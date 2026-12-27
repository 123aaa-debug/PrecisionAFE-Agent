"""Five-channel, simulator-only ADS1298 + F405 direct-input controller."""
import math
from emg_floorplan import controller
from layout import validate_layout

FIELDS = dict(peak_mv="peak differential AC mV", offset_mv="maximum absolute differential DC mV",
              common_mode_min_v="minimum common mode V", common_mode_max_v="maximum common mode V",
              source_ohm_per_leg="maximum source ohms per leg", bandwidth_hz="upper band edge Hz",
              max_loss_db="maximum RC + sinc3 loss at band edge dB", min_sample_sps="per-channel SPS",
              board_width_mm="overall width mm", board_height_mm="overall height mm",
              ambient_c="maximum ambient C", battery_max_v="maximum battery V",
              rail_load_ma="3.3 V total load mA", ldo_theta_ja_c_w="assumed LDO theta JA C/W",
              max_junction_c="design junction limit C")


def design_emg(spec):
    if not isinstance(spec, dict) or set(spec) - {"topology"} != FIELDS.keys() or spec.get("topology", "emg5") != "emg5":
        raise ValueError("肌电规格字段不完整或有未知字段，请参照 examples/emg5.json")

    def num(k, low, high):
        v = spec[k]
        if type(v) not in (int, float) or not low <= v <= high:
            raise ValueError(f"{k} 超出范围 {low}–{high}")
        return v

    w, h = num("board_width_mm", 60, 100), num("board_height_mm", 80, 100)
    peak = (num("peak_mv", .01, 50) + num("offset_mv", 0, 500)) / 1000
    lo = num("common_mode_min_v", .3, 3)
    hi = num("common_mode_max_v", lo, 3)
    gain = next((g for g in (12, 8, 6, 4, 3, 2, 1)
                 if peak * g <= .85 * 2.4 and min(lo, 3.3-hi) > .25 + peak*g/2), None)
    if not gain:
        raise ValueError("ADS1298 共模或差模余量不足")
    source = num("source_ohm_per_leg", 0, 2000)
    band = num("bandwidth_hz", 10, 1000)
    limit = num("max_loss_db", .01, 3)
    minimum = num("min_sample_sps", 500, 16000)
    candidates = []
    for rate in (500, 1000, 2000, 4000, 8000, 16000):
        if rate < max(minimum, 4*band):
            continue
        x = math.pi * band / rate
        digital = -60 * math.log10(math.sin(x) / x)
        for c, code in ((2e-9, "C710939"), (1e-9, "C2174513")):
            fc = 1 / (4 * math.pi * (2200 * 1.01 + source) * c * 1.10)
            loss = digital + 10 * math.log10(1 + (band / fc)**2)
            if loss <= limit:
                candidates.append((rate, fc, loss, c, code))
    if not candidates:
        raise ValueError("现有 RC 和 ADS1298 数据率不能满足带边损失")
    rate, fc, loss, c, code = min(candidates)
    power = (num("battery_max_v", 3.6, 4.2)-3.3)*num("rail_load_ma", 1, 120)/1000
    tj = num("ambient_c", 0, 60)+power*num("ldo_theta_ja_c_w", 100, 500)
    if tj > num("max_junction_c", 40, 110):
        raise ValueError(f"LDO 结温估算 {tj:.1f} °C 超过设计上限")
    plan = dict(name="EMG5-Direct", input="emg5", spec=spec,
                analog=dict(gain_total=gain, rc_nf=c*1e9, worst_rc_pole_hz=fc,
                            estimated_band_loss_db=loss, differential_peak_v=peak,
                            cm_margin_v=min(lo, 3.3-hi)-.25-peak*gain/2),
                adc=dict(part="ADS1298IPAG", rate_sps=rate, full_scale_v=2.4/gain,
                         frame_bits=216, payload_bps=216*rate, channels=[1, 2, 3, 4, 5],
                         reference_v=2.4, unused_power_down=[6, 7, 8]),
                thermal=dict(ldo_loss_w=power, estimated_junction_c=tj,
                             margin_c=spec["max_junction_c"]-tj),
                scope="仅用于模拟器台架。电池供电、充电关闭。禁止接人体或音频设备。")
    parts, links, modules, placement, bounds, limits, flows = [], [], [], {}, [], {}, []
    mid = 1180
    placement.update(controller())
    bottom = -round(h/.0254, 3)
    left, right = (round(mid+s*w/.0508, 3) for s in (-1, 1))
    for ch in range(1, 6):
        x = 135 + 535*((ch-1) % 2)
        y = 700 - 200*((ch-1)//2)
        jack, rp, rn, cap = f"J{ch}", f"R{14+2*ch}", f"R{15+2*ch}", f"C{38+ch}"
        p, n, ap, an = [f"{prefix}{ch}{sign}" for prefix in ("IN", "CH") for sign in "PN"]
        parts.extend([[jack, "C668608", x, y, {"1":"RLD_BUS","2":p,"3":n}],
                      [rp, "C17520", x+155, y+20, {"1":p,"2":ap}],
                      [rn, "C17520", x+155, y-30, {"1":n,"2":an}],
                      [cap, code, x+255, y-5, {"1":an,"2":ap}, 270 if code=="C2174513" else 90]])
        links.extend([[p,jack+".2",rp+".1"],[n,jack+".3",rn+".1"],
                      [ap,rp+".2",cap+".2"],[an,rn+".2",cap+".1"]])
        modules.append([f"0{ch}   CH{ch}   /   DIFFERENTIAL INPUT", [x-75,y-90,x+420,y+88], [jack,rp,rn,cap]])
        cx = mid + (3-ch)*170
        placement[jack] = [mid+(3-ch)*430, bottom+205, 180]
        placement[rp], placement[rn] = [cx+39.37,-2320,90], [cx-39.37,-2320,90]
        placement[cap] = [cx,-2190,0]
        flows.extend([[jack, r, cap] for r in [rp,rn]])
        bounds.extend([[rp,cap,3.5],[rn,cap,3.5],[jack,rp,44],[jack,rn,44]])
        limits.update({p:64,n:64,ap:20,an:20})
    modules.append(["06   SHARED REFERENCE", [595,210,1090,388], ["R26"]])
    parts.append(["R26","C17414",830,300,{"1":"参考电极","2":"RLD_BUS"}])
    placement["R26"] = [355,-1880,270]
    holes = [[x,y] for x in (left+160,right-160) for y in (-145, bottom+795)]
    plan.update(parts=parts, schematic_layout=dict(links=links, modules=modules),
        board=dict(width_mm=w,height_mm=h, passive_package="0805", jack_pitch_mm=10.922, hole_diameter_mm=3.2,
            outline_mil=[left,0,"L",right,0,right,bottom,left,bottom,left,0],
            mounting_holes_mm=[[a*.0254,b*.0254] for a,b in holes],
            placement_mm={k:[a*.0254,b*.0254,r] for k,(a,b,r) in placement.items()},
            signal_flow=flows[0], channel_flows=flows, flow_axis=1, origin_mm=[left*.0254,-h],
            priority_nets=list(limits), controller_refs=sorted(controller().keys()-{"R26"}), max_route_mm=limits, short_connections_mm=bounds,
            controller_bounds_mm=[["U7","C12",11],["U7","C14",13.5],["U7","R12",11],
                                  ["U7","C25",11],["U7","C9",13.5],["U7","C17",10],["U7","C16",12],["U7","C10",9],["U7","C15",9],["U9","X1",14],["U1","C5",5],["U1","C6",5],["U3","U2",5],["U4","C3",5],["U4","USB2",11],["U4","CN2",11],["U9","U10",18],["U9","U11",18],["U9","H1",17],["R26","R12",12],
                                  ["U9","C31",11],["U9","C32",11]]))
    validate_layout(plan)
    return plan

