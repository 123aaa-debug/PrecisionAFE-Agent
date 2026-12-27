"""Standalone analog front-end design agent."""

import argparse
import csv
from html import escape
import json
import math
import os
from pathlib import Path
import re
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from afe import cli, generate
from ecg import FIELDS, design_ecg
from emg import FIELDS as EMG_FIELDS, design_emg
from verification import positions, drill_table, reopen


def tool(name, description, properties=None):
    return {"type": "function", "function": {
        "name": name, "description": description, "parameters": {
            "type": "object", "properties": properties or {},
            "required": list(properties or {}), "additionalProperties": False,
        },
    }}


TOOLS = [
    tool("calculate_emg5", "Five TRS inputs, ADS1298 and F405, battery-only simulator bench.",
         {key: {"type": "number", "description": description} for key, description in EMG_FIELDS.items()}),
    tool("calculate_ecg", "Compute a candidate ECG simulator front-end from explicit specifications.",
         {key: {"type": "number", "description": description}
          for key, description in FIELDS.items()}),
    tool("approve_candidate", "Select the most recent valid design for local generation."),
]


def model_client(model, base_url, key):
    uri = urlsplit(base_url)
    if uri.username or uri.password or uri.query or uri.fragment or not (
        uri.scheme == "https" and uri.hostname
        or uri.scheme == "http" and uri.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("模型地址须为 HTTPS，或本机 HTTP 地址")
    if not key and uri.hostname not in ("localhost", "127.0.0.1", "::1"):
        variable="DEEPSEEK_API_KEY" if uri.hostname=="api.deepseek.com" else "OPENAI_API_KEY"
        raise ValueError("模型 API 密钥未设置，请设置 "+variable)

    def request(messages):
        payload = {"model": model, "messages": messages, "tools": TOOLS, "tool_choice": "auto"}
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        req = Request(base_url.rstrip("/") + "/chat/completions",
                      data=json.dumps(payload).encode(), headers=headers)
        try:
            with urlopen(req, timeout=75) as response:
                return json.load(response)["choices"][0]["message"]
        except HTTPError as exc:
            raise RuntimeError(f"模型 API 返回 HTTP {exc.code}") from exc
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("模型 API 返回结构无效") from exc

    return request


def run_agent(brief, request):
    messages = [
        {"role": "system", "content": (
            "Design one precision sensor simulator board using tools. "
            "Use calculate_emg5 only for five-channel EMG, and calculate_ecg for ECG. "
            "The EMG5 board uses 0805 R/C and LEDs, five fixed TRS connectors, width 60 to 100 mm "
            "and height 80 to 100 mm. Custom mounting coordinates are unsupported. "
            "Only accept bench simulator or isolated waveform-replay requirements. "
            "Supply all explicit inputs. Convert units faithfully. "
            "Do not invent missing bounds or silently relax user requirements. "
            "If information is missing or the requirements are infeasible, report why. "
            "Review cutoff deviations, sampling rate, and headroom from tool output. "
            "Call approve_candidate separately only when the calculated design satisfies the brief. "
            "Reply in the language of the brief."
        )},
        {"role": "user", "content": brief},
    ]
    candidate = None
    trace = []
    for _ in range(6):
        message = request(messages)
        calls = message.get("tool_calls") or []
        if not calls:
            raise ValueError(message.get("content") or "模型未选择可生成的候选电路")
        reply = {"role": "assistant", "content": message.get("content"), "tool_calls": calls}
        if message.get("reasoning_content"):
            reply["reasoning_content"] = message["reasoning_content"]
        messages.append(reply)
        for call in calls:
            function = call["function"]
            name = function["name"]
            outcome = {}
            try:
                arguments = json.loads(function["arguments"])
                if name == "calculate_emg5":
                    candidate = None
                    if not isinstance(arguments, dict) or arguments.keys() != EMG_FIELDS.keys():
                        raise ValueError("肌电规格缺失或包含未知字段")
                    candidate = design_emg(arguments)
                    outcome = {k:candidate[k] for k in ("analog", "adc", "thermal", "scope")}
                    outcome["board"] = {k:candidate["board"][k] for k in ("width_mm","height_mm","passive_package","mounting_holes_mm")}
                elif name == "calculate_ecg":
                    candidate = None
                    if not isinstance(arguments, dict) or arguments.keys() != FIELDS.keys():
                        raise ValueError("心电规格字段不完整或包含未知字段")
                    candidate = design_ecg(arguments)
                    outcome = {key: candidate[key] for key in ("analog", "adc", "scope")}
                elif name == "approve_candidate" and arguments == {} and candidate and len(calls) == 1:
                    trace.append({"tool": name, "approved": True})
                    return candidate, trace
                else:
                    outcome = {"error": "需要先计算可行方案，再单独调用 approve_candidate"}
            except (ValueError, TypeError) as exc:
                if name in ("calculate_ecg","calculate_emg5"):
                    candidate = None
                outcome = {"error": str(exc)}
            trace.append({"tool": name, "result": outcome})
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(outcome, ensure_ascii=False)})
    raise RuntimeError("模型在 6 轮内未完成设计")


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def audit_manufacturing(output, board):
    """Verify the files the official exporter actually produced."""
    with ZipFile(output / "gerber.zip") as archive:
        if archive.testzip():
            raise ValueError("Gerber 压缩包 CRC 校验失败")
        required = ("Gerber_TopLayer.GTL", "Gerber_BottomLayer.GBL",
                    "Gerber_BoardOutlineLayer.GKO", "Drill_PTH_Through.DRL", "Drill_NPTH_Through.DRL")
        if any(archive.getinfo(name).file_size == 0 for name in required):
            raise ValueError("Gerber 缺少有效的铜层、板框或钻孔文件")
        outline = archive.read(required[2]).decode("ascii")
        drill = archive.read(required[4]).decode("ascii")
        plated = drill_table(archive.read(required[3]).decode("ascii"))
    fmt = re.search(r"%FSLAX\d(\d)Y\d(\d)\*%", outline)
    path = re.findall(r"^G01X(-?\d+)Y(-?\d+)D0[12]\*", outline, re.M)
    if "%MOMM*%" not in outline or not fmt or len(path) != 5 or path[0] != path[-1]:
        raise ValueError("Gerber 板框没有导出为预期的闭合公制矩形")
    xs = [int(x) / 10 ** int(fmt[1]) for x, _ in path]
    ys = [int(y) / 10 ** int(fmt[2]) for _, y in path]
    size = [max(xs) - min(xs), max(ys) - min(ys)]
    if any(abs(actual - target) > 0.01 for actual, target in
           zip(size, (board["width_mm"], board["height_mm"]))):
        raise ValueError("导出的 Gerber 板框与尺寸输入不一致")
    holes = sorted((float(x), float(y)) for x, y in
                   re.findall(r"^X(-?[\d.]+)Y(-?[\d.]+)\s*$", drill, re.M))
    tools = [float(m) for m in re.findall(r"^T\d+C([\d.]+)\s*$", drill, re.M)]
    target_holes = sorted(map(tuple, board["mounting_holes_mm"]))
    if ("METRIC" not in drill or len(tools) != 1 or len(holes) != len(target_holes)
            or abs(tools[0] - board["hole_diameter_mm"]) > 0.01
            or any(math.dist(actual, target) > 0.01 for actual, target in zip(holes, target_holes))):
        raise ValueError("导出的非金属化安装孔与孔位或孔径输入不一致")
    references = positions(output, board["placement_mm"])
    if min(plated) < .299 or not any(abs(k-1.1)<.01 and len(v)==7 for k,v in plated.items()):
        raise ValueError("金属化孔径或接口孔数不符")
    return {"passed": True, "outline_size_mm": size, "npth_diameter_mm": tools[0],
            "npth_centers_mm": holes, "placement_references": len(references),
            "pth_counts": {k:len(v) for k,v in plated.items()}}


