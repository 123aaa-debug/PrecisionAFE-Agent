"""Deterministic circuit design for a low-impedance ECG simulator."""

import math
import re

import ecg_compact

from afe import ADC_RANGES, SAMPLE_RATES
from layout import validate_layout


FIELDS = {
    "peak_mv": "Maximum peak ECG differential signal in mV, excluding DC offset",
    "offset_mv": "Maximum absolute differential DC offset in mV",
    "common_mode_min_v": "Minimum source common-mode voltage in V, relative to board ground",
    "common_mode_max_v": "Maximum source common-mode voltage in V, relative to board ground",
    "source_ohm_per_leg": "Maximum DC source resistance per input leg in ohms",
    "highpass_hz": "Desired analog high-pass -3 dB cutoff in Hz",
    "lowpass_hz": "Desired analog low-pass -3 dB cutoff in Hz",
    "min_sample_sps": "Minimum requested ADS1115 sample rate in SPS",
    "board_width_mm": "Fixed PCB width in mm. Omit both dimensions for compact layout.",
    "board_height_mm": "Fixed PCB height in mm. Omit both dimensions for compact layout.",
}
RESISTORS = {1000: "C21190", 3900: "C23018", 4700: "C23162",
             5100: "C23186", 10000: "C25804", 20000: "C4184",
             22000: "C31850", 24000: "C23352", 100000: "C25803",
             330000: "C23137", 1000000: "C22935"}
CAPACITORS = {100e-9: "C14663", 1e-6: "C15849", 10e-6: "C15850"}


