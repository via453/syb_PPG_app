import csv
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app/src/main/python'))
from session_analysis import analyze_capture, analyze_csv

class CaptureChain(unittest.TestCase):
    def test_timestamped_raw_csv_round_trip(self):
        root = ROOT / '.android-tools/capture-check'
        archive = max(root.iterdir(), key=lambda p: p.stat().st_mtime)
        reference = json.loads(analyze_capture(archive))
        with (archive / 'samples.csv').open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream))
        with tempfile.TemporaryDirectory() as temp:
            exported = Path(temp) / 'raw-with-time.csv'
            with exported.open('w', encoding='utf-8', newline='') as stream:
                names = ['时间_s', '墙钟时间', 'ppg0', 'ppg1', 'ax', 'ay', 'az', '心率_bpm']
                writer = csv.DictWriter(stream, fieldnames=names)
                writer.writeheader()
                for row in rows:
                    stamp = datetime.fromtimestamp(int(row['received_epoch_ms']) / 1000,
                                                   timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
                    writer.writerow({
                        '时间_s': '%.2f' % (int(row['tick']) / 100),
                        '墙钟时间': stamp,
                        'ppg0': row['red_ac'], 'ppg1': row['ir_ac'],
                        'ax': '' if not row['ax_g'] else str(float(row['ax_g']) * 1000),
                        'ay': '' if not row['ay_g'] else str(float(row['ay_g']) * 1000),
                        'az': '' if not row['az_g'] else str(float(row['az_g']) * 1000),
                        '心率_bpm': '',
                    })
            with exported.open(encoding='utf-8', newline='') as stream:
                first = next(csv.DictReader(stream))
            self.assertTrue(first['墙钟时间'].endswith('Z'))
            imported = json.loads(analyze_csv(exported))
            self.assertEqual(imported['windows'], reference['windows'])
            self.assertEqual(imported['summary'], reference['summary'])

    def test_socket_archive_to_actual_model(self):
        root = ROOT / '.android-tools/capture-check'
        archive = max(root.iterdir(), key=lambda p: p.stat().st_mtime)
        result = json.loads(analyze_capture(archive))
        reference = json.loads(analyze_csv(ROOT / 'samples/demo_60s.csv'))
        self.assertEqual(result['windows'], reference['windows'])
        self.assertEqual(result['summary'], reference['summary'])
        self.assertEqual(result['source'], 'WIFI')
        self.assertEqual(result['duration_seconds'], 60)
        self.assertTrue((archive/'final_offline.json').exists())
        with (archive/'samples.csv').open() as f: rows = list(csv.DictReader(f))
        self.assertAlmostEqual(float(rows[0]['az_g']), .944)
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp)
            # 30s + a 5s gap + 30s: 65s timeline, never compress to 60s.
            for row in rows[3000:]: row['tick'] = str(int(row['tick'])+500)
            with (target/'samples.csv').open('w', newline='') as f:
                w=csv.DictWriter(f, fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
            split = json.loads(analyze_capture(target))
            self.assertEqual(split['duration_seconds'],65)
            self.assertTrue(any(p['status']=='GAP' and p['bpm'] is None for p in split['windows']))
            self.assertFalse(any(30<p['t_end']<43 and p['bpm'] is not None for p in split['windows']))
            # Legacy two-field protocol is saved, but cannot fabricate ACC for analysis.
            for row in rows: row['ax_g']=''
            with (target/'samples.csv').open('w', newline='') as f:
                w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
            with self.assertRaisesRegex(ValueError,'太少'): analyze_capture(target)

if __name__=='__main__': unittest.main()
