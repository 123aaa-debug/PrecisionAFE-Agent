"""Bounded synthesis of loaded linear networks from an ordered list of primitives."""
from collections import Counter
from itertools import product
import re

import numpy as np

from network_layout import R, C, compile_board
from envelopes import CATALOG

DESCRIPTION = (
    "Compose new single-ended low-voltage analog bench circuits, with analog output, no ADC. "
    "Search multiple structures and actual part values. J1/J2 pin 2 signal, pins 1 and 3 ground "
    "except J2.1 regulated 3.3 V ±3% on active designs. Four Ø3.2 holes inset 4 mm. "
    "Frequency points or sampled bands, ideal active small-signal response, resistive load."
)
def interval(description):
    return {"description": description+" Supply a number or [min, max].",
            "anyOf":[{"type":"number"},{"type":"array","items":{"type":"number"},
                                           "minItems":2,"maxItems":2}]}


TARGET = {"type":"object", "properties":{k:{"type":"number"} for k in ("hz","min_gain","max_gain")},
          "required":["hz","min_gain","max_gain"],"additionalProperties":False}
TARGET["properties"]["hz"] = interval("Hz. Bands are screened at 9 points, not a continuous guarantee.")
FIELDS = {
    "drive": {"type":"string","enum":["voltage","current"],
              "description":"Thevenin voltage (V) or Norton current (A)"},
    "bias": "Source DC level, in V or A according to drive",
    "amplitude": "Peak excursion about bias at each test frequency including DC, V or A",
    "source_ohm": interval("Series source resistance for voltage, parallel resistance for current."),
    "load_ohm": interval("External resistive output load to ground in ohms."),
    "targets": {"type":"array","minItems":1,"maxItems":16,"items":TARGET,
                "description":"Required magnitude ranges in V/V or V/A at each frequency, 0 Hz = DC"},
    "structures": {"type":"array","minItems":1,"maxItems":12,"items":{"type":"string"},
        "description":"Use ['auto-passive'] to synthesize from response goals, ['auto-active'] if powered "
        "stages are required, or include both when permitted. May also propose explicit chains. "
        "R,C = series, r,c = shunt to GND "
        "at present node. B = unity buffer, A = noninverting gain, both require 3.3 V. "
        "Examples Rc, Rrc, CrRc, RcRc, rRB, RcA. Up to 4 series/active stages, 5 variable parts, "
        "2 shunts per node. No direct capacitive op amp load. Select only permitted interfaces."},
    "max_input_v": "Maximum absolute voltage allowed at J1 signal, V",
    "max_output_v": "Maximum absolute voltage allowed at J2 signal, V",
    "ambient_max_c": "Maximum bench ambient in degrees Celsius, 0 to 60",
    "max_hotspot_c": "Design hotspot ceiling in degrees Celsius",
    "theta_c_w": "Assumed upper thermal resistance in K/W from total board loss to hottest point",
    "max_power_mw": "Board dissipation budget in mW including signal path and any active stages",
    "board_width_mm": "Required rectangular board width in mm",
    "board_height_mm": "Required rectangular board height in mm",
}


