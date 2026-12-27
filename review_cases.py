"""Build an offline index of independently generated projects, with no design mutations."""
from html import escape
import json
from pathlib import Path
import sys


def review(directory):
    def load(name):return json.loads((directory/(name+".json")).read_text("utf8"))
    plan=load("design")
    board,again,fab=load("pcb-check"),load("reopen-check"),load("manufacturing-check")
    emg=plan["input"]=="emg5"
    if not all(r["passed"] for r in (again,board,fab)):
        raise ValueError("工程核验失败 "+str(directory))
    if emg:
        status=load("release")
        if not status["verified"] or not status["copper_verified"]:
            raise ValueError("缺少肌电铜层复核")
        mode=f'PGA ×{plan["analog"]["gain_total"]} · {plan["analog"]["rc_nf"]:g} nF · {plan["adc"]["rate_sps"]} SPS'
        note=f'20 个输入网络均无过孔，46 个原理图悬空脚待审。带边衰减模拟 {load("simulation")["loss_db"]:.4f} dB。'
    else:
        mode="INA333 · OPA320 · ADS1115"
        errors=load("pcb-format-check")["strict"]["summary"]["error"]
        note=f'原生复开与制造导出核对通过。严格 PCB 格式检查有 {errors} 项字段错误，详见各板报告。'
    w,h=fab["outline_size_mm"]
    base=escape(directory.as_posix())
    title="EMG　五通道主控" if emg else "ECG　单通道前端"
    assembly=f'<a href="{base}/assembly.html">通道与位号</a>' if emg else ""
    return f"""<article><small>{mode}</small><h2>{title}</h2>
    <a href="{base}/report.html"><img src="{base}/pcb.png" alt="{title}"></a>
    <h3>{w:.0f} × {h:.0f} mm　·　{again['components']} 个器件</h3>
    <b>复开 DRC {len(again['drc'])}　未布线 {again['unrouted']}　网表差异 {len(again['nets'])}</b>
    <p>{note}</p><nav><a href="{base}/report.html">工程报告</a>{assembly}
    <a href="{base}/manufacturing-check.json">制造核对</a></nav></article>"""


def main(out,*cases):
    out=Path(out)
    cards=[review(out.parent/Path(case)) for case in cases]
    # review() emits links relative to the working directory. Use output-relative links on disk.
    prefix=out.parent.as_posix()+"/"
    html="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>精密采集板 · 工程验证</title><style>
    body{background:#ecf1ef;margin:0;color:#153432;font:16px/1.6 system-ui}main{max-width:1160px;margin:auto;padding:4%}
    header{background:#093c3d;color:white;border-radius:12px;padding:4%}header small{color:#96decc;letter-spacing:2px}
    h1,h2,h3{line-height:1.25}h1{font-size:clamp(23px,3.5vw,40px)}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(400px,100%),1fr));gap:18px;margin-top:18px}
    article{background:white;padding:5%;border-radius:12px}img{width:100%;display:block;border-radius:5px}
    small{color:#367467;font-weight:600}nav{display:flex;gap:18px;flex-wrap:wrap}a{color:#056659}
    header b{color:#ffd18f}p{margin:.7em 0}</style><main><header><small>PRECISION AFE　 /　 DESIGN AGENT</small>
    <h1>窄域量产级板卡端到端自动设计 Agent</h1>
    <p>规格求解 → 原理图与网表 → 布局布线 → 复开工程 → 制造文件核对</p>
    <p>以下案例由结构化规格生成。DeepSeek 接口已完成模拟工具调用测试，未使用真实密钥联调。</p>
    <b>仅用于隔离模拟器台架。实测、板厂工艺复核和试产尚未完成，未放行量产。</b></header><section>"""
    out.write_text(html+''.join(cards).replace('"'+prefix,'"')+"</section></main></html>","utf8")


if __name__=="__main__":
    main(*sys.argv[1:])
