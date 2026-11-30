import json
import sys
import unittest
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app/src/main/python'))
sys.path.insert(0,str(ROOT/'app/src/main/python/ssa_online'))
from online_runtime import OnlineCapture

class OnlineRuntime(unittest.TestCase):
    def test_chunked_stream_matches_one_contiguous_resample(self):
        fs=100; t=np.arange(3000)/fs; rng=np.random.default_rng(7)
        p=np.sin(2*np.pi*1.2*t)+.08*np.sin(2*np.pi*2.4*t)+.001*rng.normal(size=t.size)+400
        q=np.sin(2*np.pi*1.2*t+.1)+.001*rng.normal(size=t.size)+300
        acc=np.column_stack((.05*np.sin(t),.03*np.cos(t),1+.02*np.sin(2*t)))
        samples=np.vstack((p,q,acc.T))
        whole=OnlineCapture(); expected=json.loads(whole.push(samples,0))
        split=OnlineCapture(); actual=[]
        for start in range(0,samples.shape[1],37):
            result=json.loads(split.push(samples[:,start:start+37],start/100))
            actual.extend(result['windows'])
        self.assertEqual(expected['version'],'ssa-online-v6-1.1')
        self.assertEqual(expected['resampler'],'stateful_linear_rational_4_5_v1')
        self.assertEqual(expected['windows'],actual)
        self.assertEqual(len(actual),11)
        self.assertEqual([row['t_end'] for row in actual],list(np.arange(8.,30.,2)))

    def test_reset_starts_model_window_clock_at_segment_offset(self):
        runtime=OnlineCapture();t=np.arange(1000)/100
        p=np.sin(2*np.pi*1.1*t)+.001*np.arange(t.size);acc=np.column_stack((np.sin(t),np.cos(t),np.ones(t.size)))
        runtime.reset(25.0)
        result=json.loads(runtime.push(np.vstack((p,p+.2,acc.T)),25.0))
        self.assertEqual(result['windows'][0]['t_end'],33.0)

if __name__=='__main__':unittest.main()
