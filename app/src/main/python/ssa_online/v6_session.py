# -*- coding: utf-8 -*-
"""Optional continuous-history API; only NEW canonical 125 Hz samples."""
import numpy as np
from _v6 import create_model
from ssa_online_adapter import _format_row, _result

__all__ = ('OnlineV6Session',)


class OnlineV6Session:
    """One object per uninterrupted record. No resampling or global state.

    push accepts shape 5 x N: PPG1/PPG2/ACCx/y/z, 125 Hz, ACC in g.
    Never resend overlapping raw samples. Reset at gaps/record boundaries.
    Invalid samples are rejected; algorithm failure requires reset.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self._model = create_model()
        self._buffer = np.empty((5, 0))
        self._frames = 0
        self._failed = False

    def push(self, samples):
        result = _result(125.0)
        result.update(mode='online_stream_125hz', state_scope='session')
        if self._failed:
            result.update(status='error', message='reset_required_after_algorithm_failure')
            return result
        try:
            x = np.asarray(samples, dtype=np.float64)
        except (ValueError, TypeError, OverflowError):
            result.update(status='error', message='invalid_input_array')
            return result
        if x.ndim != 2 or x.shape[0] != 5 or not np.isfinite(x).all():
            result.update(status='error', message='expected_finite_5_by_N_new_samples_at_125Hz')
            return result
        try:
            with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
                for start in range(0, x.shape[1], 250):
                    chunk = x[:, start:start+250]
                    self._buffer = np.concatenate([self._buffer, chunk], axis=1)
                    rows = self._model.push(chunk)
                    for row in rows:
                        segment = self._buffer[:, :1000]
                        formatted = _format_row(row, segment, self._frames)
                        result['windows'].append(formatted)
                        self._frames += 1
                        self._buffer = self._buffer[:, 250:].copy()
                        if formatted['status'] == 'error':
                            raise ValueError('invalid_completed_window')
        except (ValueError, TypeError, ArithmeticError, IndexError, RuntimeError) as exc:
            self._failed = True
            result.update(status='error', message='algorithm_error_reset_required: ' + str(exc))
            # Discard this call's estimates when the session can no longer proceed.
            result['windows'] = []
            return result
        states = {row['status'] for row in result['windows']}
        result['status'] = ('insufficient' if not states else
                            ('low_quality' if 'low_quality' in states else 'valid'))
        return result