def deliver(plan, output, trace, without_eda):
    output.mkdir(parents=True, exist_ok=False)
    plan_path = output / "design.json"
    dump(plan_path, plan)
    dump(output / "agent-trace.json", trace)
    dump(output / "adc-config.json", {"adc": plan["adc"], "gain": plan["analog"]["gain_total"]})
    if plan["input"] == "emg5":
        from emg_build import build
        return build(plan, output, without_eda)
    a = plan["analog"]
    with (output / "analog-response.csv").open("w", encoding="utf-8", newline="") as file:
        rows = csv.writer(file)
        rows.writerow(("frequency_hz", "relative_gain_db_nominal"))
        for step in range(101):
            hz = 10 ** (-2 + step / 20)
            db = -10 * math.log10((1 + (a["highpass_hz"] / hz) ** 2) *
                                  (1 + (hz / a["lowpass_hz"]) ** 2))
            rows.writerow((f"{hz:.5g}", f"{db:.4f}"))
    status = "已计算"
    eda_link = ""
    preview = ""
    pcb_section = ""
    schematic_section = ""
    export_ready = without_eda
    if not without_eda:
        generate(plan, output)
        sch = next((output / "eda").glob("sch/*/*.esch2"))
        format_check = cli("format", "validate", "--file", str(sch.resolve()))
        dump(output / "format-check.json", format_check)
        if not format_check["ok"]:
            raise RuntimeError("EDA 文件格式检查未通过，请查看 format-check.json")
        report = json.loads((output / "eda-check.json").read_text(encoding="utf-8"))
        with (output / "bom.csv").open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(("Designator", "LCSC", "Manufacturer Part", "Part description"))
            for component in report["netlist"]["components"].values():
                props = component["props"]
                writer.writerow([props.get(k, "") for k in
                                 ("Designator", "Supplier Part", "Manufacturer Part", "LCSC Part Name")])
        project = next((output / "eda").glob("*.eprj3"))
        eda_link = f'<a href="eda/{escape(project.name)}">嘉立创工程</a><a href="bom.csv">BOM</a>'
        preview = '<section><img src="schematic.png" alt="嘉立创 EDA 导出的心电采集原理图"></section>'
        status = f"已生成并核对 {len(report['actual'])} 个网络"
        if report.get("modules"):
            schematic_section = (f'<section><h2>原理图</h2><p>{len(report["modules"])} 个功能区，'
                                 f'{len(report["wiredLinks"])} 段主信号直接连线。'
                                 '<a href="eda-check.json">查看网络验证</a></p></section>')
        if plan.get("board"):
            pcb = json.loads((output / "pcb-check.json").read_text(encoding="utf-8"))
            dimensions = plan["board"]
            pcb_status = "完成布线并通过 PCB DRC，待样板实测" if pcb["passed"] else "待解决 PCB 验证项"
            production_links = '<a href="pcb-check.json">PCB 检查</a>'
            audited = False
            if pcb["passed"]:
                persisted = reopen(project, report["actual"], dimensions["placement_mm"])
                dump(output / "reopen-check.json", persisted)
                if not persisted["passed"]:
                    raise RuntimeError("工程移出后复检失败，请查看 reopen-check.json")
                pcb_path = next((output / "eda").glob("pcb/*.epcb2"))
                strict = cli("format", "validate", "--file", str(pcb_path.resolve()))
                relaxed = cli("format", "validate", "--file", str(pcb_path.resolve()), "--lenient")
                dump(output / "pcb-format-check.json", {"strict": strict, "lenient": relaxed})
                production_links += '<a href="pcb-format-check.json">PCB 文件格式检查</a>'
                if not strict["ok"]:
                    pcb_status += "。CLI 严格文件格式检查有提示，详见报告"
                try:
                    audit = audit_manufacturing(output, dimensions)
                except (OSError, ValueError, KeyError, IndexError, BadZipFile) as exc:
                    audit = {"passed": False, "error": str(exc)}
                dump(output / "manufacturing-check.json", audit)
                audited = audit["passed"]
                export_ready = audited
                production_links += '<a href="manufacturing-check.json">制造文件核对</a>'
                pcb_status += "。板框、安装孔及坐标位号已核对" if audited else "。制造文件核对待处理"
            if pcb.get("error"):
                pcb_status += f"。{pcb['error']}"
            elif not pcb["passed"]:
                pcb_status += (f"。布线状态 {pcb['routing']['state']}，"
                               f"未布连线 {pcb['unrouted']}，DRC 类别 {len(pcb['drc'])}")
                if pcb.get("layoutIssues"):
                    pcb_status += "。" + "。".join(pcb["layoutIssues"])
            files = "".join(f'<a href="{filename}">{label}</a>' for filename, label in
                            (("gerber.zip", "Gerber"), ("pick-and-place.csv", "贴片坐标"))
                            if audited and pcb.get("exported", {}).get(filename))
            image = '<img src="pcb.png" alt="嘉立创 EDA PCB 预览">' if pcb.get("preview") else ""
            layout_details = ""
            if pcb.get("placementReadback"):
                lengths = pcb.get("analogLengths", {})
                rows = "".join(f"<tr><td>{escape(net)}</td><td>{length * 0.0254:.2f} mm</td></tr>"
                               for net, length in lengths.items() if isinstance(length, (int, float)))
                layout_details = (f'<p>{len(pcb["placementReadback"])} 个器件的坐标和方向已读回。'
                                  f'底层 GND 覆铜{"已重建" if pcb.get("groundPlane") else "待验证"}。'
                                  f'已确认 {len(pcb.get("controlledRoutes", []))} 条锁定的顶层信号路径、'
                                  f'{len(pcb.get("silkReadback", []))} 个统一方向的位号。</p>'
                                  f'<details><summary>优先布线网络长度</summary><table>{rows}</table></details>')
            pcb_section = (f'<section><h2>PCB {dimensions["width_mm"]} × {dimensions["height_mm"]} mm</h2>'
                           f'<p>{escape(pcb_status)}</p>{layout_details}'
                           f'<p>{production_links}{files}</p>{image}</section>')

    html = f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>心电采集前端设计报告</title>
