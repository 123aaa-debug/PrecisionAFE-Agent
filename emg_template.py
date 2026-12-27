"""Instantiate a verified, local, four-layer controller template before opening LCEDA."""
import hashlib
import json
from pathlib import Path
import shutil

BASE = Path.home() / "Documents/LCEDA-Pro/projects/肌电主控"
FILES = {
    "pcb/PCB4.epcb2": "b8848aebe7743ec1f5473fbf8800cc221ddaf50e2853ef8d5e9ab11cdfc6d2b8",
    **{f"sch/Schematic1/P{i}.esch2": sha for i, sha in enumerate((
        "7f862e51d1be3e9848a3033ddee68d4acd2695adf19d77883e3c0091166246b7",
        "34b249e0a8467f7715428fa35fc2aec50bea22b5ee60af678237071bacd6c5d6",
        "550aaad285dec994e4a0a5e56cdcea2c995005e0f702910f0246f01b5de047a3",
        "c2664290129e499b6b6d6f0f657cd33f5e8190813462aa557172cbe5250ef74c"), 1)}
}
CATALOG = json.loads(Path(__file__).with_name("emg_catalog.json").read_text("utf8"))
LEGACY = {f"R{i}": "C"+n for i, n in enumerate(
    "17661 17673 17673 175713 27834 27834 17561 17414 17414 17414 17561 17514 17414 881172 17513".split(), 1)}
for number, refs in {
    "1713": [1, 2, 3, 4, 37], "1712": [5, 6, 9, 11, 13, 14, 28], "45783": [12],
    "3851737": [16], "18339727": [25], "597270": [26, 27], "2182149": [31, 32],
    "56136804": [7, 8, 10, 15, *range(17, 25), 29, 30, *range(33, 37), 38]
}.items():
    LEGACY.update({f"C{i}": "C"+number for i in refs})


LEGACY["U2"] = "C2453774"

def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def records(data):
    for line in data.splitlines():
        a, b = line.split("||", 1)
        yield json.loads(a), json.loads(b.rstrip("|") or "null")


def render(a, b):
    return compact(a) + "||" + (compact(b) if b is not None else "") + "|"


def prepare_document(data, name, board):
    # All library definitions precede the drawing. Preserve local pin geometry,
    # including the legacy 0805 land patterns, when rebinding procurement data.
    prefix, drawing = data.rsplit('{"type":"DOCHEAD"', 1)
    rows = list(records('{"type":"DOCHEAD"' + drawing))
    if name == "PCB4.epcb2":
        return blank_board(rows, board)
    refs = {b["parentId"]: b["value"] for a, b in rows
            if a["type"] == "ATTR" and b and b.get("key") == "Designator"}
    codes = {k: LEGACY[r] for k, r in refs.items() if r in LEGACY}
    libs = {}
    for a, b in records(prefix):
        if a["type"] == "DOCHEAD":
            head = a, b
        elif a["type"] == "META" and head[1]["uuid"] in ("7482bfe23012d7cf", "adb91f93a5497505", "326f24204b9d876e"):
            libs[b["attributes"]["Designator"][0]] = (head, (a, b))
    extra, bindings = [], {}
    leds = {k for k, ref in refs.items() if ref.startswith("LED")}
    if leds:
        extra.append(Path(__file__).with_name("emg_kt0805.lib").read_text("utf8").rstrip())
    for code in sorted(set(codes.values())):
        title, uuid, library, props = CATALOG[code]
        key = next(r[0] for r in refs.values() if LEGACY.get(r) == code)
        (ha, hb), (ma, mb) = libs[key]
        uid = hashlib.sha256(("emg0805"+code).encode()).hexdigest()[:16]
        attrs = dict(props, Designator=key+"?")
        for field in ("Symbol", "Footprint", "SymbolName", "FootprintName"):
            attrs[field] = mb["attributes"][field]
        if key in ("R", "C"):
            attrs["Footprint"] = "dff11645f4ec9764" if key == "C" else "84906133b06b5696"
            attrs["FootprintName"] = compact(dict(name=key+"0805",uuid=attrs["Footprint"],source=""))
        if attrs.get("3D Model"):
            attrs["3D Model"] += "|" + library
        attrs["Name"] = "={Value}"
        bindings[code] = uid, title, attrs
        extra += [render(ha, dict(hb, uuid=uid, user={"uuid": uid})),
                  render(ma, dict(mb, title=title, images=[], source=uuid+"|"+library, attributes=attrs))]
    removed = set()
    if name == "P2.esch2":
        for a, b in rows:
            if not b:
                continue
            if a["type"] == "COMPONENT" and 680 < b["x"] < 900:
                removed.add(a["id"])
            if a["type"] == "LINE" and 680 < b["startX"] < 900 and b.get("lineGroup"):
                removed.add(b["lineGroup"])
            if a["type"] == "RECT" and b["dotX1"] >= 680:
                removed.add(a["id"])
    if name == "P3.esch2":
        removed.add("7ea79fc98cb88a97")  # orphan PB11 wire
    result = []
    for a, raw in rows:
        t, i, b = a["type"], a.get("id"), raw or {}
        if i in removed or b.get("lineGroup") in removed or b.get("parentId") in removed:
            continue
        code = codes.get(b.get("parentId") if t == "ATTR" else i)
        if i in leds and t == "COMPONENT":
            b["attrs"]["DeviceName"] = compact(dict(name="KT-0805G",uuid="1b95847fdc233e34",source=""))
            b["partId"] = "0805G (Green).1"
        if t == "ATTR" and b.get("parentId") in leds:
            b["value"] = {"Device":"1b95847fdc233e34","Symbol":"0be1d7f9eacca046",
                          "Footprint":"5630b885cf87ea4e"}.get(b["key"], b["value"])
        if code:
            uid, title, attrs = bindings[code]
            if t == "COMPONENT":
                b["attrs"]["DeviceName"] = compact(dict(uuid=uid, name=title, source=""))
                for field in b["attrs"].keys() & attrs.keys() - {"Designator", "Footprint", "Symbol"}:
                    b["attrs"][field] = attrs[field]
                b["attrs"]["Footprints"] = "[]"
            if t == "ATTR":
                k = b["key"]
                if k == "Device":
                    b["value"] = uid
                elif k == "Footprint":
                    b["value"] = attrs["Footprint"]
                elif k in attrs and k not in ("Designator", "Footprint", "Symbol", "3D Model Transform"):
                    b["value"] = attrs[k]
        # Old decorative graphics predate the required booleans in 4.1.
        if raw and t in ("POLY","RECT"):
            raw.setdefault("locked",False)
            if t=="POLY":
                raw.setdefault("closed",False)
        if raw and t=="TEXT":
            raw.setdefault("strikeout",False)
        result.append(render(a, raw))
    return prefix + "\n".join(extra + result) + "\n"


