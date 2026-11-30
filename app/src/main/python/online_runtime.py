"""Isolated bridge for stateful 100 Hz capture -> continuous online V6."""
import json
import sys
from pathlib import Path

import numpy as np

_ONLINE_DIR = Path(__file__).resolve().parent / 'ssa_online'
if str(_ONLINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ONLINE_DIR))

from stream_resampler import StatefulResampler100To125
from v6_session import OnlineV6Session


class OnlineCapture:
    def __init__(self, input_fs=100):
        self.input_fs = input_fs
        self.reset()

    def reset(self, start_seconds=0.0):
        self.resampler = StatefulResampler100To125(self.input_fs)
        self.session = OnlineV6Session()
        self.segment_start_seconds = float(start_seconds)

    def push(self, samples_5_by_n, start_seconds):
        converted = self.resampler.push(samples_5_by_n)
        if converted.shape[1] == 0:
            return json.dumps(dict(status='insufficient', windows=[]))
        result = self.session.push(converted)
        if result['status'] == 'error':
            self.reset(start_seconds)
            raise ValueError(result.get('message', 'online_model_error_reset'))
        for row in result['windows']:
            row['t_end'] = round(self.segment_start_seconds + row['t_end'], 6)
        result['input_fs'] = float(self.input_fs)
        result['resampled_fs'] = 125.0
        result['resampler'] = 'stateful_linear_rational_4_5_v1' if self.input_fs == 100 else 'stateful_linear_rational_2_5_v1'
        return json.dumps(result, ensure_ascii=False, allow_nan=False)

    def push_json(self, rows_json, start_seconds):
        rows = np.asarray(json.loads(rows_json), dtype=np.float64)
        if rows.ndim != 2 or rows.shape[1] != 5:
            raise ValueError('expected_N_by_5_rows')
        return self.push(rows.T, start_seconds)

    def reset_json(self, start_seconds):
        self.reset(start_seconds)
        return 'ok'
