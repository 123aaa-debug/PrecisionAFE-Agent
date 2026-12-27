"""MicroPython driver for the generated ADS1115 single-shot bench configuration."""

import time


def samples(i2c, profile, count):
    """Yield timestamp in microseconds, signed ADC code, and nominal ADC input volts."""
    adc = profile["adc"]
    address = int(adc["i2c_address"], 16)
    command = int(adc["trigger_word"], 16).to_bytes(2, "big")
    volts_per_code = adc["full_scale_v"] / 32768
    started = time.ticks_us()
    for _ in range(count):
        i2c.writeto_mem(address, 1, command)
        deadline = time.ticks_add(time.ticks_ms(), 50 + 3000 // adc["rate_sps"])
        while not (i2c.readfrom_mem(address, 1, 2)[0] & 0x80):
            if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                raise OSError("ADS1115 conversion timed out")
            time.sleep_us(100)
        stamp = time.ticks_diff(time.ticks_us(), started)
        data = i2c.readfrom_mem(address, 0, 2)
        code = (data[0] << 8) | data[1]
        if code >= 32768:
            code -= 65536
        yield stamp, code, code * volts_per_code