def validate(s):
    if (not isinstance(s,dict) or s.get("topology","network")!="network"
            or set(s)-{"topology","name"} != FIELDS.keys()):
        raise ValueError("网络规格字段不完整、未知或板型错误")
    if not isinstance(s.get("name","afe"),str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9-]{0,39}",s.get("name","afe")):
        raise ValueError("工程名需要 1–40 个英文字母、数字或中划线")
    def check(obj,k,lo,hi):
        if type(obj[k]) not in (int,float) or not lo <= obj[k] <= hi:
            raise ValueError(f"{k} 必须在 [{lo}, {hi}] 内")

    if s["drive"] not in ("voltage","current"):
        raise ValueError("未知信号源")
    current = s["drive"]=="current"
    peak = .025 if current else 12
    check(s,"bias",-peak,peak)
    check(s,"amplitude",1e-12,peak-abs(s["bias"]))
    def bounds(obj,k,lo,hi):
        v = obj[k]
        if isinstance(v,list):
            if len(v)!=2:
                raise ValueError(f"{k} 范围需要两个端点")
            for x in v:
                check({k:x},k,lo,hi)
            if v[0]>=v[1]:
                raise ValueError(f"{k} 范围须递增")
        else:
            check(obj,k,lo,hi)
    bounds(s,"source_ohm",1 if current else 0,1e9)
    bounds(s,"load_ohm",100,1e9)
    for key in ("max_input_v","max_output_v"):
        check(s,key,1e-9,12)
    check(s,"ambient_max_c",0,60)
    check(s,"max_hotspot_c",s["ambient_max_c"],125)
    check(s,"theta_c_w",1,10000)
    check(s,"max_power_mw",1e-9,1000)
    check(s,"board_width_mm",30,100)
    check(s,"board_height_mm",28,90)
    targets = s["targets"]
    if not isinstance(targets,list) or not 1<=len(targets)<=16:
        raise ValueError("请给出 1–16 个频点的传输范围")
    for t in targets:
        if not isinstance(t,dict) or t.keys()!=TARGET["properties"].keys():
            raise ValueError("每个目标必须有 hz、min_gain、max_gain")
        bounds(t,"hz",0,100000)
        check(t,"min_gain",0,1e9)
        check(t,"max_gain",t["min_gain"],1e9)
    if not any(t["min_gain"]>0 for t in targets):
        raise ValueError("至少提供一个有非零增益下限的工作点")
    choices = s["structures"]
    if not isinstance(choices,list) or not 1<=len(choices)<=12:
        raise ValueError("需提供 1–12 个待搜索的电路结构")
    for chain in choices:
        if chain in ("auto-active","auto-passive"):
            continue
        if (not isinstance(chain,str) or not re.fullmatch(r"[rc]{0,2}(?:[RCAB][rc]{0,2}){1,4}",chain)
                or len(catalogs(chain))>5):
            raise ValueError("结构须含 1–4 个主链级，每节点 ≤2 个支路，共 ≤5 个可变阻容")
    if len(set(choices))!=len(choices):
        raise ValueError("电路结构重复")


def operating_points(s):
    """Keep the original input unchanged. Cross resistance endpoints and centres."""
    targets = []
    for t in s["targets"]:
        f = t["hz"]
        if isinstance(f,list):
            grid = np.linspace if f[0]==0 else np.geomspace
            targets.extend(dict(t,hz=float(hz)) for hz in grid(*f,9))
        else:
            targets.append(t)
    if len(targets)>64:
        raise ValueError("展开频带后超过 64 个检查点，请减少目标段数")

    def levels(v):
        return [(v[0]+v[1])/2,*v] if isinstance(v,list) else [v]
    return [dict(s,targets=targets,source_ohm=r,load_ohm=load)
            for r,load in product(levels(s["source_ohm"]),levels(s["load_ohm"]))]


def structures(s):
    """Generate one/two sections plus optional input burden and a gain or buffer stage."""
    choices = {}
    for mode in s["structures"]:
        if mode not in ("auto-passive","auto-active"):
            choices[mode] = None
            continue
        # A series capacitor blocks DC. A shunt before the first stage can
        # convert a Norton input into a voltage, or provide a DC return.
        dc = any(t["hz"] == 0 and t["min_gain"] > 0 for t in s["targets"])
        blocks = [series+shunt for series in ("R" if dc else "RC")
                  for shunt in ("","r","c","rc") if series!="C" or "r" in shunt]
        prefixes = ("r","rc","") if s["drive"]=="current" else ("",)
        active = mode=="auto-active"
        for n in range(int(not active),3):
            for prefix, sections in product(prefixes,product(blocks,repeat=n)):
                for index,op in (product(range(n+1),"AB") if active else [(0,"")]):
                    chain = prefix+"".join(sections[:index])+op+"".join(sections[index:])
                    if len(catalogs(chain))<=4 and not re.search(r"[AB]C",chain):
                        choices[chain] = None
    return choices


