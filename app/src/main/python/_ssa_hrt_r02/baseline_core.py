"""Temko with explicit per-window PPG centering BEFORE the original filter.

Upstream: https://github.com/andtem2000/PPG
Commit: 3caf4d370f38200b6ad738c9fc61df0bc22bb87a
The nonstandard details below deliberately reproduce the released MATLAB code.
Prediction accepts PPG/ACC and a fitted transition model, never ECG labels.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Tuple
import json
import numpy as np
from scipy import signal

RECORD_IDS = tuple(['DATA_01_TYPE01'] + [f'DATA_{i:02d}_TYPE02' for i in range(2,13)] +
    ['DATA_S04_T01','TEST_S01_T01','TEST_S02_T01','TEST_S02_T02','TEST_S03_T02',
     'TEST_S04_T02','TEST_S05_T02','TEST_S06_T01','TEST_S06_T02','TEST_S07_T02','TEST_S08_T01'])

@dataclass(frozen=True)
class Config:
    fs: int = 125
    downsample_factor: int = 5
    fft_size: int = 1024
    wiener_history: int = 15
    window_seconds: int = 8
    step_seconds: int = 2
    minimum_hz: float = 0.5
    maximum_hz: float = 220.0 / 60.0
    phase_smoothing: int = 3
    transition_smoothing: int = 4
    output_smoothing: int = 4
    ppg_baseline_mode: str = 'window_mean'

    def __post_init__(self):
        if self.ppg_baseline_mode not in ('window_mean', 'none'):
            raise ValueError('ppg_baseline_mode must be window_mean or none.')


def prepare_window(segment: np.ndarray, mode: str = 'window_mean') -> np.ndarray:
    """Remove each PPG channel's constant window mean; retain ACC and input."""
    if mode not in ('window_mean', 'none'):
        raise ValueError('Unknown PPG baseline mode.')
    window = np.array(segment, dtype=np.float64, copy=True)
    if window.ndim != 2 or window.shape[0] != 5 or window.shape[1] == 0:
        raise ValueError('Expected five channels: PPG, PPG, ACCx, ACCy, ACCz.')
    if mode == 'window_mean':
        window[:2] -= window[:2].mean(axis=1, keepdims=True)
    return window


def moving_matlab(x: np.ndarray, width: int) -> np.ndarray:
    """Default-mean branch of the repository's moving.m, including edge rules.

MATLAB uses different alignments for a vector and a multi-column matrix.
Returns a 1-D result for a vector; matrix smoothing operates vertically.
"""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim not in (1,2) or width < 1:
        raise ValueError('Expected a vector/matrix and positive smoothing width.')
    vector = x.ndim == 1 or 1 in x.shape
    if vector:
        x = x.reshape(-1)
    if width == 1:
        return x.copy()
    n = x.shape[0]
    if n < width:
        raise ValueError('Input shorter than original MATLAB moving window.')
    half = width // 2
    odd = width % 2
    kernel = np.ones(width, dtype=np.float64) / width
    if vector:
        filtered = signal.lfilter(kernel, [1.0], x)
        indices = np.r_[np.full(half-1+odd,width-1),np.arange(width-1,n),np.full(half,n-1)]
        return filtered[indices.astype(np.int64)]
    # MATLAB conv2(...,'same') starts at floor(kernel_size/2) in the full result.
    full = signal.convolve2d(x, kernel[:,None], mode='full')
    y = full[half:half+n].copy()
    leading = half - (1-odd)
    y[:leading] = y[half+odd-1]
    y[n-half:] = y[n-half-1]
    return y


def frequency_grid(config: Config) -> Tuple[np.ndarray, slice]:
    """Keep MATLAB's endpoint-inclusive linspace; do not substitute fftfreq."""
    full = np.linspace(0, config.fs/config.downsample_factor, config.fft_size)
    lo = int(np.argmin(np.abs(full-config.minimum_hz)))
    hi = int(np.argmin(np.abs(full-config.maximum_hz)))
    return full[lo:hi+1], slice(lo,hi+1)


def fit_transition(label_sequences: Iterable[np.ndarray], n_states: int,
                   smoothing: int = 4, minimum_bpm: float = 30.0, maximum_bpm: float = 220.0) -> np.ndarray:
    """trans_prob.m followed by moving(trans_full',4)'.

The caller explicitly selects training labels; held-out labels must be excluded.
Zero rows become eps before smoothing, and rows are NOT renormalized afterward.
"""
    if not 0 < minimum_bpm < maximum_bpm:
        raise ValueError('Invalid BPM range.')
    edges = np.linspace(minimum_bpm,maximum_bpm,n_states+1)
    counts = np.zeros((n_states,n_states), dtype=np.float64)
    num_sequences = 0
    for labels in label_sequences:
        labels = np.asarray(labels,dtype=np.float64).reshape(-1)
        if labels.size < 2 or not np.isfinite(labels).all():
            raise ValueError('Training labels must contain at least two finite BPMs.')
        bins = np.searchsorted(edges,labels,side='right')-1
        bins[(labels<minimum_bpm)|(labels>maximum_bpm)] = 0  # histc out-of-range -> MATLAB bin 1
        bins[labels==maximum_bpm] = n_states-1
        np.add.at(counts,(bins[:-1],bins[1:]),1.0)
        num_sequences += 1
    if not num_sequences:
        raise ValueError('No training sequences supplied.')
    row_sums = counts.sum(axis=1,keepdims=True)
    raw = np.full_like(counts,np.finfo(np.float64).eps)
    np.divide(counts,row_sums,out=raw,where=row_sums!=0)
    return moving_matlab(raw.T,smoothing).T