def design_ecg(spec):
    if isinstance(spec,dict) and len({"board_width_mm","board_height_mm"} & spec.keys()) == 1:
        raise ValueError("板宽和板高须同时指定，或同时省略以使用紧凑布局")
    if isinstance(spec,dict) and not {"board_width_mm","board_height_mm"} & spec.keys():
        w,h = ecg_compact.DEFAULT_SIZE
        spec = dict(spec,board_width_mm=w,board_height_mm=h)
    if not isinstance(spec, dict) or not FIELDS.keys() <= spec.keys():
        raise ValueError("需要完整的心电模拟器规格")
    if spec.keys() - FIELDS.keys() - {"name"}:
        raise ValueError("规格包含未知字段")
    name = spec.get("name", "ecg-bench")
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,39}", name):
        raise ValueError("name 须为 1–40 个英文字母、数字或中划线")

    def number(key, low, high):
        value = spec[key]
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"{key} 必须在 [{low}, {high}] 内")
        return value

    signal = number("peak_mv", 0.1, 15) / 1000
    offset = number("offset_mv", 0, 300) / 1000
    cm_min = number("common_mode_min_v", 0.8, 2.5)
    cm_max = number("common_mode_max_v", cm_min, 2.5)
    source_r = number("source_ohm_per_leg", 0, 1000)
    hp_target = number("highpass_hz", 0.015, 2)
    lp_target = number("lowpass_hz", 12, 180)
    min_sps = number("min_sample_sps", 8, 860)
    width = number("board_width_mm", 36, 80)
    height = number("board_height_mm", 26, 60)
    peak = signal + offset
    hp_hz, hp_r, hp_c = nearest_pole(hp_target, (100000, 330000, 1000000), (1e-6, 10e-6))
    lp_hz, lp_r, lp_c = nearest_pole(lp_target, (1000, 3900, 4700, 5100), (1e-6, 10e-6))
    rate = next((v for v in SAMPLE_RATES if v >= max(min_sps, 4 * lp_hz)), None)
    if rate is None:
        raise ValueError("现有 ADC 采样率不足以覆盖所选模拟低通")

    candidates = []
    for ina_r in (20000, 22000, 24000, 100000):
        g1 = 1 + 100000 / ina_r
        # Conservative bench envelope around the center of the 3.3 V supply.
        # Check both amplified input legs of the instrumentation amplifier.
        if g1 * peak > 1.25 or cm_min - g1 * peak / 2 < 0.25 or cm_max + g1 * peak / 2 > 3.05:
            continue
        for gain_r in (1000, 3900, 4700, 5100, 10000, 20000, 22000):
            g2 = 1 + 100000 / gain_r
            total = g1 * g2
            swing = signal * total
            if swing > 1.15:
                continue
            # Allow for amplifier DC errors and some margin before clipping.
            fs = next(v for v in reversed(ADC_RANGES) if swing + 0.025 <= 0.90 * v)
            candidates.append((fs / total, -g1, ina_r, gain_r, g2, fs, swing))
    if not candidates:
        raise ValueError("输入偏置、共模或幅值使现有放大级无法留出线性裕量")
    _, neg_g1, ina_r, gain_r, g2, fs, swing = min(candidates)
    g1 = -neg_g1
    gain = g1 * g2
    config = (ADC_RANGES.index(fs) << 9) | (SAMPLE_RATES.index(rate) << 5) | 0x0103
    nominal = {
        "gain_ina": g1, "gain_post": g2, "gain_total": gain,
        "ina_output_v_including_offset": [1.65 - g1 * peak, 1.65 + g1 * peak],
        "highpass_hz": hp_hz, "lowpass_hz": lp_hz, "bias_v": 1.65,
        "adc_signal_peak_v_after_settling": swing,
        "analog_at_output_nyquist_db": -10 * math.log10(1 + (rate / (2 * lp_hz)) ** 2),
        "max_input_loading_loss_fraction": source_r / (source_r + 1000000),
    }
    plan = {
        "name": name, "input": "ecg-simulator", "spec": spec, "supply_v": 3.3,
        "analog": nominal, "parts": parts(ina_r, hp_r, hp_c, gain_r, lp_r, lp_c),
        "schematic_layout": schematic_layout(),
        "board": board_plan(width, height),
        "adc": {"part": "ADS1115IDGSR", "rate_sps": rate, "full_scale_v": fs,
                "input_equivalent_lsb_uv_nominal": 1e6 * fs / 32768 / gain,
                "i2c_address": "0x48", "config_register": "0x01", "mode": "single-shot",
                "config_word": f"0x{config:04X}", "trigger_word": f"0x{config | 0x8000:04X}"},
        "scope": "ECG simulator only. Analog results are nominal. Verify clipping, settling, "
                 "noise, component tolerances, and ADC response on the bench.",
    }
    if plan["board"].get("compact_ecg"):
        modules = plan["schematic_layout"]["modules"]
        modules[3][2] = ["U1","J2"]
        modules[5][2].remove("C7")
        modules.append(["07  ADC BYPASS / I2C PULL-UPS", [850,225,1120,400],["C7","R8","R9"]])
        for _,bounds,_ in modules[4:]:
            bounds[1],bounds[3] = 210,410
        for row in plan["parts"]:
            if row[0] in ("C7","R8","R9"):
                row[2:4] = [985,{"C7":350,"R8":305,"R9":260}[row[0]]]
            elif row[0]=="J2":
                row[2:4] = [1010,510]
            elif row[0]=="U4":
                row[3] = 300
            elif row[0]=="C2":
                row[2] = 765
    validate_layout(plan)
    return plan


def schematic_layout():
    return {
        "modules": [
            ["01  SIMULATOR INPUT", [50, 425, 245, 740], ["J1", "R1", "R2"]],
            ["02  DIFFERENTIAL GAIN", [250, 425, 455, 740], ["U2", "R3"]],
            ["03  HIGH-PASS / GAIN / LOW-PASS", [460, 425, 845, 740],
             ["C1", "R4", "U3", "R5", "R6", "R7", "C2"]],
            ["04  ADC / I2C", [850, 425, 1120, 740], ["U1", "J2", "R8", "R9"]],
            ["05  MID-SUPPLY REFERENCE", [50, 225, 455, 400], ["R10", "R11", "C3", "U4"]],
            ["06  LOCAL DECOUPLING", [460, 225, 845, 400], ["C4", "C5", "C6", "C7"]],
        ],
        "links": [
            ["ECG_P", "J1.1", "U2.3"],
            ["ECG_N", "J1.2", "U2.2"],
            ["INA_OUT", "U2.6", "C1.1"],
            ["HP_OUT", "C1.2", "U3.3"],
            ["AMP_OUT", "U3.1", "R7.1"],
            ["ADC_P", "R7.2", "U1.4"],
        ],
    }


