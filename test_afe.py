import json
from pathlib import Path
import unittest

from afe import design


def example(name):
    return json.loads(Path(__file__).with_name("examples").joinpath(name + ".json").read_text())


class AfeDesignTest(unittest.TestCase):
    def test_specs_change_components_and_configuration(self):
        pressure = design(example("pressure"))
        ecg = design(example("ecg-replay"))
        temperature = design(example("temperature"))
        self.assertLess(pressure["adc"]["rate_sps"], ecg["adc"]["rate_sps"])
        self.assertNotEqual(pressure["filter"]["c_lcsc"], ecg["filter"]["c_lcsc"])
        self.assertEqual(pressure["adc"]["full_scale_v"], 0.256)
        self.assertEqual(temperature["adc"]["full_scale_v"], 4.096)
        self.assertEqual(int(temperature["adc"]["config_word"], 16) >> 12 & 7, 4)

    def test_rejects_unrealizable_input(self):
        spec = example("pressure")
        with self.assertRaisesRegex(ValueError, "引脚"):
            design(dict(spec, common_mode_min_v=0))
        with self.assertRaisesRegex(ValueError, "bandwidth_hz"):
            design(dict(spec, bandwidth_hz=250))
        with self.assertRaisesRegex(ValueError, "source_ohm"):
            design(dict(spec, source_ohm_per_leg=100_000))
