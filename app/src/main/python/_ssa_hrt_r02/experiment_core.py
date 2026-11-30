"""Signal-only experimental Temko; no reference, subject or dataset input."""
from dataclasses import dataclass, asdict
import numpy as np
from scipy import signal
from . import baseline_core as base

@dataclass(frozen=True)
class Experiment:
    linear_trend: bool = False
    history_reset: float = 0.0
    acc_alpha: float = 1.0
    candidate_reward: float = 0.0
    recovery: bool = False

def peak_mask(row, bpm, width=3, top=None):
    peaks, props = signal.find_peaks(row, prominence=0)
    if top is not None:
        peaks = peaks[np.argsort(props['prominences'], kind='stable')[-top:]]
    if not len(peaks): return np.zeros(len(row), bool)
    return np.any(abs(bpm[:,None]-bpm[peaks][None,:]) <= width, axis=1)

def frontend(sig, model, linear_trend=False):
    """Exact baseline filtering/FFT; optional linear detrend is the sole change."""
    cfg=model.config; window=cfg.window_seconds*cfg.fs; step=cfg.step_seconds*cfg.fs
    sig=np.asarray(sig, float)
    if sig.ndim != 2 or sig.shape[0] != 5 or sig.shape[1] < window or not np.isfinite(sig).all():
        raise ValueError('Expected finite five-channel signal of >=8 seconds')
    f,band=base.frequency_grid(cfg); bpm=f*60
    n=(sig.shape[1]-window)//step+1; shape=(n,len(f))
    magnitude=np.zeros(shape); noise=np.zeros(shape); refined=np.zeros(shape)
    acf_support=np.zeros(shape,bool); previous=None; events=[]
    rate=cfg.fs/cfg.downsample_factor
    lag_low=max(1,int(np.ceil(rate/f[-1]))); lag_high=int(np.floor(rate/f[0]))
    for t in range(n):
        # Match upstream advanced channel indexing (C-order window). A plain
        # slice of a Fortran-order DaLiA input changes reduction rounding.
        x=base.prepare_window(sig[[0,1,2,3,4],t*step:t*step+window],cfg.ppg_baseline_mode)
        if linear_trend: x[:2]=signal.detrend(x[:2],axis=1,type='linear')
        filtered=signal.lfilter(model.b,model.a,x,axis=1)
        p=filtered[:2]; sd=p.std(axis=1,ddof=1)
        if np.any(sd==0): raise ValueError(f'Constant PPG at {t}')
        normalized=(p-p.mean(axis=1,keepdims=True))/sd[:,None]
        avg=.5*normalized[0]+.5*normalized[1]
        fft=np.fft.fft(avg[::cfg.downsample_factor],n=cfg.fft_size)[band]
        acc=np.abs(np.fft.fft(filtered[2:,::cfg.downsample_factor],n=cfg.fft_size,axis=1)[:,band])
        phase=f.copy()
        if previous is not None:
            delta=np.angle(fft)-np.angle(previous)
            cand=(delta[:,None]+2*np.pi*np.arange(20)[None,:])/(2*np.pi*cfg.step_seconds)
            j=np.argmin(abs(cand-f[:,None]),axis=1)
            phase=cand[np.arange(len(f)),j]
        refined[t]=base.moving_matlab(phase,cfg.phase_smoothing); previous=fft
        magnitude[t]=np.abs(fft)
        if magnitude[t].max()==0: raise ValueError(f'Zero spectrum at {t}')
        mx=acc.max(axis=1,keepdims=True)
        for axis in np.flatnonzero(mx[:,0]==0): events.append(dict(kind='zero_acc',window=t,axis=int(axis)))
        norm=np.divide(acc,mx,out=np.zeros_like(acc),where=mx!=0)
        noise[t]=(norm[0]+norm[1]+norm[2])/3
        short=avg[::cfg.downsample_factor]; short=short-short.mean()
        ac=signal.correlate(short,short,mode='full',method='direct')[len(short)-1:]
        ac/=max(ac[0],1e-30)
        peaks=signal.find_peaks(ac)[0]
        peaks=peaks[(peaks>=lag_low)&(peaks<=lag_high)&(ac[peaks]>0)]
        if len(peaks): acf_support[t]=np.any(abs(bpm[:,None]-60*rate/peaks[None,:])<=5,axis=1)
    return dict(magnitude=magnitude,noise=noise,refined=refined,frequency=f,
                acf_support=acf_support,zero_events=np.array([[e['window'],e['axis']] for e in events],int).reshape(-1,2))