def viterbi_matlab(transition: np.ndarray, emissions: np.ndarray) -> Tuple[np.ndarray,float]:
    """Reproduce viterbi_path2.m (zero-based returned states).

Emissions are additive scores, NOT log-transformed probabilities. Preserve
diag(log(TR))*emissions[:,0] initialization and first-index tie breaking.
"""
    tr = np.asarray(transition,dtype=np.float64)
    em = np.asarray(emissions,dtype=np.float64)
    if tr.ndim!=2 or tr.shape[0]!=tr.shape[1] or em.ndim!=2 or em.shape[0]!=tr.shape[0]:
        raise ValueError('Transition/emission shape mismatch.')
    if not np.isfinite(tr).all() or np.any(tr<0) or not np.isfinite(em).all():
        raise ValueError('Invalid transition or emission values.')
    states, frames = em.shape
    if frames==0:
        return np.empty(0,dtype=np.int64),float('-inf')
    with np.errstate(divide='ignore',invalid='ignore'):
        log_tr = np.log(tr)
        old = np.diag(log_tr)*em[:,0]
    pointers = np.full((states,frames),-1,dtype=np.int64)
    for t in range(frames):
        with np.errstate(invalid='ignore'):
            candidates = old[:,None]+log_tr
        # MATLAB's explicit strict > loop ignores NaN candidates.
        candidates = np.where(np.isnan(candidates),-np.inf,candidates)
        best_prev = np.argmax(candidates,axis=0)
        best = candidates[best_prev,np.arange(states)]
        pointers[:,t] = np.where(best>-np.inf,best_prev,-1)
        old = em[:,t]+best
    final = int(np.argmax(old))
    score = float(old[final])
    path = np.empty(frames,dtype=np.int64)
    path[-1] = final
    for t in range(frames-2,-1,-1):
        path[t] = pointers[path[t+1],t+1]
        if path[t]<0:
            raise ValueError('Zero transition probability encountered in backtracking.')
    return path,score


def spectral_features(sig: np.ndarray, b: np.ndarray, a: np.ndarray,
                      ppg_channels: Tuple[int,int], acc_channels: Tuple[int,int,int],
                      config: Config) -> Tuple[np.ndarray,np.ndarray,np.ndarray,np.ndarray]:
    """Windowed PPG/ACC -> Wiener ensemble emissions and phase-refined Hz."""
    sig = np.asarray(sig,dtype=np.float64)
    channels = tuple(ppg_channels)+tuple(acc_channels)
    window = config.window_seconds*config.fs
    step = config.step_seconds*config.fs
    if sig.ndim!=2 or len(set(channels))!=5 or min(channels)<0 or max(channels)>=sig.shape[0]:
        raise ValueError('Expected channels x samples and five distinct PPG/ACC channels.')
    if sig.shape[1]<window or not np.isfinite(sig[list(channels)]).all():
        raise ValueError('Input must have >=8 seconds of finite PPG/ACC data.')
    n_frames = (sig.shape[1]-window)//step+1
    freq, band = frequency_grid(config)
    n_freq = len(freq)
    w1_history = np.zeros((n_frames,n_freq))
    w2_history = np.zeros_like(w1_history)
    emissions = np.zeros_like(w1_history)
    refined = np.zeros_like(w1_history)
    previous_fft = None
    zero_acc_events = []
    for t in range(n_frames):
        segment = sig[list(channels),t*step:t*step+window]
        segment = prepare_window(segment, config.ppg_baseline_mode)
        filtered = signal.lfilter(b,a,segment,axis=1)  # reset state in EVERY window
        ppg = filtered[:2]
        ppg_std = np.std(ppg,axis=1,ddof=1)
        if np.any(ppg_std==0):
            raise ValueError(f'Constant PPG channel in window {t}; original code is undefined.')
        normalized = (ppg-ppg.mean(axis=1,keepdims=True))/ppg_std[:,None]
        average = .5*normalized[0]+.5*normalized[1]
        fft_ppg = np.fft.fft(average[::config.downsample_factor],n=config.fft_size)[band]
        fft_acc = np.fft.fft(filtered[2:,::config.downsample_factor],n=config.fft_size,axis=1)[:,band]
        phase_freq = freq.copy()
        if previous_fft is not None:
            delta = np.angle(fft_ppg)-np.angle(previous_fft)
            candidates = (delta[:,None]+2*np.pi*np.arange(20)[None,:])/(2*np.pi*config.step_seconds)
            selected = np.argmin(np.abs(candidates-freq[:,None]),axis=1)
            phase_freq = candidates[np.arange(n_freq),selected]
        refined[t] = moving_matlab(phase_freq,config.phase_smoothing)
        previous_fft = fft_ppg
        magnitude = np.abs(fft_ppg)
        acc_magnitude = np.abs(fft_acc)
        if magnitude.max()==0:
            raise ValueError(f'Zero PPG spectral normalization in window {t}; original code is undefined.')
        acc_peaks = acc_magnitude.max(axis=1,keepdims=True)
        for axis in np.flatnonzero(acc_peaks[:,0]==0):
            zero_acc_events.append((t, int(axis)))
        # User-approved: a zero ACC spectrum contributes zero noise; retain /3.
        acc_normalized = np.divide(acc_magnitude,acc_peaks,out=np.zeros_like(acc_magnitude),where=acc_peaks!=0)
        noise = (acc_normalized[0]+acc_normalized[1]+acc_normalized[2])/3
        w1_history[t] = magnitude/magnitude.max()
        start = max(0,t-config.wiener_history)  # 15 prior windows PLUS the current one
        history1 = w1_history[start:t+1].mean(axis=0)
        history1 = history1/history1.max()
        wf1 = 1-noise/history1
        wf1[wf1<0] = -1  # upstream uses -1, not zero clipping
        clean1 = magnitude*wf1
        w2_history[t] = magnitude/magnitude.max()
        history2 = w2_history[start:t+1].mean(axis=0)
        history2 = history2/history2.max()
        wf2 = history2/(noise+history2)
        clean2 = magnitude*wf2
        w2_history[t] = clean2/clean2.max()  # recursive CLEAN history for future windows
        emissions[t] = clean1/np.std(clean1,ddof=1)+clean2/np.std(clean2,ddof=1)
    if not np.isfinite(emissions).all():
        raise ValueError('Non-finite spectral features; no silent clipping or imputation.')
    return emissions,refined,freq,np.asarray(zero_acc_events,dtype=np.int64).reshape(-1,2)


