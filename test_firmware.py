"""Host protocol, generated constants, board contract, and optional linked-image tests."""

import importlib.util
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from firmware import build, poll
from firmware.verify import verify
from photo import design_photo
from pt100 import design_pt100


def fixture(kind):
    spec = Path(__file__).with_name("examples") / (kind+".json")
    design = design_pt100 if kind.startswith("pt100") else design_photo
    return design(json.loads(spec.read_text(encoding="utf-8-sig")))


def response(words):
    body = bytes([1, 4, 2*len(words)]) + struct.pack(f">{len(words)}H", *words)
    return body + struct.pack("<H", poll.crc16(body))


class FirmwareTests(unittest.TestCase):
    def test_request_and_snapshot(self):
        self.assertEqual(poll.request().hex(), "010400000010f1c6")
        self.assertEqual(poll.crc16(b"123456789"), 0x4B37)
        raw = response([1, 0, 7100, 0xffff, 0xd8f0, 1, 0, 0x102, 0x304, 7, 8, 9, 10, 0, 2, 402])
        snap = poll.decode(raw)
        self.assertEqual(snap["value"], -10)
        self.assertEqual(snap["count"], 65536)
        self.assertEqual(snap["start_us"], 0x01020304)
        for frame in (raw[:-1], raw+b'0', raw[:3]+b'!'+raw[4:]):
            with self.assertRaises(ValueError):
                poll.decode(frame)
        failed = poll.decode(response([2, 8] + [0]*14))
        self.assertIsNone(failed["value"])

    def test_raw_history_wrap_and_loss(self):
        f = poll.decode(response([2,0,0xffff,0,1000]+[0]*40+[1,0x8000,0xffff]), count=48)
        self.assertEqual(f["value"], 1)
        self.assertEqual(f["raw"], -1)
        self.assertEqual(list(poll.fresh(f, 0xfffffffd)),
                         [(0xfffffffe, 1), (0xffffffff, None), (0, -1)])
        with self.assertRaises(ValueError):
            list(poll.fresh(f, 0xffffffdf))

    def test_controller_contract(self):
        for kind in ("pt100", "photo"):
            plan = fixture(kind)
            build._pins(plan)
            next(row for row in plan["parts"] if row[0]=="U5")[4]["11"] = "GND"
            with self.assertRaisesRegex(ValueError, "U5"):
                build._pins(plan)
        with self.assertRaises(ValueError):
            build._pins({"input":"photo"})

    def test_firmware_parameters(self):
        plan = fixture("pt100")
        for bad in [(0,19200,"8N1",16), (1,19200,"8O2",16), (1,19200,"8N1",32)]:
            with self.assertRaises(ValueError):
                build._header(plan, *bad)
        _, cfg = build._header(plan, 15, 38400, "8E1", 17)
        self.assertEqual((cfg["SLAVE"],cfg["EVEN"]), (15,1))
        self.assertGreaterEqual(cfg["PERIOD_US"]*plan["adc"]["rate_sps"], 1011000)
        plan["adc"]["one_shot"] = 0xc1
        with self.assertRaises(ValueError):
            build._header(plan,1,19200,"8N1",16)
        plan = fixture("photo")
        _, cfg = build._header(plan,1,19200,"8N2",16)
        self.assertEqual((cfg["ADS_CONFIG"],cfg["TWO_STOPS"]), (0x85e3,1))
        plan["adc"]["trigger_word"] = "0xC5E3"
        with self.assertRaises(ValueError):
            build._header(plan,1,19200,"8N1",16)

    def test_arm_images(self):
        try:
            build._tools()
        except RuntimeError as error:
            self.skipTest(str(error))
        with TemporaryDirectory() as d:
            for kind in ("pt100", "photo"):
                with self.subTest(kind=kind):
                    out = Path(d)/kind
                    info = build.compile_firmware(fixture(kind), out)
                    self.assertTrue(info["pins_checked"])
                    self.assertLess(info["flash_bytes"], 16384)
                    self.assertFalse(info["hardware_verified"])
                    fw = out/"firmware"
                    data = (fw/"sensor.bin").read_bytes()
                    with self.assertRaisesRegex(ValueError, "mismatch"):
                        build._check_image(data[:-1]+bytes([data[-1]^1]), fw/"sensor.hex")
                    if importlib.util.find_spec("unicorn"):
                        self.assertTrue(verify(fw)["passed"])


if __name__ == "__main__":
    unittest.main()

