"""Physical export and persisted project checks, independent of editor drawing commands."""
import csv
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

from afe import cli


def invoke(session, script, **args):
    return cli("invoke", "--session", session, "--code-file", str(Path(__file__).with_name(script)),
               "--args", json.dumps(args, separators=(",", ":")), "--timeout", "150000", timeout=165)


def reopen(project, expected, placement, **extra):
    session = cli("open", "--path", str(project.resolve()), "--headless", "true")["sessionId"]
    try:
        return invoke(session, "reopen.js", expected=expected, placement=placement, **extra)
    finally:
        cli("session", "close", "--session", session, "--destroy")


def positions(output, placement):
    raw = (output / "pick-and-place.csv").read_bytes()
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    rows = list(csv.DictReader(text.splitlines(), delimiter="\t" if "\t" in text.splitlines()[0] else ","))
    if sorted(row["Designator"] for row in rows) != sorted(placement):
        raise ValueError("贴片坐标文件中的位号与 PCB 不一致")
    errors = []
    for row in rows:
        ref = row["Designator"]
        x,y,angle = placement[ref]
        delta = math.dist([x,y], [float(row[k].removesuffix("mm")) for k in ("Ref X","Ref Y")])
        if not delta <= .02 or row["Layer"] != "T" or not abs((float(row["Rotation"])-angle+180)%360-180) < .01:
            errors.append(ref)
    if errors:
        raise ValueError("坐标、面别或角度错误 " + ", ".join(errors))
    return rows


def drill_table(text):
    if "METRIC" not in text:
        raise ValueError("钻孔文件单位错误")
    tools = dict(re.findall(r"^(T\d+)C([\d.]+)\s*$",text,re.M))
    table = {}
    tool = None
    for line in text.splitlines():
        if line in tools:
            tool = float(tools[line])
            table.setdefault(tool, [])
        elif line.startswith("X"):
            match = re.match(r"X(-?[\d.]+)Y(-?[\d.]+)",line)
            if not match or tool is None:
                raise ValueError("钻孔坐标无法识别")
            center=tuple(map(float, match.groups()))
            if "G85" in line:
                slot=re.fullmatch(r"X([-\d.]+)Y([-\d.]+)G85X([-\d.]+)Y([-\d.]+)",line)
                if not slot:raise ValueError("Malformed G85")
                x,y,u,v=map(float,slot.groups())
                if math.hypot(x-u,y-v)<.001:raise ValueError("Zero travel in plated slot")
                center=(round((x+u)/2,6),round((y+v)/2,6))
            table[tool].append(center)
    if not table or any(not v for v in table.values()):
        raise ValueError("空钻孔文件")
    return table


def paste_via_review(archive):
    """Conservative overlap screening, including rounded and polygonal aperture bounds."""
    vias = drill_table(archive.read("Drill_PTH_Through_Via.DRL").decode("ascii"))
    text = archive.read("Gerber_TopPasteMaskLayer.GTP").decode("ascii")
    if "%FSLAX45Y45*%" not in text or "%MOMM*%" not in text:
        raise ValueError("钢网坐标格式错误")
    sizes = {k:(float(w)/2,float(h or w)/2)
             for k,w,h in re.findall(r"%ADD(\d+)[ROC],([\d.]+)(?:X([\d.]+))?\*%",text)}
    boxes, poly, tool = [], None, None
    for line in text.splitlines():
        if line == "G36*":
            poly=[]
        elif line == "G37*":
            xs, ys = zip(*poly)
            boxes.append((min(xs),min(ys),max(xs),max(ys)))
            poly=None
        elif line.startswith("G54D"):
            tool=line[4:-1]
        elif m := re.search(r"X(-?\d+)Y(-?\d+).*D0([123])\*",line):
            x,y = int(m[1])/1e5,int(m[2])/1e5
            if poly is not None:
                poly.append((x,y))
            elif m[3]=="3":
                w,h=sizes[tool]
                boxes.append((x-w,y-h,x+w,y+h))
    if not boxes or len(boxes)!=text.count("D03*")+text.count("G36*"):
        raise ValueError("钢网开窗数量不符")
    return [(x,y,d) for d,points in vias.items() for x,y in points
            if any(math.hypot(max(l-x,x-r,0),max(b-y,y-t,0)) <= d/2 for l,b,r,t in boxes)]


