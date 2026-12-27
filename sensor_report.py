"""Offline review and bench handoff for the two precision sensor topologies."""
from html import escape
import json
from pathlib import Path
from urllib.parse import quote, urlsplit


DOMAINS = {"electrical": "电气", "thermal": "热设计", "process": "工艺"}
TERMS = {
    "probe": "探头误差", "self_heat": "周期峰值自热", "adc_fs": "转换器满量程误差",
    "quantization": "量化", "reference_tolerance": "参考电阻初差", "reference_tc": "参考电阻温漂",
    "noise_3sigma": "噪声 3σ", "leakage_pullup": "漏电与上拉", "reference_trace": "参考串阻",
    "parasitic_allowance": "寄生预留", "diode_dark": "暗电流", "optical_drift": "响应度温漂",
    "leakage": "漏电与偏置电流", "rf": "反馈电阻误差", "opa_offset": "运放失调",
    "adc_load": "ADC 输入负载", "adc_gain": "ADC 增益", "adc_offset_inl_quantization": "失调、非线性与量化",
    "residual_allowance": "残余误差预留", "shot": "散粒噪声", "feedback": "反馈电阻",
    "output_r": "输出电阻", "opa_current": "运放电流", "opa_voltage": "运放电压",
    "low_frequency_allowance": "低频预留", "reference_allowance": "基准预留", "adc_typ": "ADC 典型值",
}


def _e(value):
    return escape(str(value))


def _n(value):
    return f"{value:.7g}" if isinstance(value, (float, int)) else _e(value)


def _link(path, label):
    return f'<a href="{quote(path)}">{_e(label)} ↗</a>'


def _files(output):
    groups = {
        "工程与制造": {p.relative_to(output).as_posix(): "嘉立创工程 EPRJ3" for p in (output/"eda").glob("*.eprj3")},
        "设计与台架": {"design.json":"输入与计算", "adc-config.json":"ADC 配置", "bench.csv":"实测记录表",
                     "firmware/":"固件目录", "agent-trace.json":"工具调用记录"},
        "校验证据": {"eda-check.json":"原理图与网表", "pcb-check.json":"布线与 DRC", "reopen-check.json":"移出后复开",
                     "layout-check.json":"布局与装配净空","pcb-reopen.png":"重开预览","format-check.json":"文件格式", "pcb-format-check.json":"PCB 格式",
                     "manufacturing-check.json":"制造核对", "process-check.json":"工艺核对",
                     "release.json":"验收状态", "sha256.json":"SHA-256 摘要"},
    }
    groups["工程与制造"].update({"bom.csv":"BOM", "gerber.zip":"Gerber 审查包", "pick-and-place.csv":"贴装坐标"})
    for p in sorted((output/"firmware").glob("*")):
        if p.is_file() and p.suffix.lower() in (".md", ".pdf", ".hex", ".bin", ".elf", ".csv"):
            groups["设计与台架"][p.relative_to(output).as_posix()] = p.name
    result = ""
    for name, items in groups.items():
        links = "".join(_link(key, label) for key,label in items.items() if (output/key).exists())
        if links:
            result += f"<div><h3>{name}</h3><div class='links'>{links}</div></div>"
    return result


def _op(gate):
    label = gate["name"].strip()
    if label.endswith(("≤","≥","=")):
        return label[:-1].rstrip(), label[-1]
    delta = gate["value"] - gate["limit"]
    return label, "≥" if delta * gate["margin"] > 0 else "≤"


def _routes(output, board):
    """Display editor readback, without reclassifying software acceptance."""
    try:
        record = json.loads((output/"pcb-check.json").read_text(encoding="utf-8-sig"))
    except (OSError,ValueError):
        return ""
    if not isinstance(record,dict) or not isinstance(record.get("analogLengths"),dict):
        return ""
    rows = []
    for name, limit in board.get("max_route_mm", {}).items():
        length = record["analogLengths"].get(name)
        if isinstance(length,(int,float)):
            mm = length*.0254
            rows.append(f"<tr><th scope='row'>{_e(name)}</th><td>{mm:.3f}</td>"
                        f"<td>{limit:.3f}</td><td>{limit-mm:.3f}</td></tr>")
    if not rows:
        return ""
    return f"""<details><summary>展开关键网络线长 · {len(rows)} 个网络</summary>
    <p>按 PCB 初检记录的网络总线长从 mil 换算为 mm，包含分支。</p>
    <div class="scroll"><table><thead><tr><th>网络</th><th>读回 mm</th><th>上限 mm</th><th>裕量 mm</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div></details>"""


