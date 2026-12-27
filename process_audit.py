"""Two-layer JLCEDA Pro 4.1.128 export checks. All distances below are in mm."""

from itertools import combinations
from functools import partial
import json
from math import dist, hypot, isfinite
import re
from zipfile import ZipFile, BadZipFile

from verification import drill_table, paste_via_review


SOURCE = "https://jlcpcb.com/capabilities/pcb-capabilities"
MIL = .0254
COPPER = ("Gerber_TopLayer.GTL", "Gerber_BottomLayer.GBL")
VIA_FILE = "Drill_PTH_Through_Via.DRL"


def _point_gap(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx*dx + dy*dy
    if not length2:
        return dist(point, a)
    t = ((point[0] - a[0])*dx + (point[1] - a[1])*dy) / length2
    t = min(1, max(0, t))
    return dist(point, (a[0] + t*dx, a[1] + t*dy))


def _segment_gap(a, b, c, d):
    def side(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])

    if side(a,b,c)*side(a,b,d) < 0 and side(c,d,a)*side(c,d,b) < 0:
        return 0.0
    return min(_point_gap(a,c,d), _point_gap(b,c,d), _point_gap(c,a,b), _point_gap(d,a,b))


def _native(output):
    # The file is an edit log. A blank value removes a previous primitive.
    path, = (output/"eda"/"pcb").glob("*.epcb2")
    records = {}
    pcb = False
    for row in path.read_text(encoding="utf-8-sig").splitlines():
        if not row:
            continue
        header, raw = row.removesuffix("|").split("||", 1)
        head = json.loads(header)
        kind = head["type"]
        if kind == "DOCHEAD":
            pcb = json.loads(raw)["docType"] == "PCB"
        elif pcb and kind in ("LINE","VIA","POUR","ATTR","STRING"):
            key = kind, head["id"]
            if raw:
                records[key] = json.loads(raw)
            else:
                records.pop(key, None)
    return {k:[v for (kind,_),v in records.items() if kind == k]
            for k in ("LINE","VIA","POUR","ATTR","STRING")}


def _copper(data, width, height):
    """Decode a metric positive copper file, bounding arcs by their entire circles."""
    if ("%FSLAX45Y45*%" not in data or "%MOMM*%" not in data or
            not data.rstrip().endswith("M02*")):
        raise ValueError("铜层格式与 LCEDA 4.1.128 公制导出不符")
    flashes, tracks = {}, []
    edge = min(width, height)

    def include(x, y, w, h):
        nonlocal edge
        edge = min(edge, x-w/2, width-x-w/2, y-h/2, height-y-h/2)

    apertures = {}
    section = tool = last = None
    region = False
    for line in data.splitlines():
        if match := re.fullmatch(r"%ADD(\d+)([ROC]),([\d.]+)(?:X([\d.]+))?\*%", line):
            key, shape, x, y = match.groups()
            apertures[key] = (shape, float(x), float(y or x))
        elif line.startswith("G04 "):
            if line.endswith(" Start*"):
                section = line.split()[1]
            elif line.endswith(" End*"):
                section = last = None
        elif line.startswith("G54D"):
            tool = apertures[line[4:-1]]
        elif line in ("G36*", "G37*"):
            region = line == "G36*"
            last = None
        elif match := re.fullmatch(r"G0([123])X(-?\d+)Y(-?\d+)(?:I(-?\d+)J(-?\d+))?D0([123])\*", line):
            motion, xs, ys, i, j, op = match.groups()
            x, y = point = int(xs)/1e5, int(ys)/1e5
            if region:
                include(x, y, 0, 0)
            elif not tool:
                raise ValueError("缺少光圈定义")
            if op == "3":
                include(x, y, tool[1], tool[2])
                flashes[point] = (section, min(tool[1:]))
            elif op == "1":
                if not last:
                    raise ValueError("缺少铜线起点")
                diameter = 0 if region else tool[1]
                if not region:
                    include(*last, tool[1], tool[2])
                    include(x, y, tool[1], tool[2])
                if motion != "1":
                    dx, dy = int(i)/1e5, int(j)/1e5
                    bound = 2*hypot(dx, dy) + diameter
                    include(last[0]+dx, last[1]+dy, bound, bound)
                if section == "Track":
                    if not diameter or tool[0] != "C" or motion != "1":
                        raise ValueError("仅支持圆形光圈的直线走线")
                    tracks.append((last, point, diameter))
            last = point
        elif line not in ("", "G75*", "M02*", "%MOMM*%", "%FSLAX45Y45*%"):
            raise ValueError("未支持的铜层指令 " + line[:48])
    if region or not flashes:
        raise ValueError("铜层区域未结束或没有焊盘")
    return flashes, tracks, edge


