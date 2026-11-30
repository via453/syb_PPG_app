"""Regression against the user's actual failing archive (kept outside source)."""
import json
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'app/src/main/python'))
from session_analysis import analyze_capture

class RecordedCapture(unittest.TestCase):
    def test_actual_archive_no_false_segments(self):
        path=ROOT/'.android-tools/repro-capture/6b237921-deab-4f41-9fd5-2f6f4371e823'
        result=json.loads(analyze_capture(path))
        self.assertEqual(result['n_samples'],24497)
        self.assertEqual(len(result['windows']),119)
        self.assertTrue(all(r['bpm'] is not None for r in result['windows']))
        self.assertFalse(any(r['status']=='GAP' for r in result['windows']))
        self.assertAlmostEqual(result['duration_seconds'],244.97)

if __name__=='__main__': unittest.main()
