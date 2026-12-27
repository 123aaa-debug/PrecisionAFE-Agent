"""Isolated checks for instrument handoff, without starting an editor."""
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import sensor_build as sb


class InstrumentBuildTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.output = Path(root.name)

    def test_strict_metadata_only(self):
        raw = (b'{"type":"PREFERENCE","id":"x"}||{"other":1.000}|' + b"\r\n"
               b'{"type":"PRIMITIVE","id":"y"}||{"color":"#FF0000"}|' + b"\n"
               b'{"type":"PRIMITIVE","id":"z"}||{"color":"#FFFF00"}|')
        issues = [dict(type=kind, docType="PCB", severity="error", code="SCHEMA_REQUIRED",
                       id=ident, fileLine=n, field=key)
                  for n,kind,ident,key in ((1,"PREFERENCE","x","preferenceConfig"),(2,"PRIMITIVE","y","display"))]
        patched, edits = sb._patch_metadata(raw, {"problems":[*issues, {"severity":"info"}]})
        self.assertEqual(patched, raw.replace(b'1.000}',b'1.000,"preferenceConfig":""}')
                         .replace(b'#FF0000"}',b'#FF0000","display":true}'))
        self.assertEqual(len(edits),2)
        for invalid in (dict(id="no"),dict(field="width"),dict(docType="SYMBOL"),dict(code="OTHER")):
            with self.assertRaises(ValueError):
                sb._patch_metadata(raw, {"problems":[issues[0], issues[1] | invalid]})
        with self.assertRaises(ValueError):
            sb._patch_metadata(patched,{"problems":issues})

    def test_refuse_outside_new_project(self):
        file = self.output/"unrelated.epcb2"
        file.write_bytes(b"keep")
        with patch.object(sb,"_validate",return_value={"ok":False}), self.assertRaises(ValueError):
            sb._prepare_pcb(self.output,file)
        self.assertEqual(file.read_bytes(), b"keep")

    def test_bom_rejects_catalog_and_export_mismatches(self):
        props = {"Designator":"R1","Supplier Part":"C25804","Manufacturer Part":"R-MPN",
                 "Value":"10kΩ","DeviceName":"RES","FootprintName":"R0603"}
        schematic = {"netlist":{"components":{"r":{"props":props}}}}
        placement = {"R1":[10,10,0]}
        path = self.output/"pick-and-place.csv"
        path.write_text("Designator,Device,Value,Footprint,Ref X,Ref Y,Layer,Rotation\n"
                        "R1,RES,10kΩ,R0603,10mm,10mm,T,0\n", encoding="utf8")
        self.assertEqual(sb._bom(self.output, schematic, {"R1":"C25804"}, placement), 1)
        for key in ("Supplier Part","DeviceName","FootprintName","Value"):
            with self.subTest(field=key), patch.dict(props, {key:"changed"}), self.assertRaises(ValueError):
                sb._bom(self.output, schematic, {"R1":"C25804"}, placement)

    def test_failure_report_preserves_stage_evidence(self):
        plan = dict(gates=[],notes=[],sources={},bench=[["A","B","C"]])
        with (patch.object(sb,"validate_layout"), patch.object(sb,"render",return_value="report"),
              patch.object(sb,"_firmware",side_effect=RuntimeError("compiler")),
              patch.object(sb,"_engineering",side_effect=RuntimeError("export")) as native):
            self.assertFalse(sb.build(plan,self.output,False,None))
            native.assert_called_once()
        status = sb._read(self.output/"release.json")
        self.assertFalse(status["verified"])
        self.assertFalse(status["production_released"])
        self.assertIsNone(status["measurements"])
        self.assertIn("compiler",status["error"])
        self.assertIn("export",status["error"])
        manifest = sb._read(self.output/"sha256.json")
        self.assertEqual(manifest["report.html"],sha256(b"report").hexdigest())
        self.assertNotIn("sha256.json",manifest)
        with (self.output/"bench.csv").open(encoding="utf-8-sig",newline="") as handle:
            header, test = list(csv.reader(handle))
        self.assertEqual(len(test),len(header))
        self.assertFalse(any(test[3:]))
        with self.assertRaises(ValueError):
            sb.build(plan,self.output,False,None)

    def test_calculation_has_no_hardware_claims(self):
        plan = dict(gates=[],notes=[],sources={},bench=[])
        with (patch.object(sb,"validate_layout"),patch.object(sb,"render",return_value="report"),
              patch.object(sb,"_firmware") as fw,patch.object(sb,"_engineering") as native):
            self.assertTrue(sb.build(plan,self.output,True,None))
            fw.assert_not_called()
            native.assert_not_called()
        status = json.loads((self.output/"release.json").read_text(encoding="utf8"))
        self.assertFalse(status["verified"])
        self.assertTrue(status["without_eda"])
        self.assertIsNone(status["firmware_simulated"])

    def test_instrument_calculation_entry_points(self):
        from agent import structured, deliver
        for case in ("photo","pt100"):
            with self.subTest(case=case):
                plan,trace = structured(sb._read(Path(__file__).parent/"examples"/f"{case}.json"))
                output = self.output/case
                with patch.object(sb,"generate") as editor:
                    self.assertTrue(deliver(plan, output, trace, True))
                    editor.assert_not_called()
                status = sb._read(output/"release.json")
                page = (output/"report.html").read_text(encoding="utf8")
                self.assertFalse(status["verified"])
                self.assertIn("仅完成规格核算",page)
                self.assertIn(plan["controller"]["mcu"],page)
                self.assertNotIn("软件验收通过",page)
                manifest = sb._read(output/"sha256.json")
                self.assertEqual(set(manifest),{p.name for p in output.iterdir()}-{"sha256.json"})

    def test_reopen_follows_repair_and_precedes_final_format_check(self):
        # A mocked native session keeps this regression independent of the desktop.
        plan = dict(parts=[["R1","C1"]],board={"placement_mm":{"R1":[10,10,0]}},
                    floating=["U1.20"], gates=[],notes=[],sources={},bench=[])
        status = dict(gates=[],notes=[],sources={})
        out = self.output
        pcb = out/"eda/pcb/PCB1.epcb2"
        sch = out/"eda/sch/A/P1.esch2"
        events = []
        def generate(*args):
            events.append("generated")
            pcb.parent.mkdir(parents=True)
            sch.parent.mkdir(parents=True)
            pcb.write_bytes(b'{"type":"PRIMITIVE","id":"x"}||{"color":"#FF0000"}|')
            sch.write_text("mock")
            (out/"eda/AFE.eprj3").write_text("mock")
            for name in ("schematic.png","pcb.png"):
                (out/name).write_bytes(b"\x89PNG\r\n\x1a\n")
            sb._save(out/"eda-check.json",dict(project="AFE",netlistVerified=True,
                                              actual={},expected={},unexpectedChecks=[]))
            sb._save(out/"pcb-check.json",dict(passed=True,netlistVerified=True,drc=[],unrouted=0,
                      exported={"gerber.zip":True,"pick-and-place.csv":True}))
        def strict(path):
            events.append(path.suffix)
            if path == pcb and b'"display":true' not in pcb.read_bytes():
                issue = dict(docType="PCB",type="PRIMITIVE",id="x",fileLine=1,field="display",
                             code="SCHEMA_REQUIRED",severity="error")
                return dict(ok=False,input=dict(path=str(pcb)),problems=[issue])
            return dict(ok=True)
        def reopened(project,expected,placement,**args):
            events.append("reopened")
            self.assertIn(b'"display":true',pcb.read_bytes())
            self.assertEqual(args["parts"],{"R1":"C1"})
            self.assertEqual(args["floating"],["U1.20"])
            self.assertEqual(Path(args["preview"]),out.resolve()/"pcb-reopen.png")
            Path(args["preview"]).write_bytes(b"\x89PNG\r\n\x1a\n")
            return dict(passed=True,schematic=dict(passed=True))
        successful = dict(passed=True,gates=[dict(name="check",margin=1)])
        with (patch.object(sb,"generate",side_effect=generate),patch.object(sb,"_validate",side_effect=strict),
              patch.object(sb,"_bom",return_value=1),patch.object(sb,"reopen",side_effect=reopened),
              patch("compact.audit_layout",return_value=successful),patch.object(sb,"audit",return_value=successful)):
            sb._engineering(plan,out,status,lambda *a:{"passed":True})
        self.assertEqual(events,["generated",".epcb2",".epcb2","reopened",".esch2",".epcb2"])
        report = sb._read(out/"pcb-format-check.json")
        self.assertFalse(report["before"]["ok"])
        self.assertTrue(report["after"]["ok"])
        self.assertEqual(report["patched_sha256"],sha256(pcb.read_bytes()).hexdigest())
        self.assertTrue(sb._read(out/"layout-check.json")["passed"])