def audit_emg(output, board, placement, bom, catalog):
    rows = positions(output, placement)
    for row in rows:
        ref = row["Designator"]
        code,mpn,value,_ = bom[ref]
        if re.fullmatch(r"(?:R|C|LED)\d+",ref):
            if code not in catalog or "0805" not in row["Footprint"] or "0805" not in bom[ref][3]:
                raise ValueError("未选用 0805 "+ref)
        if code in catalog:
            attr = catalog[code][-1]
            if value != attr.get("Value") or mpn != attr["Manufacturer Part"] or row["Device"] != catalog[code][0]:
                raise ValueError("料号、标称值或贴片器件不一致 "+ref)
            if ref.startswith(("R","C")) and ("0805" not in row["Footprint"] or "0805" not in attr["Supplier Footprint"]):
                raise ValueError("封装不匹配 "+ref)
            if ref.startswith("J") and row["Footprint"] != "AUDIO-SMD_PJ-313D-2":
                raise ValueError("耳机座封装不匹配")
    with ZipFile(output/"gerber.zip") as archive:
        if archive.testzip():
            raise ValueError("Gerber CRC 失败")
        for layer in ("TopLayer.GTL","BottomLayer.GBL","InnerLayer1.G1","InnerLayer2.G2",
                      "TopPasteMaskLayer.GTP","TopSolderMaskLayer.GTS","BottomSolderMaskLayer.GBS"):
            if archive.getinfo("Gerber_"+layer).file_size < 700:
                raise ValueError("缺少有效层 "+layer)
        outline = archive.read("Gerber_BoardOutlineLayer.GKO").decode("ascii")
        plated = drill_table(archive.read("Drill_PTH_Through.DRL").decode("ascii"))
        holes = drill_table(archive.read("Drill_NPTH_Through.DRL").decode("ascii"))
        review = paste_via_review(archive)
    if "%MOMM*%" not in outline or "%FSLAX45Y45*%" not in outline:
        raise ValueError("未识别的板框格式")
    vertices = [(int(x)/1e5,int(y)/1e5) for x,y in re.findall(r"^G01X(-?\d+)Y(-?\d+)D0[12]\*",outline,re.M)]
    path = [v*.0254 for v in board["outline_mil"] if v != "L"]
    if len(vertices)!=len(path)//2 or any(math.dist(a,b)>.01 for a,b in zip(vertices,zip(path[::2],path[1::2]))):
        raise ValueError("矩形板框轮廓不匹配")
    expected = {3.2:board["mounting_holes_mm"],1.3:[]}
    for i in range(1,6):
        x,y,_ = placement[f"J{i}"]
        expected[1.3].extend([(x,y-104.538*.0254),(x+.3*.0254,y+132.203*.0254)])
    if len(holes)!=2 or min(plated)<.299:
        raise ValueError("孔径超限")
    for diameter, coords in expected.items():
        actual = next((pts for dia,pts in holes.items() if abs(dia-diameter)<.01),[])
        if len(actual)!=len(coords) or any(min(math.dist(p,q) for q in actual)>.02 for p in coords):
            raise ValueError(f"{diameter} mm 非金属孔位置或数量不符")
    size = [round(max(axis)-min(axis),4) for axis in zip(*vertices)]
    if max(size)>100 or math.dist(size,(board["width_mm"],board["height_mm"]))>.01:
        raise ValueError("导出尺寸超出限制")
    return dict(passed=True, layers=4, outline_mm=vertices, outline_size_mm=size, npth=holes,
                via_paste_review_mm=review, placement_count=len(rows),
                package_0805_count=sum("0805" in r["Footprint"] for r in rows),
                pth_counts={k:len(v) for k,v in plated.items()}, catalog_matches=sum(b[0] in catalog for b in bom.values()))
