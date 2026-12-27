"""Design review, separate numerical predictions and native evidence."""
import csv,json,math
from pathlib import Path
from html import escape
from eeg import PARTS
from process_audit import audit as process
from eeg_build import dump

def finish(plan,out,entry,geo,pcb,sch,mfg):
    with (out/'bom.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['Reference','LCSC / local key','MPN','Manufacturer','Package','Value','Connections by pin'])
        for ref,code,_,_,pins,*_ in plan['parts']:
            w.writerow([ref,code,*PARTS[code],', '.join(str(n)+'='+net for n,net in sorted(pins.items(),key=lambda k:int(k[0])))])
    report=process(out,plan)
    dump(out/'process-check.json',report)
    print('Process',report.get('error',''),[g for g in report['gates'] if g['margin']<0],flush=True)
    if not report['passed']:return False
    assembly(plan,out,pcb)
    render(plan,out,entry,geo,pcb,sch,mfg,report)
    return report['passed']

def model_only(plan,out):
    text=escape(json.dumps({k:plan[k] for k in ('spec','analog','adc','thermal','power','gates') if k in plan},indent=2))
    (out/'report.html').write_text('<meta charset="utf-8"><h1>EEG 08 · 仅计算，未生成工程</h1><pre>'+text+'</pre>',encoding='utf8')

def render(plan,out,entry,geo,pcb,sch,mfg,report):
    a=plan['analog'];s=plan['spec'];t=plan['thermal'];ad=plan['adc']
    gap=min(g['value'] for g in report['gates'] if '投影' in g['name'])
    count=sum(len(c['primitives']) for c in sch['localLibraryWarnings'])
    inputs=[length*.0254 for net,length in pcb['analogLengths'].items() if net.startswith('A') and net[1].isdigit()]
    rows=''.join(f'<tr><td>{r}</td><td>{PARTS[c][0]}</td><td>{PARTS[c][3]}</td><td>{c}</td><td>{PARTS[c][2]}</td></tr>'
                 for r,c,*_ in sorted(plan['parts'],key=lambda p:(p[0][0],int(p[0][1:]))))
    page=f"""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EEG 08 · 脑电模拟器采集板</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f2f5f6;color:#132e39;font:16px/1.75 system-ui,sans-serif}}
main{{max-width:1080px;margin:auto;padding:32px 16px}}header,section{{background:white;padding:24px 30px;margin-bottom:18px;border-radius:14px;overflow:auto}}
header{{background:#0c303c;color:#fff}}h1,h2{{line-height:1.3;margin:.45em 0}}h1{{font-size:clamp(24px,4vw,40px)}}
h2{{font-size:22px}}b,small{{color:#067769}}header small{{color:#84e0c9;letter-spacing:.12em}}a{{color:#00675c;margin-right:14px}}
img,svg{{display:block;width:100%;height:auto}}table{{border-collapse:collapse;width:100%;font-size:15px}}td,th{{padding:7px;border-bottom:1px solid #d7e3e4;text-align:left}}
aside{{padding:12px 16px;background:#fff4df;border-left:4px solid #be6b13;color:#713c0d}}summary{{cursor:pointer}}code{{background:#eaf1f1;padding:3px}}
</style><main><header><small>EEG 08　 /　 REV A　 ·　 SIMULATOR INTERFACE</small>
<h1>八通道脑电模拟器采集板</h1>ADS1299IPAGR　＋　STM32F405RGT6　　|　　{a['rate']} SPS / 通道　　|　　24 bit　　|　　PGA ×{a['gain']}
<p>56 × 40 mm　·　FR-4 四层　·　外部双路稳压供电　·　SPI2 / USART3 / SWD</p>
<aside>只接台架模拟器。板上没有人体隔离、防护或电极偏置驱动，禁止连接人体。未做样板实测。</aside></header>
<section><a href="eda/{entry.name}">打开立创工程</a><a href="schematic.png">原理图</a><a href="pcb-reopen.png">复开 PCB</a>
<a href="bom.csv">BOM</a><a href="gerber.zip">Gerber 与钻孔</a><a href="pick-and-place.csv">贴装坐标</a><a href="adc-config.json">寄存器</a>
<h2>装配定位 · 顶视</h2><p>按方焊盘识别排针 1 脚。图中位号用于装配，实际丝印保留通道、接口和芯片方向。</p>
<img src="assembly.svg" alt="装配位号图"></section>
<section><h2>接口与供电</h2><table><tr><th>接口</th><th>从 1 脚开始</th><th>约束</th></tr>
<tr><td>J1 · 2 mm</td><td>8−、8+、7−、7+ … 1−、1+</td><td>每对独立，模拟器提供共模与直流回路</td></tr>
<tr><td>J2 · 2.54 mm</td><td>+5 V、GND、GND、+3.3 V</td><td>分别 ±2% 与 ±3%，建议 ≥50 mA 与 ≥150 mA</td></tr>
<tr><td>J3 · 2.54 mm</td><td>TX、RX、GND、NRST</td><td>3.3 V UART，PB10 / PB11，8N1</td></tr>
<tr><td>J4 · 2.54 mm</td><td>SWDIO、SWCLK、GND、VTref</td><td>PA13 / PA14，VTref 只作目标电压检测</td></tr></table>
<p>J2 两路电源共地，同步升降。模拟输入和外部数字信号在供电稳定前保持低电平，避免反向供电。断电前先撤去激励。无板载稳压、反接保护或 USB 接口。</p>
<h2>信号与采样</h2>
<p>允许差模峰值 {s['peak_uv']} µV，直流差模偏置不超过 ±{s['offset_mv']} mV，共模 {s['common_mode_min_v']} 至 {s['common_mode_max_v']} V，源阻抗每端 ≤{s['source_ohm_per_leg']} Ω。每端串 {a['r']} Ω，跨输入对接 10 nF。直流耦合，未设置模拟高通。</p>
<p>按电阻 ±1%、电容 ±10%、时钟 ±2.5% 估算，RC 最低极点 {a['pole_min_hz']:.0f} Hz，{s['bandwidth_hz']} Hz 处 RC 与 sinc³ 合计衰减上界 {a['loss_db']:.3f} dB。基准按 4.5 V 减额 1%，再留 10% 满量程余量，剩余差模裕量 {a['span_margin_v']*1000:.2f} mV。按电源轨各留 0.3 V，共模裕量 {a['cm_margin_v']:.3f} V。标称每码 {ad['nominal_lsb_v']*1e9:.2f} nV，实际分辨能力取决于噪声。</p>
<p>ADS1299 用内部时钟和基准。PB12 至 PB15 分别为片选、时钟、MISO、MOSI，PC6 接 DRDY，PC7 驱动低有效复位。启动前保持复位，电源稳定后确认 VCAP1 超过 1.1 V 且已过 2¹⁸ 个 ADC 时钟，再按手册复位。先 SDATAC，配置 CONFIG1 / 2 / 3 为 {ad['CONFIG1']}、0xC0、0xE0，八路 CHnSET 均为 {ad['CH1SET_to_CH8SET']}，SRB 与偏置放大器关闭。待基准稳定并回读配置后用 START 命令及 RDATAC，舍弃启动过渡帧。</p>
<p>主控采用 16 MHz HSI，SPI2 模式 1，2 MHz。每次 DRDY 下降沿读取 27 字节，含 3 字节状态和八组有符号 24 位数据。按 1.9 MHz、20 µs 开销估计每帧还剩 {a['spi_free_us']:.0f} µs。串口建议名义 460800，16 MHz / 35 约 457143 bit/s，按每帧 32 字节、最低 450 kbit/s 估算剩余 {a['uart_free_bps']/1000:.0f} kbit/s。需实测 HSI 与接收端波特率误差。此处为固件接口约定，未提供烧录程序。</p></section>
<section><h2>功耗与温升预算</h2><p>最高环境 {s['ambient_max_c']} °C。假设模拟轨 12 mA、数字轨 90 mA，整板预算 {t['total_budget_w']:.3f} W。U1 取 60 mW，U2 取 80 mA，按 46.2 和 46 °C/W 估算结温分别为 {t['afe_tj_c']:.1f} 和 {t['mcu_tj_c']:.1f} °C。电流为设计预算，未覆盖所有外设满载。需复测电源噪声、上电浪涌与稳态温度。</p></section>
<section><h2>编辑器和制造文件核验</h2>
<p>工程含 1 页原理图与 1 块 PCB。{len(sch['actual'])} 个网络，{len(pcb['padLocation'])} 个焊盘，{geo['readback_count']} 个器件。复开后 PCB 设计规则错误和飞线均为零。板面积 {geo['area_mm2']} mm²，扣除四个半径 3 mm 安装禁放区，封装外接矩形占比 {geo['usable_fill_percent']:.1f}%。</p>
<p>顶层输入线无过孔，滤波至转换器的网络总铜长 {min(inputs):.2f} 至 {max(inputs):.2f} mm，与所查数字和供电走线投影净距最小 {gap:.2f} mm。L2 为连续地平面，L3 分模拟与数字电源，底层用于跨线。名义厚度 1.6 mm，外铜 35 µm、内铜 18 µm。四个 Ø2.4 mm 安装孔，28 个排针孔，{report.get('via_count')} 个过孔。工艺筛查{'通过' if report['passed'] else '未通过'}。</p>
<aside>本地器件库有 {len(sch['localLibraryWarnings'])} 组 ATTRMATCHCODE 提示，涉及 {count} 个实例。程序已比对网表、料号、型号、值和焊盘中心，仍需人工核对厂商封装、1 脚、排针孔径、实际物料与贴片方向。小字丝印、阻焊桥和叠层需板厂复核。</aside>
<p><a href="eda-check.json">原理图检查</a><a href="pcb-check.json">PCB 检查</a><a href="reopen-check.json">复开</a><a href="layout-check.json">布局</a><a href="manufacturing-check.json">孔位与贴装</a><a href="process-check.json">工艺</a></p>
<a href="pcb-reopen.png"><img src="pcb-reopen.png"></a></section>
<section><h2>原理图</h2><a href="schematic.png"><img src="schematic.png"></a><details><summary>展开物料表</summary><table><tr><th>位号</th><th>型号</th><th>标称</th><th>料号</th><th>封装</th></tr>{rows}</table></details></section>
<section><h2>首板待测</h2>
<ol><li>断电检查电源阻抗和焊接。确认 C16 的 100 µF、C12 / C13 的基准有效总容值 ≥10 µF、两颗 2.2 µF VCAP 的直流偏压降容与 ESR。确认电源上升时序和复位波形。</li>
<li>限流上电，检查 5 V、3.3 V、参考电压及两个 MCU VCAP。核对芯片 ID、寄存器读回、DRDY 周期和 SPI 时序。</li>
<li>先用内部短路和测试源，再用共模 2.5 V 的模拟器逐路注入 10 Hz 正弦，检查极性、增益、通带、短路噪声和相邻通道串扰。扫共模及偏置边界，验证工频抑制与带外混叠。</li>
<li>连续八通道传输，核对丢帧、时钟偏差、温升和数字耦合。实测通过前仅供工程评审。</li></ol>
<a href="https://www.ti.com/lit/ds/symlink/ads1299.pdf">TI ADS1299 手册</a><a href="https://www.st.com/resource/en/datasheet/stm32f405rg.pdf">ST STM32F405 手册</a><a href="spec.json">输入规格</a><a href="design.json">计算与候选</a><a href="agent-trace.json">运行记录</a>
<p>在项目根目录使用新输出路径复现</p><code>python agent.py --spec examples/eeg8.json --out out/EEG8-next</code></section></main></html>"""
    if plan.get('power'):
        import power_review
        power_review.projection(out,plan,report,geo['boxes'])
        from packing import readback
        page=power_review.render(page,plan,pcb,report,readback(plan,pcb))
    (out/'report.html').write_text(page,encoding='utf8')

def assembly(plan,out,pcb):
    """Top-side reference drawing in physical coordinates from LCEDA readback."""
    from process_audit import _native
    from eeg_layout import SIZES
    native=_native(out)
    height=plan['board']['height_mm']
    positions={c['reference']:(c['xMm'],height-c['yMm'],c['angle']) for c in pcb['placementReadback']}
    parts={r:PARTS[code] for r,code,*_ in plan['parts']}
    from power_domain import SYMBOLS
    width=plan['board']['width_mm']
    s=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height+1}" width="{width*30}" height="{(height+1)*30}">',
       f'<rect width="{width}" height="{height}" rx=".38" fill="#073d40"/>']
    def circle(x,y,r,color):
        s.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')
    def text(x,y,t,size,color='#e5f8f4',rotate=0):
        s.append(f'<text transform="translate({x} {y}) rotate({rotate})" text-anchor="middle" y="{.33*size}" font-size="{size}" font-family="Arial,sans-serif" font-weight="bold" fill="{color}">{escape(t)}</text>')
    def box(w,h,color,r=.04):
        s.append(f'<rect x="{-w/2}" y="{-h/2}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>')
    for l in native['LINE']:
        if l['layerId']!=1:continue
        x,y,u,v=[l[k]*.0254 for k in ('startX','startY','endX','endY')]
        s.append(f'<path d="M{x} {height-y} L{u} {height-v}" stroke="#268485" stroke-width=".154" stroke-linecap="round"/>')
    for via in native['VIA']:
        circle(via['centerX']*.0254,height-via['centerY']*.0254,.235,'#05292f')
    for x,y in plan['board']['mounting_holes_mm']:
        circle(x,height-y,1.45,'#46807a');circle(x,height-y,1.2,'#f5fafa')
    for r,(x,y,ang) in positions.items():
        mpn,brand,pkg,val=parts[r]
        w,h=SIZES[pkg]
        s.append(f'<g transform="translate({x} {y}) rotate({-ang})"><title>{escape(r+" · "+mpn+" · "+val)}</title>')
        if r[0] in 'RC':
            box(w,h,'#c5d5d6')
            box(w-.45,h,'#1a2932' if r[0]=='R' else '#99622f')
            text(0,0,r,.58 if len(r)<3 else .54,'#fff',180 if ang==180 else 0)
        elif pkg in SYMBOLS:
            from eeg_layout import lands
            box(w,h,'#122b34',.13)
            for j,(px,py,pw,ph,d) in enumerate(lands(pkg)):
                s.append(f'<g transform="translate({px} {-py})">')
                box(pw,ph,'#efc074' if j==0 else '#adc3c8')
                if d:circle(0,0,d/2,'#102933')
                s.append('</g>')
            if pkg=='PH3':
                text(0,1.65,r,.82,'#ffffff',ang)
            else:
                box(min(w*.75,3.1),min(1.3,h*.92),'#152436')
                text(0,0,r,min(.85,w*.215),'#ffedbd',ang)
        elif r[0]=='U':
            for side in range(4):
                for i in range(16):
                    s.append(f'<g transform="rotate({90*side}) translate(-5.62 {i*.5-3.75})">')
                    box(1.55,.255,'#aec4cb')
                    s.append('</g>')
            box(10,10,'#16232e',.28);circle(-4.16,-4.16,.32,'#f7cc74')
            text(0,0,r,1.65,'#f1cb75',ang)
            text(0,1.55 if ang==0 else -1.55,mpn,.77,'#f7fbfd',ang)
        else:
            box(w,h,'#08222a',.12)
            n=16 if r=='J1' else 4
            for i in range(n):
                dx=(i-(n-1)/2)*w/n
                s.append(f'<g transform="translate({dx} 0)">')
                if i==0:box(1.4,1.4,'#fff9dc')
                else:circle(0,0,.68,'#f7c665')
                circle(0,0,.37,'#073336')
                s.append('</g>')
        s.append('</g>')
    for t,x,y,h in json.loads((out/'silk.json').read_text('utf8')):
        if t not in ['U1','U2']:text(x,height-y,t,h,'#fbe4ac')
    text(2.5,1.2 if plan.get('power') else 2.2,'J1',.85)
    s.append('</svg>')
    (out/'assembly.svg').write_text(''.join(s),encoding='utf8')

