"""Render design assumptions, CAD evidence and test limits separately."""
from html import escape

def render(page,plan,pcb,report,metrics):
    p=plan['power']
    usb=p['port']=='usb_c'
    b=plan['board']
    port='USB-C' if usb else 'DC'
    baseline=(88 if usb else 92)*40
    search=plan['floorplan_search']
    kept=sum('reject' not in item for item in search)
    limits=metrics['limits']
    gaps=[g['value'] for g in report['gates'] if '投影' in g['name'] and g['limit']==30]
    def length(n):return pcb['analogLengths'][n]*.0254
    conn=('5 V ±2% 专用限流隔离适配器。CC1 / CC2 独立下拉 5.1 kΩ，不接数据或协商 PD，不使用普通电脑口。F1 后接单向 TVS。'
          if usb else '6 V ±3% 专用限流隔离适配器，中心正极、外套地。F1 后串 SS14 防反接。禁止接入 9 V 或 12 V。')
    fit=('按 GCT 接口图的孔中心，用四个 Ø1.10 mm 圆形镀孔替代 0.60 × 1.20 mm 槽，投板前须与实物及板厂确认壳脚公差和固定强度。'
         if usb else 'DC 座有独立 Ø2 mm 非镀定位孔，核对插座正负极、断开脚和板边伸出量。')
    rows=''.join(f"<tr><td>{escape(g['name'])}</td><td>{g['value']:.4g}</td><td>{g['limit']:.4g} {g['unit']}</td><td>{g['margin']:.3g}</td><td>{escape(g['source'])}</td></tr>" for g in p['gates'])
    links=''.join(f'<a href="{url}">{key}</a>' for key,url in p['sources'].items())
    intro=f"""<tr><td>J2 · {port}</td><td>{p['adapter_v']} V / {p['adapter_ma']} mA</td><td>{conn}</td></tr>
<tr><td>J5 · JST PH</td><td>1 电池正、2 TS、3 地</td><td>外接带保护 1S 锂电池包，{p['capacity_mah']} mAh，TS 与地间为 10 kΩ B3435 NTC。接入前查线序，插座防呆不能防线束错接。</td></tr>"""
    review=f"""<p>适配器、串口、SWD 与电池共地。先接好模拟器地，待两路电源稳定后再注入信号，断电前移除激励。禁止调试器经 VTref 供电。</p></section>
<section><h2>板载供电 · 选型与计算</h2><p>{p['decision']}。选择范围内有 {p['alternatives']} 个组合满足预算。<a href="power.json">各档余量及淘汰原因</a></p>
<p>J2 → 750 mA 保险丝 → BQ24074（USB500 档）→ SYS。设计为适配器供系统并给电池充电，外电拔除后由电池供电。过载时可能降低充电电流或由电池补充。充电设定 {p['iset_ohm']} Ω，标称 {p['charge_ma']:.1f} mA，估算范围 {p['charge_range_ma'][0]:.1f}–{p['charge_range_ma'][1]:.1f} mA。TMR 68 kΩ，ITERM 开路使用默认终止比例。按最小充电电流并加 30% 时长预留后，距离定时器下限仅余 {p['gates'][-2]['margin']*60:.1f} 分钟，需实测低温、低电量及系统满载时能否充满。无独立关机开关，存放时拔下电池。</p>
<p>TPS61085 以 650 kHz 标称频率升压，反馈 64.9 kΩ / 18.2 kΩ，预算 {p['boost_v'][0]:.3f}–{p['boost_v'][1]:.3f} V，之后两颗 TPS7A20 分别产生 5 V 和 3.3 V。负载按平均 {p['load']['average_ma']} mA、峰值 {p['load']['peak_ma']} mA、升压效率至少 79%、电池端 3.2 V 再扣 160 mV、电量折算 75% 估计。电池峰值约 {p['battery_peak_ma']:.1f} mA，续航约 {p['runtime_h']:.2f} h，目标 {p['request']['runtime_h']} h。估算未覆盖上电冲击和电芯老化实测。</p>
<aside>{' '.join(p['safety'])} 单独采购电池包及适配器，BOM 的 P_ 前缀为本地库键。无医疗隔离或除颤防护。</aside>
<details><summary>电气及温升余量 · 模型值</summary><table><tr><th>边界</th><th>估算</th><th>限制</th><th>余量</th><th>依据</th></tr>{rows}</table></details>
<h2>紧凑布局 · 编辑器回读</h2>
<p>充电与升压电路上下排列，两个稳压器靠近主控右侧。共比较 {len(search)} 种板框和器件相对位置，{kept} 种通过几何初筛。在通过筛查的候选中优先选面积小的，面积相同时优先选电源区留白少的。只有选定方案经过布线和导出核验。</p>
<table><tr><th>检查项</th><th>本版</th><th>设计约束</th></tr>
<tr><td>板框面积</td><td>{metrics['area_mm2']} mm²，较 B 版减少 {(1-metrics['area_mm2']/baseline)*100:.1f}%</td><td>≤ {limits['max_area_mm2']} mm²</td></tr>
<tr><td>封装占比</td><td>{metrics['fill_percent']:.2f}%</td><td>≥ {limits['min_fill_percent']}%</td></tr>
<tr><td>最大无器件矩形</td><td>{metrics['largest_gap']['area_mm2']:.1f} mm²</td><td>≤ {limits['max_gap_mm2']} mm²</td></tr>
<tr><td>电源区最大无器件矩形</td><td>{metrics['power_gap']['area_mm2']:.1f} mm²</td><td>≤ {limits['max_power_gap_mm2']} mm²</td></tr></table>
<p>留白按封装外框和安装禁放框之间短边至少 4 mm 的矩形统计，包含走线。最大无器件矩形位于差分输入扇入区，实际有 16 条输入线经过。安装孔已移位，外壳须按新版孔表核对。<a href="packing-check.json">布局回读</a><a href="design.json">候选及淘汰原因</a></p>
<h2>敏感区隔离 · 导出证据</h2><a href="power-layout.svg"><img src="power-layout.svg"></a><p>实线为顶层，虚线为底层，浅蓝色为内层供电区。图中省略焊盘、地平面和多数器件外框，按实际布线投影。</p>
<p>输入和滤波在左侧，电源器件中心限定在 x ≥ {b['power_start_x']} mm，升压与充电器靠右。模拟电源从底层沿下边缘引入，L3 模拟电源区从 x = 22.3 mm 开始。SW 和 FB 顶层铜长 {length('SW'):.2f} 与 {length('FB'):.2f} mm。16 条输入支路与电源入口、电池、升压等网络跨层投影最小线边距 {min(gaps):.2f} mm，目标 ≥30 mm。稳压后的 5 V 与 3.3 V 还需到达负载，单独按 ≥1 mm 检查。另查信号焊盘到内层电源覆铜框的水平净距 {report['power_clearance']['input_plane_x_gap_mm']:.2f} mm，目标 ≥1 mm，包含顶贴焊盘、过孔、反馈和充电控制线的两区水平净距下界为 {report['power_clearance']['projected_x_gap_mm']:.2f} mm。几何检查不能证明无耦合。</p>
<p>{fit} 核对 QFN 散热焊盘钢网开窗、封装、线束和实际物料。{links}</p>
<h2>电源上板待测</h2><p>先用限流电源和电池模拟器核对极性、无电池启动、插拔切换、TS 开短路和冷热停充、终止电压及超时、反灌与低压关断。验证输入保护、短路及单故障行为、补偿环路与负载阶跃、MLCC 偏压降容、充电满载温升和电池寿命。对比纯电池、外供和边充边采的短路噪声谱、开关谐波、混叠和通道串扰。禁止接人体。量产前另需工程验证与合规评估。</p>"""
    def replace_block(s,start,end,value):
        i=s.index(start);j=s.index(end,i)
        return s[:i]+value+s[j:]
    page=replace_block(page,'<tr><td>J2','<tr><td>J3',intro)
    page=replace_block(page,'<p>J2 两路','<h2>信号与采样',review)
    return (page.replace('REV A','REV C').replace('56 × 40',str(b['width_mm'])+' × '+str(b['height_mm']))
            .replace('外部双路稳压供电',port+' + 1S 板载充电').replace('整板预算','稳压后负载预算')
            .replace('28 个排针孔',str(report['pth_pin_count'])+' 个插件孔')
            .replace('examples/eeg8.json','examples/eeg8-'+('usb' if usb else 'dc')+'.json'))