def _routing(native, copper):
    """Recover net names only for tracks whose geometry matches the export."""
    todo = []
    for row in native["LINE"]:
        if row["layerId"] in (1,2):
            ends = [tuple(row[p+k]*MIL for k in "XY") for p in ("start","end")]
            todo.append((row["layerId"], *ends, row["width"]*MIL, row["netName"]))
    result = []
    for layer, (_, tracks, _) in enumerate(copper, 1):
        for p,q,w in tracks:
            for j,(side,a,b,width,net) in enumerate(todo):
                if (layer == side and abs(w-width) < .0001 and
                        min(dist(p,a)+dist(q,b), dist(p,b)+dist(q,a)) < .0002):
                    result.append((layer,p,q,w,net))
                    todo.pop(j)
                    break
            else:
                raise ValueError(f"Gerber 铜线和原生工程不一致 L{layer} {p} → {q} / {w} mm")
    if todo or not result:
        raise ValueError("原生走线未完整导出")
    return result


def _drills(archive, name):
    table = drill_table(archive.read(name).decode("ascii"))
    result = {p:d for d, points in table.items() for p in points}
    if len(result) != sum(map(len, table.values())):
        raise ValueError("存在重叠钻孔 " + name)
    return result


def _pin_positions(data):
    if data["lengthUnit"] != "mil":
        raise ValueError("飞针文件单位异常")
    pins, smd = {}, []
    for row in data["pins"]["rows"]:
        pin = dict(zip(data["pins"]["fields"], row, strict=True))
        x, y = pin["PIN_X"]*MIL, pin["PIN_Y"]*MIL
        net = pin["NET_NAME"]
        if pin["PIN_TYPE"] == "DIP":
            # The exporter repeats each plated pin once per side.
            pins[x,y] = net
        elif pin["PIN_TYPE"] == "SMD" and pin["PAD_ANGLE"] % 90 == 0 and pin["LAYER"] == "T":
            w, h = pin["PAD_SIZEX"]*MIL, pin["PAD_SIZEY"]*MIL
            if pin["PAD_ANGLE"] % 180:
                w, h = h, w
            smd.append((x, y, w, h, net))
        else:
            raise ValueError("此双层工艺检查只支持正交顶贴及插件")
    return pins, smd


def _keepaway(tracks, rules):
    for sensitive, neighbors, target in rules:
        if not neighbors or not target > 0:
            raise ValueError("需指定邻网和正的线距目标")
        selected = [t for t in tracks if t[-1] in neighbors]
        if {t[-1] for t in selected} != set(neighbors):
            raise ValueError(f"缺少隔离约束邻网 {neighbors}")
        gap, neighbor = min(
            (_segment_gap(p,q,r,s) - (w+v)/2, other)
            for _,p,q,w,net in tracks if net == sensitive
            for _,r,s,v,other in selected)
        yield sensitive, neighbor, gap, target


def _limit(report, name, value, target, unit="mm", source="JLCPCB / Gerber", op="≥"):
    margin = {"≥":value-target, "≤":target-value, "=":-abs(value-target)}[op]
    if not isfinite(margin):
        raise ValueError("工艺参数不是有限数")
    report["gates"].append(dict(domain="process", name=f"{name} {op}", value=round(value,6),
                                limit=target, unit=unit, margin=round(margin,6), source=source))


def _editor(output, report):
    for file in ("pcb-check.json","reopen-check.json"):
        status = json.loads((output/file).read_text(encoding="utf-8-sig"))
        if not status["passed"] or status["drc"] != [] or status["unrouted"] != 0:
            raise ValueError(file + " 未通过 DRC 或连通性检查")
        if file == "pcb-check.json" and not status["groundPlane"]:
            raise ValueError("底层地铜未重建")
        _limit(report, "初检 DRC 与飞线" if file.startswith("pcb") else "复开 DRC 与飞线",
               len(status["drc"])+status["unrouted"], 0, "项", file, "=")


