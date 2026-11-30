"""Static assets are read only at import, never inside analyze."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
import numpy as np

def immutable_array(value):
    x=np.asarray(value)
    return np.frombuffer(x.tobytes(),dtype=x.dtype).reshape(x.shape)

def freeze(value):
    if isinstance(value,dict):return MappingProxyType({k:freeze(v) for k,v in value.items()})
    if isinstance(value,list):return tuple(freeze(v) for v in value)
    return value

_data=(Path(__file__).resolve().parent.parent/'model.npz').read_bytes()
MODEL_SHA256=hashlib.sha256(_data).hexdigest()
if MODEL_SHA256!='a3507cfeae1d4de5df5c270f19011f0936b88d777fbd500954dd9f2b4beb15ca':raise RuntimeError('V6 model hash mismatch')
with np.load(BytesIO(_data),allow_pickle=False) as z:
    if int(z['format_version'])!=1:raise RuntimeError('Unsupported V6 asset format')
    B=immutable_array(z['b']);A=immutable_array(z['a'])
    ORIGINAL=freeze(json.loads(str(z['config_json'])))
    SETTINGS=freeze(json.loads(str(z['v6_json'])))
    BASELINE=freeze(json.loads(str(z['baseline_json'])))
    CENTER=freeze(json.loads(str(z['center_json'])))
del _data