def emissions(front, model, experiment):
    mag=front['magnitude']; bpm=front['frequency']*60; n,k=mag.shape
    w1=np.zeros_like(mag); w2=np.zeros_like(mag); em=np.zeros_like(mag)
    original_em=np.zeros_like(mag); support=np.zeros_like(mag,dtype=bool)
    history_start=0; prev_peaks=np.zeros(k,bool); persistent=np.zeros(k,int); events=[]
    for t in range(n):
        norm=mag[t]/mag[t].max(); w1[t]=norm
        start=max(history_start,t-model.config.wiener_history)
        if experiment.history_reset and t>0:
            historical=w1[max(0,t-model.config.wiener_history):t].mean(axis=0)
            distance=.5*np.sum(abs(norm/norm.sum()-historical/historical.sum()))
            if distance>experiment.history_reset:
                history_start=t; start=t
                events.append(dict(kind='history_reset',window=t,distance=float(distance),threshold=experiment.history_reset))
        ns=front['noise'][t].copy(); peaks=peak_mask(norm,bpm,3)
        if experiment.acc_alpha<1 and t:
            protected=peaks&prev_peaks&(norm>=.3)&(ns>=.3)
            if protected.any():
                ns[protected]*=experiment.acc_alpha
                events.append(dict(kind='acc_softening',window=t,bins=np.flatnonzero(protected).tolist(),alpha=experiment.acc_alpha))
        prev_peaks=peaks
        h1=w1[start:t+1].mean(axis=0); h1/=h1.max()
        wf1=1-ns/h1; wf1[wf1<0]=-1; clean1=mag[t]*wf1
        w2[t]=norm; h2=w2[start:t+1].mean(axis=0); h2/=h2.max()
        # Keep baseline multiply ordering exactly, to preserve B0 bitwise output.
        clean2=mag[t]*(h2/(ns+h2))
        w2[t]=clean2/clean2.max()
        row=clean1/clean1.std(ddof=1)+clean2/clean2.std(ddof=1)
        original_em[t]=row
        if experiment.candidate_reward:
            raw_candidates=peak_mask(norm,bpm,5,3)
            union=raw_candidates|peak_mask(row,bpm,5,3)
            supported=union&raw_candidates&front['acf_support'][t]
            persistent=np.where(supported,persistent+1,0)
            support[t]=persistent>=3
            if support[t].any():
                row=row.copy(); row[support[t]]+=experiment.candidate_reward*np.ptp(original_em[t])
                events.append(dict(kind='candidate_reward',window=t,bins=np.flatnonzero(support[t]).tolist(),weight=experiment.candidate_reward))
        em[t]=row
    if not np.isfinite(em).all(): raise ValueError('Non-finite emissions')
    return em,original_em,support,events

def decode_recovery(transition, em, support, original_em):
    """Original initialization/recurrence, with signal-triggered time-varying T."""
    n,k=em.shape
    with np.errstate(divide='ignore'): log_tr=np.log(transition)
    relaxed=np.log(.99*transition+.01/k)
    old=np.diag(log_tr)*em[0]; pointers=np.full((n,k),-1,int)
    conflict=0; events=[]
    for t in range(n):
        track=int(np.argmax(np.where(np.isnan(old),-np.inf,old)))
        alternative=int(np.argmax(np.where(support[t],em[t],-np.inf)))
        advantage=float(em[t,alternative]-em[t,track]); scale=float(np.ptp(original_em[t]))
        if support[t].any() and alternative!=track and advantage>.2*scale: conflict+=1
        else: conflict=0
        use=log_tr
        if conflict>=3:
            use=relaxed; conflict=0
            events.append(dict(kind='recovery',window=t,previous_state=track,alternative=alternative,
                               advantage=advantage,threshold=.2*scale,uniform_mix=.01))
        candidates=old[:,None]+use
        candidates=np.where(np.isnan(candidates),-np.inf,candidates)
        best=np.argmax(candidates,axis=0); values=candidates[best,np.arange(k)]
        pointers[t]=np.where(values>-np.inf,best,-1); old=em[t]+values
    path=np.empty(n,int); path[-1]=np.argmax(old)
    for t in range(n-2,-1,-1): path[t]=pointers[t+1,path[t+1]]
    if (path<0).any(): raise ValueError('Unreachable recovery path')
    return path,events

def predict_front(front, model, experiment):
    em,original,support,events=emissions(front,model,experiment)
    if experiment.recovery:
        path,recover_events=decode_recovery(model.transition,em,support,original); events+=recover_events
    else: path,_=base.viterbi_matlab(model.transition,em.T)
    raw=60*front['refined'][np.arange(len(path)),path]
    estimate=base.moving_matlab(raw,model.config.output_smoothing)
    bpm=front['frequency']*60; q=[]
    for t,value in enumerate(estimate):
        target=abs(bpm-value)<=5
        norm=front['magnitude'][t]/front['magnitude'][t].max()
        s1=float(norm[target].max()) if target.any() else 0.
        peaks=signal.find_peaks(original[t])[0]
        peaks=peaks[np.argsort(original[t,peaks])[-3:]]
        s2=float(np.any(abs(bpm[peaks]-value)<=5))
        q.append((s1+s2)/2)
    events += [dict(kind='zero_acc',window=int(t),axis=int(a)) for t,a in front['zero_events']]
    return dict(estimate=estimate,estimate_raw=raw,path=path,confidence=np.asarray(q),
                emissions=em,frequency=front['frequency'],events=events)

def predict(sig, model, config):
    return predict_front(frontend(sig,model,config.linear_trend),model,config)