def _ring(flashes, p, drill, group):
    # The XH library rounds the copper and drill coordinates independently.
    # Charge the full radial offset to the ring on each layer.
    if not flashes:
        raise ValueError("铜盘记录为空")
    center = min(flashes, key=lambda q:dist(p,q))
    section, d = flashes[center]
    offset = dist(p,center)
    if section != group or offset > .0002:
        raise ValueError(f"钻孔与铜盘类型或位置不一致 {p}")
    return (d-drill)/2-offset,offset


def _manufacturing(output, board, report):
    limit = partial(_limit, report)
    native = _native(output)
    if not any(p["layerId"] == 2 and p["netName"] == "GND" for p in native["POUR"]):
        raise ValueError("缺少原生底层 GND 铺铜")
    with ZipFile(output/"gerber.zip") as archive:
        names = archive.namelist()
        if archive.testzip() or len(names) != len(set(names)):
            raise ValueError("Gerber 压缩包损坏或有重名条目")
        limit("铜层数", len([n for n in names if re.search(r"\.G(?:TL|BL|\d+)$",n,re.I)]),
              2, "层", "双层设计 / Gerber", "=")
        for ext in ("TopSolderMaskLayer.GTS","BottomSolderMaskLayer.GBS",
                    "TopPasteMaskLayer.GTP","TopSilkscreenLayer.GTO"):
            data = archive.read("Gerber_"+ext)
            if b"D03*" not in data and b"D01*" not in data:
                raise ValueError("缺少有效图形 " + ext)
        layers = [archive.read(n).decode("ascii") for n in COPPER]
        if not re.search(r"G04 Copper Start\*.*?G36\*.*?G37\*.*?G04 Copper End\*", layers[1], re.S):
            raise ValueError("底层 Gerber 缺少铺铜区域")
        copper = [_copper(layer, board["width_mm"], board["height_mm"]) for layer in layers]
        plated = _drills(archive,"Drill_PTH_Through.DRL")
        npth = _drills(archive,"Drill_NPTH_Through.DRL")
        vias = _drills(archive,VIA_FILE) if VIA_FILE in names else {}
        review = paste_via_review(archive) if vias else []
        pins, smd = _pin_positions(json.loads(archive.read("FlyingProbeTesting.json")))

    tracks = _routing(native, copper)
    report.update(track_segments=len(tracks), via_count=len(vias), via_paste_overlap_mm=review,
                  pth_pin_count=len(plated)-len(vias), npth_count=len(npth))
    limit("走线宽度", min(t[3] for t in tracks), .10)
    gap, a, b, layer = min(
        (_segment_gap(p,q,r,s) - (w+v)/2, a,b,l)
        for (l,p,q,w,a),(k,r,s,v,b) in combinations(tracks,2) if k == l and a != b)
    limit(f"同层异网线距 L{layer} {a} / {b}", gap, .10, source="JLCPCB / Gerber + EPCB2")
    for net, other, clearance, target in _keepaway(tracks, board.get("keepaway_mm", [])):
        limit(f"各层走线投影间距 {net} / 最近邻 {other}", clearance, target,
              source="项目隔离目标 / Gerber + EPCB2")
    pad_gap = min(hypot(max(0,abs(x-u)-(w+b)/2), max(0,abs(y-v)-(h+c)/2))
                  for (x,y,w,h,a),(u,v,b,c,d) in combinations(smd,2) if a != d)
    limit("顶贴异网焊盘外接框间距", pad_gap, .15, source="JLCPCB / FlyingProbeTesting.json")
    limit("顶贴焊盘短边", min(min(w,h) for x,y,w,h,n in smd), .25,
          source="JLCPCB / FlyingProbeTesting.json")
    limit("铜至铣边保守下界", min(c[2] for c in copper), .20)
    via_nets = {(v["centerX"]*MIL,v["centerY"]*MIL):v["netName"] for v in native["VIA"]}
    if (not vias.items() <= plated.items() or len(vias) != len(via_nets)
            or len(pins)+len(vias) != len(plated)):
        raise ValueError("过孔、全孔表、飞针文件或原生过孔数不符")
    if npth.keys() & plated.keys():
        raise ValueError("金属化与非金属化孔重合")
    holes = plated | npth
    limit("最大机械孔径", max(holes.values()), 6.30, op="≤")
    limit("NPTH 孔径", min(npth.values()), .50)
    for label, points, nets, lower in (
            ("过孔", vias, via_nets, .20),
            ("插针", plated.keys()-vias.keys(), pins, .28),
            ("NPTH", npth, {p:None for p in npth}, .20)):
        if not points:
            continue
        gaps = []
        for p in points:
            q = min(nets, key=lambda q:dist(p,q))
            if dist(p,q) > .0001:
                raise ValueError(f"{label} 坐标与钻孔表不符 {p}")
            gaps.extend(_point_gap(p,a,b)-(holes[p]+w)/2
                        for _,a,b,w,net in tracks if net != nets[q])
        limit(label+"孔壁至异网线", min(gaps), lower, source="JLCPCB / DRL + GTL + GBL")
    for group, points in (("Via",vias),("Pad",plated.keys() - vias.keys())):
        if not points:
            continue
        via = group == "Via"
        rings = []
        for p in points:
            for flashes, _, _ in copper:
                ring, offset = _ring(flashes,p,plated[p],group)
                rings.append(ring)
                report["max_hole_offset_mm"] = max(offset,report.get("max_hole_offset_mm",0))
        label = "过孔" if via else "插针"
        limit(label+"孔径", min(plated[p] for p in points), .20 if via else .50)
        limit(label+"单侧环宽", min(rings), .075 if via else .25)
    limit("钻孔与铜盘中心最大偏差", report["max_hole_offset_mm"], .0002, op="≤",
          source="DRL + GTL + GBL 坐标匹配，偏差已扣减环宽")
    for via_pair in (True,False):
        gaps = [dist(a,b)-(holes[a]+holes[b])/2 for a,b in combinations(holes,2)
                if (a in vias and b in vias) == via_pair]
        if gaps:
            limit("过孔间孔壁距离" if via_pair else "含非过孔的孔壁距离", min(gaps),
                  .20 if via_pair else .45)
    if vias:
        limit("过孔钻孔与钢网开窗相交", len(review), 0, "处", "设计要求 / DRL + GTP", "=")
    silk = native["STRING"] + [x for x in native["ATTR"] if x["key"]=="Designator" and x["valueVisible"]]
    report["legend_nominal_mm"] = dict(height=min(x["fontSize"] for x in silk)*MIL,
                                       stroke=min(x["strokeWidth"] for x in silk)*MIL)
    if "silk_mm" in board:
        limit("标称丝印字高",report["legend_nominal_mm"]["height"],1.0,source="JLCPCB / EPCB2")
        limit("标称丝印笔画",report["legend_nominal_mm"]["stroke"],.15,source="JLCPCB / EPCB2")
    elif report["legend_nominal_mm"]["height"] < .99999 or report["legend_nominal_mm"]["stroke"] < .14999:
        report["notes"].append("存在标称字高低于 1 mm 或笔画低于 0.15 mm 的丝印，请复核可读性。")


