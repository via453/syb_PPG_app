"""Independent float64 streaming port of Temko TBME 2017 online WFPV.

Original author: Andriy Temko, https://github.com/andtem2000/PPG
Source commit: 3caf4d370f38200b6ad738c9fc61df0bc22bb87a.
This module never loads ECG labels, MATLAB outputs, or offline Viterbi models.
"""
from collections import deque
from dataclasses import dataclass
from pathlib import Path
import json
from typing import Optional
import numpy as np
from scipy import signal, linalg


@dataclass(frozen=True)
class OnlineConfig:
    fs: int = 125
    window_seconds: int = 8
    step_seconds: int = 2
    downsample_factor: int = 5
    fft_size: int = 1024
    wiener_history: int = 15
    minimum_hz: float = 1.0
    maximum_hz: float = 3.0
    history_update_after: int = 15
    initial_history_width_bpm: float = 25.0
    history_margin_bpm: float = 5.0
    regression_trigger_bpm: float = 5.0
    regression_weight: float = 0.2
    delay_correction_multiplier: float = 0.1


def matlab_round_positive(value: float) -> int:
    """MATLAB rounds nonnegative half-integers away from zero, unlike round()."""
    return int(np.floor(value+0.5))


def moving_frequency3(values: np.ndarray) -> np.ndarray:
    """Exact vector branch of upstream moving(x,3), across FREQUENCY bins."""
    values=np.asarray(values,dtype=np.float64)
    filtered=signal.lfilter(np.ones(3)/3,[1.0],values)
    # The first two entries equal the first 3-bin mean; last two use last mean.
    return filtered[np.r_[2,np.arange(2,len(values)),len(values)-1]]