def catalogs(chain):
    options = {"R":[R], "C":[C], "B":[], "A":[R,{10000:R[10000]}]}
    return [lib for t in chain for lib in options[t.upper()]]


def simulate(s, chain, values, hz):
    """Solve from the load back, then propagate the actual loaded signals forwards.

    Rows are independent BOM/corner combinations, columns are test frequencies.
    The first column is DC, whether or not DC gain was constrained.
    """
    jw = 2j*np.pi*hz
    y = np.full((len(values),len(hz)), 1/s["load_ohm"], complex)
    steps = []
    index = values.shape[1]
    for t in reversed(chain):
        downstream = y
        if t in "AB":
            if t=="A":
                index -= 2
                rf,rg = values[:,index:index+2].T[:,:,None]
                gain = 1+rf/rg
                downstream = y+1/(rf+rg)
            else:
                gain = 1
            steps.append((t,gain,downstream))
            y = np.zeros_like(y)
            continue
        index -= 1
        v = values[:,index,None]
        adm = 1/v if t.upper()=="R" else jw*v
        if t.islower():
            y = y + adm
            gain = 1
        else:
            if np.any(y+adm==0):
                raise ValueError("隔直电容后无直流回路")
            gain = adm/(adm+y)
            y = y*gain
        steps.append((t,gain,v))

    rs = s["source_ohm"]
    vin = 1/(y+1/rs) if s["drive"]=="current" else 1/(1+rs*y)
    def peak(v):
        # One test tone at a time. Bound absolute peak by |DC| + |AC|.
        return abs(s["bias"])*abs(v[:,0]) + s["amplitude"]*abs(v).max(axis=1)

    total = np.zeros(len(values))
    max_r = total.copy()
    node = vin
    signals = [peak(vin)]
    gates = []
    def limit(name, actual, bound, unit, domain="electrical", lower=False):
        margin = actual-bound if lower else bound-actual
        gates.append((name+(" ≥" if lower else " ≤"), actual, bound, unit, domain, margin))

    limit("输入端峰值",signals[0],s["max_input_v"],"V")
    for t,gain,value in reversed(steps):
        output = node*gain
        if t in "Rr":
            loss = 1000*peak(node-output if t=="R" else node)**2/value[:,0]
            max_r = np.maximum(max_r,loss)
            total += loss
        if t in "AB":
            # TI SBOS513F §§6.4,6.7. Bound the entire delivered output power
            # as local heat, so feedback dissipation is already covered.
            ma = peak(output*value)*1000
            limit("运放负载峰值",ma,1.5,"mA")
            for v in (node,output):
                floor = s["bias"]*v[:,0].real-s["amplitude"]*abs(v).max(axis=1)
                limit("运放下轨余量",floor,.15,"V",lower=True)
            limit("运放正向摆幅",peak(output),3.3*.97-.15,"V")
            total += 3.3*1.03*(1.85+ma)
        signals.append(peak(output))
        node = output

    gain = abs(node)
    unit = "Ω" if s["drive"]=="current" else "V/V"
    for i,t in enumerate(s["targets"],1):
        for k,lower in (("min_gain",True),("max_gain",False)):
            limit(f"{t['hz']:g} Hz 传输幅值",gain[:,i],t[k],unit,lower=lower)
    limit("输出端峰值",signals[-1],s["max_output_v"],"V")
    limit("内部节点峰值",np.maximum.reduce(signals),12,"V")
    limit("单个信号电阻耗散",max_r,50,"mW","thermal")
    limit("整板耗散估算",total,s["max_power_mw"],"mW","thermal")
    hot = s["ambient_max_c"]+total*s["theta_c_w"]/1000
    limit("热点估算",hot,min(70,s["max_hotspot_c"]),"°C","thermal")
    return gain, gates


