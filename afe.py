"""Design a bench ADC input and optionally generate its LCEDA Pro schematic."""

import argparse
import os
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import uuid4


SAMPLE_RATES = (8, 16, 32, 64, 128, 250, 475, 860)
ADC_RANGES = (6.144, 4.096, 2.048, 1.024, 0.512, 0.256)
RESISTORS = ((100, "C22775"), (1000, "C21190"))
CAPACITORS = ((10e-9, "C57112"), (100e-9, "C14663"),
              (1e-6, "C15849"), (10e-6, "C15850"))
SUPPLY_V = 3.3


def design(spec):
    if not isinstance(spec, dict):
        raise ValueError("规格必须是 JSON 对象")
    mode = spec.get("input")
    if mode not in ("single-ended", "differential"):
        raise ValueError("input 必须是 single-ended 或 differential")
    name = spec.get("name", "afe")
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,39}", name):
        raise ValueError("name 须为 1–40 个英文字母、数字或中划线，且以字母或数字开头")

    def number(key, lower, upper):
        value = spec.get(key)
        if type(value) not in (int, float) or not lower <= value <= upper:
            raise ValueError(f"{key} 必须在 [{lower}, {upper}] 内")
        return value

    v_min = number("min_v", -SUPPLY_V, SUPPLY_V)
    v_max = number("max_v", -SUPPLY_V, SUPPLY_V)
    band = number("bandwidth_hz", 0.01, SAMPLE_RATES[-1] / 4)
    source = number("source_ohm_per_leg", 0, 100)
    max_loss = number("max_passband_loss_db", 0.01, 3)
    if v_min >= v_max:
        raise ValueError("min_v 必须小于 max_v")

    peak = max(abs(v_min), abs(v_max))
    if mode == "differential":
        cm_min = number("common_mode_min_v", 0, SUPPLY_V)
        cm_max = number("common_mode_max_v", cm_min, SUPPLY_V)
        pin_min, pin_max = cm_min - peak / 2, cm_max + peak / 2
        legs = 2
    else:
        pin_min, pin_max = v_min, v_max
        legs = 1
    if pin_min < 0 or pin_max > SUPPLY_V:
        raise ValueError("ADC 输入引脚的最坏情况电压超出 0–3.3 V")

    # Keep 10% of the selected differential range available for unexpected excursions.
    gain_code = next(i for i in reversed(range(len(ADC_RANGES)))
                     if peak <= 0.9 * ADC_RANGES[i])
    fs = ADC_RANGES[gain_code]

    def loss(hz, pole):
        return 10 * math.log10(1 + (hz / pole) ** 2)

    candidates = []
    for r, r_id in RESISTORS:
        for c, c_id in CAPACITORS:
            pole = 1 / (2 * math.pi * legs * (r + source) * c)
            if loss(band, pole) <= max_loss:
                candidates.append((pole, r, c, r_id, c_id))
    if not candidates:
        raise ValueError("现有阻容库无法达到通带指标")
    pole, r, c, r_id, c_id = min(candidates)
    rate_code = next(i for i, rate in enumerate(SAMPLE_RATES) if rate >= 4 * band)
    rate = SAMPLE_RATES[rate_code]
    # Differential AIN0/AIN1 or single-ended AIN0/GND. Continuous mode, comparator disabled.
    mux = 0 if legs == 2 else 4
    config = (mux << 12) | (gain_code << 9) | (rate_code << 5) | 3
    return {
        "name": name, "input": mode, "supply_v": SUPPLY_V, "spec": spec,
        "filter": {"r_ohm": r, "c_f": c, "r_lcsc": r_id, "c_lcsc": c_id,
                   "pole_hz_nominal": pole, "passband_loss_db_nominal": loss(band, pole),
                   "loss_at_output_nyquist_db_nominal": loss(rate / 2, pole)},
        "adc": {"part": "ADS1115IDGSR", "rate_sps": rate, "full_scale_v": fs,
                "nominal_lsb_v": fs / 32768, "input_pin_extrema_v": [pin_min, pin_max],
                "i2c_address": "0x48", "config_register": "0x01",
                "config_word": f"0x{config:04X}"},
        "scope": "Bench only. Nominal RC model; ADC response, component tolerance, "
                 "loading, noise and absolute accuracy require separate verification.",
    }


