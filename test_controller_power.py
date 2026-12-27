import json
import unittest

from controller_power import evaluate


def fixture(sensor="pt100", budget=800, ambient=35, power=37.33):
    key = "power_mw" if sensor == "pt100" else "board_power_mw"
    return dict(input=sensor, controller=dict(baud=19200), analog={key: power},
                spec=dict(ambient_max_c=ambient, instrument_power_mw=budget))


class ControllerPowerTest(unittest.TestCase):
    def test_input_power_and_corner_temperatures(self):
        for name, power, ta in [("pt100", 37.33, 35), ("photo", 30.9, 45)]:
            with self.subTest(name):
                report = evaluate(fixture(name, ambient=ta, power=power))
                json.dumps(report, allow_nan=False)
                thermal = report["thermal"]
                self.assertTrue(all(g["margin"] >= 0 for g in report["gates"]))
                self.assertEqual({g["domain"] for g in report["gates"]}, {"electrical", "thermal"})
                self.assertEqual(len(report["sources"]), 4)
                self.assertEqual(set(thermal["junctions"]), {"U5", "U6", "U7", "D1"})
                self.assertAlmostEqual(thermal["rail_current_ma"]["afe"]*3.201, power)
                load = sum(thermal["rail_current_ma"].values())
                self.assertAlmostEqual(thermal["input_power_mw"], 5.25*(load+.1))
                ldo_mw = load*(5.25-3.201)+5.25*.1
                self.assertAlmostEqual(thermal["junctions"]["U7"]["junction_c"],
                                       ta+5+ldo_mw*231.1*1.5/1000)

    def test_instrument_power_is_a_hard_boundary(self):
        predicted = evaluate(fixture())["thermal"]["input_power_mw"]
        evaluate(fixture(budget=predicted))
        with self.assertRaisesRegex(ValueError, "整机"):
            evaluate(fixture(budget=predicted-.001))
        for budget in (float("inf"), float("nan"), 0, -20, True, None):
            with self.subTest(budget), self.assertRaisesRegex(ValueError, "instrument_power_mw"):
                evaluate(fixture(budget=budget))

    def test_high_temperature_fails_even_if_power_is_available(self):
        with self.assertRaisesRegex(ValueError, "U7.*结温"):
            evaluate(fixture(ambient=60, budget=900))

    def test_rail_error_fails_before_absolute_current_limit(self):
        with self.assertRaisesRegex(ValueError, "3V3 偏差"):
            evaluate(fixture(power=150, budget=900))
