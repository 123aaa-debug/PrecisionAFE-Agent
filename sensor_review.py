"""Assemble a portable side-by-side review from independent CLI exports."""
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from shutil import copytree
import sys

from agent import audit_manufacturing, structured
from envelopes import measure
from process_audit import audit

PALETTE=dict(acquisition="#16796d",controller="#345aa0",line="#944e29",power="#8652a0")


def read(d,f):
    return json.loads((d/(f+".json")).read_text("utf8"))


def details(d,old=False):
    plan=read(d,"design")
    b=plan["board"]
    pcb=read(d,"pcb-check")
    rev=read(d,"reopen-check")
    status=read(d,"release")
    for r in (pcb,rev):
        if not r["passed"] or r["unrouted"]!=0 or r["drc"]!=[]:
            raise ValueError("Native checks failed "+str(d))
    if not old:
        if not (status["verified"] and not status["production_released"] and
                rev["schematic"]["passed"] and status["firmware_simulated"] and
                read(d,"layout-check")["passed"] and read(d,"process-check")["passed"]):
            raise ValueError("Incomplete verification "+str(d))
        current,_=structured(plan["spec"])
        for key in ("parts","board","analog","adc","controller","thermal","schematic_layout"):
            if json.loads(json.dumps(current[key]))!=plan[key]:
                raise ValueError(f"Generator differs from {d} at {key}")
        for name,digest in read(d,"sha256").items():
            if sha256((d/name).read_bytes()).hexdigest()!=digest:
                raise ValueError("Changed artifact "+name)
    fab=audit_manufacturing(d,b)
    cam=audit(d,plan)
    if not fab["passed"] or not cam["passed"]:
        raise ValueError("Manufacturing audit failed "+str(d))
    pos={p["reference"]:(p["xMm"],p["yMm"],p["angle"]) for p in pcb["placementReadback"]}
    g=measure(b,pos,{ref:code for ref,code,*_ in plan["parts"]})
    w,h=b["width_mm"],b["height_mm"]
    thermal=plan["thermal"]
    tj=thermal["junctions"]["U7"]
    def minimum(key):
        return min(x["value"] for x in cam["gates"] if x["name"].startswith(key))
    return dict(width=w,height=h,area=w*h,fill=g["fill_percent"],boxes=g["boxes_mm"],
                zones=b["zones"],holes=b["mounting_holes_mm"],size=len(pos),vias=cam["via_count"],
                nets=len(read(d,"eda-check")["actual"]),gates=len(status["gates"]),
                original_verified=status["verified"],rechecked=cam,manufacturing=fab,
                copper={k:v*.0254 for k,v in pcb["analogLengths"].items()},
                power=thermal["input_power_mw"],hot=tj["junction_c"],headroom=tj["limit_c"]-tj["junction_c"],
                spacing=minimum("同层异网线距"),width_min=minimum("走线宽度"),annulus=minimum("插针单侧环宽"),
                project=next((d/"eda").glob("*.eprj3")).name)


def drawing(q,dx,dy,title):
    w,h=q["width"],q["height"]
    s=f'<g transform="translate({dx} {dy})"><text x="0" y="-2.1" font-size="2.15" fill="#183849">{title} · {w} × {h} mm</text>'
    s+=f'<rect width="{w}" height="{h}" rx=".6" fill="#edf2f3" stroke="#4e6774" stroke-width=".18"/>'
    for x,y in q["holes"]:
        s+=f'<circle cx="{x}" cy="{h-y}" r="3.6" fill="#d8e0e3"/><circle cx="{x}" cy="{h-y}" r="1.6" fill="white"/>'
    for group,refs in q["zones"].items():
        for r in refs:
            l,d,t,u=q["boxes"][r]
            s+=f'<rect x="{l:.3f}" y="{h-u:.3f}" width="{t-l:.3f}" height="{u-d:.3f}" rx=".14" fill="{PALETTE[group]}"><title>{r}</title></rect>'
            if r.startswith(("J","U","D")):
                s+=f'<text x="{(l+t)/2:.3f}" y="{h-(d+u)/2+.41:.3f}" font-size="1.15" text-anchor="middle" fill="white">{r}</text>'
    return s+f'<text y="{h+3.6}" font-size="1.9" fill="#183849">{w*h} mm² · {q["fill"]:.1f}%</text></g>'


