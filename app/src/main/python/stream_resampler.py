"""Stateful phase-continuous 100 Hz -> 125 Hz linear interpolator."""
import numpy as np


class StatefulResampler100To125:
    """Linear interpolation on the rational 4/5 grid, holding the last input sample.

    Keeps one source sample across calls so arbitrary packet boundaries produce
    exactly the same output as a single contiguous call. Output time is anchored
    to source sample zero; a right-edge sample is emitted only when available.
    """
    def __init__(self, input_fs=100):
        if input_fs not in (50, 100): raise ValueError("unsupported input rate")
        self._step = int(input_fs) // 25
        self.reset()

    def reset(self):
        self._total_input = 0
        self._next_output = 0
        self._last = None

    def push(self, samples):
        values = np.asarray(samples, dtype=np.float64)
        if values.ndim != 2 or values.shape[0] != 5 or not np.isfinite(values).all():
            raise ValueError('expected_finite_5_by_N_samples_at_100Hz')
        if not values.shape[1]:
            return np.empty((5, 0), dtype=np.float64)
        base = self._total_input
        data = values if self._last is None else np.concatenate((self._last[:, None], values), axis=1)
        data_base = base if self._last is None else base - 1
        self._total_input += values.shape[1]
        self._last = values[:, -1].copy()

        # Output sample m lies at source position 4m/5. Keep output until
        # position <= newest source position; no future sample is fabricated.
        last_position_num = 5 * (self._total_input - 1)
        final_output = last_position_num // self._step
        if final_output < self._next_output:
            return np.empty((5, 0), dtype=np.float64)
        indices = np.arange(self._next_output, final_output + 1, dtype=np.int64)
        position_num = indices * self._step
        left = position_num // 5
        remainder = position_num % 5
        local = left - data_base
        right_local = np.minimum(local + 1, data.shape[1] - 1)
        output = data[:, local] + (data[:, right_local] - data[:, local]) * (remainder / 5.0)
        self._next_output = final_output + 1
        return output