def _gates(gates):
    rows, cards, options = [], [], []
    for key in dict.fromkeys([*DOMAINS, *(g["domain"] for g in gates)]):
        group = [g for g in gates if g["domain"] == key]
        passed = sum(g["margin"] >= 0 for g in group)
        name = _e(DOMAINS.get(key, key))
        state = "bad" if passed < len(group) else "good" if group else "idle"
        count = f"{passed} / {len(group)} 通过" if group else "未核验"
        cards.append(f'<div class="{state}">{name}<strong>{count}</strong></div>')
        if not group:
            continue
        options.append(f'<option value="{_e(key)}">{name}</option>')
        for g in group:
            label, op = _op(g)
            ok = g["margin"] >= 0
            rows.append(f"""<tr data-domain="{_e(key)}" data-ok="{int(ok)}">
              <td class="{'good' if ok else 'bad'}">{'通过' if ok else '失败'}</td>
              <th scope="row"><small>{name}</small>{_e(label)}</th>
              <td>{_n(g['value'])}</td><td>{op} {_n(g['limit'])}</td><td>{_n(g['margin'])}</td>
              <td>{_e(g['unit'])}</td><td>{_e(g['source'])}</td></tr>""")
    return f"""<div class="cards">{''.join(cards)}</div>
    <p>电气与热设计按模型筛查。工艺依据导出文件和编辑器记录。裕量小于零表示超限，判定采用计算值，表内数值按有效位显示。</p>
    <div class="controls" hidden><select aria-label="筛查类别"><option value="">全部类别</option>{''.join(options)}</select>
    <input type="search" aria-label="查找检查项或依据" placeholder="查找项目或依据">
    <label><input type="checkbox"> 只看失败</label><output aria-live="polite"></output></div>
    <div class="scroll"><table id="checks"><thead><tr><th>判定</th><th>检查项</th><th>核算值</th><th>门限</th>
    <th>裕量</th><th>单位</th><th>依据</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"""


def _candidates(plan, rtd):
    a = plan["analog"]
    rows = []
    for c in plan["candidates"]:
        if rtd:
            name = f'R1 · {_n(c["reference_ohm"])} Ω'
            selected = c["reference_ohm"] == a["reference_ohm"]
        else:
            name = f'R1 · {_n(c["rf_ohm"]/1000)} kΩ　C1 · {_n(c["cf_nf"])} nF'
            selected = (c["rf_ohm"], c["cf_nf"]) == (a["transimpedance_ohm"], a["feedback_nf"])
        failed = "。".join(f'{_e(_op(g)[0])} {_n(g["value"])} {_e(g["unit"])}，裕量 {_n(g["margin"])}'
                          for g in c["failed"])
        state, label = ("bad","淘汰") if failed else ("good","选用") if selected else ("idle","可用")
        rows.append(f'<tr><td>{name}</td><td class="{state}">{label}</td><td>{failed or "满足选型约束"}</td></tr>')
    intro = "满足条件后优先选较小的参考阻值，减小每码电阻步长。" if rtd else "先选可行的最大跨阻值，再选该阻值下可行的最大反馈电容。"
    return f"""<p>{intro}</p><div class="scroll"><table><thead><tr><th>候选器件</th>
    <th>选型</th><th>计算依据</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"""


def _bars(title, terms, unit):
    peak = max(terms.values()) or 1
    bars = "".join(
        f'<div class="term"><span>{_e(TERMS.get(key,key))}</span>'
        f'<span class="rail"><i style="width:{100*value/peak:.4f}%"></i></span><b>{_n(value)}</b></div>'
        for key,value in sorted(terms.items(), key=lambda pair:-pair[1]))
    return f'<div><h3>{title} · {unit}</h3>{bars}</div>'


def _budget(plan, rtd):
    a = plan["analog"]
    if rtd:
        chart = _bars("绝对误差分项", a["error_terms_c"], "°C")
        rows = "".join("<tr>"+"".join(f"<td>{_n(v)}</td>" for v in row)+"</tr>"
                       for row in plan["transfer"])
        other = f"""<div><h3>标准电阻对照 · 理想值</h3><div class="scroll"><table><thead>
        <tr><th>设定 °C</th><th>电阻 Ω</th><th>15 位码</th><th>反算 °C</th></tr></thead>
        <tbody>{rows}</tbody></table></div>
        <p>最小参考压降 {_n(a['min_vref_v'])} V，最差温度步长 {_n(a['worst_lsb_c'])} °C/码。
        探头峰值功耗 {_n(a['peak_rtd_mw'])} mW，平均功耗 {_n(a['average_rtd_mw'])} mW。</p></div>"""
    else:
        chart = _bars("未扣暗直流误差分项", a["raw_dc_error_terms_na"], "nA")
        other = _bars("噪声分项", a["noise_terms_uv_rms"], "µV RMS")
    return f"""<p>各图独立缩放，最长条表示该图最大分项。直流误差按绝对值相加，包含 3 倍估算噪声。</p>
    <div class="columns">{chart}{other}</div>"""


