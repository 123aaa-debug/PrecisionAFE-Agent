"""ECG simulator-specific files and report."""
import csv
from html import escape
import json
import math
from zipfile import BadZipFile

from afe import cli, generate
from verification import reopen
from compact import audit_layout
from process_audit import audit as audit_process


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build(plan, output, without_eda, audit_manufacturing):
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
                from sensor_build import _prepare_pcb
                pcb_path, = (output / "eda").glob("pcb/*.epcb2")
                _prepare_pcb(output,pcb_path)
                initial = json.loads((output/"pcb-format-check.json").read_text("utf8"))
                persisted = reopen(project, report["actual"], dimensions["placement_mm"],
                                   parts={r:c for r,c,*_ in plan["parts"]},
                                   floating=plan.get("floating",["U1.2","U1.6","U1.7"]),
                                   preview=(output/"pcb-reopen.png").resolve().as_posix())
                dump(output / "reopen-check.json", persisted)
                if not persisted["passed"]:
                    raise RuntimeError("工程移出后复检失败，请查看 reopen-check.json")
                strict = cli("format", "validate", "--file", str(pcb_path.resolve()))
                relaxed = cli("format", "validate", "--file", str(pcb_path.resolve()), "--lenient")
                dump(output / "pcb-format-check.json", {**initial, "strict": strict, "lenient": relaxed})
                production_links += '<a href="pcb-format-check.json">PCB 文件格式检查</a>'
                if not strict["ok"]:
                    pcb_status += "。CLI 严格文件格式检查有提示，详见报告"
                try:
                    audit = audit_manufacturing(output, dimensions)
                except (OSError, ValueError, KeyError, IndexError, BadZipFile) as exc:
                    audit = {"passed": False, "error": str(exc)}
                dump(output / "manufacturing-check.json", audit)
                audited = audit["passed"]
                production_links += '<a href="manufacturing-check.json">制造文件核对</a>'
                pcb_status += "。板框、安装孔及坐标位号已核对" if audited else "。制造文件核对待处理"
                if "density_limits" in dimensions:
                    layout = audit_layout(plan, pcb)
                    dump(output / "layout-check.json", layout)
                    process = audit_process(output, plan)
                    dump(output / "process-check.json", process)
                    audited = audited and layout["passed"] and process["passed"]
                    production_links += ('<a href="layout-check.json">紧凑度与布局</a>'
                                         '<a href="process-check.json">走线间距与工艺</a>')
                    pcb_status += (f'。板面积 {layout["area_mm2"]:.1f} mm²，扣除安装孔禁放圈后，'
                                   f'封装外接矩形占可用面积 {layout["fill_percent"]:.1f}%。'
                                   f'布局检查{"通过" if layout["passed"] else "未通过"}，'
                                   f'工艺检查{"通过" if process["passed"] else "未通过"}。')
                export_ready = audited and strict["ok"]
            if pcb.get("error"):
                pcb_status += f"。{pcb['error']}"
            elif not pcb["passed"]:
                pcb_status += (f"。布线状态 {pcb['routing']['state']}，"
                               f"未布连线 {pcb['unrouted']}，DRC 类别 {len(pcb['drc'])}")
                if pcb.get("layoutIssues"):
                    pcb_status += "。" + "。".join(pcb["layoutIssues"])
            files = "".join(f'<a href="{filename}">{label}</a>' for filename, label in
                            (("gerber.zip", "Gerber"), ("pick-and-place.csv", "贴片坐标"))
                            if export_ready and pcb.get("exported", {}).get(filename))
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


