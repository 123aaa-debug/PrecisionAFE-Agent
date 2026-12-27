"""Read-only RTU master. Requires pyserial only when opening a real port."""

import argparse
import csv
import json
from pathlib import Path
import struct
import sys
import time


def crc16(data):
    c = 0xFFFF
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = (c >> 1) ^ (0xA001 if c & 1 else 0)
    return c


def request(address=1, count=16):
    if not 1 <= address <= 247 or count not in (16, 48):
        raise ValueError("Bad RTU address or register count")
    body = struct.pack(">BBHH", address, 4, 0, count)
    return body + struct.pack("<H", crc16(body))


def signed(x, bits):
    return x-(1 << bits) if x & (1 << (bits-1)) else x


def decode(data, address=1, count=16):
    if len(data) < 5 or data[0] != address or crc16(data):
        raise ValueError("Short response, address or CRC error")
    if data[1] == 0x84:
        raise ValueError(f"Modbus exception {data[2]}")
    if data[1:3] != bytes([4, count*2]) or len(data) != 5 + count*2:
        raise ValueError("Function or length mismatch")
    words = struct.unpack(f">{count}H", data[3:-2])
    if words[0] not in (1, 2):
        raise ValueError("Unrecognized sensor ID")
    flags = words[1]
    def pair(i):
        return words[i] << 16 | words[i+1]
    return dict(kind="pt100" if words[0] == 1 else "photo", flags=flags,
                raw=signed(words[2], 16), value=None if flags else signed(pair(3), 32)/1000,
                unit="degC" if words[0] == 1 else "nA", count=pair(5), start_us=pair(7),
                interval_us=pair(9), peak_us=pair(11), failures=pair(13), resistor=words[15],
                history=list(words[16:]))


def read(port, address, count):
    port.write(request(address, count))
    port.flush()
    head = port.read(3)
    if len(head) != 3:
        raise TimeoutError("No RTU header")
    n = 2 if head[1] & 0x80 else head[2]+2
    return decode(head+port.read(n), address, count)


def fresh(snapshot, previous):
    """Return every new raw conversion or fail explicitly on lost history."""
    count = snapshot["count"]
    delta = (count-previous) & 0xFFFFFFFF
    if delta > len(snapshot["history"]):
        raise ValueError(f"History overrun or board reset: {delta} new attempts")
    for i in reversed(range(delta)):
        raw = snapshot["history"][-1-i]
        yield (count-i) & 0xFFFFFFFF, None if raw == 0x8000 else signed(raw, 16)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="COM3, /dev/ttyUSB0, ...")
    parser.add_argument("--address", type=int)
    parser.add_argument("--baud", type=int, choices=[9600, 19200, 38400])
    parser.add_argument("--framing", choices=["8N1", "8E1", "8N2"])
    parser.add_argument("--snapshots", type=int, default=1)
    parser.add_argument("--interval", type=float, default=.5, help="seconds between snapshot requests")
    parser.add_argument("--samples", type=int, default=0, help="raw attempts to stream as CSV")
    args = parser.parse_args()
    profile = Path(__file__).with_name("build.json")
    meta = json.loads(profile.read_text(encoding="utf8")) if profile.exists() else {}
    address = args.address or meta.get("address", 1)
    baud = args.baud or meta.get("baud", 19200)
    fmt = args.framing or meta.get("framing", "8N1")
    if args.samples < 0 or args.interval < 0 or args.snapshots < 1:
        parser.error("Invalid sample count or interval")
    import serial
    with serial.Serial(args.port, baud, timeout=.5, write_timeout=.5, parity=fmt[1],
                       stopbits=int(fmt[2])) as port:
        gap = max(.0025, 50/baud)
        port.reset_input_buffer()
        time.sleep(gap)
        if not args.samples:
            for i in range(args.snapshots):
                if i:
                    time.sleep(max(args.interval, gap))
                print(json.dumps(read(port, address, 16)), flush=True)
            return
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(("attempt", "raw", "valid", "batch_end_count", "batch_end_start_us", "peak_interval_us"))
        previous = read(port, address, 16)["count"]
        left = args.samples
        changed = time.monotonic()
        while left:
            time.sleep(gap)
            frame = read(port, address, 48)
            if frame["count"] == previous and time.monotonic()-changed > 15:
                raise TimeoutError("No new attempts for 15 s")
            for index, raw in fresh(frame, previous):
                changed = time.monotonic()
                writer.writerow((index, raw, int(raw is not None), frame["count"], frame["start_us"], frame["peak_us"]))
                left -= 1
                if not left:
                    break
            previous = frame["count"]
            sys.stdout.flush()


if __name__ == "__main__":
    main()
