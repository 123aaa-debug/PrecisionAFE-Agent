"""Reproducible assembly map, connection schedule and bench acceptance records."""
import csv, json
from html import escape as e
from air8_npu import PARTS, SYMBOLS, SIZES
from air8_imaging import generate
from pathlib import Path

TESTS=[
('投产前','核准 BOM、封装与实购物料','逐一核对自建库、引脚一、插座开口、线束触点、钢网及 U1 裸焊盘分窗。确认板厂阻抗叠层及差分仿真。'),
('断电','检查短路及机械干涉','检查 J19 极性、G85 槽、USB 定位孔与机壳开口。检查 QFN 焊接、接地和各电源对地阻值。'),
('空载','拔掉所有外设，限流缓升至 5 V','D1 亮。测 V5、D33、A33、V12、V18、N33、NSYS、NCORE、VM 及启动次序。记录浪涌和纹波，有异常立即断电。'),
('下载','接匹配 1.8 V JTAG，先读 ID，再临时下载 SRAM','核对器件和引脚复用，测 24 MHz、各输出静止状态。验证后再考虑写入内置 Flash。'),
('通信','保持主板供电，插入 USB-C','正反插均枚举。测单边供电的回灌电流，确认 115200 8N1 收发和 P 停止。'),
('发射','先用假负载，发送 S 再 P','依次测 8 路各 4 周期、40 kHz、幅值、占空比和串扰，P 后确认输出低。'),
('接收','逐路低幅注入 40 kHz，再做同相注入','测 VM、增益、饱和恢复、噪声、通道间增益相位差、ADC 数据对齐及 600 kS/s。'),
('显示','短线接支持固定模式的屏','测 HPD、眼图、极性、锁定和掉帧。用串口原图比对屏幕。'),
('NPU','J22 用 3.3 V SWD，核对 U32 ID 和电源','用 eIQ 转换模型并检查 NeutronGraph 分区。验证 SYNC、MARK、每帧 768 字节、加速器调用计数及返回最高位。'),
('声学','先固定单反射体，再移动双目标','记录阵元坐标、温度、声速、零点和通道校正，评估近场盲区、旁瓣、分辨率和可用距离。'),
('耐久','最坏输入、最高设计环境温度及连续显示','测稳态电流、LDO 和 FPGA 温升、长时间丢帧及电源循环启动。另行评审 ESD、EMC 和防反接。')]