def cli(*args, timeout=120):
    run = subprocess.run(["lceda-pro", *args], capture_output=True, timeout=timeout)
    raw = run.stdout.decode("utf-8-sig", errors="replace").strip()
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise RuntimeError(run.stderr.decode("utf-8", errors="replace").strip() or raw
                           or "嘉立创 CLI 未返回 JSON") from exc
    if run.returncode or not data.get("ok"):
        raise RuntimeError(str(data.get("error", data)))
    return data["value"]


def generate(plan, output):
    from layout import validate_layout

    validate_layout(plan)
    doctor = cli("doctor")
    if doctor.get("connected") and not doctor.get("versionMatch"):
        raise RuntimeError("请启动匹配版本的嘉立创 EDA 专业版桌面客户端")
    project = f"AFE-{plan['name']}-{uuid4().hex[:12]}"
    # Keep verbose model diagnostics and reports off the Windows command line.
    parameters = {"plan": {k:plan[k] for k in ("input","parts","schematic_layout","filter","floating") if k in plan},
                  "project": project}
    if plan.get("board"):
        parameters["previewPath"] = (output / "schematic.png").resolve().as_posix()
    cache = os.getenv("AFE_COMPONENT_CACHE")
    pool = [p for p in os.getenv("AFE_COMPONENT_POOL","").split(os.pathsep) if p]
    if pool and cache:
        raise ValueError("请选择单工程复用或本地组件池其中一种")
    if pool:
        cache = pool[0]
    options = []
    if cache and plan.get("board"):
        from native_cache import prepare
        entry,ids = prepare(cache,plan,output,project,pool=pool)
        parameters["cached"] = ids
        options = ["--path",str(entry.resolve())]
    session = cli("open", *options, "--headless", "true")["sessionId"]
    pcb = None
    result = None
    source = None
    closed = False
    try:
        if cli("mode", "query")["mode"] != "HALF_OFFLINE":
            raise RuntimeError("此脚本在半离线模式运行，以使用本地工程与系统元件库")
        project_roots = cli("invoke", "--session", session, "--code",
                            "return await eda.sys_FileSystem.getProjectsPaths();")
        project_root = Path(project_roots[0]).resolve(strict=True)
        candidate = project_root / project
        if candidate.exists() or candidate.is_symlink():
            raise RuntimeError("临时工程路径已存在")
        source = None if options else candidate
        result = cli("invoke", "--session", session, "--code-file",
                     str(Path(__file__).with_name("schematic.js").resolve()),
                     "--args", json.dumps(parameters),
                     "--timeout", "480000",timeout=500)
        if plan.get("board") and not result["unexpectedChecks"]:
            try:
                pcb = cli("invoke", "--session", session, "--code-file",
                          str(Path(__file__).with_name("pcb.js").resolve()),
                          "--args", json.dumps({"board": plan["board"], "expected": result["actual"],
                                                "out": output.resolve().as_posix()}),
                          "--timeout", "150000",timeout=165)
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                pcb = {"passed": False, "error": str(exc)}
    finally:
        try:
            cli("session", "close", "--session", session, "--destroy", timeout=20)
            closed = True
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            print(f"测试会话关闭失败：{exc}", file=sys.stderr)
        if closed and source and (source / f"{project}.eprj3").is_file():
            target_name = "eda" if result else "eda-diagnostics"
            target = output.resolve(strict=True) / target_name
            if (source.resolve(strict=True).parent != project_root
                    or source.resolve(strict=True).name != project
                    or target.exists() or target.is_symlink()):
                raise RuntimeError("拒绝转移不在本次生成范围内的工程")
            # Archiving the only staging copy avoids a duplicate in the editor's project tree.
            shutil.move(str(source), str(target))
    destination = output / "eda"
    if not (destination / f"{project}.eprj3").is_file() or not list(destination.glob("sch/*/*.esch2")):
        raise RuntimeError("找不到已转移的 .eprj3 和 .esch2")
    (output / "eda-check.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if pcb is not None:
        (output / "pcb-check.json").write_text(
            json.dumps(pcb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if result["unexpectedChecks"]:
        raise RuntimeError(f"原理图存在预期之外的规则检查项，请查看 {output / 'eda-check.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--eda", action="store_true", help="generate an editable schematic")
    args = parser.parse_args()
    try:
        plan = design(json.loads(args.spec.read_text(encoding="utf-8-sig")))
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "design.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.eda:
            generate(plan, args.out)
        print(args.out.resolve())
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"设计失败：{exc}\n")


if __name__ == "__main__":
    main()