def board_plan(w, h):
    """Place one left-to-right analog strip and a compact bias row on a 0.25 mm grid."""
    if w < 50 or h < 36:
        return ecg_compact.board_plan(w,h)

    def grid(value):
        return round(value * 4) / 4

    y = grid(0.55 * h)
    ix, ax, dx = (grid(fraction * w) for fraction in (0.25, 0.49, 0.74))
    bx, by = ax, y - 9
    placement = {
        "J1": [5, y, 90], "J2": [w - 5, y, 90],
        "U2": [ix, y, 270], "U3": [ax, y, 90], "U1": [dx, y, 270], "U4": [bx, by, 90],
        "R1": [ix - 4.5, y - 3.0, 0], "R2": [ix - 4.5, y + 2.0, 0],
        "R3": [ix, y + 4, 0], "C4": [ix + 4.5, y + 2.0, 0],
        "C1": [ax - 5.5, y, 0], "R4": [ax - 5.75, y - 3.5, 0],
        "R5": [ax + 3.5, y - 0.75, 180], "R6": [ax - 2.5, y - 3.5, 0],
        "C5": [ax + 3.5, y - 3.5, 0],
        "R7": [dx - 6.5, y + 1.25, 0], "C2": [dx - 4.25, y - 3.5, 270],
        "C7": [dx + 4, y - 2.5, 0], "R8": [dx + 4, y + 3.5, 180],
        "R9": [dx + 4, y + 6.5, 180],
        "R10": [bx - 7, by, 0], "R11": [bx - 4, by, 0],
        "C3": [bx - 4, by - 3, 0], "C6": [bx + 3, by - 2.5, 0],
    }
    reference_offsets = {
        "J1": (0, 4.35), "J2": (0, 5.6),
        "U1": (0, 2.45), "U2": (0, 2.05), "U3": (0, 2.45), "U4": (0, 2.45),
        "C2": (0, -2),
        "R1": (0, -1.35), "R4": (0, -1.35), "R6": (0, -1.35),
        "C5": (0, -1.35), "C6": (0, -1.35),
    }
    references = {ref: [x + reference_offsets.get(ref, (0, 1.35))[0],
                        y_ref + reference_offsets.get(ref, (0, 1.35))[1]]
                  for ref, (x, y_ref, _) in placement.items()}
    return {
        "width_mm": w, "height_mm": h, "hole_diameter_mm": 3.2,
        "mounting_holes_mm": [[4, 4], [w - 4, 4], [4, h - 4], [w - 4, h - 4]],
        "signal_flow": ["J1", "U2", "C1", "U3", "R7", "U1", "J2"],
        "short_connections_mm": [
            ["J1", "U2", 15], ["U2", "R3", 5], ["U2", "C4", 6],
            ["U3", "R5", 5], ["U3", "R6", 5], ["U3", "C5", 6],
            ["U4", "C6", 5], ["U1", "C2", 6], ["U1", "C7", 6],
        ],
        "priority_nets": ["ECG_P", "ECG_N", "INA_OUT", "HP_OUT", "AMP_OUT", "ADC_P"],
        "max_route_mm": dict(ECG_P=0.43 * w, ECG_N=0.43 * w,
                             INA_OUT=0.30 * w, HP_OUT=0.32 * w,
                             AMP_OUT=0.43 * w, ADC_P=0.29 * w),
        "top_tracks": [
            ["ECG_P", "J1.1", "U2.3"], ["ECG_N", "J1.2", "U2.2"],
            ["INA_OUT", "U2.6", "C1.1"], ["HP_OUT", "C1.2", "U3.3"],
            ["AMP_OUT", "U3.1", "R7.1"], ["ADC_P", "R7.2", "U1.4", 1.30],
        ],
        "reference_xy_mm": references,
        "silkscreen": [
            ["ECG AFE", w / 2, h - 4, 1.5], ["REV B", w / 2, h - 6.25, 0.9],
            ["ECG IN", 5, y - 5.3, 1.0], ["3V3 / I2C", w - 5.75, y - 6.5, 1.0],
            ["GND", 2.4, y + 2.54, 0.9], ["-", 2.4, y, 0.9], ["+", 2.4, y - 2.54, 0.9],
            ["SCL", w - 2.0, y + 3.81, 0.85], ["SDA", w - 2.0, y + 1.27, 0.85],
            ["GND", w - 2.0, y - 1.27, 0.85], ["3V3", w - 2.0, y - 3.81, 0.85],
        ],
        "placement_mm": placement,
    }


