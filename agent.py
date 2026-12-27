"""Standalone analog front-end design agent."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zipfile import ZipFile

from layout import validate_layout
from topologies import TOPOLOGIES
from verification import positions, drill_table


def calculate(kind, spec):
    topology = TOPOLOGIES[kind]
    plan = topology.calculate(spec)
    if plan["input"] != topology.plan_input:
        raise ValueError("计算器与交付类型不一致")
    from packing import require_policy
    if 'board' in plan:require_policy(spec,plan['board'])
    validate_layout(plan)
    for gate in plan.get("gates", []):
        if not math.isfinite(gate["margin"]) or gate["margin"] < 0:
            raise ValueError("未通过检查 " + gate["name"])
    return plan


def structured(spec):
    if not isinstance(spec,dict):
        raise ValueError("规格必须是 JSON 对象")
    kind = spec.get("topology")
    if "topology" not in spec:
        matches = [key for key,t in TOPOLOGIES.items() if t.accepts(set(spec)-{"name"})]
        if len(matches)!=1:
            raise ValueError("无法唯一判定板型，请核对字段并指定 topology")
        kind = matches[0]
    if not isinstance(kind,str) or kind not in TOPOLOGIES:
        raise ValueError("未知板型，可用 " + ", ".join(TOPOLOGIES))
    return calculate(kind, spec), [{"mode":"reproduction","tool":"calculate_"+kind}]



def tool(name, description, properties=None, optional=frozenset()):
    return {"type": "function", "function": {
        "name": name, "description": description, "parameters": {
            "type": "object", "properties": properties or {},
            "required": [k for k in properties or {} if k not in optional], "additionalProperties": False,
        },
    }}


TOOLS = [
    tool("calculate_"+kind, t.description, t.properties(), t.optional)
    for kind,t in TOPOLOGIES.items()
] + [tool("approve_candidate", "Select the most recent valid design for local generation.")]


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
            "Deliver a complete low-voltage instrument board design for the requested bench use. No human connection, lasers or clinical use. "
            "Default to a finished integrated design. Regression fixtures are internal tests only. "
            "Account for power input and protection, rails, boot, programming, communication, indicators, "
            "mating cables and mounting. Prefer keyed connectors for field wiring. Reserve headers for service or expansion. "
            "Keep external accessories, unimplemented functions and outstanding hardware tests explicit. "
            "Extract interfaces, electrical, thermal, mechanical and fabrication constraints. "
            "Use a composable design tool for new signal chains. Propose multiple circuit structures when useful. "
            "Use a reference board only when its entire function and interfaces match. "
            "When portable, dual power, charging or battery support is requested use the integrated power field. "
            "Use auto connector and cell unless explicitly specified. Never charge a primary cell. "
            "Treat medical contact, mains, isolation, charging and runtime as hard constraints. "
            "Distinguish sensor head power from complete instrument power. "
            "Never substitute the nearest example, omit a constraint, or claim measured performance. "
            "If no tool covers the brief, explain the missing model, components or validation in the user's language. "
            "Supply all explicit inputs. Convert units faithfully. "
            "Minimize area and avoid large empty regions while meeting electrical, assembly and mechanical constraints. "
            "Review package utilization, continuous gaps and sensitive routing before approval. "
            "Omit optional board dimensions unless explicitly specified. Never inherit example dimensions. "
            "Do not invent missing bounds or silently relax user requirements. "
            "If information is missing or the requirements are infeasible, report why. "
            "Check the returned scope, worst margins and interfaces against every requirement. "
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
                if name.startswith("calculate_"):
                    candidate = None
                    kind = name.removeprefix("calculate_")
                    if kind not in TOPOLOGIES:
                        raise ValueError("未知的计算工具")
                    topology = TOPOLOGIES[kind]
                    if not isinstance(arguments,dict) or not topology.accepts(arguments.keys()):
                        keys = set(arguments) if isinstance(arguments,dict) else set()
                        required = topology.fields.keys() - topology.optional
                        raise ValueError(f"缺少 {sorted(required-keys)}，未知 {sorted(keys-topology.fields.keys())}")
                    if (kind=="eeg8" and "power" not in arguments and
                        re.search(r"板载供电|板载电源|集成电源|电池|充电|适配器|双供电|battery|charg(?:e|ing)|type[- ]?c|usb[- ]?c",brief,re.I)):
                        raise ValueError("供电需求必须由 power 明确建模")
                    candidate = calculate(kind, arguments)
                    outcome = {k:candidate[k] for k in ("analog","adc","thermal","scope","controller","power") if k in candidate}
                    if "gates" in candidate:
                        outcome["checks"] = {"passed":len(candidate["gates"]),
                            "closest": sorted(candidate["gates"], key=lambda g: g["margin"] /
                                max(abs(g["limit"]), 1e-12))[:4],
                            }
                        if "candidates" in candidate:
                            outcome["checks"]["alternatives"] = len(candidate["candidates"])
                    if TOPOLOGIES[kind].summary:
                        outcome.update(TOPOLOGIES[kind].summary(candidate))
                    board=candidate["board"]
                    if "density_limits" in board:
                        from packing import evaluate
                        outcome['compactness']=evaluate(candidate)
                    outcome["board"] = {k:board[k] for k in ("width_mm","height_mm","passive_package","mounting_holes_mm") if k in board}
                elif name == "approve_candidate" and arguments == {} and candidate and len(calls) == 1:
                    trace.append({"tool": name, "approved": True})
                    return candidate, trace
                else:
                    candidate = None
                    outcome = {"error": "需要先计算可行方案，再单独调用 approve_candidate"}
            except (ValueError, TypeError) as exc:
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
    if board.get("locating_holes_mm"):
        expected=[(*xy,board["hole_diameter_mm"]) for xy in target_holes]+[tuple(h) for h in board["locating_holes_mm"]]
        got=[(*xy,d) for d,points in drill_table(drill).items() for xy in points]
        if len(got)!=len(expected) or any(math.dist(a,b)>.01 for a,b in zip(sorted(expected),sorted(got))):
            raise ValueError("电源插座定位孔或安装孔不匹配")
    elif ("METRIC" not in drill or len(tools) != 1 or len(holes) != len(target_holes)
            or abs(tools[0] - board["hole_diameter_mm"]) > 0.01
            or any(math.dist(actual, target) > 0.01 for actual, target in zip(holes, target_holes))):
        raise ValueError("导出的非金属化安装孔与孔位或孔径输入不一致")
    references = positions(output, board["placement_mm"])
    if min(plated) < .299:
        raise ValueError("金属化钻孔过小")
    if board.get("connector_drills"):
        actual = [(x,y,d) for d,pts in plated.items() if d>.5 for x,y in pts]
        for ref,(dia,n,pitch) in board["connector_drills"].items():
            x,y,angle = board["placement_mm"][ref]
            for i in range(n):
                delta = pitch*(i-(n-1)/2)
                theta = math.radians(angle)
                center = (x+delta*math.cos(theta),y+delta*math.sin(theta),dia)
                match = next((p for p in actual if math.dist(center,p)<.015),None)
                if match is None:
                    raise ValueError(f"{ref}.{i+1} 插件孔位或直径错误")
                actual.remove(match)
        for center in board.get("special_drills",[]):
            match=next((p for p in actual if math.dist(center,p)<.015),None)
            if match is None:raise ValueError("USB-C 屏蔽脚孔位或直径错误")
            actual.remove(match)
        if actual:
            raise ValueError("导出文件有意外插件孔")
    elif not any(abs(k-1.1)<.01 and len(v)==7 for k,v in plated.items()):
        raise ValueError("金属化孔径或接口孔数不符")
    return {"passed": True, "outline_size_mm": size, "npth_diameter_mm": board["hole_diameter_mm"], "npth_table":drill_table(drill),
            "npth_centers_mm": holes, "placement_references": len(references),
            "pth_counts": {k:len(v) for k,v in plated.items()}}


def deliver(plan, output, trace, without_eda):
    matches = [t for t in TOPOLOGIES.values() if t.plan_input == plan["input"]]
    if len(matches) != 1:
        raise ValueError("未找到唯一的交付工具")
    validate_layout(plan)
    output.mkdir(parents=True, exist_ok=False)
    dump(output / "design.json", plan)
    dump(output / "agent-trace.json", trace)
    ready=matches[0].build(plan, output, without_eda, audit_manufacturing)
    if ready and not without_eda and 'density_limits' in plan['board']:
        from packing import readback
        source=output/'pcb-check.json'
        if not source.is_file():raise ValueError('紧凑度验收缺少 PCB 回读')
        proof=readback(plan,json.loads(source.read_text('utf-8-sig')))
        dump(output/'packing-check.json',proof)
    if ready and not without_eda and 'interface_contract' in plan:
        from sensor_contract import validate
        dump(output/'interfaces-check.json',validate(plan,json.loads((output/'pcb-check.json').read_text('utf8'))))
    return ready


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--brief", type=Path, help="natural-language requirements; calls the model")
    mode.add_argument("--spec", type=Path, help="reproduce a structured case without a model")
    mode.add_argument("--tools", action="store_true", help="print the supported tool definitions as JSON")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--model", default=os.getenv("AFE_MODEL"))
    parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    parser.add_argument("--no-eda", action="store_true")
    args = parser.parse_args()
    if args.tools:
        print(json.dumps(TOOLS, indent=2))
        return
    if args.out is None:
        parser.error("生成需要 --out")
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
            plan, trace = structured(spec)
        ready = deliver(plan, args.out, trace, args.no_eda)
        print(args.out.resolve() / "report.html")
        if not ready:
            parser.exit(2, "工程报告已保存，制造文件尚未通过验收。\n")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"设计失败：{exc}\n")


if __name__ == "__main__":
    main()