<style>
body{{margin:0;background:#f3f5f5;color:#162e30;font:16px/1.6 system-ui,sans-serif}}
main{{max-width:900px;margin:auto;padding:48px 24px}} h1{{margin:.25em 0}}
section{{background:#fff;padding:20px 24px;margin:18px 0;border-radius:12px}}
dl{{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:14px}}
dt{{color:#41615d}} dd{{font-size:25px;margin:0}} a{{color:#005b51;margin-right:1.3em}}
img{{width:100%;height:auto;display:block}}
td{{padding:4px 28px 4px 0}}
</style>
<main><p>{status}</p><h1>心电采集前端设计报告</h1>
<p>心电模拟器 → INA333 差分放大 → 高通与二级放大 → 低通 → ADS1115</p>
<section><dl>
<div><dt>总增益</dt><dd>{a['gain_total']:.1f} ×</dd></div>
<div><dt>高通与低通拐点</dt><dd>{a['highpass_hz']:.2f} / {a['lowpass_hz']:.1f} Hz</dd></div>
<div><dt>偏置电压</dt><dd>{a['bias_v']:.2f} V</dd></div>
<div><dt>ADC 转换率设置</dt><dd>{plan['adc']['rate_sps']} SPS</dd></div>
</dl><p>标称计算。低通衰减在输出奈奎斯特频率处为 {a['analog_at_output_nyquist_db']:.1f} dB，实际带外抑制、噪声和采样节拍需台架验证。</p></section>
<section>{eda_link}<a href="design.json">设计参数</a><a href="adc-config.json">采样配置</a>
<a href="analog-response.csv">名义频响</a><a href="agent-trace.json">运行记录</a></section>
{pcb_section}
{schematic_section}
{preview}
</main></html>"""
    (output / "report.html").write_text(html, encoding="utf-8")
    return export_ready


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--brief", type=Path, help="natural-language requirements; calls the model")
    mode.add_argument("--spec", type=Path, help="reproduce a structured case without a model")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default=os.getenv("AFE_MODEL"))
    parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    parser.add_argument("--no-eda", action="store_true")
    args = parser.parse_args()
    try:
        if args.out.exists():
            raise ValueError("请指定新的输出目录")
        if args.brief:
            if not args.model:
                raise ValueError("请用 --model 指定支持工具调用的模型")
            key = "DEEPSEEK_API_KEY" if urlsplit(args.base_url).hostname == "api.deepseek.com" else "OPENAI_API_KEY"
            request = model_client(args.model, args.base_url, os.getenv(key))
            plan, trace = run_agent(args.brief.read_text(encoding="utf-8-sig"), request)
        else:
            spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
            emg = isinstance(spec, dict) and spec.get("topology") == "emg5"
            plan = (design_emg if emg else design_ecg)(spec)
            trace = [{"mode": "reproduction", "tool": "calculate_emg5" if emg else "calculate_ecg"}]
        ready = deliver(plan, args.out, trace, args.no_eda)
        print(args.out.resolve() / "report.html")
        if not ready:
            parser.exit(2, "工程报告已保存，制造文件尚未通过验收。\n")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"设计失败：{exc}\n")


if __name__ == "__main__":
    main()
