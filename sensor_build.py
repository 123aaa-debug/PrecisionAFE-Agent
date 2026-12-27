"""Build one instrument in a fresh output folder, with evidence from each stage."""

import csv
from hashlib import sha256
import json
import math
import re
from pathlib import Path

from afe import cli, generate
from firmware.build import compile_firmware
from firmware.verify import verify
from layout import validate_layout
from process_audit import audit
from sensor_report import render
from verification import positions, reopen


def _save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _gate(status, name, passed, evidence, domain="process"):
    status["gates"].append(dict(name=name+" =", domain=domain, value=int(passed), limit=1,
                                unit="项", margin=int(passed)-1, source=evidence))


def _merge(status, report):
    status["notes"].extend(report.get("notes", []))
    status["sources"].update(report.get("sources", {}))
    status["gates"].extend(report["gates"])


def _validate(path):
    return cli("format", "validate", "--file", str(path.resolve()))


def _patch_metadata(data, check):
    """Only insert missing preference keys at exact record IDs reported by strict CLI."""
    defaults = {("PREFERENCE","preferenceConfig"):"", ("PRIMITIVE","display"):True}
    rows = data.splitlines(keepends=True)
    edits = []
    for problem in check["problems"]:
        if problem["severity"] != "error":
            continue
        key = problem.get("type"), problem.get("field")
        if problem["code"] != "SCHEMA_REQUIRED" or problem.get("docType") != "PCB" or key not in defaults:
            raise ValueError("PCB 严格校验包含未支持的错误，保留原文件")
        line = problem["fileLine"]
        if type(line) is not int or not 1 <= line <= len(rows):
            raise ValueError("格式校验行号无效")
        row = rows[line-1]
        header, payload = row.rstrip(b"\r\n").split(b"||", 1)
        head = json.loads(header)
        if not payload.endswith(b"}|") or head["id"] != problem["id"] or head["type"] != key[0]:
            raise ValueError("PCB 记录与 CLI 诊断不匹配")
        attributes = json.loads(payload[:-1])
        if not isinstance(attributes,dict) or key[1] in attributes:
            raise ValueError("拒绝覆盖原有 PCB 属性")
        entry = json.dumps({key[1]:defaults[key]},separators=(",",":")).encode()[1:-1]
        end = len(header) + len(payload)
        rows[line-1] = row[:end] + (b"," if attributes else b"") + entry + row[end:]
        edits.append(dict(fileLine=line, type=key[0], id=head["id"], field=key[1], value=defaults[key]))
    if not edits:
        raise ValueError("严格校验未通过且无可补齐的显示设置")
    return b"".join(rows), edits


def _prepare_pcb(output, path):
    before = _validate(path)
    log = dict(before=before, changes=[])
    file = output/"pcb-format-check.json"
    _save(file, log)
    if before["ok"]:
        return 0
    if (path.resolve(strict=True).parent != output.resolve()/"eda"/"pcb"
            or path.suffix != ".epcb2" or path.is_symlink()
            or Path(before["input"]["path"]).resolve() != path.resolve()):
        raise ValueError("禁止修改本次工程以外的文件")
    raw = path.read_bytes()
    patched, edits = _patch_metadata(raw, before)
    log.update(changes=edits, original_sha256=sha256(raw).hexdigest(), patched_sha256=sha256(patched).hexdigest())
    temp = path.with_suffix(".epcb2.new")
    with temp.open("xb") as handle:
        handle.write(patched)
    if path.read_bytes() != raw:
        raise ValueError("PCB 在校验期间已发生更改")
    temp.replace(path)
    log["after"] = _validate(path)
    _save(file, log)
    if not log["after"]["ok"]:
        raise ValueError("补齐显示设置后 PCB 严格校验仍未通过")
    return len(edits)


def _verify_passives(schematic, expected):
    """Compare solver values with real library attributes independently of the LCSC mapping."""
    scales = {"":1, "k":1e3, "M":1e6, "n":1e-9, "u":1e-6, "µ":1e-6, "p":1e-12}
    checked = set()
    for component in schematic["netlist"]["components"].values():
        props = component["props"]
        ref = props["Designator"]
        if not re.fullmatch(r"[RC]\d+",ref):
            continue
        match = re.fullmatch(r"(\d+(?:\.\d+)?)([kMnµup]?)(Ω|F)",props.get("Value",""))
        if (not match or ref not in expected or ref in checked
                or match[3]!=("Ω" if ref[0]=="R" else "F")
                or not math.isclose(float(match[1])*scales[match[2]],expected[ref],rel_tol=1e-9)):
            raise ValueError("计算值与原生元件不符 "+ref)
        checked.add(ref)
    if checked!=expected.keys():
        raise ValueError("阻容计算值清单不完整")
    return len(checked)


