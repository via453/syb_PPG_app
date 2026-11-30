"""CSV -> frozen offline SSA -> timeline-based summary. No reference HR input."""
import csv
import json
import math
from pathlib import Path
from time import perf_counter

import numpy as np
from ssa_adapter import analyze
from b7_prompts import build_messages


def analyze_csv(path):
    started = perf_counter()
    with open(path, encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if {'墙钟时间', 'ppg1'}.issubset(set(reader.fieldnames or [])):
            return analyze_raw_capture_csv(reader, started)
    times, ppg, acc = [], [], []
    with open(path, encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        required = ('时间_s', 'ppg0', 'ax', 'ay', 'az')
        missing = [name for name in required if name not in (reader.fieldnames or [])]
        if missing:
            raise ValueError('CSV 缺少列：' + '、'.join(missing))
        for line, row in enumerate(reader, 2):
            if not any(row.values()):
                continue
            try:
                values = [float(row[key]) for key in required]
                if not all(math.isfinite(value) for value in values):
                    raise ValueError()
            except (ValueError, TypeError):
                raise ValueError('CSV 第 %d 行存在空值或非有限数字' % line)
            times.append(values[0])
            ppg.append(values[1])
            acc.append([v / 1000.0 for v in values[2:]])
            if len(times) > 300000:
                raise ValueError('本版最多支持 300000 个样本')
    if len(times) < 2:
        raise ValueError('文件没有足够的样本')
    delta = np.diff(times)
    dt = float(np.median(delta))
    fs = round(1 / dt) if dt > 0 else 0
    if fs not in (50, 64, 100, 125):
        raise ValueError('仅支持 64、100 或 125 Hz，时间列推导采样率不符')
    if np.any(np.abs(delta - 1 / fs) > 0.1 / fs):
        raise ValueError('时间列存在缺口、重复或不均匀采样，本版不拼接缺口')
    duration = len(times) / fs
    if duration < 30:
        raise ValueError('本次数据不足 30 秒，请导入更长的记录')
    compute = perf_counter()
    result = analyze(np.asarray(ppg), np.asarray(acc), fs, None)
    compute_ms = round((perf_counter() - compute) * 1000)
    return finish_result(result, duration, len(ppg), compute_ms, started)


def analyze_raw_capture_csv(reader, started):
    """Re-analyze this app's raw export while preserving acquisition gaps on its timeline."""
    required = ('时间_s', 'ppg0', 'ax', 'ay', 'az')
    missing = [name for name in required if name not in (reader.fieldnames or [])]
    if missing:
        raise ValueError('CSV 缺少列：' + '、'.join(missing))
    fieldnames = reader.fieldnames
    reader = list(reader)
    sample_times = [float(r["时间_s"]) for r in reader if r.get("时间_s")]
    delta = np.diff(sample_times)
    fs = 50 if len(delta) and abs(float(np.median(delta)) - .02) < .001 else 100
    has_ppg2 = 'ppg1' in (fieldnames or [])
    segments, segment = [], []
    last_tick = None
    first_tick = None
    total = invalid = compute_ms = 0
    template = None
    combined = []

    def finish_segment():
        nonlocal segment, template, compute_ms
        if len(segment) < 14 * fs:
            segment = []
            return
        values = np.asarray([row[1] for row in segment], dtype=np.float64)
        compute = perf_counter()
        result = analyze(values[:, 0], values[:, 2:5] if has_ppg2 else values[:, 1:4], fs,
                         values[:, 1] if has_ppg2 else None)
        compute_ms += round((perf_counter() - compute) * 1000)
        if result['status'] != 'error':
            if combined:
                combined.append(dict(t_end=segment[0][0] / fs, bpm=None,
                                     status='GAP', confidence=0))
            offset = segment[0][0] / fs
            combined.extend(dict(row, t_end=row['t_end'] + offset)
                            for row in result['windows'])
            template = result
        segment = []

    for line, row in enumerate(reader, 2):
        if not any(row.values()):
            continue
        try:
            elapsed = float(row['时间_s'])
            if not math.isfinite(elapsed) or elapsed < 0:
                raise ValueError()
            tick = round(elapsed * fs)
            if abs(elapsed - tick / fs) > 0.0001:
                raise ValueError()
            if last_tick is not None and tick <= last_tick:
                raise ValueError()
        except (ValueError, TypeError, KeyError):
            raise ValueError('CSV 第 %d 行时间戳无效或不递增' % line)
        if first_tick is None:
            first_tick = tick
        if last_tick is not None and tick != last_tick + 1:
            finish_segment()
        last_tick = tick
        total += 1
        if total > 300000:
            raise ValueError('本版最多支持 300000 个样本')
        try:
            ppg = float(row['ppg0'])
            ppg2 = float(row['ppg1']) if has_ppg2 else None
            acc = [float(row[key]) / 1000.0 for key in ('ax', 'ay', 'az')]
            values = [ppg, *acc] if ppg2 is None else [ppg, ppg2, *acc]
            if not all(math.isfinite(value) for value in values):
                raise ValueError()
            segment.append((tick, values))
        except (ValueError, TypeError):
            invalid += 1
            finish_segment()
    finish_segment()
    if total < 2 or first_tick is None or last_tick is None:
        raise ValueError('文件没有足够的样本')
    duration = (last_tick - first_tick + 1) / fs
    if duration < 30:
        raise ValueError('文件数据不足 30 秒，建议重新采集')
    if template is None:
        raise ValueError('本次数据太少，建议重新采集')
    usable = sum(row.get('bpm') is not None for row in combined)
    expected = max(1, int((duration - 8) // 2) + 1)
    if usable < max(4, expected * 0.5):
        raise ValueError('本次数据太少，建议重新采集')
    template = dict(template, windows=combined, timeline_version=2,
                    source='CSV_RAW_EXPORT', sample_count=total,
                    invalid_samples=invalid)
    return finish_result(template, duration, total, compute_ms, started)


def analyze_npz(path):
    """Analyze the frozen NPZ interchange format used by the model handoff."""
    started = perf_counter()
    try:
        data = np.load(path, allow_pickle=False)
        ppg = np.asarray(data['ppg'], dtype=np.float64).reshape(-1)
        acc = np.asarray(data['acc'], dtype=np.float64)
        fs = float(np.asarray(data['ppg_fs']).reshape(-1)[0])
        ppg2 = np.asarray(data['ppg2'], dtype=np.float64).reshape(-1) if 'ppg2' in data else None
    except (KeyError, ValueError, OSError) as exc:
        raise ValueError('NPZ 文件缺少有效的传感器数据') from exc
    if acc.ndim != 2 or acc.shape[0] != len(ppg) or acc.shape[1] != 3:
        raise ValueError('NPZ 的加速度数据格式不正确')
    if ppg2 is not None and len(ppg2) != len(ppg):
        raise ValueError('NPZ 的第二路心率数据长度不一致')
    if fs not in (50, 64, 100, 125) or len(ppg) < 2:
        raise ValueError('NPZ 的采样率或数据长度不支持')
    result = analyze(ppg, acc, fs, ppg2)
    return finish_result(result, len(ppg) / fs, len(ppg), round((perf_counter() - started) * 1000), started)


def finish_result(result, duration, sample_count, compute_ms, started):
    if result['status'] == 'error':
        raise ValueError('模型无法分析本次文件：' + result.get('message', '计算失败'))
    rows = result['windows']
    usable = [row for row in rows if row['bpm'] is not None]
    if len(usable) < 4 or len(usable) < len(rows) * 0.5:
        raise ValueError('本次数据太少，建议重新采集')
    mean = lambda values: sum(values) / len(values)
    bpms = [row['bpm'] for row in usable]
    start = [row['bpm'] for row in usable if row['t_end'] <= 30]
    end = [row['bpm'] for row in usable if row['t_end'] >= duration - 30]
    peak = max(usable, key=lambda row: row['bpm'])
    summary = dict(hr_start=mean(start) if start else None, hr_mean=mean(bpms),
                   hr_max=max(bpms), hr_min=min(bpms), hr_end=mean(end) if end else None,
                   peak_position=peak['t_end'] / duration, hr_range=max(bpms)-min(bpms))
    result.update(duration_seconds=duration, n_samples=sample_count, summary=summary,
                  analysis_ms=compute_ms, total_ms=round((perf_counter()-started)*1000))
    return json.dumps(result, ensure_ascii=False, allow_nan=False)


def recovered_capture_ticks(directory):
    """Recover legacy clock-drift splits from original datagrams, not PPG interpolation."""
    metadata = directory / 'capture.json'
    if not metadata.exists(): return None
    info = json.loads(metadata.read_text(encoding='utf-8'))
    if info.get('timeline_version', 1) >= 2: return None
    if not (directory/'raw.bin').exists() or not (directory/'packets.csv').exists(): return None
    ticks, partial, last_ns, end = [], b'', None, -1
    with (directory/'raw.bin').open('rb') as raw, (directory/'packets.csv').open(newline='') as stream:
        for packet in csv.DictReader(stream):
            raw.seek(int(packet['offset']))
            data = raw.read(int(packet['size']))
            lines = (partial+data).split(b'\n');partial=lines.pop()
            count=0
            for line in lines:
                try:
                    text=line.decode('ascii').strip()
                    if not text.startswith('PPG:'): continue
                    values=[float(v.strip()) for v in text[4:].split(',')]
                    if len(values) in (2,5) and all(math.isfinite(v) for v in values): count+=1
                except (ValueError,UnicodeError): pass
            if not count: continue
            now=int(packet['received_monotonic_ns'])
            gap=0 if last_ns is None else max(0, round((now-last_ns)/1e7)-count)
            if gap<=25: gap=0
            start=end+1+gap
            ticks.extend(range(start,start+count));end=start+count-1;last_ns=now
    if len(ticks)!=info['sample_count']:
        raise ValueError('原始数据报与保存样本数量不一致，无法恢复时间轴')
    return ticks


def analyze_capture(directory):
    """Analyze continuous segments, retain wall timeline; never bridge missing ACC/gaps."""
    started = perf_counter()
    directory = Path(directory)
    info = json.loads((directory / "capture.json").read_text(encoding="utf-8"))
    fs = int(info.get("fs", 100))
    recovered = recovered_capture_ticks(directory)
    segments, segment = [], []
    last_tick = None
    total = 0
    diagnostics = dict(sample_count=0, missing_or_invalid_rows=0, tick_gaps=0,
                       segments=[], model_calls=[])
    with (directory / 'samples.csv').open(encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            tick = recovered[total] if recovered is not None else int(row['tick'])
            if last_tick is not None and tick != last_tick + 1:
                diagnostics['tick_gaps'] += 1
                if segment: segments.append(segment)
                segment = []
            try:
                values = [float(row[k]) for k in ('red_ac', 'ir_ac', 'ax_g', 'ay_g', 'az_g')]
                if not all(math.isfinite(v) for v in values): raise ValueError()
            except (ValueError, TypeError):
                diagnostics['missing_or_invalid_rows'] += 1
                if segment: segments.append(segment)
                segment = []
            else:
                segment.append((tick, values))
            total += 1
            if total > 300000: raise ValueError('本版最多支持 50 分钟采集')
            last_tick = tick
    if segment: segments.append(segment)
    duration = (last_tick + 1) / fs if last_tick is not None else 0
    diagnostics.update(sample_count=total, duration_seconds=duration,
                       timeline_recovered=recovered is not None,
                       segments=[dict(start_tick=p[0][0], samples=len(p)) for p in segments])
    diagnostic_path = directory / 'analysis_diagnostics.json'
    def save_diagnostics():
        diagnostic_path.write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding='utf-8')
    save_diagnostics()
    if duration < 30: raise ValueError('本次数据不足 30 秒，建议重新采集')
    combined, template, compute_ms = [], None, 0
    for part in segments:
        if len(part) < 14 * fs: continue
        values = np.asarray([r[1] for r in part])
        compute = perf_counter()
        result = analyze(values[:, 0], values[:, 2:5], fs, values[:, 1])
        diagnostics['model_calls'].append(dict(start_tick=part[0][0], samples=len(part),
            status=result['status'], message=result.get('message'),
            windows=len(result['windows']), usable=sum(r['bpm'] is not None for r in result['windows'])))
        save_diagnostics()
        compute_ms += round((perf_counter()-compute)*1000)
        if result['status'] == 'error': continue
        template = result
        offset = part[0][0] / fs
        if combined: combined.append(dict(t_end=offset, bpm=None, status='GAP', confidence=0))
        combined.extend(dict(r, t_end=r['t_end']+offset) for r in result['windows'])
    if template is None: raise ValueError('连续数据不足 14 秒，无法生成报告；原始记录已保留')
    expected_windows = max(1, int((duration-8)//2)+1)
    if sum(r['bpm'] is not None for r in combined) < expected_windows * .5:
        raise ValueError('有效心率覆盖不足一半：接收中断过多；原始记录已保留')
    template = dict(template, windows=combined, recording_id=directory.name, source='WIFI')
    template['timeline_version'] = 2
    metadata = directory / 'capture.json'
    if metadata.exists():
        template['capture_state'] = json.loads(metadata.read_text(encoding='utf-8')).get('state', 'INTERRUPTED')
    encoded = finish_result(template, duration, total, compute_ms, started)
    (directory / 'final_offline.json').write_text(encoded, encoding='utf-8')
    return encoded


def messages(result_json, exercise_type, history_json='[]'):
    result = json.loads(result_json)
    return json.dumps(build_messages(exercise_type, result['duration_seconds'],
                                     result['summary'], json.loads(history_json)),
                      ensure_ascii=False, allow_nan=False)
