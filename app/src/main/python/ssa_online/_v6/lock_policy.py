"""Causal sustained boundary-lock output policy, independent of ECG and identity."""
from collections import deque
import numpy as np
from .v4_policy import choose_expert as choose_v4

class PersistentLockPolicy:
    def __init__(self,settings):self.settings=settings;self.reset()
    def reset(self):
        self.edge_count=0;self.recovery_count=0;self.latched=False;self.last_alternative=2
        self.pin_count=0
        self.risk_remaining=0;self.signal_recovery_count=0
        self.pin_history=deque(maxlen=self.settings.get('pin_occupancy_windows',15))
        self.occupancy=deque(maxlen=self.settings.get('occupancy_windows',30))
    def step(self,candidates,quality):
        c=self.settings;p=candidates;q=quality
        self.edge_count=self.edge_count+1 if p[0]>c['upper_edge_bpm'] else 0
        self.occupancy.append(bool(p[0]>c['upper_edge_bpm']))
        pinned=abs(p[0]-180)<c.get('pin_tolerance_bpm',1.5)
        if c.get('pin_both_paths',False):pinned=pinned and abs(p[1]-180)<c.get('pin_tolerance_bpm',1.5)
        self.pin_count=self.pin_count+1 if pinned else 0
        self.pin_history.append(pinned)
        selected,reason=choose_v4(p,q,self.edge_count,c)
        mode=c.get('persistent_mode','none')
        options=[j for j in [1,2] if p[j]<c['edge_alternative_max_bpm']]
        alternative=max(options,key=lambda j:q[j]) if options else None
        sustained=self.edge_count>=c.get('persistent_windows',15)
        if mode in ['pin_latch','recurrent_pin']:sustained=self.pin_count>=c.get('persistent_windows',5)
        if c.get('use_pin_occupancy',False):
            sustained=sustained or (len(self.pin_history)==self.pin_history.maxlen and sum(self.pin_history)>=c['pin_occupancy_required'])
        if mode=='occupancy':
            sustained=len(self.occupancy)==self.occupancy.maxlen and sum(self.occupancy)>=c['occupancy_required']
        supported=alternative is not None and q[alternative]>c.get('persistent_quality_ratio',.25)*q[0]
        trigger=sustained and supported and p[0]>c['upper_edge_bpm']
        self.risk_remaining=max(0,self.risk_remaining-1)
        if mode=='recurrent_pin':
            if trigger:self.risk_remaining=c['risk_memory_windows']
            recurrence=self.risk_remaining>0 and p[0]>c['upper_edge_bpm'] and alternative is not None and q[alternative]>c['recurrence_quality_ratio']*q[0]
            if recurrence and c.get('refresh_memory_on_recurrence',False):self.risk_remaining=c['risk_memory_windows']
            trigger=trigger or recurrence
        if mode=='relaxed' and trigger:
            return alternative,'persistent_evidence'
        if mode in ['latch','occupancy','pin_latch','recurrent_pin']:
            if trigger:self.latched=True;self.last_alternative=alternative
            if self.latched:
                recovered=p[0]<c.get('recovery_bpm',170)
                if c.get('recovery_requires_agreement',False):
                    recovered=recovered and alternative is not None and abs(p[0]-p[alternative])<c['recovery_agreement_bpm']
                if mode=='recurrent_pin':
                    strong=alternative is not None and abs(p[0]-p[1])<5 and q[0]>10*q[alternative] and q[0]>=c.get('strong_recovery_min_quality',0)
                    self.signal_recovery_count=self.signal_recovery_count+1 if strong else 0
                    if self.signal_recovery_count>=5:
                        self.latched=False;self.recovery_count=0
                        if not c.get('retain_memory_after_strong_recovery',False):self.risk_remaining=0
                        return selected,reason
                self.recovery_count=self.recovery_count+1 if recovered else 0
                if self.recovery_count>=c.get('recovery_windows',5):
                    self.latched=False;self.recovery_count=0
                elif alternative is not None:
                    self.last_alternative=alternative
                    return alternative,'persistent_latched'
                else:
                    # Never reuse an old BPM: candidates must be current outputs.
                    self.latched=False;self.recovery_count=0
        return selected,reason
