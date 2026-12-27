"""Photodiode TIA. Dimensions are mm on the PCB and LCEDA units on the sheet."""

from ecg import CAPACITORS, RESISTORS


def layout_photo(width_mm, height_mm, rf_lcsc, cf_lcsc):
    """Map the selected feedback parts into a fixed pin contract and scalable floorplan."""
    if not (54 <= width_mm <= 56 and 35 <= height_mm <= 36):
        raise ValueError("光电板支持 54–56 mm × 35–36 mm")

    def passive(ref, code, x, y, a, b):
        return [ref, code, x, y, {"1": a, "2": b}]

    vdd, gnd = "VDD_3V3", "GND"
    parts = [
        ["J1", "C131339", 145, 725, {"1": "PD_K", "2": gnd, "3": gnd}, 180],
        ["U2", "C92494", 370, 705, {"1": "TIA_OUT", "2": gnd, "3": "VMID",
                                     "4": "PD_K", "5": vdd}],
        passive("R1", rf_lcsc, 370, 620, "PD_K", "TIA_OUT"),
        # The TDK symbol has pin 1 on the right, the Murata symbol on the left.
        [*passive("C1", cf_lcsc, 370, 575, "PD_K", "TIA_OUT"),
         180 if cf_lcsc == "C2174513" else 0],
        passive("R2", RESISTORS[1000], 585, 705, "TIA_OUT", "ADC_P"),
        passive("C2", CAPACITORS[1e-6], 565, 620, "ADC_P", gnd),
        ["U1", "C37593", 795, 715, {"1": gnd, "3": gnd, "4": "ADC_P", "5": "VMID",
                                     "8": vdd, "9": "SDA", "10": "SCL"}],
        passive("R8", RESISTORS[10000], 1030, 695, vdd, "SDA"),
        passive("R9", RESISTORS[10000], 1030, 620, vdd, "SCL"),
        passive("R10", RESISTORS[10000], 125, 475, vdd, "VBIAS_RAW"),
        passive("R11", RESISTORS[10000], 125, 420, "VBIAS_RAW", gnd),
        passive("C3", CAPACITORS[1e-6], 125, 365, "VBIAS_RAW", gnd),
        ["U4", "C92494", 330, 420, {"1": "VMID", "2": gnd, "3": "VBIAS_RAW",
                                     "4": "VMID", "5": vdd}],
        *[passive(ref, CAPACITORS[100e-9], 525, y, vdd, gnd)
          for ref, y in [("C4", 475), ("C5", 420), ("C6", 365)]],
    ]
    sheet = {
        "modules": [
            ["01  PD INPUT   /   1 K   2 A   3 SHIELD", [40, 545, 230, 785], ["J1"]],
            ["02  TRANSIMPEDANCE", [235, 545, 485, 785], ["U2", "R1", "C1"]],
            ["03  ADC FILTER", [490, 545, 650, 785], ["R2", "C2"]],
            ["04  DIFFERENTIAL ADC", [655, 545, 930, 785], ["U1"]],
            ["05  I2C PULL-UPS", [935, 545, 1120, 785], ["R8", "R9"]],
            ["06  BUFFERED MIDPOINT", [40, 310, 430, 540], ["R10", "R11", "C3", "U4"]],
            ["07  AFE BYPASS", [435, 310, 610, 540], ["C4", "C5", "C6"]],
        ],
        "links": [
            ["PD_K", "J1.1", "U2.4"],
            ["TIA_OUT", "U2.1", "R2.1"],
            ["ADC_P", "R2.2", "U1.4"],
        ],
    }
    from controller import attach
    return attach({"parts": parts, "schematic_layout": sheet, "board": _board(width_mm, height_mm),
            "floating": ["U1.2", "U1.6", "U1.7"]}, "photo", width_mm, height_mm)


