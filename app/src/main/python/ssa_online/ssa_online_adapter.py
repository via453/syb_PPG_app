# -*- coding: utf-8 -*-
"""App-compatible pure function for the frozen online WFPV V6 (not offline SSA)."""
import math
from typing import Optional

import numpy as np
from scipy.signal import resample_poly

from _v6 import create_model
from _v6.assets import MODEL_SHA256
from _v6.guarded_online import evidence_quality

__all__ = ('analyze',)
VERSION = 'ssa-online-v6-1.1'
SUPPORTED_FS = frozenset((64, 100, 125))


def _result(fs):
    return dict(version=VERSION, model_sha256=MODEL_SHA256, fs_in=fs,
                fs_model=125.0, window_s=8.0, step_s=2.0, windows=[],
                algorithm_version='Temko_WFPV_Online_V6_history15',
                mode='online_window_replay', state_scope='call', status='valid')


def _failure(result, status, message, count=0):
    result.update(status=status, message=message)
    result['windows'] = [dict(t_end=float(8 + 2*i), bpm=None,
                              confidence=0.0, status=status) for i in range(count)]
    return result


def _format_row(row, segment, index):
    bpm = float(row['estimate_bpm'])
    if np.any(np.ptp(segment[:2], axis=1) == 0):
        return dict(t_end=float(8 + 2*index), bpm=None, confidence=0.0, status='error')
    quality = float(evidence_quality(segment, [bpm], floor=0.0)[0])
    finite = math.isfinite(bpm) and math.isfinite(quality)
    quality = min(1.0, max(0.0, quality)) if finite else 0.0
    status = ('valid' if quality >= 0.2 else 'low_quality') if finite else 'error'
    return dict(t_end=float(8 + 2*index), bpm=bpm if finite else None,
                confidence=quality, status=status,
                selected_expert=int(row['selected_expert']),
                selection_reason=str(row['selection_reason']),
                recovery_applied=bool(row.get('recovery_applied', False)))


def analyze(ppg: np.ndarray, acc: np.ndarray, fs: float,
            ppg2: Optional[np.ndarray] = None) -> dict:
    """Replay one raw continuous segment through a fresh online V6 instance.

    ACC is in g, shaped N x 3 or flattened by sample; ppg2=None duplicates ppg.
    No history survives this call. Whole-record and rolling-60s results can differ.
    Quality flags do not discard or change finite V6 BPM values.
    """
    try:
        rate = float(fs)
    except (TypeError, ValueError, OverflowError):
        return _failure(_result(None), 'error', 'invalid_sampling_rate')
    result = _result(rate if math.isfinite(rate) else None)
    if isinstance(fs, (bool, np.bool_)) or not math.isfinite(rate) or rate not in SUPPORTED_FS:
        return _failure(result, 'error', 'supported_sampling_rates: 64, 100, 125 Hz')
    rate_int = int(rate)
    try:
        ppg = np.asarray(ppg, dtype=np.float64)
        if ppg.ndim != 1:
            return _failure(result, 'error', 'ppg_must_have_shape_N')
        count = max(0, (len(ppg) - 8*rate_int)//(2*rate_int) + 1)
        acc = np.asarray(acc, dtype=np.float64)
        if acc.ndim == 1 and acc.size == len(ppg)*3:
            acc = acc.reshape(-1, 3)
        if acc.shape != (len(ppg), 3):
            return _failure(result, 'error', 'acc_must_have_shape_N_3', count)
        second = ppg if ppg2 is None else np.asarray(ppg2, dtype=np.float64)
        if second.shape != ppg.shape:
            return _failure(result, 'error', 'ppg2_must_match_ppg', count)
    except (TypeError, ValueError, OverflowError):
        return _failure(result, 'error', 'invalid_input_arrays')
    if not (np.isfinite(ppg).all() and np.isfinite(second).all() and np.isfinite(acc).all()):
        return _failure(result, 'error', 'non_finite_input', count)
    if count == 0:
        return _failure(result, 'insufficient', 'fewer_than_8_seconds')
    if np.ptp(ppg) == 0 or np.ptp(second) == 0:
        return _failure(result, 'error', 'constant_or_zero_ppg', count)
    if np.any(np.all(acc == 0, axis=0)):
        return _failure(result, 'error', 'original_v6_undefined_for_all_zero_acc_axis', count)

    try:
        # Same numerical preprocessing as the contract, integer rational factors.
        stacked = np.vstack([ppg, second, acc.T])
        signal = resample_poly(stacked, 125, rate_int, axis=1, padtype='line')
        model = create_model()
        rows = []
        # Keep internal temporary buffers bounded; preserve all within-call history.
        with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
            for start in range(0, signal.shape[1], 250):
                rows.extend(model.push(signal[:, start:start + 250]))
        if len(rows) < count:
            return _failure(result, 'error', 'algorithm_window_count_mismatch', count)
        for i, row in enumerate(rows[:count]):
            segment = signal[:, i*250:i*250 + 1000]
            result['windows'].append(_format_row(row, segment, i))
    except (ValueError, TypeError, ArithmeticError, IndexError, RuntimeError) as exc:
        return _failure(result, 'error', 'algorithm_error: ' + str(exc), count)
    states = {row['status'] for row in result['windows']}
    result['status'] = 'error' if 'error' in states else (
        'low_quality' if 'low_quality' in states else 'valid')
    return result
