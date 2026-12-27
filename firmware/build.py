"""Generate, compile and check one sensor image. No editor or device access."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess


def _tools():
    path = shutil.which("armclang")
    default = Path(path).parent if path else Path("E:/keil/ARM/ARMCLANG/bin")
    root = Path(os.environ.get("ARMCLANG_BIN", default))
    tools = {}
    for name in ("armclang", "armlink", "fromelf"):
        file = shutil.which(name, path=str(root))
        if not file:
            raise RuntimeError(f"Missing {name}. Set ARMCLANG_BIN to Arm Compiler 6 bin.")
        tools[name] = str(Path(file).resolve())
    return tools


def _pins(plan):
    """Fail closed if a board revision no longer matches the firmware driver."""
    ctl = plan.get("controller", {})
    if ctl.get("mcu") != "STM32F030F4P6" or ctl.get("protocol") != "Modbus RTU":
        raise ValueError("Expected STM32F030F4P6 controller with Modbus RTU")
    pt = plan["input"] == "pt100"
    serial = ({"8":"DRDY", "9":"CS_N", "11":"SCLK", "12":"MISO", "13":"MOSI"}
              if pt else {"11":"SCL", "12":"SDA"})
    targets = {
        "U5": {"1":"BOOT", "4":"NRST", "5":"VDD_3V3", "10":"DIR", "15":"GND", "16":"VDD_3V3",
               "17":"TX", "18":"RX", "19":"SWDIO", "20":"SWCLK", **serial},
        "U6": {"1":"RX", "2":"DIR", "3":"DIR", "4":"TX", "6":"A", "7":"B"},
        "J4": {"1":"VIN5", "2":"GND", "3":"B", "4":"A"},
        "J5": {"1":"VDD_3V3", "2":"SWDIO", "3":"GND", "4":"SWCLK", "5":"NRST"},
        "U1": ({"1":"DRDY", "14":"MOSI", "15":"SCLK", "16":"CS_N", "17":"MISO"}
               if pt else {"1":"GND", "4":"ADC_P", "5":"VMID", "9":"SDA", "10":"SCL"}),
    }
    pins = {p[0]:p[4] for p in plan["parts"]}
    for ref, required in targets.items():
        if not required.items() <= pins.get(ref, {}).items():
            raise ValueError("Firmware pin mismatch: " + ref)
    if ctl.get("acquisition_pins") != serial:
        raise ValueError("Controller acquisition map mismatch")
    return ctl


def _header(plan, address, baud, framing, trim):
    if not (1 <= address <= 247 and baud in (9600, 19200, 38400)
            and framing in ("8N1", "8E1", "8N2") and 0 <= trim <= 31):
        raise ValueError("Invalid RTU address, baud, framing or HSI trim")
    a = plan["adc"]
    kind = plan["input"]
    opt = dict(SLAVE=address, BAUD=baud, EVEN=int(framing == "8E1"),
               TWO_STOPS=int(framing == "8N2"), TRIM=trim)
    table = ""
    if kind == "pt100":
        if a["spi_mode"] != 1 or a["spi_hz"] != 500000 or not 0 < a["low_code"] < a["high_code"] < 32768:
            raise ValueError("Invalid MAX31865 profile")
        # 1 C knots in ohms * 32768. The interpolation stays in 32-bit arithmetic.
        from pt100_capture import resistance
        values = [str(round(resistance(t) * 32768)) for t in range(-120, 321)]
        table = "static const uint32_t cvd[] = {\n" + "".join(
            "    " + ", ".join(values[i:i+8]) + ",\n" for i in range(0, len(values), 8)) + "};\n"
        opt.update(PT100=1, PERIOD_US=math.ceil(1.011e6/a["rate_sps"]))
        for key in ("reference_ohm", "bias_clear", "auto_fault", "one_shot", "off",
                    "low_code", "high_code", "on_budget_ms", "conversion_ms"):
            opt[key.upper()] = a[key]
        if opt["ON_BUDGET_MS"] < opt["CONVERSION_MS"] + 19:
            raise ValueError("Bias window shorter than firmware guard")
        line = int(a["notch_hz"] == 50)
        if (a["notch_hz"] not in (50, 60) or a["conversion_ms"] != (66 if line else 55)
                or a["reference_ohm"] not in (402,430,499)
                or [a[k] for k in ("off", "bias_clear", "auto_fault", "one_shot")] !=
                [line, 0x82|line, 0x84|line, 0xA0|line]):
            raise ValueError("Invalid RTD register sequence")
    elif kind == "photo":
        if (int(a["i2c_address"], 0) != 0x48 or int(a["trigger_word"], 0) != 0x85E3
                or a["rate_sps"] != 860 or a["full_scale_v"] != 2.048):
            raise ValueError("Expected ADS1115 0x48 single shot, 860 SPS, AIN0−AIN1, ±2.048 V")
        rf = plan["analog"]["transimpedance_ohm"]
        if rf not in (100000, 330000, 1000000):
            raise ValueError("Unsupported feedback resistor")
        opt.update(PT100=0, PERIOD_US=3100, RF_OHM=rf, ADS_CONFIG=int(a["trigger_word"], 0),
                   MAX_PA=math.ceil(1000*(plan["spec"]["photo_max_na"] + plan["spec"]["max_raw_error_na"])),
                   NEG_PA=math.ceil(1000*plan["spec"]["max_raw_error_na"]))
    else:
        raise ValueError("Firmware topology must be pt100 or photo")
    if any(type(v) is not int for v in opt.values()):
        raise ValueError("Noninteger firmware constant")
    values = []
    for crc in range(256):
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
        values.append(f"0x{crc:04x}")
    table += "static const uint16_t crc_table[] = {\n" + "".join(
        "    " + ", ".join(values[i:i+8]) + ",\n" for i in range(0, 256, 8)) + "};\n"
    return "".join(f"#define {k} {v}\n" for k, v in opt.items()) + table, opt


def _check_image(binary, hex_file):
    if len(binary) > 16384:
        raise ValueError("STM32F030F4 flash overflow")
    sp, reset = struct.unpack_from("<II", binary)
    uart, = struct.unpack_from("<I", binary, 0xAC)
    if sp != 0x20001000 or any(not (v & 1 and 0x08000000 < v < 0x08000000 + len(binary))
                               for v in (reset, uart)):
        raise ValueError("Invalid stack, reset or USART1 vector")
    check = bytearray()
    base = 0
    lines = hex_file.read_text(encoding="ascii").splitlines()
    for line in lines:
        record = bytes.fromhex(line.removeprefix(":"))
        n, offset, kind = struct.unpack_from(">BHB", record)
        if len(record) != n+5 or sum(record) & 255:
            raise ValueError("Invalid Intel HEX record")
        if kind == 4:
            base = int.from_bytes(record[4:-1], "big") << 16
        elif kind == 0:
            if base + offset != 0x08000000 + len(check):
                raise ValueError("Non-contiguous image")
            check.extend(record[4:-1])
        elif kind not in (1, 5):
            raise ValueError("Unknown Intel HEX record type")
    if check != binary or lines[-1] != ":00000001FF":
        raise ValueError("BIN / HEX mismatch")
    return {"stack": hex(sp), "reset": hex(reset), "usart1": hex(uart)}


def compile_firmware(plan, output, *, address=None, baud=None, framing=None, trim=16):
    """Write source, configuration, command log and image in a fresh firmware directory."""
    controller = _pins(plan)
    if address is None:
        address = controller["address"]
    if baud is None:
        baud = controller["baud"]
    if framing is None:
        framing = controller["framing"]
    header, profile = _header(plan, address, baud, framing, trim)
    tools = _tools()
    target = Path(output).resolve() / "firmware"
    target.mkdir(parents=True, exist_ok=False)
    for f in ("sensor.c", "poll.py", "README.md", "memory.sct"):
        shutil.copyfile(Path(__file__).with_name(f), target / f)
    (target / "config.h").write_text(header, encoding="ascii")
    commands = []

    def run(line):
        cmd = line.split()
        commands.append(line)
        result = subprocess.run([tools[cmd[0]], *cmd[1:]], cwd=target, capture_output=True,
                                timeout=60, text=True, errors="replace")
        log = result.stdout + result.stderr
        with (target / "build.log").open("a", encoding="utf8") as file:
            file.write(line + "\n" + log + "\n")
        if result.returncode:
            raise RuntimeError(f"{line}\n{log}")
        return log

    compiler = run("armclang --version")
    run("armclang --target=arm-arm-none-eabi -mcpu=cortex-m0 -mthumb -std=c11 -O2 "
        "-ffreestanding -fno-builtin -Wall -Wextra -Werror -c sensor.c -o sensor.o")
    run("armlink sensor.o --cpu=Cortex-M0 --entry=reset --scatter=memory.sct "
        "--map --symbols --info=sizes --list=sensor.map --output=sensor.axf")
    run("fromelf --bincombined --output=sensor.bin sensor.axf")
    run("fromelf --i32combined --output=sensor.hex sensor.axf")
    data = (target / "sensor.bin").read_bytes()
    vectors = _check_image(data, target / "sensor.hex")
    result = dict(passed=True, pins_checked=True, hardware_verified=False, input=plan["input"], address=address,
                  baud=baud, framing=framing, period_us=profile["PERIOD_US"], hsi_trim=trim,
                  constants=profile, toolchain=next(line for line in compiler.splitlines()
                  if "Compiler" in line or "armclang" in line), commands=commands, flash_bytes=len(data),
                  vectors=vectors, sha256=hashlib.sha256(data).hexdigest())
    (target/"build.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("design", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--address", type=int)
    parser.add_argument("--baud", type=int)
    parser.add_argument("--framing")
    parser.add_argument("--trim", type=int, default=16)
    args = parser.parse_args()
    print(compile_firmware(json.loads(args.design.read_text(encoding="utf-8-sig")), args.output,
                           address=args.address, baud=args.baud, framing=args.framing, trim=args.trim))
