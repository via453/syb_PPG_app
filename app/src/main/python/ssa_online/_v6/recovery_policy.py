"""Conservative signal-supported recovery; never a fixed upward BPM offset."""
from collections import deque
import numpy as np

class RecoveryPolicy:
    def __init__(self,settings):self.settings=settings;self.reset()
    def reset(self):self.recent=deque(maxlen=self.settings['stability_windows'])
    def step(self,f,old_bpm,risk):
        c=self.settings
        if not risk:
            self.recent.clear();return float(old_bpm),False,'v5_no_confirmed_risk'
        j=c['method_index'];candidate=float(f['candidate'][j]);self.recent.append(candidate)
        if old_bpm>=c['low_output_bpm']:return float(old_bpm),False,'v5_not_low'
        if len(self.recent)<self.recent.maxlen:return float(old_bpm),False,'recovery_warmup'
        if max(self.recent)-min(self.recent)>c['stability_range_bpm']:return float(old_bpm),False,'recovery_unstable'
        proposed=float(np.median(self.recent))
        valid=(proposed<c['maximum_recovery_bpm'] and abs(proposed-old_bpm)>c['minimum_change_bpm']
            and f['ratio'][j]>=c['peak_to_old_ratio'] and f['prominence'][j]>=c['peak_prominence']
            and f['concentration'][j]>=c['minimum_concentration'])
        if valid:return proposed,True,'signal_supported_recovery'
        return float(old_bpm),False,'recovery_insufficient_evidence'
