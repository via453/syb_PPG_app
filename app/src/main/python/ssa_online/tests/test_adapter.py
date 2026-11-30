# -*- coding: utf-8 -*-
import builtins
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

import numpy as np

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
import ssa_online_adapter as api
from _v6 import assets, create_model


def synthetic(fs=100, seconds=24, dc=True):
    t = np.arange(int(fs*seconds))/fs
    rng = np.random.default_rng(89)
    p = np.sin(2*np.pi*1.4*t) + .12*np.sin(2*np.pi*2.8*t) + .01*rng.normal(size=len(t))
    q = np.sin(2*np.pi*1.4*t + .15) + .02*rng.normal(size=len(t))
    if dc:
        p, q = p + 40000, q + 300000
    a = np.column_stack([.08*np.sin(2*np.pi*1.1*t + k) + .005*rng.normal(size=len(t)) for k in range(3)])
    a[:, 2] += 1.
    return p, a, q


class AdapterTests(unittest.TestCase):
    def test_contract_fields_and_rates(self):
        for fs in [64, 100, 125]:
            p, a, q = synthetic(fs)
            result = api.analyze(p, a, fs, q)
            json.dumps(result, allow_nan=False)
            self.assertEqual([r['t_end'] for r in result['windows']], list(np.arange(8., 25., 2)))
            self.assertEqual(result['version'], 'ssa-online-v6-1.1')
            self.assertNotEqual(result['status'], 'error')
            for r in result['windows']:
                self.assertIsInstance(r['bpm'], float)
                self.assertTrue(0 <= r['confidence'] <= 1)

    def test_exact_original_v6_smoke(self):
        with np.load(PACKAGE/'samples/online_v6_smoke_input.npz') as z:
            result = api.analyze(z['ppg'], z['acc'], float(z['ppg_fs']), z['ppg2'])
        with np.load(PACKAGE/'samples/online_v6_smoke_expected.npz') as z:
            np.testing.assert_array_equal([r['bpm'] for r in result['windows']], z['v6_hr'])
            np.testing.assert_array_equal([r['selected_expert'] for r in result['windows']], z['selected_expert'])

    def test_single_ppg_equals_duplicate(self):
        p, a, _ = synthetic()
        self.assertEqual(api.analyze(p, a, 100), api.analyze(p, a, 100, p))

    def test_flat_acc_and_lists(self):
        p, a, q = synthetic()
        self.assertEqual(api.analyze(p, a, 100, q), api.analyze(p.tolist(), a.ravel().tolist(), 100, q.tolist()))

    def test_float32_promotes_before_compute(self):
        p, a, q = [x.astype(np.float32) for x in synthetic()]
        self.assertEqual(api.analyze(p, a, 100, q), api.analyze(p.astype(float), a.astype(float), 100, q.astype(float)))

    def test_repeatability_and_input_protection(self):
        p, a, q = synthetic()
        old = [x.copy() for x in (p, a, q)]
        self.assertEqual(api.analyze(p, a, 100, q), api.analyze(p, a, 100, q))
        for value, original in zip((p, a, q), old):
            np.testing.assert_array_equal(value, original)

    def test_background_thread(self):
        values = synthetic()
        expected = api.analyze(values[0], values[1], 100, values[2])
        with ThreadPoolExecutor(1) as executor:
            self.assertEqual(executor.submit(api.analyze, values[0], values[1], 100, values[2]).result(), expected)

    def test_analyze_has_no_runtime_io_or_print(self):
        p, a, q = synthetic()
        expected = api.analyze(p, a, 100, q)
        with contextlib.ExitStack() as stack:
            for target in ['builtins.open', 'pathlib.Path.open', 'pathlib.Path.read_bytes',
                           'pathlib.Path.read_text', 'numpy.load', 'numpy.save',
                           'numpy.savez', 'numpy.savez_compressed', 'builtins.print', 'socket.socket']:
                stack.enter_context(patch(target, side_effect=AssertionError(target)))
            actual = api.analyze(p, a, 100, q)
        self.assertEqual(actual, expected)

    def test_immutable_static_cache(self):
        for array in [assets.B, assets.A]:
            with self.assertRaises(ValueError):
                array.setflags(write=True)
        with self.assertRaises(TypeError):
            assets.SETTINGS['recovery']['low_output_bpm'] = 100

    def test_no_cross_call_history(self):
        p, a, q = synthetic()
        expected = api.analyze(p, a, 100, q)
        other = synthetic(dc=False)
        api.analyze(other[0], other[1], 100, other[2])
        self.assertEqual(api.analyze(p, a, 100, q), expected)

    def test_under_8_seconds_empty(self):
        p, a, q = synthetic(seconds=7)
        result = api.analyze(p, a, 100, q)
        self.assertEqual(result['windows'], [])
        self.assertEqual(result['status'], 'insufficient')

    def test_empty_arrays(self):
        result = api.analyze([], [], 100)
        self.assertEqual(result['windows'], [])
        self.assertEqual(result['status'], 'insufficient')

    def test_first_result_at_8_seconds(self):
        p, a, q = synthetic(seconds=8)
        result = api.analyze(p, a, 100, q)
        self.assertEqual(len(result['windows']), 1)
        self.assertEqual(result['windows'][0]['t_end'], 8.)
        self.assertIsNotNone(result['windows'][0]['bpm'])

    def test_nan_and_inf(self):
        for where in [0, 1, 2]:
            values = list(synthetic())
            values[where].flat[3] = float('nan') if where % 2 else float('inf')
            result = api.analyze(values[0], values[1], 100, values[2])
            self.assertEqual(result['status'], 'error')
            self.assertTrue(all(r['bpm'] is None for r in result['windows']))
            json.dumps(result, allow_nan=False)

    def test_zero_and_constant_ppg(self):
        p, a, q = synthetic()
        for bad in [np.zeros_like(p), np.full_like(p, 40000.)]:
            self.assertEqual(api.analyze(bad, a, 100, q)['status'], 'error')
            self.assertEqual(api.analyze(p, a, 100, bad)['status'], 'error')

    def test_zero_acc_axis_is_explicit_error(self):
        p, a, q = synthetic()
        a[:, 1] = 0
        result = api.analyze(p, a, 100, q)
        self.assertEqual(result['status'], 'error')
        self.assertTrue(all(r['bpm'] is None for r in result['windows']))

    def test_invalid_shapes(self):
        p, a, q = synthetic()
        for pp, aa, qq in [(p[:, None], a, q), (p, a.T, q), (p, a[:-1], q), (p, a, q[:-1])]:
            self.assertEqual(api.analyze(pp, aa, 100, qq)['status'], 'error')

    def test_invalid_rates(self):
        p, a, q = synthetic()
        for fs in [True, 0, -1, 99.5, 128, float('nan'), float('inf'), 'bad']:
            result = api.analyze(p, a, fs, q)
            self.assertEqual(result['status'], 'error')
            json.dumps(result, allow_nan=False)

    def test_original_duration_limits_tail(self):
        p, a, q = synthetic(fs=64, seconds=10)
        result = api.analyze(p[:-1], a[:-1], 64, q[:-1])
        self.assertEqual([r['t_end'] for r in result['windows']], [8.])

    def test_low_quality_preserves_bpm(self):
        p, a, q = synthetic()
        expected = api.analyze(p, a, 100, q)
        with patch.object(api, 'evidence_quality', return_value=np.array([0.01])):
            actual = api.analyze(p, a, 100, q)
        self.assertTrue(all(r['status'] == 'low_quality' for r in actual['windows']))
        self.assertEqual([r['bpm'] for r in actual['windows']], [r['bpm'] for r in expected['windows']])

    def test_native125_prefix_causality(self):
        p, a, q = synthetic(125, seconds=32)
        x = np.vstack([p, q, a.T])
        changed = x.copy()
        changed[:, 2500:] *= -9
        left, right = create_model().push(x), create_model().push(changed)
        n = (2500 - 1000)//250 + 1
        self.assertEqual([r['estimate_bpm'] for r in left[:n]], [r['estimate_bpm'] for r in right[:n]])

    def test_factory_instances_have_independent_state(self):
        p, a, q = synthetic(125)
        x = np.vstack([p, q, a.T])
        left, right = create_model(), create_model()
        left.push(x)
        self.assertEqual(right.original.frames_processed, 0)
        self.assertIsNone(right.baseline_enabled)

    def test_session_arbitrary_chunks_match_native_analyze(self):
        from v6_session import OnlineV6Session
        p, a, q = synthetic(125, seconds=60)
        x = np.vstack([p, q, a.T])
        expected = api.analyze(p, a, 125, q)['windows']
        session, actual = OnlineV6Session(), []
        for start in range(0, len(p), 173):
            actual.extend(session.push(x[:, start:start+173])['windows'])
        self.assertEqual(actual, expected)
        session.reset()
        self.assertEqual(session.push(x[:, :999])['windows'], [])
        self.assertEqual(session.push(x[:, 999:1000])['windows'][0]['t_end'], 8.)

    def test_session_rejects_bad_input_without_consuming_samples(self):
        from v6_session import OnlineV6Session
        p, a, q = synthetic(125, seconds=8)
        session = OnlineV6Session()
        self.assertEqual(session.push(np.full((5, 1), np.nan))['status'], 'error')
        self.assertEqual(session.push(np.vstack([p, q, a.T]))['windows'][0]['t_end'], 8.)

    def test_session_failure_requires_reset(self):
        from v6_session import OnlineV6Session
        session = OnlineV6Session()
        self.assertEqual(session.push(np.zeros((5, 1000)))['status'], 'error')
        self.assertIn('reset_required', session.push(np.empty((5, 0)))['message'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