def audit(output, plan):
    """Fail closed on incomplete checks, including unfamiliar native or CAM formats."""
    report = dict(passed=False, gates=[], sources={"JLCPCB 刚性板工艺能力":SOURCE}, notes=[
        "工艺按 FR-4 双层、1.6 mm、外铜 1 oz、CNC 铣边筛查。厚度、铜重及板厂实际公差需下单时确认。",
        "孔径与环宽采用设计值。过孔孔径与环宽、插件孔径与环宽采用厂商建议值。含非过孔的孔对统一按 0.45 mm 筛查。",
        "走线按原生网络匹配导出直线，逐层核算异网线距。铜至矩形板边包含铺铜及圆弧的外接界。钢网检查按开窗外接框筛查过孔钻孔。",
        "走线投影隔离只比较指定网络的直线铜箔，未计焊盘、过孔及电场耦合。焊盘至走线、覆铜间距依赖编辑器 DRC。",
        "阻焊桥、丝印可读性、同网狭缝、回流及拼板等仍需板厂 DFM 与首件验证。",
    ])
    try:
        _editor(output, report)
        _manufacturing(output, plan["board"], report)
    except (ArithmeticError,BadZipFile,IndexError,KeyError,OSError,TypeError,ValueError) as exc:
        report["error"] = str(exc)
        report["notes"].append("工艺检查中断，未验收。" + str(exc))
        report["gates"].append(dict(domain="process",name="工艺证据完整性 =",value=0,limit=1,
                                    margin=-1,unit="项",source="process_audit.py"))
        return report
    report["passed"] = all(g["margin"] >= 0 for g in report["gates"])
    return report
