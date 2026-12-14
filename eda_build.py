"""Generate the v1 design in a fresh local EasyEDA project from a blank board template."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from eda_export import call, export, parse_protel

HERE = Path(__file__).resolve().parent

# Expected native values and package names for the reviewed V1 part numbers.
PARTS = {
    "C492403": (None, "HDR-TH_4P-P2.54-V-M"),
    "C492404": (None, "HDR-TH_5P-P2.54-V-M"),
    "C19450": (None, "MSOP-8_L3.0-W3.0-P0.65-LS5.0-BL"),
    "C92494": (None, "SOT-23-5_L3.0-W1.7-P0.95-LS2.8-BR"),
    "C455432": (None, "VSSOP-10_L3.0-W3.0-P0.50-LS4.9-BL"),
    **{k:(v+"\u03a9","R0603") for k,v in {
        "C23068":"5.23k", "C25803":"100k", "C25804":"10k", "C325615":"36k",
        "C23266":"93.1k", "C22998":"3.57k", "C23345":"22",
    }.items()},
    **{k:(v,"C0603") for k,v in {
        "C64705":"220nF", "C14663":"100nF", "C380311":"2.2nF", "C15849":"1uF",
    }.items()},
    "C97971": ("22uF", "C1210"),
}

def make_blank(template, destination):
    original = json.loads(template.read_text(encoding="utf-8-sig"))
    p = original["profile"]
    if len(p["boards"]) != 1:
        raise ValueError("Expected one board in the template project")
    board_id, board = next(iter(p["boards"].items()))
    sch_id, schematic = next((k, v) for k, v in p["schematics"].items() if v["board"] == board_id)
    page_id, page = next((k, v) for k, v in p["sheets"].items() if v["schematic_uuid"] == sch_id)
    pcb_id, pcb = next((k, v) for k, v in p["pcbs"].items() if v["board"] == board_id)
    sch = Path("sch") / schematic["name"]
    files = [sch / (page["title"] + ".esch2"), sch / (schematic["name"] + ".ecfg"), Path("pcb") / (pcb["title"] + ".epcb2")]
    source = [(template.parent / f).read_text(encoding="utf-8-sig") for f in files]
    in_page = False
    for line in source[0].splitlines():
        if "||" not in line:
            continue
        a, b = line.split("||", 1)
        kind = json.loads(a)["type"]
        body = b.rstrip("|")
        if kind == "DOCHEAD":
            in_page = json.loads(body)["docType"] == "SCH_PAGE"
        elif in_page and body:
            record = json.loads(body)
            if kind in {"WIRE", "LINE", "NET"} or (kind == "ATTR" and record.get("key") == "Designator"):
                raise ValueError("Template sheet must be electrically blank")
    if sum(1 for line in source[2].splitlines() if "||" in line and line.split("||", 1)[1].rstrip("|")) != 2:
        raise ValueError("Template PCB must be blank")
    remap = dict(zip((board_id, sch_id, page_id, pcb_id), (uuid4().hex[:16] for _ in range(4))))

    def new_ids(data):
        for old, new in remap.items():
            data = data.replace(old, new)
        return data

    destination.mkdir(parents=True, exist_ok=False)
    for f, data in zip(files, source):
        out = destination / f
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(new_ids(data), encoding="utf-8")
    original["name"] = destination.name
    original["content"] = "PrecisionAFE v1, synthetic source only; not fabrication approved."
    p.update(boards={board_id:board}, schematics={sch_id:schematic}, sheets={page_id:page},
             pcbs={pcb_id:pcb}, panels={})
    path = destination / (destination.name + ".eprj3")
    path.write_text(new_ids(json.dumps(original, ensure_ascii=False, indent=2)), encoding="utf-8")
    return path, remap[page_id]

def verify(text, spec):
    parts, nets = parse_protel(text)
    expected = {}
    for ref, code, wiring in spec:
        actual_part = parts.get(ref, {})
        if actual_part.get("Supplier Part") != code or (actual_part.get("Value"), actual_part.get("FOOTPRINT")) != PARTS[code]:
            raise ValueError(f"Wrong component, value or footprint: {ref}, got {actual_part}")
        for n, name in enumerate(wiring, 1):
            expected.setdefault(name, set()).add((ref, str(n)))
    if set(parts) != {ref for ref, _, _ in spec}:
        raise ValueError(f"Unexpected component set: {sorted(parts)}")
    want, actual = set(map(frozenset, expected.values())), set(map(frozenset, nets.values()))
    if want != actual:
        raise ValueError(f"Native netlist mismatch; missing={want-actual!r}; unexpected={actual-want!r}")
    return len(parts), len(nets)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("blank_template", type=Path)
    parser.add_argument("output_folder", type=Path)
    opt = parser.parse_args()
    path, page = make_blank(opt.blank_template, opt.output_folder.resolve())
    print(f"Blank project: {path}, sheet {page}", flush=True)
    spec = json.loads((HERE / "v1_circuit.json").read_text(encoding="utf-8"))
    s = call("open", "--path", path, "--headless", "true")["sessionId"]
    try:
        parts = call("invoke", "--session", s, "--code-file", HERE / "eda-build.js",
                     "--args", json.dumps({"name":path.stem, "page":page, "parts":spec}, separators=(",",":")), "--timeout", "110000")
        print(f"Generated and saved {len(parts)} parts", flush=True)
    finally:
        call("session", "close", "--session", s, "--destroy")
    net = export(path, page)
    (path.parent / "v1_native.net").write_text(net, encoding="utf-8", newline="")
    print("Reopened native netlist parts/nets:", verify(net, spec), flush=True)
