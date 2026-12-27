"""LCEDA build, readback, and evidence bundle for the EMG controller."""
import csv
import hashlib
import json
import os
from pathlib import Path
from time import sleep
from zipfile import ZipFile

from afe import cli
from emg_template import LEGACY, CATALOG, instantiate, FILES, from_seed, SEED_DIGEST
from layout import validate_layout
from verification import invoke, reopen, audit_emg

APPROVED_NETS = json.loads(Path(__file__).with_name("emg_nets.json").read_text("utf8"))
OPEN_PINS = {"U3":{3}, "USB2":{7}, "U7":{62,37,29,27,18,17,*range(1,7)},
             "U9":{2,3,4,7,8,9,10,11,14,15,16,17,28,29,30,39,40,41,44,45,50,51,52,53,54,55,56,57,58,59,61,62}}


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+"\n", "utf8")


def verify_schematic(sch):
    if not sch["netlistVerified"]:
        raise ValueError(f"原理图连接检查失败 {sch['errors']}")
    review = []
    for group in sch["checks"]:
        for p in group["primitives"]:
            if group["rule"] == "CHECKFLOATPIN" and int(p["name"]) in OPEN_PINS.get(p["designator"],set()):
                continue
            if group["rule"] == "ATTRMATCHCODE" and p["name"].split("(")[0] in {f"J{i}" for i in range(1,6)}:
                review.append(p["name"])
            else:
                raise ValueError(f"原理图检查新增项 {group['rule']} {p['name']}")
    if {k:sorted(v) for k,v in sch["actual"].items()} != {k:sorted(v) for k,v in APPROVED_NETS.items()}:
        raise ValueError("控制器网表与已核对的 71 个网络不一致")
    # Check polarity by terminal, independent of local automatic net labels.
    nets={terminal:net for net,terminals in sch["actual"].items() for terminal in terminals}
    for idx,anode,cathode in [(1,"U4.4","R2.2"),(2,"U4.4","R3.1"),(3,"R15.1","U7.20")]:
        ref=f"LED{idx}"
        if (sch["bom"][ref][0]!="C2297" or nets[ref+".1"]!=nets[anode]
                or nets[ref+".2"]!=nets[cathode]):
            raise ValueError("LED 极性或料号不符 "+ref)
    return review


def route_board(session,plan,output,sch):
    from emg_router import generate
    import tempfile
    verify_schematic(sch)
    routes=generate(plan["board"],APPROVED_NETS)
    save(output/"routes.json",routes)
    script=Path(__file__).with_name("emg_pcb.js").read_text("utf8")
    # Avoid Windows argv length limits. Use a unique, private CLI program per build.
    with tempfile.TemporaryDirectory() as work:
        code=Path(work)/"place_and_route.js"
        code.write_text("const routing="+json.dumps(routes,separators=(",",":"))+";\n"+script,"utf8")
        return cli("invoke","--session",session,"--code-file",str(code),"--args",
                   json.dumps(dict(plan=plan,out=output.resolve().as_posix(),expected=sch["actual"]),separators=(",",":")),
                   "--timeout","240000",timeout=260)


def native(plan, output):
    source = os.environ.get("EMG_TEMPLATE")
    validate_layout(plan)
    if cli("mode","query")["mode"] != "HALF_OFFLINE":
        raise RuntimeError("请使用 LCEDA 半离线模式")
    project = (instantiate(Path(source), output/"eda", plan["board"]) if source else
               from_seed(output/"eda",plan["board"]))
    save(output/"template-check.json", FILES if source else {"emg_seed.zip":SEED_DIGEST})
    session = cli("open","--path",str(project.resolve()),"--headless","true")["sessionId"]
    try:
        sleep(4)
        sch = invoke(session,"emg_schematic.js",plan=plan,out=output.resolve().as_posix(),legacy=LEGACY)
        save(output/"eda-check.json",sch)
        verify_schematic(sch)
        with ZipFile(output/"schematic.zip") as archive:
            for page in range(1,5):
                name = next(k for k in archive.namelist() if f"-P{page}_" in k)
                (output/f"P{page}.png").write_bytes(archive.read(name))
        with (output/"bom.csv").open("w",encoding="utf-8-sig",newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Designator","LCSC","MPN","Value","Supplier footprint"])
            writer.writerows([ref,*attrs] for ref,attrs in sch["bom"].items())
        pcb = route_board(session,plan,output,sch)
        save(output/"pcb-check.json",pcb)
    finally:
        cli("session","close","--session",session,"--destroy")
    return finalize(project,sch,pcb,plan,output)


def finalize(project,sch,pcb,plan,output):
    review=verify_schematic(sch)
    if not pcb.get("passed"):
        raise RuntimeError("PCB 验证失败，检查 pcb-check.json")
    persisted = reopen(project,sch["actual"],pcb["placement"])
    save(output/"reopen-check.json",persisted)
    if not persisted["passed"]:
        raise RuntimeError("复开工程后验证失败")
    audit = audit_emg(output,plan["board"],pcb["placement"],sch["bom"],CATALOG)
    save(output/"manufacturing-check.json",audit)
    fmt = {}
    for file in sorted(project.parent.rglob("*.e*2")):
        if file.suffix not in (".esch2",".epcb2"):
            continue
        fmt[file.name] = cli("format","validate","--file",str(file.resolve()))
    save(output/"format-check.json",fmt)
    return dict(verified=True, production_released=False, jack_warnings=review,
                strict_format_issues=[name for name,result in fmt.items() if not result["ok"]],
                via_paste_review_mm=audit["via_paste_review_mm"], measurements=None)


def build(plan, output, without_eda):
    status = dict(verified=False, production_released=False, measurements=None)
    if not without_eda:
        status = native(plan,output)
    return finish(output,plan,status,without_eda)


def finish(output,plan,status,without_eda=False):
    from emg_review import simulate,bench_sheet,inspect_copper
    save(output/"simulation.json",simulate(plan))
    bench_sheet(output,plan)
    if status["verified"]:
        read=lambda name: json.loads((output/name).read_text("utf8"))
        pcb=read("pcb-check.json")
        verify_schematic(read("eda-check.json"))
        if not all(doc["passed"] for doc in (pcb,read("reopen-check.json"),read("manufacturing-check.json"))):
            raise ValueError("复开或出图检查失败")
        if not pcb["startedBlank"] or status["via_paste_review_mm"] or status["strict_format_issues"]:
            raise ValueError("空白板、盘中孔或文件格式检查未通过")
        copper=inspect_copper(output/"eda/pcb/PCB4.epcb2",plan,pcb)
        save(output/"copper-check.json",copper)
        status.update(copper_verified=True, simulated=True, review_only=True,
                      schematic_open_pin_count=sum(len(g["primitives"]) for g in read("eda-check.json")["checks"] if g["rule"]=="CHECKFLOATPIN"))
        from emg_map import write_map
        write_map(output,plan,pcb,read("eda-check.json")["bom"])
    save(output/"release.json", status)
    write_report(output,plan,status)
    save(output/"sha256.json",{p.relative_to(output).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sorted(output.rglob("*")) if p.is_file() and p.name!="sha256.json"})
    return without_eda or status["verified"]


def write_report(output,plan,status):
    from emg_report import render
    (output/"report.html").write_text(render(output,plan,status),"utf8")