class OnlineWFPV:
    """Push canonical 5 x N chunks; get completed-window dictionaries.

Channel order: PPG1, PPG2, ACCx, ACCy, ACCz. All channels are sampled at 125 Hz.
Choose history_update_after=30 for the original first 12 IEEE records and 15
for the remaining records. New devices must explicitly select a configuration.
The instance belongs to one uninterrupted recording; call reset() between them.
"""
    def __init__(self,b: np.ndarray,a: np.ndarray,config: OnlineConfig=OnlineConfig(),
                 diagnostics: bool=False):
        if config.fs!=125 or config.window_seconds!=8 or config.step_seconds!=2:
            raise ValueError('This validated original model requires 125 Hz, 8 s windows, 2 s steps.')
        if config.history_update_after not in (15,30):
            raise ValueError('Original history thresholds are 15 or 30 windows.')
        self.b=np.asarray(b,dtype=np.float64).reshape(-1).copy()
        self.a=np.asarray(a,dtype=np.float64).reshape(-1).copy()
        if len(self.a)!=9 or len(self.b)!=9 or not np.isfinite(self.a).all() or not np.isfinite(self.b).all():
            raise ValueError('Expected the original finite 9-coefficient filter arrays.')
        self.config=config
        self.diagnostics=diagnostics
        full=np.linspace(0,config.fs/config.downsample_factor,config.fft_size)
        lo=int(np.argmin(abs(full-config.minimum_hz)))
        hi=int(np.argmin(abs(full-config.maximum_hz)))
        self.frequency_hz=full[lo:hi+1]
        self._band=slice(lo,hi+1)
        self._window=config.fs*config.window_seconds
        self._step=config.fs*config.step_seconds
        self.reset()

    def reset(self) -> None:
        self._buffer=np.empty((5,0),dtype=np.float64)
        self._previous_fft=None
        self._w1=deque(maxlen=self.config.wiener_history+1)
        self._w2=deque(maxlen=self.config.wiener_history+1)
        self._previous_bpm=deque(maxlen=7)
        self._max_previous_jump=0.0
        self._range=None
        self.frames_processed=0

    def save_parameters(self,path: Path) -> None:
        """Save static algorithm parameters only, never recording state or labels."""
        np.savez_compressed(path,b=self.b,a=self.a,config_json=json.dumps(self.config.__dict__),
            format_version=np.array(1),algorithm=np.array('Temko 2017 online WFPV'))


    def push(self,samples: np.ndarray) -> list:
        """Receive new samples in time order, with no overlap between chunks.

An empty list means an 8-second window is not yet complete. Each returned
prediction becomes available at its available_at_seconds timestamp.
"""
        samples=np.asarray(samples,dtype=np.float64)
        if samples.ndim!=2 or samples.shape[0]!=5:
            raise ValueError('samples must have shape (5, N): PPG1, PPG2, ACCx, ACCy, ACCz.')
        if not np.isfinite(samples).all():
            raise ValueError('PPG/ACC contains a non-finite value.')
        if samples.shape[1]==0:
            return []
        self._buffer=np.concatenate((self._buffer,samples),axis=1)
        output=[]
        while self._buffer.shape[1]>=self._window:
            output.append(self._process_window(self._buffer[:,:self._window]))
            self._buffer=self._buffer[:,self._step:]
        # Detach the <8-second remainder from a potentially large incoming chunk.
        self._buffer=self._buffer.copy()
        return output

    def _process_window(self,segment: np.ndarray) -> dict:
        c=self.config
        filtered=signal.lfilter(self.b,self.a,segment,axis=1)  # zero state EVERY window
        ppg=filtered[:2]
        std=np.std(ppg,axis=1,ddof=1)
        if np.any(std==0):
            raise ValueError('Constant PPG channel; original normalization is undefined.')
        normalized=(ppg-ppg.mean(axis=1,keepdims=True))/std[:,None]
        average=.5*normalized[0]+.5*normalized[1]
        fft_ppg=np.fft.fft(average[::c.downsample_factor],n=c.fft_size)[self._band]
        fft_acc=np.fft.fft(filtered[2:,::c.downsample_factor],n=c.fft_size,axis=1)[:,self._band]
        refined=self.frequency_hz.copy()
        if self._previous_fft is not None:
            delta=np.angle(fft_ppg)-np.angle(self._previous_fft)
            candidates=(delta[:,None]+2*np.pi*np.arange(20)[None,:])/(2*np.pi*c.step_seconds)
            indices=np.argmin(abs(candidates-self.frequency_hz[:,None]),axis=1)
            refined=candidates[np.arange(len(indices)),indices]
        refined=moving_frequency3(refined)
        magnitude=np.abs(fft_ppg); acc=np.abs(fft_acc)
        if magnitude.max()==0 or np.any(acc.max(axis=1)==0):
            raise ValueError('Zero PPG/ACC spectral normalization; original code is undefined.')
        acc=acc/acc.max(axis=1,keepdims=True)
        noise=(acc[0]+acc[1]+acc[2])/3
        normalized_magnitude=magnitude/magnitude.max()
        self._w1.append(normalized_magnitude)
        history1=np.mean(np.stack(self._w1),axis=0)
        history1=history1/history1.max()
        gain1=1-noise/history1
        gain1[gain1<0]=-1  # preserve the original negative-gain rule
        clean1=magnitude*gain1
        self._w2.append(normalized_magnitude)
        history2=np.mean(np.stack(self._w2),axis=0)
        history2=history2/history2.max()
        clean2=magnitude*(history2/(noise+history2))
        self._w2[-1]=clean2/clean2.max()  # clean recursive history, not raw history
        emission=clean1/np.std(clean1,ddof=1)+clean2/np.std(clean2,ddof=1)
        if not np.isfinite(emission).all():
            raise ValueError('Non-finite Wiener ensemble output.')

        frame=self.frames_processed+1  # MATLAB 1-based frame index
        history_width=c.initial_history_width_bpm
        if frame>c.history_update_after:
            history_width=self._max_previous_jump+c.history_margin_bpm
        if self._range is None:
            selected=int(np.argmax(emission))
        else:
            selected=int(self._range[np.argmax(emission[self._range])])
        raw_bpm=float(refined[selected]*60)
        half_width=matlab_round_positive(history_width/((self.frequency_hz[1]-self.frequency_hz[0])*60))
        next_range=np.arange(max(0,selected-half_width),min(len(refined)-1,selected+half_width)+1)

        bpm=raw_bpm
        regression_applied=False
        if frame>5 and abs(bpm-self._previous_bpm[-1])>c.regression_trigger_bpm:
            y=np.asarray(self._previous_bpm,dtype=np.float64)[-5:]
            x=np.arange(1,len(y)+1,dtype=np.float64)
            # MATLAB polyfit(x,y,1): unscaled linear least-squares coefficients.
            coeff=linalg.lstsq(np.column_stack((x,np.ones_like(x))),y,
                               lapack_driver='gelsy',check_finite=False)[0]
            prediction=coeff[0]*(len(y)+1)+coeff[1]
            bpm=(1-c.regression_weight)*bpm+c.regression_weight*prediction
            regression_applied=True
        regression_bpm=float(bpm)
        recent=np.r_[np.asarray(self._previous_bpm),bpm]
        correction=float(np.sum(np.sign(np.diff(recent))*c.delay_correction_multiplier))
        bpm=float(bpm+correction)
        if not np.isfinite(bpm):
            raise ValueError('Non-finite final heart rate.')
        if self._previous_bpm:
            self._max_previous_jump=max(self._max_previous_jump,abs(bpm-self._previous_bpm[-1]))
        self._previous_bpm.append(bpm)
        self._previous_fft=fft_ppg
        self._range=next_range
        self.frames_processed=frame
        result=dict(estimate_bpm=bpm,window_index=frame,
            window_start_seconds=(frame-1)*c.step_seconds,
            window_center_seconds=(frame-1)*c.step_seconds+c.window_seconds/2,
            available_at_seconds=(frame-1)*c.step_seconds+c.window_seconds)
        if self.diagnostics:
            result.update(selected_index=selected,history_width_bpm=history_width,
                search_half_width_bins=half_width,raw_bpm=raw_bpm,regression_bpm=regression_bpm,
                regression_applied=regression_applied,delay_correction_bpm=correction,
                emission=emission,refined_hz=refined)
        return result


def canonical_signal(sig: np.ndarray) -> np.ndarray:
    """Select the five used channels from official 5/6-row IEEE signal layouts."""
    sig=np.asarray(sig)
    if sig.ndim!=2 or sig.shape[0] not in (5,6):
        raise ValueError('IEEE input must be channels x samples with 5 or 6 rows.')
    return np.asarray(sig[1:] if sig.shape[0]==6 else sig,dtype=np.float64)


def predict_record(model: OnlineWFPV,sig: np.ndarray,chunk_samples: int=250) -> list:
    """Replay one record; resets the model, supplies new nonoverlapping chunks."""
    if chunk_samples<1:
        raise ValueError('chunk_samples must be positive.')
    sig=canonical_signal(sig)
    model.reset()
    result=[]
    for start in range(0,sig.shape[1],chunk_samples):
        result.extend(model.push(sig[:,start:start+chunk_samples]))
    return result
