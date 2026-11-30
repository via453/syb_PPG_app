import json
from pathlib import Path
from time import perf_counter

import numpy as np

from ssa_adapter import analyze


def run():
    started = perf_counter()
    root = Path(__file__).resolve().parent
    with np.load(root / "samples" / "generated_64hz_smoke_input.npz", allow_pickle=False) as data:
        ppg = data["ppg"].copy()
        ppg2 = data["ppg2"].copy() if "ppg2" in data else None
        acc = data["acc"].copy()
        fs = float(data["ppg_fs"])

    analysis_started = perf_counter()
    result = analyze(ppg, acc, fs, ppg2)
    analysis_ms = round((perf_counter() - analysis_started) * 1000)

    with np.load(root / "samples" / "generated_64hz_smoke_estimate.npz", allow_pickle=False) as expected:
        expected_bpm = expected["ssa_hr"].astype(float)
        expected_ends = expected["window_center_seconds"].astype(float) + 4.0

    actual_bpm = np.array([
        np.nan if row["bpm"] is None else float(row["bpm"])
        for row in result["windows"]
    ])
    actual_ends = np.array([float(row["t_end"]) for row in result["windows"]])

    same_shape = actual_bpm.shape == expected_bpm.shape
    values_match = same_shape and np.allclose(actual_bpm, expected_bpm, rtol=0, atol=1e-6)
    times_match = actual_ends.shape == expected_ends.shape and np.allclose(
        actual_ends, expected_ends, rtol=0, atol=1e-9
    )
    passed = bool(result.get("status") != "error" and values_match and times_match)
    max_difference = (
        float(np.max(np.abs(actual_bpm - expected_bpm)))
        if same_shape and actual_bpm.size and np.isfinite(actual_bpm).all()
        else None
    )

    payload = {
        "passed": passed,
        "version": result.get("version", "unknown"),
        "algorithm_version": result.get("algorithm_version", "unknown"),
        "windows": len(result.get("windows", [])),
        "first_bpm": round(float(actual_bpm[0]), 3) if actual_bpm.size else None,
        "max_difference_bpm": max_difference,
        "analysis_ms": analysis_ms,
        "total_ms": round((perf_counter() - started) * 1000),
        "message": "固定样例与模型交付结果一致，离线 SSA 已在本机运行。" if passed else "模型可以调用，但结果未通过固定样例校验。",
    }
    return json.dumps(payload, ensure_ascii=False, allow_nan=False)
