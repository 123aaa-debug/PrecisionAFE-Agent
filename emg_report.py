"""Self-contained local design review index with links to native evidence."""
import json
from html import escape


def render(output,plan,status):
    a, adc, b, t = (plan[key] for key in ("analog","adc","board","thermal"))
    s = plan["spec"]
    evidence = ""
    if status["verified"]:
        pcb = json.loads((output/"pcb-check.json").read_text("utf8"))
        copper=json.loads((output/"copper-check.json").read_text("utf8"))
        rows = []
        for i in range(1,6):
            lp,ln,ap,an = [pcb["lengths"][prefix+str(i)+leg] for prefix in ("IN","CH") for leg in "PN"]
            rows.append(f"<tr><td>J{i}</td><td>R{14+2*i} / R{15+2*i}</td><td>C{38+i}</td>"
                        f"<td>{18-2*i} / {17-2*i}</td><td>{lp:.2f} / {ln:.2f}</td><td>{ap:.2f} / {an:.2f}</td></tr>")
        fmt = escape("、".join(status["strict_format_issues"]) or "无")
        evidence = f"""
        <section><h2>工程回读与制造数据</h2>
        <p>90 个器件，其中 26 个电阻、43 个电容和 3 个指示灯均为 0805。原理图与 PCB 全网表一致。复开后 PCB DRC 0 项，未布线 0 条。
        4 层铜、矩形外轮廓、4 个 Ø3.2 mm 安装孔、10 个 Ø1.3 mm 插座定位孔与 90 个位号的坐标、面别及角度通过核对。</p>
        <nav><a href="eda/EMG5-Direct.eprj3">打开工程</a><a href="bom.csv">BOM</a>
        <a href="gerber.zip">Gerber 审查版</a><a href="pick-and-place.csv">贴片坐标</a>
        <a href="manufacturing-check.json">制造核对</a><a href="reopen-check.json">复开记录</a></nav>
        <h2><a href="assembly.html">交互装配图与通道定位 ↗</a></h2>
        <p>PCB 从空白板导入经核对的 71 个网络，四层依次为器件与信号、GND、3.3 V、辅助信号。
        顶部左侧为电源，右侧为数字控制和无线接口。插座在下沿，从顶面左至右为 J5 到 J1。下排孔距底边约 20.19 mm。
        仅主要接口和芯片保留板面位号，其他位号可在装配图搜索。器件参考点和角度以贴片坐标为准。</p>
        <a href="pcb.png"><img src="pcb.png" alt="PCB 编辑器预览"></a>
        <h2>五路输入布线</h2><p>20 个输入网络在顶层锁定，输入过孔数为 0。滤波后至 U7 的正负线长差最大 {max(copper["post_filter_pair_difference_mm"]):.3f} mm。
        插座两侧同号焊盘引出方式不同，插座端走线长度不对称，须实测共模转差模与串扰。表内为网络总铜长，包含同号双焊盘的连接段。单位为 mm。</p>
        <table><tr><th>输入</th><th>正 / 负</th><th>差分电容</th><th>U7 正 / 负脚</th><th>座至电阻 + / −</th><th>滤波至 ADC + / −</th></tr>
        {''.join(rows)}</table><p><a href="copper-check.json">保存后铜层检查</a> · <a href="pcb-check.json">走线记录</a> · <a href="eda-check.json">网表与原理图检查</a></p></section>
        <section><h2>投板前待审</h2><p>原理图保留 {status["schematic_open_pin_count"]} 个已登记的悬空脚，含 U9 复位脚、U7 未用通道及 USB 外壳。须复核上电复位和屏蔽处理。旧版 P1–P3 部分标注较密，请放大审图。插座属性匹配提示 {len(status["jack_warnings"])} 项。
        严格格式检查未通过的文件为 {fmt}。单页缺省画布和跨文件引用提示单列在检查详情中。<a href="format-check.json">检查详情</a></p>
        <p>根据导出的过孔钻孔和顶层钢网开窗外框，筛出 {len(status["via_paste_review_mm"])} 处疑似盘中孔。板厂仍需确认焊膏和阻焊工艺。
        原工程的文字和属性不一致处按标注统一为 R7/R11 22 Ω、R12 1 MΩ、R14 10 Ω、U2 10 µH，请按原实物核实。U3 的 EN 与 VOUT 同网，未单独引出控制脚，需验证低电压冷启动。核实 0805 电容在偏压下的有效容量、U2 饱和电流、U3 供货和线束通断。<a href="release.json">审查项</a></p>
        <p>用隔离信号源逐路检查相位、削顶、通道串扰、短路噪声及 50 Hz 干扰。记录无线开关及升压负载变化前后的频谱，
        核对实测采样节拍、电池低压时的稳压余量和满载温升。未取得实测记录，不放行量产。</p></section>
        <section><h2>原理图</h2><nav>{''.join(f'<a href="P{i}.png">P{i} · {name}</a>' for i,name in enumerate(['供电','ADS1298','主控','五路直连'],1))}</nav>
        <a href="P4.png"><img src="P4.png" alt="五路直连与参考电极"></a></section>"""
    phase = "已完成软件核验 · 待工程审查" if status["verified"] else "仅规格计算"
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>EMG 05 · 直连版工程审查</title><style>
    body{{background:#edf1f0;color:#14302e;font:16px/1.72 system-ui;margin:0}}main{{max-width:1050px;margin:auto;padding:40px 4%}}
    header,section{{padding:26px 4%;margin-bottom:18px;border-radius:12px;background:white}}header{{background:#073e40;color:white}}
    h1,h2{{line-height:1.3;margin:10px 0}}small{{letter-spacing:2px;color:#96e3cb}}b{{color:#ffd89d}}
    article,nav{{display:flex;gap:16px;flex-wrap:wrap}}article div{{flex:1;min-width:155px}}strong{{font-size:24px;display:block}}
    img{{display:block;width:100%;margin-top:20px}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
    th,td{{padding:8px;text-align:left;border-bottom:1px solid #c7dcd9}}a{{color:#08625c}}section{{overflow:auto}}
    </style><main><header><small>EMG 05   /   DIRECT   ·   REV C</small>
    <h1>五路肌电模拟器采集主控</h1><p>{phase}　·　<b>未放行量产</b></p><p>{plan["scope"]}</p>
    <article><div>板框最大尺寸<strong>{b["width_mm"]} × {b["height_mm"]} mm</strong></div>
    <div>每通道设定<strong>{adc["rate_sps"]} SPS</strong></div><div>ADS1298 PGA<strong>× {a["gain_total"]}</strong></div>
    <div>LDO 估算结温<strong>{t["estimated_junction_c"]:.1f} °C</strong></div></article></header>
    <section><h2>验收证据</h2><p>数值模拟以最坏 RC 极点和三级滑动平均复算带边衰减，得到 {json.loads((output/"simulation.json").read_text("utf8"))["loss_db"]:.4f} dB。它检验理想滤波模型，未计入芯片噪声、寄生耦合、实际时钟和模拟器误差。无实测数据。</p>
    <nav><a href="simulation.json">时域模拟</a><a href="bench.csv">台架验收记录表</a></nav></section>
    <section><h2>信号与参考</h2><p>J1–J5 使用 PJ-313D。相邻插座中心距 10.922 mm，插座前端按封装图伸出板边约 2.45 mm。统一按焊盘 2 接正端，3 接负端，1 接公共参考。
    公共参考通过 R26 接 U7 的 RLDOUT，禁止当作地线。插头接点与焊盘的对应关系需用实物核实。旧线束接入前逐路核对极性。</p>
    <p>每臂 2.2 kΩ，差分电容 {a["rc_nf"]:.1f} nF。计入源阻抗和阻容正公差后，最低 RC 极点 {a["worst_rc_pole_hz"]:.0f} Hz。
    按 sinc³ 近似，{s["bandwidth_hz"]} Hz 处总损失估算 {a["estimated_band_loss_db"]:.3f} dB。此 RC 用于高频干扰抑制，需实测带外混叠。
    共模设计余量 {a["cm_margin_v"]:.3f} V。每帧 216 位，数据载荷 {adc["payload_bps"]/1000:.0f} kbit/s。</p>
    <p>热估算仅覆盖电池 {s["battery_max_v"]} V、3.3 V 端 {s["rail_load_ma"]} mA、环境 {s["ambient_c"]} °C、假设热阻 {s["ldo_theta_ja_c_w"]} °C/W 条件下的 LDO。
    损耗 {t["ldo_loss_w"]*1000:.1f} mW，距输入温度上限 {t["margin_c"]:.1f} °C。充电、升压和整板温升未验证。</p>
    <nav><a href="design.json">输入与计算</a><a href="adc-config.json">采样参数</a><a href="agent-trace.json">决策记录</a>
    <a href="https://www.ti.com/lit/ds/symlink/ads1298.pdf">TI ADS1298 数据手册</a></nav></section>{evidence}</main></html>"""
