"""Private V6 numerical core, isolated from source-project imports."""
import numpy as np
from . import assets, recovery_features, enhanced_features, adaptive_features
from .online_wfpv import OnlineConfig,OnlineWFPV
from .baseline_online import CausalBaselineRemover,BaselineRemovedWFPV
from .adaptive_online import AdaptiveWindowCore,AdaptiveWFPV
from .guarded_online import GuardedAdaptiveWFPV

# All shared array constants are backed by immutable bytes.
for _module in (recovery_features,enhanced_features,adaptive_features):
    for _name,_value in tuple(vars(_module).items()):
        if isinstance(_value,np.ndarray):setattr(_module,_name,assets.immutable_array(_value))
del _module,_name,_value

def create_model(history_update_after=15):
    settings=dict(assets.ORIGINAL)
    settings['history_update_after']=history_update_after
    config=OnlineConfig(**settings)
    original=OnlineWFPV(assets.B,assets.A,config)
    highpass=BaselineRemovedWFPV(OnlineWFPV(assets.B,assets.A,config),
        CausalBaselineRemover(assets.BASELINE['fs_hz'],assets.BASELINE['cutoff_hz']))
    center=AdaptiveWFPV(AdaptiveWindowCore(assets.B,assets.A,config),
        assets.CENTER['gate_ratio_threshold'],assets.CENTER['gate_samples'])
    return GuardedAdaptiveWFPV(original,highpass,center,assets.SETTINGS)