def instantiate(source, target, board):
    project = json.loads((source / "肌电主控.eprj3").read_text("utf8"))
    project["name"] = "EMG5-Direct"
    profile = project["profile"]
    for group, field, allowed in [
        ("boards", "title", {"Board1"}), ("schematics", "name", {"Schematic1"}),
        ("pcbs", "title", {"PCB4"}), ("sheets", "schematic_uuid", {"3003a444c5f77dc5"})
    ]:
        profile[group] = {k: v for k, v in profile[group].items() if v[field] in allowed}
    project["default_sheet"] = project["config"]["defaultSheet"] = "b444db4cb346647b"
    target.mkdir()
    for filename, digest in FILES.items():
        raw = (source / filename).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"主控模板发生变更，请复核引脚和布局后再生成 {filename}")
        path = target / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(prepare_document(raw.decode("utf8"), path.name, board), "utf8", newline="\n")
    for filename in ("sch/Schematic1/Schematic1.ecfg", "panel/Panel1.epan2", "eprj3-intro.md"):
        (target / filename).parent.mkdir(exist_ok=True)
        shutil.copyfile(source / filename, target / filename)
    path = target / "EMG5-Direct.eprj3"
    path.write_text(json.dumps(project, ensure_ascii=False, indent=2), "utf8")
    return path


def blank_board(rows, board):
    """Only document setup, stack and constraints. No device, copper or net carried over."""
    setup = {"DOCHEAD","META","CANVAS","LAYER","LAYER_PHYS","ACTIVE_LAYER","PRIMITIVE",
             "RULE_SELECTOR","RULE","SILK_OPTS","RULE_TEMPLATE","D3_ATTRIBUTE","PREFERENCE","PANELIZE"}
    result = []
    for a,b in rows:
        if a["type"] not in setup or not b:
            continue
        if a["type"]=="PRIMITIVE":
            b.setdefault("display",True)
        result.append(render(a,b))
    def add(t, ident, **kwargs):
        result.append(render(dict(type=t, ticket=160000+len(result), id=ident),kwargs))
    contour=board["outline_mil"]
    base=dict(partitionId="",groupId=0,locked=False,zIndex=-1)
    add("POLY","f805000000000011",**base,netName="",layerId=11,width=10,path=contour,polyType="NORMAL")
    left,top,_,right,_,_,bottom,*_=contour
    for layer,net in [(15,"GND"),(16,"3.3V")]:
        path=[left+10.1,-10.1,"L",right-10.1,-10.1,right-10.1,bottom+10.1,
              left+10.1,bottom+10.1,left+10.1,-10.1]
        fill=dict(**base,netName=net,layerId=layer,width=0,path=[path],isBridgingCopper=False,
                  networkList=[],refs=None,specialColor=None,id="f8050000000000"+str(layer))
        add("LAYER_FILL",compact(["LAYER_FILL",layer]),fill=[fill])
    for layer in (1,2):
        add("POUR","f80500000000000"+str(layer),**base,netName="GND",layerId=layer,width=.2,
            name="GND"+str(layer),order=0,path=[["R",left-30,30,right-left+60,60-bottom,0,0]],
            pourType=dict(pourType="SOLID",fineness=8),keepIsland=False)
    return "\n".join(result)+"\n"

# Offline seed contains the approved sheets, a project descriptor and bare stack rules only.
SEED_DIGEST = "b843ff5054521ee451d4111d350ae013e6fdd66442ff1074b392d311ac9bd77a"

def from_seed(target,board):
    from zipfile import ZipFile
    path=Path(__file__).with_name("emg_seed.zip")
    if hashlib.sha256(path.read_bytes()).hexdigest()!=SEED_DIGEST:
        raise ValueError("本地模板校验失败")
    project=target/"EMG5-Direct.eprj3"
    target.mkdir()
    with ZipFile(path) as z:
        for name in z.namelist():
            if name=="stack.ndjson":
                rows=list(records(z.read(name).decode("utf8")))
                pcb=target/"pcb/PCB4.epcb2"
                pcb.parent.mkdir()
                pcb.write_text(blank_board(rows,board),"utf8",newline="\n")
            else:
                dest=project if name=="project.json" else target/name
                dest.parent.mkdir(exist_ok=True,parents=True)
                dest.write_bytes(z.read(name))
    return project
