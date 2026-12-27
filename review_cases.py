"""Build an offline index of independently generated projects, with no design mutations."""
from hashlib import sha256
from html import escape
from os.path import relpath
from urllib.parse import quote
import json
from pathlib import Path
import sys


def recheck(directory, plan, board, again, load):
    """Re-evaluate maintained two-layer designs independently of the original report."""
    from agent import structured, audit_manufacturing
    from compact import audit_layout
    from process_audit import audit
    from sensor_build import _verify_passives

    status = load("release")
    if (not status["verified"] or status["without_eda"] or not again["schematic"]["passed"]
            or not load("layout-check")["passed"] or not load("process-check")["passed"]):
        raise ValueError("工程验收证据不完整 "+str(directory))
    manifest = load("sha256")
    files = {f.relative_to(directory).as_posix():f for f in directory.rglob("*")
             if f.is_file() and f!=directory/"sha256.json"}
    if set(manifest)!=set(files) or any(sha256(path.read_bytes()).hexdigest()!=manifest[k]
                                          for k,path in files.items()):
        raise ValueError("交付目录文件已变化 "+str(directory))
    current = structured(plan["spec"])[0]
    for key in ("parts","schematic_layout","board","analog","thermal","gates","adc","controller"):
        if json.loads(json.dumps(current.get(key)))!=plan.get(key):
            raise ValueError("当前计算和工程记录不符 "+key)
    if "values_si" in current:
        _verify_passives(load("eda-check"),current["values_si"])
    for result in (audit_layout(current,board),audit_manufacturing(directory,current["board"]),
                   audit(directory,current)):
        if not result["passed"]:
            raise ValueError("工程复核失败 "+str(directory))
    return status


def review(directory,relative=None):
    def load(name):return json.loads((directory/(name+".json")).read_text("utf8"))
    plan=load("design")
    board,again,fab=load("pcb-check"),load("reopen-check"),load("manufacturing-check")
    emg=plan["input"]=="emg5"
    if not all(r["passed"] for r in (again,board,fab)):
        raise ValueError("工程核验失败 "+str(directory))
    if any(r["drc"] or r["unrouted"]!=0 for r in (board,again)) or again["nets"]:
        raise ValueError("复检 DRC、飞线或网络异常")
    if emg:
        title="EMG　五通道主控"
        status=load("release")
        if not status["verified"] or not status["copper_verified"]:
            raise ValueError("缺少肌电铜层复核")
        mode=f'PGA ×{plan["analog"]["gain_total"]} · {plan["analog"]["rc_nf"]:g} nF · {plan["adc"]["rate_sps"]} SPS'
        note=f'20 个输入网络均无过孔，46 个原理图悬空脚待审。带边衰减模拟 {load("simulation")["loss_db"]:.4f} dB。'
    elif plan["input"]=="ecg-simulator":
        title="ECG　单通道前端"
        mode="INA333 · OPA320 · ADS1115"
        errors=load("pcb-format-check")["strict"]["summary"]["error"]
        note=f'原生复开与制造导出核对通过。严格 PCB 格式检查有 {errors} 项字段错误，详见各板报告。'
    else:
        status = recheck(directory,plan,board,again,load)
        title = escape(plan["name"])
        a = plan["analog"]
        t = plan["thermal"]
        mode = escape(a.get("chain",plan["input"]))
        note = f'{len(status["gates"])} 项计算与工程检查，已复算并重新核对导出。'
        if "search" in plan:
            rows = plan["search"]["structures"]
            mode = ("电压输入" if plan["spec"]["drive"]=="voltage" else "电流输入") + " · " + (
                    "有源调理" if any(op in a["chain"] for op in "AB") else "无源调理") + " · " + mode
            note = (f'比较 {len(rows)} 种结构、{sum(r.get("examined",0) for r in rows)} 组料值。'
                    f'估算耗散 {t["board_mw"]:.4g} mW，热点 {t["hotspot_c"]:.3f} °C。'+note)
    w,h=fab["outline_size_mm"]
    base=quote((relative or directory).as_posix(),safe="/:")
    assembly=f'<a href="{base}/assembly.html">通道与位号</a>' if emg else ""
    return f"""<article><small>{mode}</small><h2>{title}</h2>
    <a href="{base}/report.html"><img src="{base}/pcb.png" alt="{title}"></a>
    <h3>{round(w,3):g} × {round(h,3):g} mm　·　{again['components']} 个器件</h3>
    <b>复开 DRC {len(again['drc'])}　未布线 {again['unrouted']}　网表差异 {len(again['nets'])}</b>
    <p>{note}</p><nav><a href="{base}/report.html">工程报告</a>{assembly}
    <a href="{base}/manufacturing-check.json">制造核对</a></nav></article>"""


def main(out,*cases):
    out=Path(out)
    if not cases or out.exists():
        raise ValueError("请指定新的汇总文件和至少一份工程")
    paths = [(out.parent/Path(case)).resolve(strict=True) for case in cases]
    if any(out.resolve().is_relative_to(path) for path in paths):
        raise ValueError("汇总文件须放在工程目录外")
    cards = [review(d,Path(relpath(d,out.parent))) for d in paths]
    html="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>精密采集板 · 工程验证</title><style>
    body{background:#ecf1ef;margin:0;color:#153432;font:16px/1.6 system-ui}main{max-width:1160px;margin:auto;padding:4%}
    header{background:#093c3d;color:white;border-radius:12px;padding:4%}header small{color:#96decc;letter-spacing:2px}
    h1,h2,h3{line-height:1.25}h1{font-size:clamp(23px,3.5vw,40px)}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(400px,100%),1fr));gap:18px;margin-top:18px}
    article{background:white;padding:5%;border-radius:12px}img{width:100%;display:block;border-radius:5px}
    small{color:#367467;font-weight:600}nav{display:flex;gap:18px;flex-wrap:wrap}a{color:#056659}
    header b{color:#ffd18f}p{margin:.7em 0}</style><main><header><small>PRECISION AFE　 /　 DESIGN AGENT</small>
    <h1>模拟前端设计与工程复核</h1>
    <p>规格求解 → 原理图与网表 → 布局布线 → 复开工程 → 制造文件核对</p>
    <p>点击板图查看原理图、选型、约束和制造文件。</p>
    <b>仅用于非人体台架。实测、板厂工艺复核和试产尚未完成，未放行量产。</b></header><section>"""
    with out.open("x",encoding="utf8") as page:
        page.write(html+"".join(cards)+"</section></main></html>")


if __name__=="__main__":
    main(*sys.argv[1:])
