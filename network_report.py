"""Offline engineering review for analog networks."""
from html import escape


def render(plan, output, status):
    def link(path,label):
        if (output/path).is_file():
            return f'<a href="{escape(path)}">{escape(label)}</a>'
        return ""
    def table(headers,rows):
        cols = "".join(f"<th>{escape(k)}</th>" for k in headers)
        body = "".join("<tr>"+"".join(f"<td>{escape(str(v))}</td>" for v in r)+"</tr>" for r in rows)
        return f"<table><thead><tr>{cols}</tr></thead><tbody>{body}</tbody></table>"
    def section(title,content):
        return f"<section><h2>{escape(title)}</h2>{content}</section>"
    a,b,t = plan["analog"],plan["board"],plan["thermal"]
    title = escape(plan["name"])
    state = ("仅完成规格核算" if status["without_eda"] else
             "工程与导出检查通过" if status["verified"] else "工程验收未通过")
    links = "".join(link(path,label) for path,label in [
        ("design.json","规格与选型"),("agent-trace.json","工具记录"),("release.json","检查记录"),
        ("bench.csv","实测记录表"),("bom.csv","BOM"),("layout-check.json","布局"),
        ("process-check.json","工艺"),("manufacturing-check.json","尺寸与孔位")])
    if status["verified"]:
        links += link(next((output/"eda").glob("*.eprj3")).relative_to(output).as_posix(),"LCEDA 工程")
        links += link("gerber.zip","Gerber")+link("pick-and-place.csv","贴装坐标")
    page = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>{title} · 模拟调理</title><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{background:#f3f6f6;color:#163b40;font:16px/1.6 system-ui;margin:auto;max-width:1000px;padding:30px 16px}}
section{{background:white;padding:16px 24px;margin:20px auto;overflow:auto;border-radius:10px}}
table,img{{width:100%}}td,th{{text-align:left;padding:6px;border-bottom:1px solid #dce7e7}}
h2{{font-size:20px}}a{{display:inline-block;color:#00695f;margin-right:18px}}strong{{color:#a43b12}}</style>
<main><p>{state} · 台架待测 · 未放行生产</p>
<h1>{title} · {escape(a["chain"])}</h1>
<p>{b["width_mm"]} × {b["height_mm"]} mm　估算耗散 {t["board_mw"]:.4g} mW　热点 {t["hotspot_c"]:.3f} °C</p>
<p>{escape(a["interface"])}</p><strong>{escape(status.get("error",""))}</strong><nav>{links}</nav>"""
    page += section("方案搜索",table(["结构","料值组合","电热可行","每组角点","限制"],
        [(r["structure"],r.get("examined","—"),r.get("feasible","—"),r.get("corners_per_bom","—"),
          r.get("error") or "、".join(r["rejected_checks"])) for r in plan["search"]["structures"]])+
        "<p>R、C 为串联，r、c 为当前位置对地支路，A 为同相放大，B 为缓冲。先筛电热，再校验布局。</p>")
    page += section("标称传输 · "+a["unit"],table(["频率 Hz","下限","标称幅值","上限"],
        [(q["hz"],q["min_gain"],f"{v:.6g}",q["max_gain"]) for v,q in zip(a["nominal_gain"],a["targets"])]))
    page += section("器件",table(["位号","嘉立创料号","标称值","引脚网络"],
        [(r,code,f"{plan['values_si'][r]:g} "+("Ω" if r.startswith("R") else "F")
          if r in plan["values_si"] else "—","　".join(f"{k} {v}" for k,v in pins.items()))
         for r,code,x,y,pins,*_ in plan["parts"]]))
    for title,domains in [("电气与热估算",("electrical","thermal")),("工程、布局与工艺",("process","布局"))]:
        rows = [(g["name"],f"{g['value']:.7g}",g["limit"],g["unit"],f"{g['margin']:.5g}")
                for g in status["gates"] if g["domain"] in domains]
        if rows:
            page += section(title,table(["检查","结果","限值","单位","裕量"],rows))
    for file,label in [("schematic.png","原理图"),("pcb-reopen.png","移出后复开 PCB")]:
        if (output/file).exists():
            page += section(label,f'<img src="{file}" alt="{label}">')
    return page + section("假设与待验项","".join(f"<p>{escape(n)}</p>" for n in status["notes"]) +
        "".join(f'<a href="{escape(url)}">{escape(label)}</a>' for label,url in status["sources"].items()))+"</main></html>"

