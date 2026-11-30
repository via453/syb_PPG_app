"""Causal three-path WFPV with signal evidence and upper-edge protection.

No dataset identifiers or ECG enter this module. Three experts keep independent
state. A choice only changes the emitted estimate, never an expert's history.
"""
import numpy as np
from scipy.signal import detrend
from .lock_policy import PersistentLockPolicy
from .recovery_policy import RecoveryPolicy
from .recovery_features import ContinuousBandpass
from .adaptive_features import features
from .online_wfpv import OnlineWFPV
from .baseline_online import BaselineRemovedWFPV
from .adaptive_online import AdaptiveWFPV


def evidence_quality(window,bpms,floor=.01):
    y=detrend(np.asarray(window[:2,::5],float),axis=1,type='linear')
    sd=y.std(axis=1,keepdims=True)
    y=np.divide(y,sd,out=np.zeros_like(y),where=sd>0)
    ft=np.fft.rfft(y*np.hanning(y.shape[1])[None,:],n=1024,axis=1)
    power=(abs(ft)**2).mean(axis=0)
    power=np.convolve(power,np.array([1,2,3,4,3,2,1])/16,mode='same')
    power=power/(power.max()+np.finfo(float).tiny)
    freq=np.fft.rfftfreq(1024,d=1/25)
    return np.interp(np.asarray(bpms)/60,freq,power)+floor


def choose_expert(candidates,quality,edge_count,c):
    best=int(np.argmax(quality))
    selected=0;reason='default_highpass'
    if best==1 and quality[best]>c['switch_quality_ratio']*quality[0] and abs(candidates[best]-candidates[0])>c['minimum_disagreement_bpm']:
        selected=best;reason='spectral_evidence'
    if edge_count>=c['edge_consecutive_windows']:
        options=[j for j in [1,2] if candidates[j]<c['edge_alternative_max_bpm']]
        if options:
            alternative=max(options,key=lambda j:quality[j])
            if quality[alternative]>c['edge_quality_ratio']*quality[0]:
                selected=alternative;reason='upper_edge_guard'
    return selected,reason


class GuardedAdaptiveWFPV:
    def __init__(self,original,highpass,center,settings,diagnostics=False):
        self.original=original;self.highpass=highpass;self.center=center
        self.config=original.config;self.settings=settings;self.diagnostics=diagnostics
        self.reset()


    def reset(self):
        for expert in [self.original,self.highpass,self.center]:expert.reset()
        self._pending=np.empty((5,0));self._quality_buffer=np.empty((5,0))
        self.baseline_enabled=None;self.initial_dc_ratios=None
        self.policy=PersistentLockPolicy(self.settings)
        self.recovery_policy=RecoveryPolicy(self.settings['recovery'])
        self.recovery_filter=ContinuousBandpass();self._recovery_buffer=np.empty((2,0))
        self.recovery_profile_seen=False
        self.edge_count=0;self.selection_counts=np.zeros(4,int);self.guard_count=0;self.recovery_count=0

    def push(self,samples):
        x=np.asarray(samples,dtype=np.float64)
        if x.ndim!=2 or x.shape[0]!=5 or not np.isfinite(x).all():
            raise ValueError('Expected finite5xN new samples.')
        if self.baseline_enabled is None:
            self._pending=np.concatenate([self._pending,x],axis=1)
            if self._pending.shape[1]<1000:return []
            first=self._pending[:2,:1000];sd=first.std(axis=1,ddof=1)
            self.initial_dc_ratios=np.divide(abs(first.mean(axis=1)),sd,out=np.full(2,np.inf),where=sd>0)
            self.baseline_enabled=bool(np.all(self.initial_dc_ratios>self.settings['dc_ratio_threshold']))
            x=self._pending;self._pending=np.empty((5,0))
        if not self.baseline_enabled:
            out=self.original.push(x)
            for r in out:r.update(selected_expert=2,selection_reason='low_dc_bypass')
            self.selection_counts[2]+=len(out)
            return out
        self._quality_buffer=np.concatenate([self._quality_buffer,x],axis=1)
        self._recovery_buffer=np.concatenate([self._recovery_buffer,self.recovery_filter.process(x)],axis=1)
        paths=[self.highpass.push(x),self.center.push(x),self.original.push(x)]
        if not len(paths[0])==len(paths[1])==len(paths[2]):
            raise RuntimeError('Expert window schedules diverged.')
        output=[]
        for group in zip(*paths):
            candidates=np.array([r['estimate_bpm'] for r in group])
            quality=evidence_quality(self._quality_buffer[:,:1000],candidates,self.settings['quality_floor'])
            self.edge_count=self.edge_count+1 if candidates[0]>self.settings['upper_edge_bpm'] else 0
            selected,reason=self.policy.step(candidates,quality)
            r=dict(group[selected]);previous_bpm=r['estimate_bpm']
            risk=self.policy.latched or self.policy.risk_remaining>0
            self.recovery_profile_seen=self.recovery_profile_seen or risk
            active=self.recovery_profile_seen if self.settings['recovery']['activation_scope']=='profile_seen' else risk
            recovery_features=features(self._quality_buffer[:,:1000],self._recovery_buffer[:,:1000],previous_bpm) if active else None
            recovered,changed,recovery_reason=self.recovery_policy.step(recovery_features,previous_bpm,active)
            if changed:
                selected=3;reason=recovery_reason;r['estimate_bpm']=recovered;self.recovery_count+=1
            self.selection_counts[selected]+=1
            r.update(previous_estimate_bpm=previous_bpm,recovery_applied=changed,recovery_reason=recovery_reason,risk_memory_remaining=self.policy.risk_remaining,recovery_profile_seen=self.recovery_profile_seen)
            self.guard_count+=int(reason=='upper_edge_guard')
            r.update(selected_expert=selected,selection_reason=reason,persistent_lock=self.policy.latched)
            if self.diagnostics:
                r.update(selected_expert=selected,selection_reason=reason,expert_candidates_bpm=candidates,
                         expert_quality=quality,edge_count=self.edge_count,pin_count=self.policy.pin_count)
            output.append(r)
            self._quality_buffer=self._quality_buffer[:,250:]
            self._recovery_buffer=self._recovery_buffer[:,250:]
        self._quality_buffer=self._quality_buffer.copy()
        self._recovery_buffer=self._recovery_buffer.copy()
        return output
