"""Exercise actual CSV input, summary semantics and missing/malformed boundaries."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app/src/main/python'))
from session_analysis import analyze_csv, messages, finish_result
from time import perf_counter


class CsvChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = json.loads(analyze_csv(ROOT / 'samples/demo_60s.csv'))
        with open(ROOT / 'samples/demo_60s.csv', encoding='utf-8-sig') as stream:
            cls.rows = list(csv.DictReader(stream))

    def test_actual_model_output(self):
        r = self.result
        self.assertEqual(len(r['windows']), 27)
        self.assertEqual([p['t_end'] for p in r['windows']], list(range(8, 61, 2)))
        self.assertEqual(r['fs_in'], 100)
        self.assertEqual(r['duration_seconds'], 60)
        self.assertTrue(all(p['bpm'] is not None for p in r['windows']))
        start = [p['bpm'] for p in r['windows'] if p['t_end'] <= 30]
        self.assertAlmostEqual(r['summary']['hr_start'], sum(start) / len(start))
        peak = max(r['windows'], key=lambda p: p['bpm'])
        self.assertAlmostEqual(r['summary']['peak_position'], peak['t_end'] / 60)

    def test_reference_column_is_never_used(self):
        rows = [dict(row, 心率_bpm='99999') for row in self.rows]
        other = self.run_rows(rows)
        self.assertEqual(self.result['windows'], other['windows'])

    def test_gap_and_non_finite_rejected(self):
        rows = self.rows[:100] + self.rows[101:]
        with self.assertRaisesRegex(ValueError, '缺口'):
            self.run_rows(rows)
        rows = [dict(row) for row in self.rows]
        rows[20]['ppg0'] = 'nan'
        with self.assertRaisesRegex(ValueError, '非有限'):
            self.run_rows(rows)

    def test_short_file_rejected(self):
        with self.assertRaisesRegex(ValueError, '30 秒'):
            self.run_rows(self.rows[:1000])

    def test_ai_payload_is_summary_only(self):
        payload = json.loads(messages(json.dumps(self.result), '慢跑'))
        self.assertEqual(len(payload), 2)
        context = payload[1]['content']
        self.assertNotIn('valid_ratio', context)
        self.assertNotIn('windows', context)
        self.assertIn('60 秒', context)

    def test_missing_start_phase_stays_unknown_for_ai(self):
        rows = [dict(row, bpm=None) if row['t_end'] <= 30 else dict(row)
                for row in self.result['windows']]
        result = dict(self.result, windows=rows)
        encoded = finish_result(result, 60, 6000, 0, perf_counter())
        saved = json.loads(encoded)
        self.assertIsNone(saved['summary']['hr_start'])
        context = json.loads(messages(encoded, '慢跑'))[1]['content']
        self.assertIn('开始：未知', context)

    def run_rows(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.csv'
            with path.open('w', encoding='utf-8', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=self.rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            return json.loads(analyze_csv(path))


if __name__ == '__main__':
    unittest.main()