def _board(w, h):
    # Keep the high impedance node fixed as the enclosure grows. The filter
    # stays against AIN0, with the bias buffer isolated below the signal strip.
    y, tx, dx = h-12.5, 14.5, 26.5 + (w-54)*.25
    bx, by = 12.5, 12.5
    placement = {
        "J1": [5.1, y, 270],
        "U2": [tx, y, 90], "U1": [dx, y, 270], "U4": [bx, by, 90],
        "R1": [tx - 5.5, y, 90], "C1": [tx - 3, y, 90],
        "R2": [dx - 8.5, y + 1.3, 0], "C2": [dx - 4.75, y - 1.2, 270],
        "C4": [tx + 3.25, y - 1.5, 0], "C5": [dx + 4.5, y - 2, 0],
        "R8": [dx + .5, y + 4, 180], "R9": [dx + .5, y + 6.7, 180],
        "R10": [bx - 8, by + 1.25, 0], "R11": [bx - 4, by + 1.25, 0],
        "C3": [bx - 4, by - 1.75, 0], "C6": [bx + 3.25, by - 1.5, 0],
    }
    offsets = {
        "J1": (0, 5.6), "U1": (0, -2.6), "R8": (-3,0), "R9": (-3,0),
        "U2": (0, 3.2), "U4": (0, 2.85), "R1": (0, -2.9), "C1": (0, 3.2),
        "C2": (0, -2.4), "C3": (0, -1.65), "C4": (2.85, .5),
        "C5": (0, 1.65), "C6": (0, -1.65),
        "R10": (0, 1.95), "R11": (0, 1.95),
    }
    labels = {}
    for ref, (x, yy, _) in placement.items():
        ox, oy = offsets.get(ref, (0, 1.65))
        labels[ref] = [x + ox, yy + oy]

    return {
        "width_mm": w, "height_mm": h, "hole_diameter_mm": 3.2,
        "mounting_holes_mm": [[4, 4], [w - 4, 4], [4, h - 4], [w - 4, h - 4]],
        "placement_mm": placement, "reference_xy_mm": labels, "silk_mm": 1.05,
        "signal_flow": ["J1", "R1", "C1", "U2", "R2", "C2", "U1"],
        "short_connections_mm": [
            ["J1", "U2", 9.4], ["U2", "R1", 5.6], ["U2", "C1", 3.1],
            ["U2", "C4", 3.7], ["U1", "C5", 5], ["U4", "C6", 3.7],
            ["U1", "R2", 9.7], ["U1", "C2", 5.8], ["R2", "C2", 4.8],
            ["U4", "C3", 4.5], ["U4", "R11", 4.3], ["R10", "R11", 4.1],
            ["U1", "R8", 5], ["U1", "R9", 6.8],
        ],
        "priority_nets": ["PD_K", "TIA_OUT", "ADC_P", "VMID"],
        "max_route_mm": {"PD_K": 9.5, "TIA_OUT": 24, "ADC_P": 8, "VMID": 50},
        "keepaway_mm": [["PD_K", ["SCL", "SDA"], 8.0], ["PD_K", ["VDD_3V3"], .5]],
        "top_tracks": [
            ["PD_K", "J1.1", "R1.1"], ["PD_K", "R1.1", "C1.1"],
            ["PD_K", "C1.1", "U2.4"], ["TIA_OUT", "R1.2", "C1.2"],
            # Return around the SOT-23-5 non-inverting and ground pads.
            ["TIA_OUT", "C1.2", "U2.1", 0, [
                [tx - 3, y + 1.45], [tx - 1.75, y + 2.7],
                [tx + .10, y + 2.7], [tx + .95, y + 1.85],
            ]],
            ["TIA_OUT", "U2.1", "R2.1"],
            ["ADC_P", "R2.2", "C2.1"], ["ADC_P", "C2.1", "U1.4", 1.3],
        ],
        "silkscreen": [
            ["PHOTODIODE TIA", 15.5, h - 2.6, 1.25],
            ["OPA320  /  ADS1115", 15.5, h - 4.8, 1.05],
            ["SH", 1.45, y + 2, 1.05], ["A", 1.45, y, 1.05], ["K", 1.45, y - 2, 1.05],
        ],
    }