def _bom(output, schematic, part_ids, placement):
    rows = positions(output, placement)
    parts = {}
    for component in schematic["netlist"]["components"].values():
        attrs = component["props"]
        ref = attrs["Designator"]
        if ref in parts or part_ids.get(ref) != attrs["Supplier Part"]:
            raise ValueError("原理图位号重复或料号不匹配 " + ref)
        from envelopes import CATALOG
        code = part_ids[ref]
        if code in CATALOG and not attrs["FootprintName"].startswith(CATALOG[code][0]):
            raise ValueError("封装与布局约束不匹配 "+ref)
        parts[ref] = attrs
    if parts.keys() != part_ids.keys() or set(placement) != parts.keys():
        raise ValueError("原理图器件与计划或 PCB 位号不一致")
    for row in rows:
        ref = row["Designator"]
        props = parts[ref]
        for key, column in (("DeviceName","Device"), ("FootprintName","Footprint"), ("Value","Value")):
            expected = props.get(key, "")
            if row[column] != expected or (not expected and (key != "Value" or ref.startswith(("R","C")))):
                raise ValueError(f"{ref} 原理图与坐标文件不符 {key} {expected!r} / {row[column]!r}")
        if not props.get("Manufacturer Part"):
            raise ValueError("缺少原厂料号 " + ref)
    columns = ("Designator","Supplier Part","Manufacturer Part","Value","DeviceName","FootprintName",
               "Manufacturer","LCSC Part Name")
    with (output/"bom.csv").open("w",encoding="utf-8-sig",newline="") as file:
        writer = csv.DictWriter(file,fieldnames=columns,extrasaction="ignore")
        writer.writeheader()
        writer.writerows(parts[ref] for ref in sorted(parts))
    return len(parts)


def _firmware(plan, output, status):
    profile = compile_firmware(plan, output)
    folder = output/"firmware"
    if (not profile["passed"] or not profile["pins_checked"] or profile["input"] != plan["input"] or
            any(profile[k] != plan["controller"][k] for k in ("address","baud","framing")) or
            profile["sha256"] != sha256((folder/"sensor.bin").read_bytes()).hexdigest()):
        raise ValueError("固件配置或镜像与采集仪表不一致")
    _gate(status, "引脚映射、固件编译与 BIN / HEX 一致性", True, "firmware/build.json", "固件")
    status["notes"].append(f"{profile['toolchain']} 编译，镜像 {profile['flash_bytes']} 字节。"
                           f"串口 {profile['framing']}，调度周期 {profile['period_us']} µs。"
                           "实际时钟、外设、总线与采样时序未实测。")
    try:
        result = verify(folder)
    except ModuleNotFoundError as exc:
        if exc.name != "unicorn":
            raise
        result = dict(passed=None, hardware_verified=False, reason="未安装 Unicorn，未执行指令级仿真")
        status["notes"].append(result["reason"])
    _save(folder/"verify.json",result)
    status["firmware_simulated"] = result["passed"]
    if result["passed"] is not None:
        if not result["passed"] or result["sha256"] != profile["sha256"]:
            raise ValueError("固件指令仿真或摘要核对失败")
        _gate(status, "采样换算与 Modbus 报文指令仿真", True, "firmware/verify.json", "固件")
        status["notes"].append(f"Unicorn 对编译镜像执行 {result['conversions']} 个换算点和 "
                               f"{result['protocol_vectors']} 组协议测试，另测 {result['mocked_bus_vectors']} 组模拟总线事务。未仿真真实时序和板级外设。")