def table(head,rows):
    return '<table><thead><tr>'+''.join('<th>'+e(str(v))+'</th>' for v in head)+'</tr></thead><tbody>'+''.join(
        '<tr>'+''.join('<td>'+e(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table>'

def writecsv(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerows(rows)

def assembly(plan,out,route,pcb):
    b=plan['board']
    w,h=b['width_mm'],b['height_mm']
    pos={p['reference']:(p['xMm'],p['yMm'],p['angle']) for p in pcb.get('placementReadback',[])} or b['placement_mm']
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 {w+2} {h+2}"><rect width="{w}" height="{h}" fill="#103a41" rx=".45"/>']
    for x,y in b['mounting_holes_mm']:svg.append(f'<circle cx="{x}" cy="{h-y}" r="1.6" fill="#f5f8f9"/>')
    rows=[['Reference','Pin','Function','Net','X_mm','Y_mm','MPN']]
    info={}
    for r,k,*_ in plan['parts']:
        mpn,maker,pkg,value=PARTS[k]
        x,y,a=pos[r]
        u,v=SIZES[pkg]
        if a%180==90:u,v=v,u
        names=SYMBOLS.get(pkg,[''])[0].split()
        fill='#15605c' if r.startswith('U') else '#375877' if r.startswith('J') else '#284851'
        title=f'{r}   {mpn}   {value}'
        info[r]=[title,f'X {x:.3f}    Y {y:.3f} mm    {a:g}°']
        svg.append(f'<g id="{r}" style="cursor:pointer"><title>{e(title)}</title><rect x="{x-u/2:.3f}" y="{h-y-v/2:.3f}" width="{u}" height="{v}" fill="{fill}" stroke="#779698" stroke-width=".06" rx=".14"/>')
        i=1
        while f'{r}.{i}' in route['pads']:
            net,px,py,pw,ph,d=route['pads'][f'{r}.{i}']
            name=names[i-1] if len(names)>=i else ''
            rows.append([r,i,name,net or 'NC',round(px,4),round(py,4),mpn])
            info[r].append(f'{i:>2}   {name:<8}  {net or "NC"}')
            if i==1:svg.append(f'<circle cx="{px:.3f}" cy="{h-py:.3f}" r=".19" fill="#ffb652"/>')
            i+=1
        font=min(.95,u/(len(r)*.69),v*.55)
        svg.append(f'<text x="{x:.3f}" y="{h-y+font*.34:.3f}" text-anchor="middle" font-size="{font}" font-family="monospace" fill="white">{r}</text></g>')
    writecsv(out/'pinout.csv',rows)
    svg=''.join(svg)+'</svg>'
    (out/'assembly.svg').write_text(svg,encoding='utf8')
    return svg,info

def report(plan,out,entry=None):
    out=Path(out)
    def read(file):return json.loads((out/file).read_text('utf-8-sig'))
    s=plan['spec']
    generate(s,out/'fpga')
    import shutil
    nroot=out/'neutron'
    nroot.mkdir(exist_ok=True)
    for f in (Path(__file__).parent/'firmware/neutron').glob('*.*'):
        if f.is_file():shutil.copyfile(f,nroot/f.name)
    hw=entry is not None
    pcb=read('pcb-check.json') if hw else {}
    svg,info=assembly(plan,out,read('routing.json'),pcb)
    if not (out/'bench.csv').exists():
        writecsv(out/'bench.csv',[['工序','操作','检查项目','记录','判定','人员与日期']]+[list(t)+['','待测',''] for t in TESTS])
    def links(items):
        return ' '.join(f'<a href="{e(str(url))}">{e(label)}</a>' for label,url in items if str(url).startswith('https://') or (out/url).is_file())
    b=plan['board']
    a=plan['analog']
    items=[('装配定位图','assembly.svg'),('逐脚接线表','pinout.csv'),('物料清单','bom.csv'),('台架验收表','bench.csv'),('设计计算','design.json')]
    proof=''
    if hw:
        from air8_copper import verify
        coverage=verify(out)
        from air8_stencil import emit
        emit(out)
        sch=read('eda-check.json')
        ag=read('reopen-check.json')
        pack=read('packing-check.json')
        cam=read('manufacturing-check.json')
        proc=read('process-check.json')
        layout=read('layout-check.json')
        assert all(j['passed'] for j in (pcb,ag,pack,cam,proc,layout))
        items=[('嘉立创 EPRJ3',Path(entry).relative_to(out).as_posix()),('原理图','schematic.png'),('PCB 回读','pcb-reopen.png'),('制板文件','gerber.zip'),('贴片坐标','pick-and-place.csv')]+items
        proof=f"""<h2>原生工程与制造回读</h2>
<p>原理图及 PCB 共 {pcb['components']} 个器件，{len(sch['actual'])} 个网络。原理图有 {len(sch['localLibraryWarnings'])} 条本地器件匹配码提示，采购时按 BOM 的 MPN 核料。初检和重新打开工程后，PCB DRC 分别为 {len(pcb['drc'])} / {len(ag['drc'])}，飞线为 {pcb['unrouted']} / {ag['unrouted']}。{proc['track_segments']} 段走线，{proc['via_count']} 个过孔。视频各对内长度差最大 {max(layout['skew_mm'].values()):.3f} mm。模拟主链与视频线均在顶层。</p>
<p>方案和回读的封装占用率分别为 {pack['proposed']['fill_percent']:.2f}% 与 {pack['fill_percent']:.2f}%，最大连续空区 {pack['largest_gap']['area_mm2']:.1f} mm²，电源区 {pack['power_gap']['area_mm2']:.1f} mm²。制板外形回读 {cam['outline_size_mm'][0]:.3f} × {cam['outline_size_mm'][1]:.3f} mm，贴片坐标 {cam['placement_references']} 项。通孔焊盘 {proc['pth_pin_count']}，其中 8 个为插座金属壳长槽，另有 4 个安装孔与 2 个定位孔。</p>
<p>四层 FR-4，标称 1.6 mm，外铜 35 μm、内铜 18 μm。L2 地参考，L3 为 V5、A33、D33、N33 分区。要求板厂复核介质厚度、视频 100 Ω 差分目标和 USB 阻抗。线长检查不能证明眼图或阻抗达标。</p>
<img width="100%" alt="实际内层铺铜边界" src="planes.svg">
<p>从导出的 Gerber G1、G2 读取 G36 区域并按多边形面积计算。只统计铺铜区，不含单独闪绘焊盘和热焊盘连接。L2 提供连续地参考，L3 将模拟电源与 FPGA、NPU 分开，5 V 自板边引至发射端。底层数字信号跨分区的回流、板边 5 V 通路的压降和过孔附近的局部缩颈仍需复核。</p>"""
        proof+=links([(f,f+'.json') for f in ('eda-check','pcb-check','reopen-check','packing-check','layout-check','manufacturing-check','process-check','slots')])

    converted=(nroot/'compiler.log').exists() and (nroot/'echo_mcxn94x.h').exists() and 'Number of operators NOT converted = 0' in (nroot/'compiler.log').read_text('utf-8-sig')
    conversion='已用 Neutron Compiler 3.3.1 生成 MCXN94x 目标模型及微码，3 个算子全部映射为 1 个 NeutronGraph。编译器未设置时钟，耗时字段无效。转换后试运行使用占位处理器，内核名称表另列 NotSupported 项，需上板复核。' if converted else '尚未生成目标微码。'
    ports=[
        ('J19 主电源','JST B2B-XH-A，配 XHP-2。1 脚 +5 V，2 脚 GND。稳压 ±3%，限流 1 A，F1 为 1 A 保险丝。无反接保护。D1 指示数字 3.3 V。'),
        ('J21 串口','USB-C 数据线，CH340N，115200 8N1。VBUS 单独给串口供电。主板先上电，关机前先拔 USB。'),
        ('J1 接收 / J9 发射','两只 FH12-16S-0.5SH(55)，16 芯、0.5 mm、下接点。1、3、5、7、9、11、13、15 对应通道 0 至 7，偶数脚接地。核对线缆端序，禁止把发射端直接接到接收端。'),
        ('J17 下载','1 至 6 脚依次为 V18 参考、TMS、TCK、TDI、TDO、GND。下载器须匹配电平，参考脚不作电源输入。'),
        ('J18 视频','HDMI-A 座，固定 640 × 480 / 60 Hz、DVI 兼容视频时序，需 HPD 有效。无音频、EDID 协商和 HDCP。F2 额定 750 mA，仅作故障保护。'),
        ('U32 板载 NPU','MCXN947VKLT 内含 eIQ Neutron。U33 从 V5 稳压到 N33，P1_8 至 P1_11 连接板内 SPI，P1_12 和 P1_13 接 SYNC 和 MARK。'),
        ('J22 贴片触点','从 1 脚起依次为 N33 参考、SWDIO、SWCLK、SWO、RESET_N 和 GND。仅用于下载与维护，无需焊接连接器。')]
    sim=read('fpga/simulation.json')
    fw=out/'fpga'
    evidence=''
    if (fw/'simulation.log').exists() and 'pixels=768 SPI=768 UART=772 errors=0' in (fw/'simulation.log').read_text():
        evidence+='<p>ModelSim 仿真通过。串行 ADC 模型送入 102400 个样本，逐项比对 768 个亮度值、768 个 SPI 字节及 772 个串口字节，另测了增强向量和 256 个 TMDS 数据字节。未覆盖实际 ADC 建立保持时间、PLL 及串行器电气行为。</p>'
    if (fw/'timing.json').exists():
        t=read('fpga/timing.json')
        evidence+=table(['布局布线后时钟域','约束 MHz','估算上限 MHz'],[(k,round(v['constraint'],2),round(v['achieved'],2)) for k,v in t['fmax'].items()])
        evidence+='<p>'+ ' · '.join(f"{k} {v['used']}/{v['available']}" for k,v in t['utilization'].items() if k in ('BSRAM','LUT4','DFF'))+'。此表只覆盖列出的逻辑域。126 MHz 串行时钟、外部 IO 时序与跨时钟路径须单独验证。</p>'
    files=links([('位流','fpga/air8.fs'),('管脚约束','fpga/air8.cst'),('仿真记录','fpga/simulation.log'),('综合日志','fpga/report-yosys.log'),('布线日志','fpga/place-route.log'),('时序报告','fpga/timing.json'),('上位机','fpga/viewer.py'),('单元测试','tests.txt')])
    sources=links([('MCXN947VKLT','https://www.nxp.com/part/MCXN947VKLT'),('HLQFP100','https://www.nxp.com/docs/en/package-information/SOT2229-1.pdf'),('Neutron 转换','https://eiq.nxp.com/learning-hub/tools/neutronSdk/softwareTools/NeutronConverter.html'),('FPGA 引脚','https://cdn.gowinsemi.com.cn/UG119E.pdf'),('MCX 数据表','https://www.nxp.com/docs/en/data-sheet/MCXNP184M150F70.pdf'),('ADC','https://www.ti.com/lit/ds/symlink/ads7883.pdf'),('放大器','https://www.ti.com/product/OPA320'),('驱动器','https://www.ti.com/product/SN74AHCT1G125'),('LDO','https://www.ti.com/product/TLV755P'),('振荡器','https://abracon.com/Oscillators/ASV.pdf'),('排线座','https://www.hirose.com/product/p/CL0586-0531-4-55'),('USB-C','https://gct.co/files/drawings/usb4105.pdf'),('CH340N','https://download.kamami.pl/p1178695-ch340n.pdf'),('视频座','https://xonstorage.z8.web.core.windows.net/pdf/shou_hdmi19pin043_apr22_xonlink.pdf'),('制板能力','https://jlcpcb.com/capabilities/pcb-capabilities')])
    html=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AIR8 · 近场超声成像主板</title>
<style>
body{{margin:0 auto;max-width:1100px;background:#f5f8f8;color:#15343c;font:16px/1.7 'Microsoft YaHei',sans-serif;padding:24px}}header{{background:#103a41;padding:30px;color:white;border-radius:12px}}h1{{font-size:clamp(23px,4vw,38px);margin:5px 0}}small{{color:#9eedd1;letter-spacing:2px}}h2{{margin:38px 0 12px;border-top:1px solid #b8d0ce;padding-top:17px}}a,button{{color:#046858;background:white;border:1px solid #b7d4d0;border-radius:6px;display:inline-block;margin:4px 0;padding:5px 10px;text-decoration:none;cursor:pointer}}button:hover,a:hover{{background:#cef1e4}}table{{border-collapse:collapse;width:100%;background:white;font-size:14px}}td,th{{padding:8px 11px;text-align:left;border-bottom:1px solid #d7e1e0}}th{{background:#dcece9}}td:first-child{{min-width:88px;font-weight:bold}}.map{{display:grid;grid-template-columns:2fr 1fr;gap:18px}}svg{{width:100%;background:white}}g:hover rect,g.active rect{{fill:#ad4517;stroke:white;stroke-width:.18}}pre{{font-size:14px;overflow:auto;max-height:460px}}input{{padding:9px;width:78%}}aside{{background:#fff1d9;border-left:5px solid #edb145;padding:12px;margin:15px 0}}code{{word-break:break-all}}@media(max-width:710px){{.map{{display:block}} body{{padding:12px}}}}@media print{{body{{font-size:11px}}tr,svg{{break-inside:avoid}}}}
</style>
<header><small>AIR 08 N　 /　40 kHz　·　8 TX　×　8 RX</small><h1>空气超声近场成像主板</h1>
{b['width_mm']} × {b['height_mm']} mm　 /　四层　 /　GW1NR-LV9QN88PC6/I5　 /　12 bit × 600 kS/s 每路</header>
<aside>{'已完成原生工程及制造文件回读' if hw else '仅设计计算，尚未生成原生工程及制造文件'}。当前没有装机实测数据。仅供空气台架使用，阵列及夹具另配。投板前按下表完成物料、钢网和电气复核。</aside>
{links(items)}
<h2>装配定位与接口</h2>
<p>元件面朝上，坐标原点为左下角，橙点指示焊盘 1。点击器件或输入位号查网络。{ '器件中心及角度来自编辑器回读。打开 EPRJ3 时保留整个 eda 目录。' if hw else '位置取自布置方案。'}</p>
<div class="map">{svg}<div><input id="ref" value="J19" placeholder="输入位号，如 U1" aria-label="位号"><p>{''.join('<button>'+r+'</button> ' for r in ['J19','J21','J1','J9','J17','J18','J22','U32','U1'])}</p><pre id="details"></pre></div></div>
{table(['位号','接线与使用'],ports)}
<h2>开机与成像</h2>
<ol><li>先按验收表空载检查各电源，确认 JTAG 器件 ID 后用匹配的下载器加载位流到 SRAM。检查输出静止后断电接阵列，若未写入 Flash，每次重新上电都要重新下载。</li>
<li>主电源稳定后接 USB 数据线。在 fpga 目录安装 pyserial，运行 <code>python viewer.py COM7</code>，端口按系统调整。无参数运行显示合成目标。串口收到的每帧以 ASCII <code>AIR8</code> 开头，随后 768 字节无符号灰度，按行从近到远传输。</li>
<li>上电默认停止。发送大写单字节 S 启动、P 停止、N 启用增强、R 恢复原图。先发 P 再断开串口。拔线不会自动停发。先用假负载确认波形。</li></ol>
<p>外接两排阵元，横向间距 {s['pitch_mm']} mm，收发排间距 6 mm，同向编号。8 路发射可分别驱动，当前程序依次发射，每路 4 周期。8 路接收同时采样，每发 1600 点。FPGA 对 64 路传播路径做延时相干求和，取相隔 4 个采样点的近似正交分量计算幅度。延时表按 343 m/s 和 30 个采样点的固定偏置生成。需按实际阵列和温度重标定。</p>
<p>横向 ±95 mm，深度 80 至 {s['max_range_mm']} mm，采样网格 32 × 24，每个网格按 20 × 20 像素显示。上述数值为算法视场，实际声学分辨率和有效量程待测。视频采用 270 Ω 串阻和 FPGA 差分输出模拟 TMDS，未完成 HDMI 电气认证。60 Hz 为屏幕刷新率，图像更新还受采集、计算及串口速率限制。</p>
<h2>板载 Neutron NPU</h2>
<p>U32 与 FPGA 均焊在主板上。片内 Flash 和 SRAM 用于程序、模型和图像缓存。额定预算按 N33 为 {s['npu_ma']} mA，内部 LDO 模式，不装外接开关电感。MCU 配置需保持 DCDC 关闭，复核掉电次序及跨电源域回灌。J22 为 3.3 V 触点，J17 为 1.8 V，严禁混用。</p>
<p>FPGA 的 N 指令控制本地增强。NPU 支路单独接收图像，用于回波响应检测。板内 SPI 模式 0、3 MHz、高位先发，每像素单独片选。SYNC 标记采集开始，MARK 标记首像素。最近一次返回值的最高位控制屏顶绿色标记。</p>
<p>neutron 目录提供 INT8 回波滤波器组及接入源码。权重由手工设计，未使用实测数据训练。{conversion}尚未完成板级启动工程、MCUXpresso 固件链接、烧录或芯片推理实测，FPGA 可独立成像。钢网需按 SOT2229-1 复核 U32 中心焊盘 3 × 3 分窗，每窗 1.6 mm，中心距 1.9 mm。中心焊盘在库中编号 101，对应原厂 EP0。原生 Gerber 中央开窗未分割，另附独立钢网建议文件，U1 为 4 × 4 分窗，U32 为 3 × 3 分窗。请装配厂确认后选用，切勿叠印。</p>
{links([('原始模型','neutron/echo.tflite'),('NPU 目标模型','neutron/echo_mcxn94x.tflite'),('微码头文件','neutron/echo_mcxn94x.h'),('编译日志','neutron/compiler.log'),('钢网分窗建议','stencil-review.GTP'),('板内接口核对','interfaces-check.json'),('CPU 验证','neutron/model-test.json'),('接入说明','neutron/README.md'),('铺铜核对','copper-check.json')])}
{proof}
<h2>数字验证与复现</h2>
<p>合成静止反射体位于 x = {sim['target_mm'][0]:.2f} mm、z = {sim['target_mm'][1]:.2f} mm。预期与计算峰值的行列索引分别为 {sim['expected_pixel']} 与 {sim['rtl_luma_peak']}，从 0 开始。测试使用理想传播模型，未建模阵元振铃及真实声场。</p>
{evidence}{files}
<p>在 fpga 目录运行 <code>python build.py --sim</code> 可执行仿真、综合、布局布线和打包。依赖 ModelSim、YoWASP Yosys、nextpnr-himbaechel-gowin 及 Apicula 的 gowin_pack。确认复用引脚和综合警告后再上板。</p>
<h2>电气假设和计算余量</h2>
<p>J9 为 5 V 单端输出，每路串 680 Ω，含线缆的假设负载 {s['tx_cap_nf']} nF。J1 输入按源阻抗 {s['source_ohm']} Ω、峰值 {s['echo_peak_mv']} mV 估算。OPA320 配 {a['rf']/1000:g} kΩ 反馈，40 kHz 估算最小增益 {a['gain_min']:.2f}，输出相对中点上限 {a['upper_peak_v']:.3f} V。ADS7883 分两组共用同步时钟，原始数据 57.6 Mbit/s。</p>
<p>环境温度按 10 至 {s['ambient_max_c']} °C、核心电流按 {s['core_ma']} mA 估算。热阻假设为主稳压器 95、小封装稳压器 190、FPGA 55、MCX 70 °C/W。下表为设计约束，余量等于限制值减计算值。电流、结温、噪声及负载需实测。</p>
{table(['约束项','计算值','限制值','余量'],[(g['name'],*(f'{g[k]:.3f}' for k in ('value','limit','margin'))) for g in plan['gates']])}
<h2>投板复核与台架验收</h2>{table(['阶段','操作','待核实项目'],TESTS)}
<p>接口未加专用 ESD 阵列。接线、插拔和外设电平需先评审，禁止接人体。小于 1 mm 的丝印请结合装配图复核。检查综合日志中存储器端口位宽提示，先在 SRAM 验证图像数据，再写入非易失存储器。</p>
<h2>选型资料</h2>{sources}
<script>const data={json.dumps(info,ensure_ascii=False)};const input=document.getElementById('ref');
function show(ref){{document.querySelectorAll('g.active').forEach(el=>el.classList.remove('active'));document.getElementById('details').textContent=(data[ref]||['未找到位号']).join('\\n');if(data[ref])document.getElementById(ref).classList.add('active')}}
input.oninput=()=>show(input.value.trim().toUpperCase());document.querySelectorAll('g,button').forEach(el=>el.onclick=()=>show(input.value=el.id||el.textContent));show('J19');</script></html>"""
    (out/'report.html').write_text(html,encoding='utf8')
