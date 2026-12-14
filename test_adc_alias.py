import csv
import math
import tempfile
import unittest
from pathlib import Path

from afe import response
from adc_alias import compare

class TestADCAlias(unittest.TestCase):
    def test_two_captures_same_spectral_peak_different_outcomes(self):
        with tempfile.TemporaryDirectory() as d:
            paths=[Path(d)/f"{i}.csv" for i in range(3)]
            ratio=response(1900,20,450)/response(100,20,450)
            for p,f,amp in zip(paths,(100,1900,1900),(1,ratio,0.01)):
                with p.open("w",newline="") as fp:
                    w=csv.writer(fp)
                    w.writerow(("sample_index","voltage_v"))
                    for n in range(4000):
                        w.writerow((n,1.65+amp*math.sin(math.tau*f*n/2000+.27)))
            args=(2000,100,1900,.005,.005,30)
            bad=compare(paths[0],paths[1],*args)
            self.assertEqual(bad["folded_hz"],100)
            self.assertEqual(bad["status"],"fail")
            self.assertAlmostEqual(bad["rejection_db"],12.37,places=2)
            self.assertEqual(compare(paths[0],paths[2],*args)["status"],"pass")
            with self.assertRaises(ValueError):
                compare(paths[0],paths[0],*args)