def _engineering(plan, output, status, audit_manufacturing):
    from compact import audit_layout

    generate(plan, output)
    board = plan["board"]
    placement = board["placement_mm"]
    part_ids = {ref:lcsc for ref,lcsc,*_ in plan["parts"]}
    sch, pcb = (_read(output/f"{kind}-check.json") for kind in ("eda","pcb"))
    project, = (output/"eda").glob("*.eprj3")
    schematic, = (output/"eda"/"sch").glob("*/*.esch2")
    board_path, = (output/"eda"/"pcb").glob("*.epcb2")
    if (project.stem != sch["project"] or not sch["netlistVerified"] or sch["unexpectedChecks"]
            or sch["actual"] != sch["expected"]):
        raise ValueError("工程、网表或原理图检查不符")
    if not pcb["passed"] or not pcb["netlistVerified"] or pcb["drc"] or pcb["unrouted"] != 0:
        raise ValueError(pcb.get("error") or f"PCB 初检未通过，请查 pcb-check.json {pcb.get('layoutIssues', [])}")
    if not all(pcb["exported"][name] for name in ("gerber.zip","pick-and-place.csv")):
        raise ValueError("制造文件未完整导出")
    edits = _prepare_pcb(output, board_path)
    if edits:
        status["notes"].append(f"初次严格格式检查报告 {edits} 条缺失的偏好或显示属性。仅在工程移出后按诊断"
                               "补入默认值，记录见 pcb-format-check.json。")
    result = reopen(project, sch["actual"], placement, parts=part_ids, floating=plan["floating"],
                    preview=(output/"pcb-reopen.png").resolve().as_posix())
    _save(output/"reopen-check.json",result)
    fmt = {p.name:_validate(p) for p in (schematic,board_path)}
    _save(output/"format-check.json",fmt)
    if not all(check["ok"] for check in fmt.values()):
        raise ValueError("工程重开后严格格式检查未通过")
    if not result["passed"] or not result["schematic"]["passed"]:
        raise ValueError("工程重开后读回检查失败，请查 reopen-check.json")
    for name in ("schematic.png","pcb.png","pcb-reopen.png"):
        if not (output/name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"编辑器预览无效 {name}")
    _gate(status,"移出后重开原理图、网表和 PCB",True,"reopen-check.json")
    _gate(status,"重开后严格格式检查",True,"format-check.json")
    status["notes"].append(f"复开核对 {len(sch['actual'])} 个网络。允许未接脚为 "
                           f"{'、'.join(plan['floating']) or '无'}。复开截图见 pcb-reopen.png。")
    try:
        manufacturing = audit_manufacturing(output, board)
        manufacturing["bom_matches"] = _bom(output,sch,part_ids,placement)
        if "values_si" in plan:
            manufacturing["value_matches"] = _verify_passives(sch,plan["values_si"])
    except Exception as exc:
        _save(output/"manufacturing-check.json",dict(passed=False,error=str(exc)))
        raise
    _save(output/"manufacturing-check.json",manufacturing)
    if not manufacturing["passed"]:
        raise ValueError("制造文件核对失败")
    _gate(status,"板框、钻孔、贴装坐标与逐项 BOM 核对",True,"manufacturing-check.json")
    for name, check, args in (("layout",audit_layout,(plan,pcb)), ("process",audit,(output,plan))):
        try:
            result = check(*args)
        except Exception as exc:
            _save(output/f"{name}-check.json", dict(passed=False, error=str(exc)))
            raise
        _save(output/f"{name}-check.json",result)
        _merge(status,result)
        if not result["gates"] or (not result["passed"] and not any(g["margin"] < 0 for g in result["gates"])):
            raise ValueError(result.get("error") or f"{name} 验收未通过")


def build(plan, output: Path, without_eda, audit_manufacturing, *, firmware=True, renderer=None):
    """Called by agent.deliver only after creating a new output directory."""
    if any((output/key).exists() for key in ("eda","eda-diagnostics","firmware","release.json","bench.csv")):
        raise ValueError("拒绝在已有工程或交付目录中生成")
    validate_layout(plan)
    status = dict(verified=False, production_released=False, measurements=None, without_eda=without_eda,
                  firmware_simulated=None, notes=[], gates=[], sources={})
    _merge(status,plan)
    with (output/"bench.csv").open("x",encoding="utf-8-sig",newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["项目","方法","验收标准","日期","人员","样板编号","环境","仪器与校准","原始记录",
                         "实测值","不确定度","结论","备注"])
        writer.writerows([*test,*([""]*10)] for test in plan["bench"])
    errors = []
    if not without_eda:
        tasks = [("工程",_engineering,(audit_manufacturing,))]
        if firmware:
            tasks.insert(0, ("固件",_firmware,()))
        for name, task, args in tasks:
            try:
                task(plan,output,status,*args)
            except Exception as exc:
                errors.append(f"{name}失败。{type(exc).__name__} {str(exc)[:2000]}")
                _gate(status,name+"交付",False,"release.json",name)
    failed = [g["name"] for g in status["gates"] if not math.isfinite(g["margin"]) or g["margin"] < 0]
    if failed:
        errors.append("未通过的检查项包括 " + "、".join(failed))
    if errors:
        status["error"] = "。".join(errors)
    status["verified"] = not errors and not without_eda
    _save(output/"release.json",status)
    manifest = output/"sha256.json"
    _save(manifest,{})
    (output/"report.html").write_text((renderer or render)(plan,output,status),encoding="utf-8")
    _save(manifest,{path.relative_to(output).as_posix():sha256(path.read_bytes()).hexdigest()
                    for path in sorted(output.rglob("*")) if path.is_file() and path != manifest})
    return not errors