def publish(dest,baseline,*inputs):
    if len(inputs)!=4 or dest.exists():
        raise ValueError("Supply a new folder and four projects in PT / PT wide / photo / photo wide order")
    data={}
    keys=("pt100","pt100-wide","photo","photo-wide")
    for k,d in zip(keys,inputs):
        if read(d,"design")["spec"]!=json.loads((Path(__file__).parent/"examples"/(k+".json")).read_text("utf8")):
            raise ValueError("Wrong sample "+k)
        data[k]=details(d)
    svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 136 116" font-family="Arial,sans-serif"><rect width="136" height="116" fill="white"/>'
    rows=[]
    for i,(k,title,nets) in enumerate([("pt100","PT100",["SP","SN"]),("photo","TIA",["PD_K","TIA_OUT"])]):
        a=data[k+"-D3"]=details(baseline/(k+"-D3"),True)
        b=data[k]
        svg+=drawing(a,4,7+i*54,title+" D3")+drawing(b,72,7+i*54,title+(" D9" if not i else " D7"))
        route=" · ".join(f'{n} {a["copper"][n]:.2f} → {b["copper"][n]:.2f}' for n in nets)
        rows.append(f'<tr><th>{title}</th><td>−{100*(1-b["area"]/a["area"]):.1f}%</td><td>{route}</td><td>{a["vias"]} → {b["vias"]}</td><td>{a["spacing"]:.3f} → {b["spacing"]:.3f}</td><td>{a["headroom"]:.1f} → {b["headroom"]:.1f}</td></tr>')
    svg+='</svg>'
    dest.mkdir(parents=True)
    cards=[]
    for k,d in zip(keys,inputs):
        q=data[k]
        copytree(d,dest/k)
        plan=read(d,"design")
        a=plan["analog"]
        mode=(f'四线 PT100 · {a["reference_ohm"]} Ω · {plan["spec"]["notch_hz"]} Hz 陷波' if k.startswith("pt")
              else f'光电 · {a["transimpedance_ohm"]/1000:g} kΩ / {a["feedback_nf"]} nF · {plan["spec"]["bandwidth_hz"]} Hz')
        cards.append(f'''<article><h3>{mode}</h3><a href="{k}/pcb-reopen.png"><img src="{k}/pcb-reopen.png" alt="{k} 原生复开截图"></a>
        <p>{q["width"]} × {q["height"]} mm　{q["size"]} 件 · {q["nets"]} 网 · {q["gates"]} 项通过</p>
        <p>持续发送估算 {q["power"]:.1f} mW，U7 结温估算 {q["hot"]:.1f} ℃，距降额上限 {q["headroom"]:.1f} K。</p>
        <a href="{k}/report.html">验收报告</a><a href="{k}/schematic.png">原理图</a><a href="{k}/eda/{escape(q["project"])}">工程入口</a><a href="{k}/bench.csv">实测表</a><a href="{k}/firmware/README.md">烧录与读数</a></article>''')
    (dest/"comparison.svg").write_text(svg,encoding="utf8")
    (dest/"evidence.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    html=f'''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>双板方案评审 · 精密采集板</title><style>
    body{{font:16px/1.7 system-ui;color:#183849;max-width:1020px;margin:40px auto;padding:0 16px;background:#f5f7f9}}
    img{{width:100%;display:block}}section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(390px,100%),1fr));gap:18px}}article{{background:white;padding:18px}}a{{color:#12695c;margin-right:1em}}table{{width:100%;background:white;border-collapse:collapse}}td,th{{padding:10px;text-align:left;border-bottom:1px solid #d7e0e3}}small{{color:#546674}}h3{{margin-top:0}}strong{{color:#93461a}}</style>
    <small>STM32F030 · RS-485 / Modbus RTU · 5 V</small><h1>四线测温与微弱光电流采集</h1>
    <p><strong>工程验证完成，未量产放行。</strong> 四个独立工程均已在嘉立创复开，原理图与 PCB 网表一致，PCB DRC 0、未布线 0。固件只做编译和指令仿真，未烧板。仅限外部隔离的同地短线台架。</p>
    <h2>同一比例下的布局变化</h2><p>左列为 D3，右列为紧凑版。绿色为采集，蓝色为主控，棕色为通信，紫色为电源。灰圈标出螺钉禁放区。占用率按本体和焊盘外接矩形面积之和除以扣去四个禁放圈的面积计算。</p>
    <img src="comparison.svg" alt="两类采集板前后布局"><div style="overflow:auto"><table><tr><th>板型</th><th>板面积</th><th>关键网络总铜长 mm</th><th>过孔</th><th>异网线距 mm</th><th>U7 裕量 K</th></tr>{''.join(rows)}</table></div>
    <p>光电输入为连接器让出装配空间，PD_K 增长约 0.15 mm，仍低于 9.5 mm 门槛。结温采用相同热阻假设，缩板后需复测互热、局部环境和地铜散热。D3 原报告工艺证据不完整，按新版坐标匹配复查两份旧导出通过，原文件保留。<a href="evidence.json">查看复查依据与数值</a></p>
    <h2>工程及变体</h2><p>打开前请完整解压并保留 eda 子目录。点击图片查看复开原图。</p><section>{''.join(cards)}</section>
    <h2>实测优先项</h2><p>标准测温方案总预算约 2.086 ℃，距 2.1 ℃ 仅约 0.014 ℃。优先测四线标准电阻、偏置时序及探头自热。光电宽量程版需重点检查稳压器温升、暗电流、反馈阶跃与 30 Hz 衰减。两种电路均需在通信静默和满载时比较噪声。</p></html>'''
    (dest/"index.html").write_text(html,encoding="utf8")


if __name__=="__main__":
    publish(*map(Path,sys.argv[1:]))