def projection(out,plan,report,boxes):
    """Net highlight from native copper matched to the two outer Gerbers."""
    from process_audit import _native,MIL
    native=_native(out)
    W=plan['board']['width_mm']
    H=plan['board']['height_mm']
    clear=report['power_clearance']
    x1,x2=clear['input_max_x_mm'],clear['power_min_x_mm']
    colors=['#066b65','#c64b14','#265ab0','#b62167','#c5d1d7']
    def color(n):
        if n in clear['nets']:return colors[1]
        if n in ('AV5','D3V3'):return colors[2]
        if n=='REF':return colors[3]
        if n[:1] in ('A','E') and n[1:2].isdigit():return colors[0]
        return colors[4]
    def label(x,y,s,c='#233f51',size=1.12):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="middle" fill="{c}">{s}</text>')
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -7 {W+2} {H+13}" font-family="Microsoft YaHei,Arial,sans-serif">',
          f'<rect width="{W}" height="{H}" fill="#f5f9fa" stroke="#657f89" stroke-width=".12"/>',
          f'<rect width="{x1}" height="{H}" fill="#e1f5ef"/>',
          f'<rect x="{x2}" width="{W-x2}" height="{H}" fill="#fff0e4"/>']
    for p in native['POUR']:
        if p['layerId']==16:
            xx=[v*MIL for v in p['path'][0] if type(v)!=str][::2]
            svg.append(f'<rect x="{min(xx)}" y=".5" width="{max(xx)-min(xx)}" height="{H-1}" fill="#285bb7" opacity=".075"/>')
    for l in sorted(native['LINE'],key=lambda l:color(l['netName'])!=colors[4]):
        if l['layerId'] not in (1,2):continue
        a,b,c,d=[l[k]*MIL for k in ('startX','startY','endX','endY')]
        n=l['netName']
        dash='stroke-dasharray=".45 .26"' if l['layerId']==2 else ''
        svg.append(f'<path d="M{a} {H-b}L{c} {H-d}" stroke="{color(n)}" stroke-width="{l["width"]*MIL}" stroke-linecap="round" {dash}><title>{n}</title></path>')
    for r,(x,y,w,h) in boxes.items():
        if r not in ('U1','U2','U3','U4','U5','U6','J2','J5','L1'):continue
        svg.append(f'<rect x="{x-w/2}" y="{H-y-h/2}" width="{w}" height="{h}" rx=".25" fill="#fff" fill-opacity=".4" stroke="#869ca5" stroke-width=".09"/>')
        label(x,H-y+.35,{'U1':'ADS1299','U2':'STM32F405','J2':('USB-C' if plan['power']['port']=='usb_c' else 'DC')}.get(r,r))
    for x in (x1,x2):
        svg.append(f'<path d="M{x} -3.6V{H}" stroke="#657f89" stroke-width=".08" stroke-dasharray=".4 .24"/>')
    svg.append(f'<path d="M{x1} -2H{x2}" stroke="#657f89" stroke-width=".1"/>')
    label((x1+x2)/2,-3.1,f'水平净距下界 {x2-x1:.2f} mm')
    label(x1/2,-1.8,'八对差分输入',colors[0],1.35)
    label((x2+W)/2,-1.8,'入口、充电与升压',colors[1],1.35)
    for i,txt in enumerate(('输入','电源域','稳压后供电','基准','其他走线')):
        label((i+.5)*W/5,H+3.5,txt,colors[i] if i!=4 else '#708794')
    svg.append('</svg>')
    (out/'power-layout.svg').write_text(''.join(svg),encoding='utf8')