@dataclass
class WFPVModel:
    b: np.ndarray
    a: np.ndarray
    transition: np.ndarray
    training_records: Tuple[str,...]
    excluded_record: str
    config: Config = Config()

    def predict(self, sig: np.ndarray, ppg_channels: Tuple[int,int],
                acc_channels: Tuple[int,int,int], diagnostics: bool = False) -> dict:
        emissions,refined,freq,zero_acc_events = spectral_features(sig,self.b,self.a,ppg_channels,acc_channels,self.config)
        path,score = viterbi_matlab(self.transition,emissions.T)
        raw = 60*refined[np.arange(len(path)),path]
        estimate = moving_matlab(raw,self.config.output_smoothing)
        result = dict(estimate_raw=raw,estimate=estimate,path=path,zero_acc_events=zero_acc_events,
            ppg_baseline_mode=np.array(self.config.ppg_baseline_mode),
            window_start_seconds=np.arange(len(path))*self.config.step_seconds,
            window_center_seconds=np.arange(len(path))*self.config.step_seconds+self.config.window_seconds/2,
            window_end_seconds=np.arange(len(path))*self.config.step_seconds+self.config.window_seconds)
        if diagnostics:
            result.update(emissions=emissions,refined_hz=refined,frequency_hz=freq,score=score)
        return result

    def save(self, path: Path) -> None:
        np.savez_compressed(path,b=self.b,a=self.a,transition=self.transition,
            training_records=np.asarray(self.training_records),excluded_record=self.excluded_record,
            config_json=json.dumps(self.config.__dict__),format_version=np.array(2))

    @classmethod
    def load(cls, path: Path) -> 'WFPVModel':
        with np.load(path,allow_pickle=False) as z:
            if int(z['format_version'])!=2:
                raise ValueError('Expected model format 2; explicitly convert old models with from_legacy().')
            config = json.loads(str(z['config_json']))
            if 'ppg_baseline_mode' not in config:
                raise ValueError('Model must explicitly record ppg_baseline_mode.')
            return cls(z['b'],z['a'],z['transition'],tuple(z['training_records'].tolist()),
                       str(z['excluded_record']),Config(**config))

    @classmethod
    def from_legacy(cls, path: Path, baseline_mode: str = 'window_mean') -> 'WFPVModel':
        """Explicitly opt into centering while reusing all frozen numerical weights."""
        with np.load(path, allow_pickle=False) as z:
            if int(z['format_version']) != 1:
                raise ValueError('from_legacy requires original model format 1.')
            config = json.loads(str(z['config_json']))
            config['ppg_baseline_mode'] = baseline_mode
            return cls(z['b'].copy(), z['a'].copy(), z['transition'].copy(),
                       tuple(z['training_records'].tolist()), str(z['excluded_record']), Config(**config))
