# -*- coding: utf-8 -*-
"""NPZ/CSV to strict JSON; expected values must be V6, not old offline SSA."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys

import numpy as np
from ssa_online_adapter import analyze


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--expected', type=Path, help='V6 NPZ containing v6_hr and window_center_seconds')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--fs', type=float)
    parser.add_argument('--acc-mg', action='store_true')
    parser.add_argument('--atol', type=float, default=1e-8)
    args = parser.parse_args()
    if args.input.suffix.lower() == '.csv':
        if args.fs is None:
            parser.error('CSV requires --fs')
        with args.input.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        ppg = np.array([float(r['ppg0']) for r in rows])
        acc = np.array([[float(r[k]) for k in ('ax', 'ay', 'az')] for r in rows])
        second, fs = None, args.fs
    else:
        with np.load(args.input, allow_pickle=False) as z:
            ppg, acc = z['ppg'].copy(), z['acc'].copy()
            second = z['ppg2'].copy() if 'ppg2' in z else None
            fs = args.fs if args.fs is not None else float(z['ppg_fs'])
            if 'acc_fs' in z and float(z['acc_fs']) != fs:
                parser.error('PPG/ACC rates differ')
    if args.acc_mg:
        acc = acc/1000.
    result = analyze(ppg, acc, fs, second)
    encoded = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(encoded + '\n', encoding='utf-8')
    else:
        print(encoded)
    if args.expected:
        with np.load(args.expected, allow_pickle=False) as z:
            if 'v6_hr' not in z:
                parser.error('Expected file must contain v6_hr; old ssa_hr is a different algorithm')
            expected = z['v6_hr'].copy()
            ends = z['window_center_seconds'] + 4
        values = np.array([r['bpm'] if r['bpm'] is not None else np.nan for r in result['windows']])
        times = np.array([r['t_end'] for r in result['windows']])
        passed = (values.shape == expected.shape and times.shape == ends.shape
                  and np.allclose(values, expected, atol=args.atol, rtol=0)
                  and np.array_equal(times, ends))
        delta = float(np.max(np.abs(values - expected))) if values.shape == expected.shape and values.size else None
        if delta is not None and not math.isfinite(delta):
            delta = None
        print(json.dumps(dict(expected_match=bool(passed), max_difference_bpm=delta),
                         allow_nan=False), file=sys.stderr)
        return 0 if passed else 2
    return 2 if result['status'] == 'error' else 0


if __name__ == '__main__':
    raise SystemExit(main())
