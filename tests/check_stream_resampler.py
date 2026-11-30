import sys
import unittest
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app/src/main/python'))
from stream_resampler import StatefulResampler100To125

class StreamResampler(unittest.TestCase):
    def test_arbitrary_packet_boundaries_are_invariant(self):
        x=np.random.default_rng(2201).normal(size=(5,10003))
        expected=StatefulResampler100To125().push(x)
        for sizes in ([1]*x.shape[1],[7,113,2,1000,61,88,2001,6731],[400]*24+[403]):
            converter=StatefulResampler100To125();chunks=[];at=0
            for size in sizes:
                chunks.append(converter.push(x[:,at:at+size]));at+=size
            chunks.append(converter.push(x[:,at:]))
            np.testing.assert_array_equal(np.concatenate(chunks,axis=1),expected)
        self.assertEqual(expected.shape,(5,12503))

    def test_reset_discards_fractional_phase_and_history(self):
        converter=StatefulResampler100To125();x=np.arange(5*12,dtype=float).reshape(5,12)
        first=converter.push(x[:,:7]);converter.reset();second=converter.push(x[:,7:])
        fresh=StatefulResampler100To125().push(x[:,7:])
        np.testing.assert_array_equal(second,fresh)
        combined=np.concatenate((first,second),axis=1)
        uninterrupted=StatefulResampler100To125().push(x)
        self.assertFalse(np.array_equal(combined,uninterrupted))

    def test_rejects_invalid_input(self):
        converter=StatefulResampler100To125()
        with self.assertRaisesRegex(ValueError,'5_by_N'):
            converter.push(np.zeros((4,10)))
        values=np.zeros((5,10));values[0,0]=np.nan
        with self.assertRaisesRegex(ValueError,'5_by_N'):
            converter.push(values)

if __name__=='__main__':unittest.main()
