"""Prefer IR; use motion-cancelled shared spectrum only with explanatory evidence."""
import numpy as np
from scipy import signal
from .enhanced_features import SOS,normalize,whiten,motion_project
from .recovery_features import BAND,BFREQ
METHODS=['sos07_infrared','sos07_acc_projected','sos07_motion_adaptive']

def extract(s,old_bpm):
    peaks=signal.find_peaks(s)[0];j=int(peaks[np.argmax(s[peaks])]) if len(peaks) else int(np.argmax(s));delta=0.
    if 0<j<len(s)-1:
        log=np.log(s[j-1:j+2]+1e-30);den=log[0]-2*log[1]+log[2]
        if den<0:delta=float(np.clip(.5*(log[0]-log[2])/den,-.5,.5))
    return dict(candidate=float(BFREQ[j]+delta*(BFREQ[1]-BFREQ[0])),
        ratio=float((s[j]+.001)/(np.interp(old_bpm,BFREQ,s)+.001)),
        prominence=float((s[j]+.001)/(s[abs(BFREQ-BFREQ[j])>10].max()+.001)),
        concentration=float(s[abs(BFREQ-BFREQ[j])<=5].sum()/(s.sum()+1e-30)))

def features(window,continuous_window,old_bpm,full=False):
    relative=window-window[:,0,None]
    small=signal.resample_poly(relative,1,5,axis=1,padtype='line');small=signal.detrend(small,axis=1,type='linear')
    baseline_free=signal.sosfiltfilt(SOS.copy(),small[:2],axis=1)
    y=normalize(baseline_free);residual=motion_project(y,small[2:])
    fraction=np.mean(residual**2,axis=1)/(np.mean(y**2,axis=1)+1e-30)
    r2=1-fraction
    # Adjust for 27 regressors fitted to 200 samples; avoid mistaking fit freedom
    # for explained motion. Require both residual channels retain real energy.
    adjusted=1-(1-r2)*(y.shape[1]-1)/(y.shape[1]-27-1)
    wi,raw=whiten(baseline_free);wp,rawp=whiten(residual)
    si=wi[1,BAND];sp=np.sqrt(wp[0]*wp[1])[BAND]
    fi=extract(si,old_bpm);fp=extract(sp,old_bpm)
    choose_motion=bool(np.mean(adjusted)>.2 and np.all(fraction>.05)
        and abs(fi['candidate']-old_bpm)<10 and fp['ratio']>=2 and abs(fp['candidate']-old_bpm)>8)
    fh=fp if choose_motion else fi
    result={key:np.array([fi[key],fp[key],fh[key]]) for key in fi}
    result.update(motion_selected=choose_motion,motion_adjusted_r2=adjusted,residual_fraction=fraction)
    if full:result.update(spectra=np.stack([si,sp,sp if choose_motion else si]),frequency_bpm=BFREQ,
        baseline_free=baseline_free,normalized=y,residual=residual,raw_spectra=np.stack([raw[1,BAND],np.sqrt(rawp[0]*rawp[1])[BAND]]))
    return result