def screen(points,chain):
    s = points[0]
    if re.search(r"[AB][rc]*[cC]",chain):
        raise ValueError("运放输出需串电阻隔离容性负载")
    if any(t in "AB" for t in chain):
        if s["theta_c_w"]<219.3:
            raise ValueError("热阻假设低于 OPA320 DBV 参考值 219.3 K/W")
        if max(t["hz"] for t in s["targets"])>10000:
            raise ValueError("主动级理想模型仅筛查到 10 kHz")
    libs = catalogs(chain)
    n = len(libs)
    nominal = np.array(list(product(*libs)),float)
    hz = np.array([0]+[t["hz"] for t in s["targets"]])
    gain, gates = simulate(s,chain,nominal,hz)
    valid = np.logical_and.reduce([g[-1]>=0 for g in gates])
    rejected = Counter()
    def failures(rows):
        for name,actual,bound,unit,domain,m in rows:
            if np.any(m<0):
                rejected[name]+=int(np.sum(m<0))
    failures(gates)
    accepted = {}
    feasible = 0
    corners = np.array(list(product((-1,1),repeat=n)))
    drift = max(25,abs(s["max_hotspot_c"]-25))*200e-6
    surviving = np.flatnonzero(valid)
    batch = max(1,min(128,100000//(len(corners)*len(hz))))
    for start in range(0,len(surviving),batch):
        ids = surviving[start:start+batch]
        base = nominal[ids]
        # X7R/X5R capacitance envelope includes an assumed DC bias allowance.
        err = np.where(base>=1e3,.01+drift,np.where(base==2e-9,.06,.40))
        vals = (base[:,None,:]*(1+err[:,None,:]*corners)).reshape(len(ids)*len(corners),n)
        margins = np.stack([g[-1][ids] for g in gates])
        for i,point in enumerate(points):
            # Recheck the nominal BOM at every external load as well.
            samples = np.vstack((vals,base)) if i else vals
            _, rows = simulate(point,chain,samples,hz)
            failures(rows)
            for j,row in enumerate(rows):
                m = row[-1]
                worst = m[:len(vals)].reshape(len(ids),-1).min(axis=1)
                if i:
                    worst = np.minimum(worst,m[len(vals):])
                margins[j] = np.minimum(margins[j],worst)
            if (margins<0).any(axis=0).all():
                break
        ok = np.all(np.isfinite(margins)&(margins>=0),axis=0)
        # Normalized minimum headroom, then power, then deterministic BOM order.
        score = np.min(margins / np.array([abs(g[2]) or 1 for g in rows])[:,None],axis=0)
        feasible += int(ok.sum())
        for j in np.flatnonzero(ok):
            # The mechanical feasibility of this chain depends on footprint
            # classes. Keep its strongest candidate for every distinct layout.
            shape = tuple(CATALOG[lib[v]][0] for lib,v in zip(libs,base[j]))
            key = (-float(score[j]),float(rows[-2][2]-margins[-2,j]),len(chain),chain,tuple(map(float,base[j])))
            if shape in accepted and accepted[shape][0] <= key:
                continue
            record = []
            for i,(name,_,bound,unit,domain,_) in enumerate(rows):
                m = float(margins[i,j])
                record.append(dict(name=name,unit=unit,limit=bound,margin=m,domain=domain,
                    value=bound+m if name.endswith("≥") else bound-m,source="带载网络 / 标称与独立容差角点"))
            accepted[shape] = (key, record, gain[ids[j],1:].tolist())
    return sorted(accepted.values()),dict(structure=chain,examined=len(nominal),feasible=feasible,
        corners_per_bom=len(corners)*len(points),rejected_checks=dict(rejected.most_common(4)))


def design(s):
    validate(s)
    candidates, reports = [], []
    points = operating_points(s)
    for chain in structures(points[0]):
        try:
            possible,report = screen(points,chain)
        except ValueError as exc:
            reports.append(dict(structure=chain,error=str(exc)))
            continue
        reports.append(report)
        candidates.extend(possible)
    errors = set()
    for key,gates,gains in sorted(candidates):
        score,_,_,chain,values = key
        try:
            physical = compile_board(s["board_width_mm"],s["board_height_mm"],chain,values)
        except ValueError as exc:
            errors.add(str(exc))
            continue
        break
    else:
        detail = "；".join(r["structure"]+" "+(r.get("error") or
                      "、".join(r["rejected_checks"])) for r in reports)
        raise ValueError("当前料库、结构及布局无可行解。"+detail+" "+"、".join(sorted(errors)))
    plan = assemble(points[0],physical,chain,gates,gains,reports,-score)
    plan["spec"] = s
    if len(points)>1 or len(points[0]["targets"])>len(s["targets"]):
        note = (f"源阻抗 {s['source_ohm']} Ω，负载 {s['load_ohm']} Ω，按端点和中点交叉为 {len(points)} 组。"
                f"标称响应取中点。共 {len(gains)} 个频点，每个频带取含两端的 9 点，从直流起等距，否则对数取点。"
                "任一受检组合超限即淘汰，未证明连续区间。")
        plan["notes"].append(note)
        plan["scope"] += note
        plan["bench"].insert(1,["工况覆盖","逐组测量以下各频点",note])
    return plan


def summary(plan):
    rows = plan["search"]["structures"]
    return {"search": dict(structures=len(rows),
                           evaluated=sum(r.get("examined",0) for r in rows),
                           feasible_before_layout=sum(r.get("feasible",0) for r in rows))}


def build(plan, output, without_eda, audit):
    from network_report import render
    from sensor_build import build as build_board
    return build_board(plan, output, without_eda, audit, firmware=False, renderer=render)

def assemble(s,physical,chain,gates,gains,reports,score):
    targets = s["targets"]
    unit = "Ω" if s["drive"]=="current" else "V/V"
    interface = "J1、J2 的 2 脚分别为输入、输出，3 脚及 J1.1 接地。"
    active = any(t in chain for t in "AB")
    interface += "J2.1 接 3.3 V ±3% 稳压电源。" if active else "J2.1 接地。"
    notes = [interface,
        "仅限低压台架。信号源与负载视为精确纯电阻，逐个频点施加偏置加峰值正弦，另查直流极值。"
        "不保证频点之间、瞬态、噪声、漏电、寄生及源负载变化下的表现。",
        "计算标称值及独立端点组合。电阻 ±1% 加 200 ppm/K 设计预算，2 nF 按 ±6%，其余电容按 ±40% 筛查。"
        "小信号容差、直流偏压和温漂假设须逐料确认，角点未覆盖所有连续取值。",
        "按各电阻峰值压差平方除以阻值累计。热点按总耗散乘输入等效热阻加环境温度，"
        "另限 70 °C、信号电阻 50 mW。实际热阻、散热边界及器件降额须实测核实。"]
    if active:
        notes.append("OPA320 为理想闭环近似，留轨端 150 mV，负载峰值限 1.5 mA。"
            "以 3.399 V 乘 1.85 mA 加负载峰值电流之和估算每级耗散，含反馈负载。"
            "219.3 K/W 是 DBV 参考板值。未计失调、带宽和容性负载稳定性，需要单独验证。")
    bench = [["接口","断电检查引脚和极性",interface],
             *[[f"{t['hz']:g} Hz","按规格源和负载测幅值传输",
                f"{t['min_gain']:g} 至 {t['max_gain']:g} {unit}"] for t in targets],
             ["功耗与温升","最高环境温度下满幅逐频测试至热稳定",
              f"≤ {s['max_power_mw']:g} mW，热点 ≤ {min(s['max_hotspot_c'],70):g} °C"]]
    return dict(name=s.get("name","network"),input="network",spec=s,**physical,
        analog=dict(chain=chain,nominal_gain=gains,targets=targets,unit=unit,interface=interface,
                    values_si=physical["values_si"]),
        thermal=dict(hotspot_c=gates[-1]["value"],board_mw=gates[-2]["value"]),
        search=dict(structures=reports,minimum_relative_margin=score),
        gates=gates,scope=" ".join(notes),notes=notes,bench=bench,
        sources={"TI OPA320 SBOS513F §§6.4,6.7":"https://www.ti.com/lit/ds/symlink/opa320.pdf"} if active else {})
