import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from adc_capture import samples
from agent import run_agent, structured, TOOLS
from compact import audit_layout
from ecg import design_ecg
from layout import validate_layout


SPEC = json.loads(Path(__file__).with_name("examples").joinpath("ecg-simulator.json").read_text())
ARGS = {k: v for k, v in SPEC.items() if k != "name"}


def call(name, arguments):
    return {"tool_calls": [{"id": name, "type": "function",
                            "function": {"name": name, "arguments": json.dumps(arguments)}}]}


class EcgTest(unittest.TestCase):
    def test_compact_default_from_json_and_tool_call(self):
        implicit = {k:v for k,v in ARGS.items() if k not in ("board_width_mm","board_height_mm")}
        plan, _ = structured(implicit)
        self.assertEqual(plan["analog"], design_ecg(SPEC)["analog"])
        self.assertEqual(plan["adc"], design_ecg(SPEC)["adc"])
        board = plan["board"]
        self.assertEqual((board["width_mm"],board["height_mm"]),(36,26))
        self.assertEqual(board["mounting_holes_mm"],[[4,4],[32,4],[4,22],[32,22]])
        self.assertEqual(len(plan["parts"]),24)
        schema = next(t["function"]["parameters"] for t in TOOLS if t["function"]["name"]=="calculate_ecg")
        self.assertEqual(set(schema["required"]),implicit.keys())
        replies = iter([call("calculate_ecg",dict(implicit,board_width_mm=55)),
                        call("calculate_ecg",implicit),call("approve_candidate",{})])
        result, trace = run_agent("紧凑 ECG", lambda messages: next(replies))
        self.assertIn("同时指定",trace[0]["result"]["error"])
        self.assertEqual(result["board"],board)
        self.assertFalse(design_ecg(SPEC)["board"].get("compact_ecg"))

    def test_compact_samples_and_limits(self):
        for name,old,width in [("ecg-compact","ecg-simulator",36),("ecg-compact-wide","ecg-wide",38)]:
            def load(stem):
                return json.loads(Path(__file__).with_name("examples").joinpath(stem+".json").read_text("utf8"))
            plan,_ = structured(load(name))
            original = design_ecg(load(old))
            board = plan["board"]
            self.assertEqual((board["width_mm"],board["height_mm"]),(width,26))
            self.assertEqual(plan["analog"],original["analog"])
            self.assertEqual({r:(c,pins) for r,c,_,_,pins,*_ in plan["parts"]},
                             {r:(c,pins) for r,c,_,_,pins,*_ in original["parts"]})
            self.assertLess(width*26,.5*original["board"]["width_mm"]*original["board"]["height_mm"])
            self.assertEqual(len(plan["schematic_layout"]["modules"]),7)
            self.assertEqual(len(plan["schematic_layout"]["links"]),6)
        with self.assertRaisesRegex(ValueError,"紧凑 ECG"):
            design_ecg(dict(SPEC,board_width_mm=42,board_height_mm=26))

    def test_density_enforced_at_planning_and_readback(self):
        plan = design_ecg(dict(SPEC,board_width_mm=36,board_height_mm=26))
        board = plan["board"]
        board["width_mm"] = 40
        with self.assertRaisesRegex(ValueError,"板框面积"):
            validate_layout(plan)
        board["width_mm"] = 36
        board["density_limits"]["min_fill_percent"] = 25
        with self.assertRaisesRegex(ValueError,"封装占比"):
            validate_layout(plan)
        board["density_limits"]["min_fill_percent"] = 16
        board["reference_xy_mm"]["J2"] = board["reference_xy_mm"]["R9"]
        with self.assertRaisesRegex(ValueError,"位号预估间隙"):
            validate_layout(plan)
        plan = design_ecg(dict(SPEC,board_width_mm=36,board_height_mm=26))
        pos = dict(plan["board"]["placement_mm"])
        pos["R5"] = pos["R6"]
        pcb = {"placementReadback":[dict(reference=r,xMm=x,yMm=y,angle=a) for r,(x,y,a) in pos.items()]}
        with self.assertRaisesRegex(ValueError,"封装间隙"):
            audit_layout(plan,pcb)

    def test_front_end_and_adc_configuration(self):
        plan = design_ecg(SPEC)
        analog, adc = plan["analog"], plan["adc"]
        self.assertAlmostEqual(analog["highpass_hz"], 0.4823, places=3)
        self.assertAlmostEqual(analog["lowpass_hz"], 40.809, places=2)
        self.assertLess(analog["adc_signal_peak_v_after_settling"], adc["full_scale_v"])
        self.assertNotEqual(design_ecg(dict(SPEC, offset_mv=300))["analog"]["gain_ina"],
                            analog["gain_ina"])
        self.assertEqual(int(adc["trigger_word"], 16) ^ int(adc["config_word"], 16), 0x8000)
        self.assertTrue(int(adc["config_word"], 16) & 0x100)

    def test_board_size_drives_placement_and_hole_locations(self):
        base = design_ecg(SPEC)["board"]
        wider = design_ecg(dict(SPEC, board_width_mm=65))["board"]
        self.assertEqual(base["mounting_holes_mm"][1], [51, 4])
        self.assertEqual(wider["mounting_holes_mm"][1], [61, 4])
        self.assertAlmostEqual(wider["placement_mm"]["J2"][0] - base["placement_mm"]["J2"][0], 10)
        with self.assertRaisesRegex(ValueError, "board_width_mm"):
            design_ecg(dict(SPEC, board_width_mm=20))

    def test_layout_rejects_unowned_part_and_reversed_signal_flow(self):
        plan = design_ecg(SPEC)
        plan["schematic_layout"]["modules"][0][2].remove("J1")
        with self.assertRaisesRegex(ValueError, "归入"):
            validate_layout(plan)
        plan = design_ecg(SPEC)
        plan["board"]["signal_flow"][0:2] = ["U2", "J1"]
        with self.assertRaisesRegex(ValueError, "主信号链"):
            validate_layout(plan)

    def test_agent_recovers_from_invalid_candidate(self):
        replies = iter([
            call("calculate_ecg", dict(ARGS, min_sample_sps=1000)),
            call("calculate_ecg", ARGS),
            call("approve_candidate", {}),
        ])
        plan, trace = run_agent("fixture", lambda messages: next(replies))
        self.assertIn("error", trace[0]["result"])
        self.assertTrue(trace[-1]["approved"])
        self.assertEqual(plan["adc"]["rate_sps"], 250)

    def test_capture_polls_conversion_and_decodes_signed_code(self):
        bus = Mock()
        bus.readfrom_mem.side_effect = [b"\x00\x00", b"\x80\x00", b"\xff\xe0"]
        clock = Mock()
        clock.ticks_us.side_effect = [0, 4500]
        clock.ticks_diff.side_effect = lambda a, b: a - b
        clock.ticks_add.side_effect = lambda a, b: a + b
        clock.ticks_ms.return_value = 0
        with patch("adc_capture.time", clock):
            stamp, code, voltage = next(samples(bus, design_ecg(SPEC), 1))
        bus.writeto_mem.assert_called_once_with(0x48, 1, b"\x87\xa3")
        bus.readfrom_mem.assert_called_with(0x48, 0, 2)
        self.assertEqual((stamp, code), (4500, -32))
        self.assertAlmostEqual(voltage, -0.001)