def nearest_pole(target, resistors, capacitors):
    poles = [(1 / (2 * math.pi * r * c), r, c) for r in resistors for c in capacitors]
    return min(poles, key=lambda choice: abs(math.log(choice[0] / target)))


def parts(ina_r, hp_r, hp_c, gain_r, lp_r, lp_c):
    def passive(ref, value, x, y, a, b):
        catalog = RESISTORS if ref.startswith("R") else CAPACITORS
        return [ref, catalog[value], x, y, {"1": a, "2": b}]

    return [
        ["J1", "C492402", 165, 635, {"1": "ECG_P", "2": "ECG_N", "3": "GND"}, 180],
        passive("R1", 1000000, 145, 520, "ECG_P", "VMID"),
        passive("R2", 1000000, 145, 475, "ECG_N", "VMID"),
        ["U2", "C2057648", 350, 635, {"1": "GAIN_A", "2": "ECG_N", "3": "ECG_P",
                                      "4": "GND", "5": "VMID", "6": "INA_OUT",
                                      "7": "VDD_3V3", "8": "GAIN_B"}],
        passive("R3", ina_r, 350, 535, "GAIN_A", "GAIN_B"),
        passive("C1", hp_c, 515, 635, "INA_OUT", "HP_OUT"),
        passive("R4", hp_r, 540, 535, "HP_OUT", "VMID"),
        ["U3", "C92494", 675, 635, {"1": "AMP_OUT", "2": "GND", "3": "HP_OUT",
                                     "4": "FB", "5": "VDD_3V3"}],
        passive("R5", 100000, 710, 535, "AMP_OUT", "FB"),
        passive("R6", gain_r, 710, 485, "FB", "VMID"),
        passive("R7", lp_r, 800, 635, "AMP_OUT", "ADC_P"),
        passive("C2", lp_c, 785, 580, "ADC_P", "GND"),
        ["U1", "C37593", 975, 635, {"1": "GND", "3": "GND", "4": "ADC_P", "5": "VMID",
                                     "8": "VDD_3V3", "9": "SDA", "10": "SCL"}],
        ["J2", "C124378", 1050, 545, {"1": "VDD_3V3", "2": "GND", "3": "SDA", "4": "SCL"}],
        passive("R8", 10000, 975, 490, "VDD_3V3", "SDA"),
        passive("R9", 10000, 975, 450, "VDD_3V3", "SCL"),
        passive("R10", 10000, 145, 350, "VDD_3V3", "VBIAS_RAW"),
        passive("R11", 10000, 145, 310, "VBIAS_RAW", "GND"),
        passive("C3", 1e-6, 145, 270, "VBIAS_RAW", "GND"),
        ["U4", "C92494", 325, 320, {"1": "VMID", "2": "GND", "3": "VBIAS_RAW",
                                     "4": "VMID", "5": "VDD_3V3"}],
        *[passive(f"C{i}", 100e-9, x, y, "VDD_3V3", "GND")
          for i, (x, y) in enumerate(((555, 330), (555, 275), (735, 330), (735, 275)), 4)],
    ]