def _hardware(plan):
    c = plan.get("controller")
    if not c:
        return ""
    plugs = []
    for ref, _, _, _, pins, *_ in plan["parts"]:
        if ref.startswith("J"):
            names = "　".join(f"{_e(n)} · {_e(net)}" for n,net in pins.items())
            plugs.append(f"<li><b>{_e(ref)}</b>　{names}</li>")
    return f"""<h3>供电与通信</h3><p>{_n(c['supply_v'])} V 输入，经 LDO 供电。
    {_e(c['mcu'])} 通过 SWD 下载，RS-485 使用 {_e(c['protocol'])}，
    {_n(c['baud'])} baud，站号 {_n(c['address'])}。请按原理图核对排针方向，断电接线。</p>
    <ul>{''.join(plugs)}</ul><p>以上为设计配置。固件下载、总线互通与连续采样仍需样机验证。</p>"""


def render(plan, output: Path, status):
    """Return an offline HTML document. Only existing artifacts get local links."""
    a, s, adc, b = (plan[key] for key in ("analog", "spec", "adc", "board"))
    rtd = plan["input"] == "pt100"
    title = ("四线制 PT100 温度" if rtd else "光电二极管电流") + ("采集仪表" if plan.get("controller") else "采集前端")
    if rtd:
        chain = "四线探头 → MAX31865 比率转换 → SPI"
        metrics = [("测温范围",f"{s['temp_min_c']:g} 至 {s['temp_max_c']:g}", "°C"),
                   ("单次采样目标",s["rate_sps"],"SPS"), ("峰值自热估算",a["peak_heat_c"],"°C"),
                   ("总误差估算",a["error_c"],"°C")]
        summary = (f"参考电阻 {a['reference_ohm']} Ω，偏置电流 {a['current_ma'][0]:.3f}–{a['current_ma'][1]:.3f} mA。"
                   f"{adc['notch_hz']} Hz 陷波，偏置时长上限 {a['on_ms']} ms，占空比 {a['duty']:.2%}。")
    else:
        chain = "外接 BPW34 → OPA320 跨阻放大 → ADS1115 差分采样 → I²C"
        metrics = [("最大光电流",s["photo_max_na"],"nA"), ("模拟带宽目标",s["bandwidth_hz"],"Hz"),
                   ("输入等效噪声估算",a["noise_na_rms"],"nA RMS"), ("未扣暗误差估算",a["raw_dc_error_na"],"nA")]
        summary = (f"跨阻 {a['transimpedance_ohm']/1000:g} kΩ，反馈电容 {a['feedback_nf']} nF。"
                   f"模拟带边损失 {a['passband_loss_db']:.4g} dB，动态范围估算 {a['dynamic_range_db']:.2f} dB。"
                   f"ADC 设置 {adc['rate_sps']} SPS，实测速率需计入单次触发及通信开销。")
    if plan.get("controller"):
        chain += " → STM32 → RS-485"
    figures = "".join(f"<div>{label}<strong>{value:.5g} <em>{unit}</em></strong></div>"
                      if not isinstance(value,str) else f"<div>{label}<strong>{value} <em>{unit}</em></strong></div>"
                      for label,value,unit in metrics)
    if status.get("error") or any(g["margin"] < 0 for g in status["gates"]):
        state, phase = "bad", "验收失败"
    elif status["without_eda"]:
        state, phase = "idle", "仅完成规格核算"
    elif status["verified"]:
        state, phase = "good", "软件验收通过"
    else:
        state, phase = "bad", "软件验收未通过"
    warning = f'<p class="alert">{_e(status["error"])}</p>' if status.get("error") else ""
    if state == "bad":
        warning += '<p class="alert">本次输出仅供排查，禁止使用其中的制造文件投板。</p>'
    images = "".join(f'<a href="{path}"><img src="{path}" alt="{name}">{name} · 打开原图 ↗</a>'
                     for path,name in (("schematic.png","原理图"),("pcb.png","PCB")) if (output/path).is_file())
    notes = "".join(f"<li>{_e(item)}</li>" for item in status["notes"])
    sources = "".join(f'<a href="{_e(url)}">{_e(name)} ↗</a>' for name,url in status["sources"].items()
                      if urlsplit(url).scheme in ("http","https"))
    tests = "".join(f"<tr><th scope='row'>{_e(test)}</th><td>{_e(method)}</td><td>{_e(criteria)}</td></tr>"
                    for test, method, criteria in plan["bench"])
    bench = _link("bench.csv","填写台架记录") if (output/"bench.csv").is_file() else ""
    return f"""<!doctype html>
    <html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{title} · {_e(plan['name'])}</title><style>{STYLE}</style></head>
    <body><main>
    <header><div class="line"><span>精密传感器工程审查　/　{_e(plan['name'])}</span>
    <b class="{state}">{phase}</b></div><h1>{title}</h1><p>{chain}</p>
    <div class="figures">{figures}</div></header>
    <div class="scope"><b>未实测 · 未放行量产</b>　{_e(plan['scope'])}</div>{warning}
    <nav><a href="#board">工程文件</a><a href="#choice">器件选型</a><a href="#limits">验收明细</a>
    <a href="#bench">台架复测</a><a href="#notes">假设与资料</a></nav>
    <section id="board"><h2>工程文件</h2><p>设计板框 {_n(b['width_mm'])} × {_n(b['height_mm'])} mm，
    {len(b['placement_mm'])} 个器件。{summary}</p>
    <div class="files">{_files(output)}</div>
    {'<p>请整目录保留 eda 内的工程及关联文件。选择下方预览可打开原图。</p>' if images else ''}
    <div class="columns preview">{images}</div>{_hardware(plan)}{_routes(output,b)}</section>
    <section id="choice"><h2>器件选型</h2>{_candidates(plan,rtd)}
    <h2>误差预算</h2>{_budget(plan,rtd)}</section>
    <section id="limits"><h2>验收明细</h2>{_gates(status['gates'])}</section>
    <section id="bench"><div class="line"><h2>台架复测</h2>{bench}</div>
    <p>以下均为待测项。保留仪器编号、环境、校准状态、原始读数及时间戳，记录偏差与复测结论。</p>
    <div class="scroll"><table><thead><tr><th>项目</th><th>操作与记录</th><th>验收标准</th></tr></thead>
    <tbody>{tests}</tbody></table></div></section>
    <section id="notes"><h2>设计假设与限制</h2><ol>{notes}</ol>
    <h2>参考资料</h2><div class="links">{sources}</div></section>
    </main><script>{SCRIPT}</script></body></html>"""


