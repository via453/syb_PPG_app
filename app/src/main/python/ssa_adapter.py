"""SSA-HRT offline App API v1.0; only ``analyze`` is public.

Assets are loaded once at import. analyze performs no file/network I/O, does
not print, and uses immutable model buffers and call-local algorithm history.
"""
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from typing import Optional

import numpy as np
from scipy.signal import resample_poly

from _ssa_hrt_r02 import baseline_core as _base
from _ssa_hrt_r02 import experiment_core as _core

__all__ = ('analyze',)
_VERSION = 'ssa-1.0'
_ALGORITHM = 'Temko_R02_H1_reset020'
_EXPECTED_MODEL_SHA256 = 'bcaad63b7689466f329608e325802a306de98a4ca1710eee3471c74a76c9d511'
_SUPPORTED_FS = frozenset((50, 64, 100, 125))
_CONFIDENCE_THRESHOLD = 0.5


@dataclass(frozen=True)
class _ReadOnlyModel:
    b: np.ndarray
    a: np.ndarray
    transition: np.ndarray
    config: _base.Config


def _immutable_array(value):
    array = np.asarray(value, dtype=np.float64)
    # Bytes-backed arrays cannot be made writable with setflags(write=True).
    return np.frombuffer(array.tobytes(), dtype=np.float64).reshape(array.shape)


def _load_assets():
    root = Path(__file__).absolute().parent
    model_path = root / 'model.npz'
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    if digest != _EXPECTED_MODEL_SHA256:
        raise RuntimeError('SSA model.npz does not match the frozen ssa-1.0 model')
    settings = json.loads((root / 'config.json').read_text(encoding='utf-8-sig'))
    expected = dict(linear_trend=False, history_reset=0.2, acc_alpha=1.0,
                    candidate_reward=0.0, recovery=False)
    if settings['name'] != _ALGORITHM or settings['experiment'] != expected:
        raise RuntimeError('SSA config.json does not match ssa-1.0')
    loaded = _base.WFPVModel.load(model_path)
    model = _ReadOnlyModel(_immutable_array(loaded.b), _immutable_array(loaded.a),
                          _immutable_array(loaded.transition), loaded.config)
    return model, _core.Experiment(**expected), digest


_MODEL, _EXPERIMENT, _MODEL_SHA256 = _load_assets()


def _empty_result(fs):
    return dict(version=_VERSION, model_sha256=_MODEL_SHA256, fs_in=fs,
                fs_model=125.0, window_s=8.0, step_s=2.0, windows=[],
                algorithm_version=_ALGORITHM, mode='offline', status='valid')


def _failure(result, status, message, count=0):
    result['status'] = status
    result['message'] = str(message)
    result['windows'] = [dict(t_end=float(8 + 2*i), bpm=None,
                              confidence=0.0, status=status) for i in range(count)]
    return result


def analyze(ppg: np.ndarray, acc: np.ndarray, fs: float,
            ppg2: Optional[np.ndarray] = None) -> dict:
    """Estimate offline HR from synchronized raw samples.

    ppg: one-dimensional samples; acc: (N, 3) or flattened N*3, in g.
    fs: 64, 100 or 125 Hz. Missing ppg2 duplicates ppg.
    Results are native Python values. Finite low-support estimates are kept
    and flagged low_quality; missing mathematical estimates are null.
    Invalid inputs produce error/insufficient results rather than fake BPM.
    """
    try:
        fs_value = float(fs)
    except (TypeError, ValueError, OverflowError):
        return _failure(_empty_result(None), 'error', 'invalid_sampling_rate')
    result = _empty_result(fs_value if math.isfinite(fs_value) else None)
    if (isinstance(fs, (bool, np.bool_)) or not math.isfinite(fs_value)
            or fs_value not in _SUPPORTED_FS):
        return _failure(result, 'error', 'supported_sampling_rates: 64, 100, 125 Hz')
    fs_int = int(fs_value)

    try:
        ppg = np.asarray(ppg, dtype=np.float64)
    except (TypeError, ValueError, OverflowError):
        return _failure(result, 'error', 'invalid_ppg_array')
    if ppg.ndim != 1:
        return _failure(result, 'error', 'ppg_must_have_shape_N')
    size = len(ppg)
    count = max(0, (size - 8*fs_int)//(2*fs_int) + 1)

    try:
        acc = np.asarray(acc, dtype=np.float64)
        if acc.ndim == 1 and acc.size == size*3:
            acc = acc.reshape(-1, 3)
        if acc.shape != (size, 3):
            return _failure(result, 'error', 'acc_must_have_shape_N_3', count)
        second = ppg if ppg2 is None else np.asarray(ppg2, dtype=np.float64)
        if second.shape != (size,):
            return _failure(result, 'error', 'ppg2_must_match_ppg', count)
    except (TypeError, ValueError, OverflowError):
        return _failure(result, 'error', 'invalid_acc_or_ppg2_array', count)

    if not (np.isfinite(ppg).all() and np.isfinite(second).all()
            and np.isfinite(acc).all()):
        return _failure(result, 'error', 'non_finite_input', count)
    if count == 0:
        return _failure(result, 'insufficient', 'fewer_than_8_seconds')
    if np.ptp(ppg) == 0 or np.ptp(second) == 0:
        return _failure(result, 'error', 'constant_or_zero_ppg', count)
    if count < 4:
        return _failure(result, 'insufficient',
                        'offline_smoothing_requires_4_windows_14_seconds', count)

    try:
        # Match the existing ssa_prediction numerical operation order exactly.
        stacked = np.vstack([ppg, second, acc.T])
        signal = resample_poly(stacked, 125, fs_int, axis=1, padtype='line')
        with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
            prediction = _core.predict(signal, _MODEL, _EXPERIMENT)
        estimate = np.asarray(prediction['estimate'])
        quality = np.asarray(prediction['confidence'])
        if len(estimate) < count or len(quality) < count:
            return _failure(result, 'error', 'algorithm_window_count_mismatch', count)
        # Do not trim before offline decoding/smoothing: that changes past HR.
        for i in range(count):
            bpm, confidence = float(estimate[i]), float(quality[i])
            if not (math.isfinite(bpm) and math.isfinite(confidence)):
                row = dict(t_end=float(8+2*i), bpm=None, confidence=0.0, status='error')
            else:
                confidence = min(1.0, max(0.0, confidence))
                status = 'low_quality' if confidence < _CONFIDENCE_THRESHOLD else 'valid'
                row = dict(t_end=float(8+2*i), bpm=bpm, confidence=confidence, status=status)
            result['windows'].append(row)
    except (ValueError, TypeError, ArithmeticError, IndexError) as exc:
        return _failure(result, 'error', 'algorithm_error: '+str(exc), count)

    states = {row['status'] for row in result['windows']}
    result['status'] = 'error' if 'error' in states else (
        'low_quality' if 'low_quality' in states else 'valid')
    return result
