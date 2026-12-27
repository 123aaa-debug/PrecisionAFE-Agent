"""MicroPython. Host supplies SPI mode 1, MSB first, 500 kHz and active-low CS."""
import time


def resistance(t):
    if not -200 <= t <= 850:
        raise ValueError("PT100 temperature outside CVD interval")
    c = -4.18301e-12 if t < 0 else 0
    return 100*(1+.0039083*t-5.775e-7*t*t+c*(t-100)*t**3)


def temperature(ohms):
    lo, hi = -200, 850
    if not resistance(lo) <= ohms <= resistance(hi):
        raise ValueError("PT100 resistance outside CVD interval")
    for _ in range(36):
        t = (lo+hi)/2
        if resistance(t) < ohms:
            lo = t
        else:
            hi = t
    return (lo+hi)/2


def samples(spi, cs, profile, count):
    a = profile["adc"]
    def transfer(data, n=0):
        cs(0)
        try:
            time.sleep_us(2)
            spi.write(bytes(data))
            if n:
                return spi.read(n)
        finally:
            time.sleep_us(2)
            cs(1)
            time.sleep_us(2)

    cs(1)
    transfer([0x80,a["off"]])
    h,l = a["high_code"]<<1, a["low_code"]<<1
    transfer([0x83,h>>8,h&255,l>>8,l&255])
    if transfer([3],4)!=bytes([h>>8,h&255,l>>8,l&255]):
        raise OSError("MAX31865 threshold readback")
    due = time.ticks_us()
    for _ in range(count):
        left = time.ticks_diff(due,time.ticks_us())
        if left > 0:
            time.sleep_us(left)
        start = time.ticks_us()
        due = time.ticks_add(start,round(1e6/a["rate_sps"]))
        try:
            transfer([0x80,a["bias_clear"]])
            time.sleep_ms(12)
            transfer([0x80,a["auto_fault"]])
            time.sleep_ms(1)
            transfer([0x80,a["one_shot"]])
            time.sleep_ms(a["conversion_ms"]+1)
            status,msb,lsb = transfer([0],3)
            fault = transfer([7],1)[0]
        finally:
            transfer([0x80,a["off"]])
        stamp = time.ticks_us()
        if time.ticks_diff(stamp,start)>1000*a["on_budget_ms"]:
            raise OSError("MAX31865 bias duty exceeded")
        code = (msb<<7)|(lsb>>1)
        if (status != 0x80 | a["off"] or fault or lsb&1 or
                not a["low_code"] < code < a["high_code"]):
            raise OSError("MAX31865 invalid sample: status, fault, code",status,fault,code)
        ohm = code*a["reference_ohm"]/32768
        yield stamp,code,ohm,temperature(ohm)
