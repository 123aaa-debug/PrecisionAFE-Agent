import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from adc_capture import samples
from agent import run_agent
from ecg import design_ecg
from layout import validate_layout


SPEC = json.loads(Path(__file__).with_name("examples").joinpath("ecg-simulator.json").read_text())
ARGS = {k: v for k, v in SPEC.items() if k != "name"}


def call(name, arguments):
    return {"tool_calls": [{"id": name, "type": "function",
                            "function": {"name": name, "arguments": json.dumps(arguments)}}]}


class EcgTest(unittest.TestCase):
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
