"""Causal, persistent PPG baseline removal before the frozen original WFPV.

Only current/past PPG samples determine the baseline. Process each new sample
once, and reset both layers at a recording boundary or true acquisition gap.
The two ACC channels plus ACCz (rows 2:5) pass through unchanged.
"""
from pathlib import Path
import json
import numpy as np
from scipy.signal import lfilter

from .online_wfpv import OnlineWFPV



class CausalBaselineRemover:
    """Stateful first-order high-pass for the two PPG rows of 5xN new samples.

    y[n] = a * (x[n]-x[n-1]+y[n-1]), a=exp(-2*pi*fc/fs).
    Set x[-1]=x[0], y[-1]=0. Subtracting a fixed first-sample origin
    before lfilter is algebraically equivalent and avoids cancellation of large
    ADC offsets. This is not per-window mean subtraction or filtfilt.
    """
    def __init__(self, fs_hz=125, cutoff_hz=.3):
        if not np.isfinite([fs_hz,cutoff_hz]).all() or fs_hz<=0 or not 0<cutoff_hz<fs_hz/2:
            raise ValueError('Require finite fs>0 and 0<cutoff<Nyquist.')
        self.fs_hz=float(fs_hz)
        self.cutoff_hz=float(cutoff_hz)
        self.alpha=float(np.exp(-2*np.pi*cutoff_hz/fs_hz))
        self._b=np.array([self.alpha,-self.alpha])
        self._a=np.array([1.,-self.alpha])
        self.reset()

    def reset(self):
        self._origin=None
        self._zi=np.zeros((2,1),dtype=np.float64)

    def process(self,samples):
        x=np.asarray(samples,dtype=np.float64)
        if x.ndim!=2 or x.shape[0]!=5:
            raise ValueError('Expected 5xN new samples: PPG1, PPG2, ACCx/y/z.')
        if not np.isfinite(x).all():
            raise ValueError('Input contains non-finite samples; split/reset at gaps.')
        y=x.copy()
        if not x.shape[1]:
            return y
        if self._origin is None:
            self._origin=x[:2,0].copy()
        y[:2],self._zi=lfilter(self._b,self._a,x[:2]-self._origin[:,None],axis=1,zi=self._zi)
        return y


class BaselineRemovedWFPV:
    """Drop-in push/reset wrapper, no ECG labels or reference inputs."""
    def __init__(self, core, baseline):
        if baseline.fs_hz!=core.config.fs:
            raise ValueError('Baseline and core sample rates must agree.')
        self.core=core
        self.baseline=baseline
        self.config=core.config
        self.reset()


    def reset(self):
        self.core.reset()
        self.baseline.reset()

    def push(self,samples):
        return self.core.push(self.baseline.process(samples))