STYLE = """
:root{--ink:#142f40;--muted:#4e6876;--accent:#006b64;--rule:#d8e4e6;--fail:#a42a26}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);background:#edf3f4;font:16px/1.7 system-ui,'Microsoft YaHei',sans-serif;
  font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1180px;margin:auto;padding:36px 2.5% 70px}
header,section{padding:28px 3.6%}
header{background:#113549;color:white;border-radius:16px 16px 0 0}
.line,nav,.controls,.links{display:flex;gap:10px 20px;align-items:center;flex-wrap:wrap}
.line{justify-content:space-between}
header .line{color:#b8dadd;font-size:.92rem;letter-spacing:.04em}
header b{border-radius:5px;background:white;padding:3px 10px}
h1,h2,h3{line-height:1.35}
h1{margin:22px 0 5px;font-size:clamp(1.8rem,4vw,2.65rem)}
p{margin:8px 0 16px;color:var(--muted)}
header p{color:#e0f0f4}
h2{margin:0 0 12px;font-size:1.42rem}
*+h2{margin-top:34px}
h3{font-size:1rem;margin:0 0 12px}
section{background:white;margin:16px 0;border-radius:12px;border:1px solid var(--rule)}
a{color:var(--accent);text-underline-offset:4px;text-decoration-thickness:1px}
a:hover{color:#1748aa}
summary{cursor:pointer;color:var(--accent);font-weight:600}
.scope,.alert{background:#fff2d9;color:#69450b;padding:12px 3.6%;border-radius:0 0 12px 12px}
.alert{background:#fce6e4;color:var(--fail);border-radius:8px;white-space:pre-wrap}
nav{margin:22px 0 0;padding:0 4px;font-weight:600}
.figures,.columns,.files,.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px 3%}
.figures{grid-template-columns:repeat(4,minmax(0,1fr));padding-top:20px;border-top:1px solid #3f6170;color:#bfdae1}
strong{display:block;font-size:1.3rem}
header strong{color:#fff;font-size:clamp(1.35rem,2.4vw,1.9rem)}
em{font-size:.88rem;font-style:normal;color:inherit;font-weight:500}
.files,.cards{grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.files>div,.cards>div{padding:16px;background:#f2f7f8;border-radius:9px}
.files:has(>div:only-child){grid-template-columns:1fr}
.links{font-size:.94rem;gap:8px 16px}
.preview{margin-bottom:18px}
.preview a{display:flex;flex-direction:column;align-items:center}
img{width:100%;height:auto;flex:1;object-fit:contain;border:1px solid var(--rule);border-radius:5px;margin-bottom:8px}
ul,ol{padding-left:1.45em;margin-bottom:0}
li{margin-bottom:12px}
li::marker{color:var(--accent);font-weight:700}
.good{color:var(--accent);font-weight:700}
.bad{color:var(--fail);font-weight:700}
.idle,small{color:var(--muted)}
small{display:block;font-weight:400}
.term{display:grid;grid-template-columns:1.1fr 1fr .8fr;gap:10px;padding:4px 0;align-items:center;font-size:.91rem}
.term b{text-align:right}
.rail{display:block;height:8px;border-radius:3px;background:#e4eff1}
i{display:block;background:#17837c;border-radius:3px;height:100%}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:.93rem}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--rule);vertical-align:top}
thead{background:#eef5f6;color:#385567}
tbody tr:hover{background:#f4f9fa}
#choice table{min-width:412px}
#checks{min-width:830px}
#checks :is(td,th):nth-child(n+3):nth-child(-n+5){text-align:right;white-space:nowrap}
#checks tr[data-ok="0"]{background:#fff2ef}
#checks td:first-child,#choice td:nth-child(2){white-space:nowrap}
#checks tr>:nth-child(2){width:22%}
#checks td:last-child{color:#4c6370;font-size:.89rem;width:30%}
#bench table{min-width:650px}
#bench tr>:first-child{width:17%}
#bench tr>:last-child{width:40%}
.controls{margin-bottom:14px}
[hidden]{display:none!important}
select,input{font:inherit;color:inherit;accent-color:var(--accent)}
select,input[type="search"]{max-width:100%;background:white;border:1px solid #9bb3bd;border-radius:6px;padding:6px 10px}
output{color:var(--muted);margin-left:auto}
@media(max-width:800px){
 main{padding:12px 3%}
 .figures{grid-template-columns:repeat(2,minmax(0,1fr))}
 .files,.columns{grid-template-columns:100%}
 .cards>div{padding:10px}
 .cards strong{font-size:1rem}
 .controls{gap:10px}
 header,section{padding:20px 4%}
}
@media(max-width:520px){.cards{grid-template-columns:100%}.cards strong{display:inline;margin-left:12px}}
@media print{
 @page{size:A4;margin:13mm}
 body{background:white;font-size:10pt}
 main,header,section{padding:0;margin:0;border:none}
 header,header strong,header p,header .line,.figures{background:white;color:var(--ink)}
 .figures{padding:8px 0}
 strong,header strong{font-size:13pt}
 section{padding-top:20px}
 h2,h3{break-after:avoid}
 tr,li,.term,.cards,.preview{break-inside:avoid}
 .scroll{overflow:visible}
 #checks,#choice table,#bench table{min-width:0;font-size:8.5pt}
 #checks td:last-child{font-size:8pt;width:23%}
 th,td{padding:5px}
 nav,.controls{display:none}
 #checks tr[hidden]{display:table-row!important}
 .files,.cards{grid-template-columns:repeat(3,minmax(0,1fr))}
 .columns{grid-template-columns:repeat(2,minmax(0,1fr))}
 .term,.links{font-size:9pt}
 .rail,i{print-color-adjust:exact}
}
"""


SCRIPT = """
const controls = document.querySelector('.controls');
const category = controls.querySelector('select');
const search = controls.querySelector('[type=search]');
const failedOnly = controls.querySelector('[type=checkbox]');
const rows = [...document.querySelectorAll('#checks tbody tr')];
function filterGates() {
  const term = search.value.trim().toLowerCase();
  let count = 0;
  for (const row of rows) {
    row.hidden = (category.value && row.dataset.domain !== category.value)
      || (failedOnly.checked && row.dataset.ok === '1')
      || !row.textContent.toLowerCase().includes(term);
    if (!row.hidden) count++;
  }
  controls.querySelector('output').textContent = '显示 ' + count + ' / ' + rows.length + ' 项';
}
controls.addEventListener('input', filterGates);
filterGates();
controls.hidden = false;
"""
