"""Current completed-window baseline/FFT evidence, no ECG or identity inputs."""
import numpy as np
from scipy import signal
from .assets import B, A

FS=125;NFFT=1024;FREQ=np.fft.rfftfreq(NFFT,1/25)*60
BAND=(FREQ>=40)&(FREQ<=180);BFREQ=FREQ[BAND]
MODES=['mean_zero_state','linear_zero_state','linear_hann','continuous_sos_hann']
COMBINES=['mean','common','motion_suppressed']
METHODS=[m+'__'+c for m in MODES for c in COMBINES]
SOS=signal.butter(4,[.4,4.],fs=125,btype='bandpass',output='sos')

class ContinuousBandpass:
    def __init__(self):self.reset()
    def reset(self):self.origin=None;self.zi=np.zeros((SOS.shape[0],2,2))
    def process(self,x):
        x=np.asarray(x,dtype=float)
        if x.shape[1]==0:return np.empty((2,0))
        if self.origin is None:self.origin=x[:2,0].copy()
        y,self.zi=signal.sosfilt(SOS.copy(),x[:2]-self.origin[:,None],axis=1,zi=self.zi)
        return y

def standardize(y):
    y=y-y.mean(axis=1,keepdims=True);sd=y.std(axis=1,keepdims=True)
    return np.divide(y,sd,out=np.zeros_like(y),where=sd>np.finfo(float).tiny)

def features(window,continuous_window,old_bpm,full=False):
    # Work relative to a fixed sample before fitting a local baseline, avoiding
    # large-ADC-offset cancellation. All samples have already arrived at output.
    relative=window-window[:,0,None]
    small=signal.resample_poly(relative,1,5,axis=1,padtype='line')
    linear=signal.detrend(small,axis=1,type='linear')
    centered=relative[:2]-relative[:2].mean(axis=1,keepdims=True)
    linear_native=signal.detrend(relative[:2],axis=1,type='linear')
    representations=[signal.lfilter(B,A,centered,axis=1)[:,::5],
        signal.lfilter(B,A,linear_native,axis=1)[:,::5],linear[:2],continuous_window[:,::5]]
    motion=standardize(linear[2:])*np.hanning(small.shape[1])[None,:]
    accpower=(abs(np.fft.rfft(motion,n=NFFT,axis=1))**2).mean(axis=0)
    accpower=accpower/(accpower[BAND].max()+np.finfo(float).tiny)
    spectra=[];channel_peaks=[];wave=[]
    for i,y in enumerate(representations):
        y=standardize(y)
        if i>=2:y=y*np.hanning(y.shape[1])[None,:]
        ft=np.fft.rfft(y,n=NFFT,axis=1);power=abs(ft)**2
        power=power/(power[:,BAND].max(axis=1,keepdims=True)+np.finfo(float).tiny)
        mean=power.mean(axis=0);common=np.sqrt(power[0]*power[1]);suppressed=common/(1+3*accpower)
        channel_peaks.append(BFREQ[np.argmax(power[:,BAND],axis=1)])
        for s in [mean,common,suppressed]:spectra.append(s[BAND])
        if full:wave.append(y)
    spectra=np.array(spectra);indices=np.argmax(spectra,axis=1);out=[];ratio=[];prominence=[];concentration=[]
    for s,j in zip(spectra,indices):
        # Local log-power interpolation reduces fixed FFT-bin quantization.
        delta=0.
        if 0<j<len(s)-1:
            log=np.log(s[j-1:j+2]+1e-30);den=log[0]-2*log[1]+log[2]
            if den<0:delta=float(np.clip(.5*(log[0]-log[2])/den,-.5,.5))
        bpm=float(BFREQ[j]+delta*(BFREQ[1]-BFREQ[0]));out.append(bpm)
        old=float(np.interp(old_bpm,BFREQ,s));ratio.append(float((s[j]+.001)/(old+.001)))
        far=abs(BFREQ-BFREQ[j])>10
        prominence.append(float((s[j]+.001)/(s[far].max()+.001)))
        concentration.append(float(s[abs(BFREQ-BFREQ[j])<=5].sum()/(s.sum()+1e-30)))
    result=dict(candidate=np.array(out),ratio=np.array(ratio),prominence=np.array(prominence),
        concentration=np.array(concentration),channel_peaks=np.array(channel_peaks))
    if full:result.update(spectra=spectra,frequency_bpm=BFREQ,waveforms=np.array(wave),accpower=accpower[BAND])
    return result
