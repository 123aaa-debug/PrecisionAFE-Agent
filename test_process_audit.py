"""Geometry and fail-closed tests for rigid two-layer output."""
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from process_audit import _copper, _segment_gap, _keepaway, _routing, _text_drill_gap, audit


class ProcessTests(unittest.TestCase):
    def test_silkscreen_stroke_crosses_drill(self):
        gerber = """%FSLAX45Y45*%
%MOMM*%
%ADD10C,0.15*%
G04 Text Start*
G54D10*
G01X100000Y200000D02*
G01X300000Y200000D01*
G04 Text End*"""
        self.assertAlmostEqual(_text_drill_gap(gerber,{(2,2):.30}),-.225)
        self.assertAlmostEqual(_text_drill_gap(gerber,{(2,2.5):.30}),.275)
        with self.assertRaises(ValueError):
            _text_drill_gap(gerber.replace("G01","G02"),{(2,2):.30})

    def test_spacing_crossings_and_endpoints(self):
        self.assertEqual(_segment_gap((0,0),(4,4),(0,4),(4,0)), 0)
        self.assertEqual(_segment_gap((0,0),(1,0),(3,0),(2,0)), 1)
        self.assertEqual(_segment_gap((0,0),(0,0),(1,0),(1,1)), 1)
        self.assertEqual(_segment_gap((0,0),(2,0),(1,1),(1,2)), 1)

    def test_keepaway_includes_opposite_layer(self):
        tracks = [(1,(0,0),(2,0),.2,"PD"), (2,(1,1),(1,2),.4,"CLK")]
        result, = _keepaway(tracks, [["PD",["CLK"],.8]])
        self.assertAlmostEqual(result[2], .7)
        self.assertLess(result[2], result[3])
        with self.assertRaises(ValueError):
            list(_keepaway(tracks, [["PD",["CLK","DATA"],.5]]))

    def test_metric_copper_matches_native_track_reversed(self):
        data = """%FSLAX45Y45*%
%MOMM*%
%ADD12C,0.2*%
G04 Via Start*
G54D12*
G01X200000Y200000D03*
G04 Via End*
G04 Track Start*
G54D12*
G01X254000Y254000D02*
G01X25400Y254000D01*
G04 Track End*
M02*"""
        copper = _copper(data, 5, 5)
        self.assertAlmostEqual(copper[2], .154)
        native = dict(LINE=[dict(startX=10,startY=100,endX=100,endY=100,
                                 layerId=1,width=.2/.0254,netName="SN")])
        self.assertEqual(_routing(native,[copper])[0][-1], "SN")
        native["LINE"][0]["width"] = 12
        with self.assertRaises(ValueError):
            _routing(native,[copper])
        with self.assertRaises(ValueError):
            _copper(data.replace("%MOMM*%", "%MOIN*%"), 5, 5)

    def test_missing_evidence_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            result = audit(Path(folder), {"board":{}})
        self.assertFalse(result["passed"])
        self.assertLess(result["gates"][-1]["margin"], 0)

    def test_reference_export_and_reduced_ring(self):
        case = Path(__file__).parent / "out/validation-C3/ecg-standard"
        if not (case/"gerber.zip").exists():
            self.skipTest("Optional C3 regression export is absent")
        plan = json.loads((case/"design.json").read_text(encoding="utf-8"))
        report = audit(case, plan)
        self.assertTrue(report["passed"], report)
        self.assertEqual((report["track_segments"], report["via_count"]), (256, 25))
        # Change only the via aperture in a throwaway copy. Both DRC reports
        # still pass, but the CAM check must reject the remaining ring.
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            for f in [case/"pcb-check.json", case/"reopen-check.json", *case.glob("eda/pcb/*.epcb2")]:
                copy = target/f.relative_to(case)
                copy.parent.mkdir(parents=True,exist_ok=True)
                copy.write_bytes(f.read_bytes())
            with ZipFile(case/"gerber.zip") as src, ZipFile(target/"gerber.zip","w") as dst:
                for name in src.namelist():
                    data = src.read(name)
                    if name.endswith(".GTL"):
                        data = data.replace(b"ADD20C,0.61*", b"ADD20C,0.40*")
                    dst.writestr(name, data)
            report = audit(target, plan)
        self.assertFalse(report["passed"])
        self.assertTrue(any(g["name"].startswith("过孔单侧环宽") and g["margin"] < 0
                            for g in report["gates"]))
