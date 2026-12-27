"""Optional Cortex-M0 instruction checks on the linked image, without peripherals."""
import hashlib
import json
from pathlib import Path
import re
import struct

from .poll import crc16, request, decode


def verify(folder):
    from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_MEM_WRITE,
                         UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE)
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
    from pt100_capture import temperature

    firmware = Path(folder)
    profile = json.loads((firmware / "build.json").read_text(encoding="utf8"))
    address = profile["address"]
    linker_map = (firmware / "sensor.map").read_text(encoding="utf8")
    entries = {key: int(addr, 16) for key, addr in
               re.findall(r"^\s*(convert|reply|ads|transfer)\s+(0x\w+)\s+Thumb Code", linker_map, re.M)}
    if not {"convert", "reply"}.issubset(entries):
        raise RuntimeError("Missing test symbols")
    emu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    emu.mem_map(0x08000000, 16384)
    emu.mem_map(0x20000000, 4096)
    binary = (firmware/"sensor.bin").read_bytes()
    if hashlib.sha256(binary).hexdigest() != profile["sha256"]:
        raise ValueError("Firmware does not match build.json")
    emu.mem_write(0x08000000, binary)

    def call(name, *args):
        emu.reg_write(UC_ARM_REG_SP, 0x20001000)
        emu.reg_write(UC_ARM_REG_LR, 0x08003FFF)
        for i, arg in enumerate(args):
            emu.reg_write(UC_ARM_REG_R0+i, arg)
        emu.emu_start(entries[name], 0x08003FFE, count=100000)
        if emu.reg_read(UC_ARM_REG_PC) != 0x08003FFE:
            raise RuntimeError("Routine did not return")
        return struct.unpack("<i", struct.pack("<I", emu.reg_read(UC_ARM_REG_R0)))[0]

    def exchange(data):
        emu.mem_write(0x20000800, data)
        n = call("reply", 0x20000800, len(data), 0x20000900)
        return bytes(emu.mem_read(0x20000900,n))

    def check(passed):
        if not passed:
            raise AssertionError("Linked image check failed")

    for count in (16,48):
        msg = request(address, count)
        result = decode(exchange(msg), address, count)
        check(result["kind"] == profile["input"])
        check(not exchange(msg[:-1]+bytes([msg[-1]^1])))
        check(not exchange(request(address%247+1, count)))
    for fn, first, n, exception in [(3,0,1,1), (4,48,1,2), (4,0,0,3), (4,0,126,3)]:
        p = struct.pack(">BBHH", address, fn, first, n)
        r = exchange(p+struct.pack("<H", crc16(p)))
        check(r[:3] == bytes([address, fn|128, exception]) and not crc16(r))
    cfg = profile["constants"]
    # Mock only the register-level bus transactions. The tick counter below
    # advances on reads, so it offers no evidence of physical timing.
    emu.mem_map(0xe000e000, 4096)
    emu.mem_map(0x48000000, 4096)
    ticks = 0

    def timer(uc, access, address, size, value, user):
        nonlocal ticks
        ticks = (ticks-8) & 0xffffff
        uc.mem_write(address, struct.pack("<I", ticks))

    def hook(event, address, func):
        emu.hook_add(event, func, begin=address, end=address)

    hook(UC_HOOK_MEM_READ, 0xe000e018, timer)
    buf = 0x20000800
    if cfg["PT100"]:
        codes = list(range(cfg["LOW_CODE"],cfg["HIGH_CODE"]+1,17))+[cfg["HIGH_CODE"]]
        errors = [abs(call("convert", raw)-1000*temperature(raw*cfg["REFERENCE_OHM"]/32768))
                  for raw in codes]
        check(max(errors)<1)
        unit = "mdegC"
        emu.mem_map(0x40013000, 4096)
        emu.mem_write(0x40013008, struct.pack("<I", 3))
        sent, cs = [], []

        def select(uc, access, address, size, value, user):
            cs.append(value)

        def spi(uc, access, address, size, value, user):
            if access == UC_MEM_WRITE:
                sent.append(value)
            else:
                uc.mem_write(address, bytes([0x40+len(sent)]))

        hook(UC_HOOK_MEM_WRITE, 0x48000018, select)
        hook(UC_HOOK_MEM_WRITE | UC_HOOK_MEM_READ, 0x4001300c, spi)
        emu.mem_write(buf, b"\x12\x34")
        check(call("transfer", 0x83, buf, 2) == 1 and sent == [0x83,0x12,0x34])
        sent.clear()
        check(call("transfer", 1, buf, 2) == 1 and sent == [1,0,0])
        check(emu.mem_read(buf,2) == b"\x42\x43" and cs == [1<<19, 8]*2)
        emu.mem_write(0x40013008, bytes(4))
        check(call("transfer", 1, buf, 2) == 0 and cs[-1] == 8)
    else:
        codes = list(range(-32768,32768,127))+[32767, -1, 0, 1]
        errors = [abs(call("convert", raw&65535)-raw*62500000/cfg["RF_OHM"]) for raw in codes]
        check(max(errors)<=.5)
        unit = "pA"
        # Each rising SCL edge consumes one bit from the simulated device.
        # Compare the master's SDA output, including the final read NACK.
        scl = sda = 1
        drives = []
        response = []

        def gpio(uc, access, address, size, value, user):
            nonlocal scl, sda
            if value & (1<<6): sda = 1
            if value & (1<<22): sda = 0
            if value & (1<<21): scl = 0
            if value & (1<<5) and not scl:
                scl = 1
                drives.append(sda)
            level = sda & (response[len(drives)-1] if drives and scl else 1)
            uc.mem_write(0x48000010, struct.pack("<I", (scl<<5) | (level<<6)))

        def bits(n):
            return [int(bit) for bit in f"{n:08b}"]

        hook(UC_HOOK_MEM_WRITE, 0x48000018, gpio)
        emu.mem_write(buf, struct.pack("<H", cfg["ADS_CONFIG"]))
        response = ([1]*8+[0])*4+[1]
        check(call("ads",129,buf)==1)
        check(drives == [b for v in (0x90,1,0x85,0xe3) for b in bits(v)+[1]] + [0])
        drives.clear()
        response = ([1]*8+[0])*2+[1]+[1]*8+[0]+bits(0x12)+[1]+bits(0x34)+[1,1]
        check(call("ads",0,buf)==1 and emu.mem_read(buf,2)==b"\x34\x12")
        check(drives == bits(0x90)+[1]+bits(0)+[1,1]+bits(0x91)+[1]*9+[0]+[1]*9+[0])
        drives.clear()
        response = [1]*10
        check(call("ads",0,buf)==0)
    return dict(passed=True, hardware_verified=False, sensor=profile["input"],
                conversions=len(codes), max_absolute_error=max(errors), unit=unit,
                protocol_vectors=10, mocked_bus_vectors=3, sha256=profile["sha256"])


if __name__ == "__main__":
    import sys
    for path in sys.argv[1:]:
        print(json.dumps(verify(path)))
