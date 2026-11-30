"""Adaptive causal-window baseline handling before the original OnlineWFPV.

The initial decision uses only the first completed8s window. At high DC, each
completed window loses only a constant; no extra filter or dataset identity is
used. Every estimate is available at the original window end, without lookahead.
"""
from pathlib import Path
import json
import numpy as np

from .online_wfpv import OnlineWFPV



class AdaptiveWindowCore(OnlineWFPV):
    def _process_window(self,segment):
        if self.remove_window_dc:
            segment=segment.copy()
            segment[:2]-=segment[:2].mean(axis=1,keepdims=True)
        result=super()._process_window(segment)
        if self.diagnostics:
            result.update(baseline_enabled=self.remove_window_dc,initial_dc_ratios=self.initial_dc_ratios.copy())
        return result


class AdaptiveWFPV:
    """Same load/push/reset interface; model sees only5xN input samples."""
    def __init__(self,core,threshold=1.,gate_samples=1000):
        if gate_samples!=1000 or not np.isfinite(threshold) or threshold<=0:
            raise ValueError('Require first8s gate and positive finite threshold.')
        self.core=core
        self.config=core.config
        self.threshold=float(threshold)
        self.gate_samples=gate_samples
        self.reset()


    def reset(self):
        self.core.reset()
        self.core.remove_window_dc=False
        self.core.initial_dc_ratios=np.zeros(2)
        self._pending=np.empty((5,0),dtype=np.float64)
        self.baseline_enabled=None
        self.initial_dc_ratios=None

    def push(self,samples):
        x=np.asarray(samples,dtype=np.float64)
        if x.ndim!=2 or x.shape[0]!=5 or not np.isfinite(x).all():
            raise ValueError('Expected finite5xN new samples: PPG1/PPG2/ACCx/y/z.')
        if self.baseline_enabled is None:
            self._pending=np.concatenate([self._pending,x],axis=1)
            if self._pending.shape[1]<self.gate_samples:
                return []
            first=self._pending[:2,:self.gate_samples]
            sd=first.std(axis=1,ddof=1)
            self.initial_dc_ratios=np.divide(abs(first.mean(axis=1)),sd,
                out=np.full(2,np.inf),where=sd>0)
            self.baseline_enabled=bool(np.all(self.initial_dc_ratios>self.threshold))
            self.core.remove_window_dc=self.baseline_enabled
            self.core.initial_dc_ratios=self.initial_dc_ratios.copy()
            x=self._pending
            self._pending=np.empty((5,0),dtype=np.float64)
        return self.core.push(x)
