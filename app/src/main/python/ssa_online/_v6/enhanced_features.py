"""Completed-window nonlinear baseline and colored-noise spectral recovery.

The zero-phase filter is confined to the already received 8s window; it never
sees a later window. This is causal for window-end HR output, not sample output.
"""
import numpy as np
from scipy import signal,ndimage,linalg
from .recovery_features import FREQ,BAND,BFREQ

MODES=['window_sos_07','median_2s','savgol_2s']
COMBINES=['green','infrared','common','acc_projected']
METHODS=[m+'__'+c for m in MODES for c in COMBINES]
SOS=signal.butter(3,[.7,4.],fs=25,btype='bandpass',output='sos')

def normalize(y):
    y=signal.detrend(y,axis=1,type='linear');sd=y.std(axis=1,keepdims=True)
    return np.divide(y,sd,out=np.zeros_like(y),where=sd>np.finfo(float).tiny)

def motion_project(y,acc):
    # Estimate shared motion through nine current/past ACC taps per axis.
    a=normalize(acc);padded=np.pad(a,((0,0),(8,0)),mode='edge')
    design=np.stack([padded[ch,8-lag:8-lag+a.shape[1]] for ch in range(3) for lag in range(9)],axis=1)
    design-=design.mean(axis=0,keepdims=True)
    gram=design.T@design;regularizer=.1*np.trace(gram)/len(gram)+1e-12
    coef=linalg.solve(gram+regularizer*np.eye(len(gram)),design.T@y.T,assume_a='pos',check_finite=False)
    return y-(design@coef).T

def whiten(y):
    y=normalize(y)*np.hanning(y.shape[1])[None,:]
    power=abs(np.fft.rfft(y,n=1024,axis=1))**2
    power=ndimage.uniform_filter1d(power,size=3,axis=1,mode='nearest')
    power=np.maximum(power,0.)  # roundoff in running sums cannot be negative power
    background=ndimage.median_filter(power,size=(1,21),mode='nearest')
    floor=.05*power[:,BAND].max(axis=1,keepdims=True)+1e-30
    white=power/(background+floor)
    return white,power

def features(window,continuous_window,old_bpm,full=False):
    relative=window-window[:,0,None]
    small=signal.resample_poly(relative,1,5,axis=1,padtype='line')
    small=signal.detrend(small,axis=1,type='linear')
    p=small[:2];acc=small[2:]
    waves=[signal.sosfiltfilt(SOS.copy(),p,axis=1),
        p-ndimage.median_filter(p,size=(1,51),mode='nearest'),
        p-signal.savgol_filter(p,51,2,axis=1,mode='interp')]
    spectra=[];raw=[]
    for y in waves:
        w,power=whiten(y);projected,projpower=whiten(motion_project(normalize(y),acc))
        variants=[w[0],w[1],np.sqrt(w[0]*w[1]),np.sqrt(projected[0]*projected[1])]
        originals=[power[0],power[1],np.sqrt(power[0]*power[1]),np.sqrt(projpower[0]*projpower[1])]
        spectra.extend([s[BAND] for s in variants]);raw.extend([s[BAND] for s in originals])
    spectra=np.array(spectra);candidate=[];ratio=[];prominence=[];concentration=[]
    for s in spectra:
        # Explicitly reject monotonic band-edge shoulders as a pulse peak.
        peaks=signal.find_peaks(s)[0]
        j=int(peaks[np.argmax(s[peaks])]) if len(peaks) else int(np.argmax(s))
        delta=0.
        if 0<j<len(s)-1:
            log=np.log(s[j-1:j+2]+1e-30);den=log[0]-2*log[1]+log[2]
            if den<0:delta=float(np.clip(.5*(log[0]-log[2])/den,-.5,.5))
        bpm=float(BFREQ[j]+delta*(BFREQ[1]-BFREQ[0]));candidate.append(bpm)
        old=float(np.interp(old_bpm,BFREQ,s));ratio.append(float((s[j]+.001)/(old+.001)))
        far=abs(BFREQ-BFREQ[j])>10;prominence.append(float((s[j]+.001)/(s[far].max()+.001)))
        concentration.append(float(s[abs(BFREQ-BFREQ[j])<=5].sum()/(s.sum()+1e-30)))
    result=dict(candidate=np.array(candidate),ratio=np.array(ratio),prominence=np.array(prominence),concentration=np.array(concentration),channel_peaks=np.zeros((4,2)))
    if full:result.update(spectra=spectra,frequency_bpm=BFREQ,waveforms=np.array(waves),raw_spectra=np.array(raw))
    return result
