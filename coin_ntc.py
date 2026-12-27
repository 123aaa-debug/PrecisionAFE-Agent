"""A passive, battery-only NTC divider for a floating voltmeter."""
from math import exp,pi,dist
import re,json,csv
from onboard_power import SCHEMA,select,gate

FIELDS=dict(ambient_max_c='Maximum ambient °C',meter_mohm='Voltmeter resistance in megaohms',power=SCHEMA)
POS={'B1':[14,12,0],'R1':[29,13.25,0],'R2':[31.15,12.5,270],'C1':[29.3,10.45,0],'J1':[35.45,12,270]}

def design(s):
    name=s.get('name','Coin-NTC')
    if not isinstance(name,str) or not re.fullmatch('[A-Za-z0-9-]{1,32}',name):raise ValueError('name')
    if set(s)-{'topology','name'}!=set(FIELDS) or any(type(s[k]) not in (int,float) or
            not 0<s[k]<=1e6 for k in ('ambient_max_c','meter_mohm')):raise ValueError('NTC 参数')
    # Even a shorted output sees 99 kΩ min. Allow a further 1 µA for surface leakage.
    peak=3300/99000+.001
    p=select(s['power'],rails='raw_2V_3V3',avg_ma=peak,peak_ma=peak,ambient_c=s['ambient_max_c'])
    p['sources']=dict(p['sources'],holder='https://www.batteryholders.com/uploads/parts/BC-2003/datasheets/BC-2003-datasheet.pdf',
        ntc='https://komplekt-a.ru/image/catalog/pdf/MURATA_ncp-18-e.pdf')
    def resistance(t):return 10000*exp(3380*(1/(273.15+t)-1/298.15))
    def voltage(t):
        parallel=1/(1/resistance(t)+1/(1e6*s['meter_mohm']))
        return 3*parallel/(100000+parallel)
    heat=3.3**2/4/99000*1000
    gates=p['gates']+[gate('电压表输入阻抗',s['meter_mohm'],10,'MΩ','无源读数',True),
                      gate('NTC 峰值耗散',heat,.05,'mW','分压最大功率控制自热')]
    parts=[['B1','P_CELL',125,535,{'1':'CELL','2':'GND','3':'CELL'},0],
           ['R1','P_100K',335,555,{'1':'CELL','2':'SENSE'},0],
           ['R2','P_NTC',420,470,{'1':'SENSE','2':'GND'},0],
           ['C1','C14663',420,410,{'1':'SENSE','2':'GND'},0],
           ['J1','P_OUT',660,545,{'1':'SENSE','2':'GND'},0]]
    layout=dict(modules=[['01   CR2032   /   NO CHARGE',[35,355,250,650],['B1']],
                         ['02   NTC   /   FILTER',[255,355,555,650],['R1','R2','C1']],
                         ['03   FLOATING METER',[560,355,765,650],['J1']]],
                links=[['CELL','B1.1','R1.1'],['SENSE','R1.2','J1.1']])
    board=dict(width_mm=39,height_mm=24,layers=2,
               density_limits=dict(max_area_mm2=936,min_fill_percent=65,max_gap_mm2=40),placement_mm={k:list(v) for k,v in POS.items()},
               passive_package='0603',mounting_holes_mm=[[34,3.5],[34,20.5]],hole_diameter_mm=2.4,
               signal_flow=['B1','R1','R2','J1'],priority_nets=['SENSE','CELL'],
               max_route_mm=dict(SENSE=13,CELL=55),short_connections_mm=[('R2','C1',3),('C1','J1',7),('R1','R2',3)],
               connector_drills={'J1':[1,2,2.5]})
    return dict(name=name,input='coin_ntc',spec=s,power=p,parts=parts,schematic_layout=layout,board=board,
                gates=gates,scope='Floating high impedance voltmeter only. No external power.',
                analog=dict(output_at_3v=[(t,voltage(t)) for t in p['ambient_c']],b25_50=3380),
                thermal=dict(ntc_max_mw=heat),floating=[])

def measure(plan,pos):
    from eeg_layout import SIZES
    from eeg import PARTS
    b=plan['board']
    if plan['power']['charge_ma'] or plan['power']['port']!='none' or plan['power']['battery']!='cr2032':
        raise ValueError('一次电池不得有充电路径')
    if set(pos)!=set(POS) or any(dist(pos[r],POS[r])>.025 for r in pos):raise ValueError('电池座与接口位置')
    boxes={};gaps=[]
    for r,k,_,_,pins,*_ in plan['parts']:
        if r=='J1' and pins!={'1':'SENSE','2':'GND'}:raise ValueError('禁止电池直出')
        x,y,a=pos[r];w,h=SIZES[PARTS[k][2]]
        if a%180:w,h=h,w
        gaps.extend([x-w/2,39-x-w/2,y-h/2,24-y-h/2])
        for u,v in b['mounting_holes_mm']:gaps.append(dist((max(0,abs(x-u)-w/2),max(0,abs(y-v)-h/2)),(0,0))-3)
        for u,v,m,n in boxes.values():gaps.append(max(abs(x-u)-(m+w)/2,abs(y-v)-(n+h)/2))
        boxes[r]=(x,y,w,h)
    if min(gaps)<.20:raise ValueError(min(gaps))
    return dict(area_mm2=936,boxes=boxes,minimum_box_gap_mm=min(gaps),
                usable_fill_percent=100*sum(w*h for x,y,w,h in boxes.values())/(936-18*pi))

def artwork(plan):
    from eeg_route import pads
    points=pads(plan)
    lines=[]
    def wire(n,*seq):
        xy=[points[p][1:3] if isinstance(p,str) else p for p in seq]
        for a,b in zip(xy,xy[1:]):lines.append([n,1,*a,*b])
    wire('CELL','B1.3',(2.095,4),(4.595,1.5),(23.405,1.5),(25.905,4),'B1.1',(27,12),'R1.1')
    wire('SENSE','R1.2','R2.1','J1.1')
    wire('SENSE','R1.2',(29.75,11.65),'C1.1')
    wire('GND','R2.2',(31.15,10.75),'J1.2')
    wire('GND','C1.2',(30.85,10.45),(31.15,10.75))
    wire('GND','B1.2',(14,21.95))
    routes=dict(pads=points,lines=lines,vias=[['GND',14,21.95]],planes=[['GND',2,.5,38.5]])
    return routes,[['CR2032  + UP',14,2.05,1],['NO CHARGE',8,22.4,1],['NTC',29.5,16.3,1],['V',37.6,13.25,1],['G',37.6,10.75,1]]

def finish(plan,out,entry,geo,pcb,sch,mfg):
    from zipfile import ZipFile
    from process_audit import audit,_copper
    from eeg import PARTS
    from eeg_build import dump
    result=audit(out,plan)
    with ZipFile(out/'gerber.zip') as z:
        paste,_,_=_copper(z.read('Gerber_TopPasteMaskLayer.GTP').decode('ascii'),39,24)
        mask=z.read('Gerber_TopSolderMaskLayer.GTS').decode('ascii')
        contact=re.search(r'%ADD(\d+)C,17\.8(?:0*)\*%',mask)
        if len(paste)!=8 or any(dist(xy,(14,12))<8.9 for xy in paste) or not (
            contact and '%FSLAX45Y45*%' in mask and '%MOMM*%' in mask and
            re.search(r'G54D'+contact[1]+r'\*\s+G01X1400000Y1200000D03\*',mask)):
            raise ValueError('电池负极须露铜且禁止钢网开窗')
    result.update(cell_contact_no_paste=True,cell_contact_mask_open=True)
    dump(out/'process-check.json',result)
    with (out/'bom.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['Reference','LCSC / local key','MPN','Manufacturer','Package','Value'])
        for ref,k,*_ in plan['parts']:w.writerow([ref,k,*PARTS[k]])
    p=plan['power']
    rows=''.join(f"<tr><td>{g['name']}</td><td>{g['value']:.4g}</td><td>{g['limit']} {g['unit']}</td><td>{g['margin']:.4g}</td></tr>" for g in plan['gates'])
    links=''.join(f'<a href="{p["sources"][k]}">{k}</a> ' for k in ['holder','coin','ntc','enclosure'])
    page=f"""<!doctype html><meta charset="utf-8"><title>CR2032 · NTC 分压采样</title>
<style>body{{margin:32px auto;max-width:870px;font:16px/1.7 system-ui;color:#123744}}aside{{background:#fff0d0;padding:12px}}a{{color:#006657;margin-right:15px}}img,table{{width:100%}}th,td{{padding:6px;text-align:left;border-bottom:1px solid #cadcd7}}</style>
<h1>CR2032 · 低功耗温度分压板</h1><p><a href="eda/{entry.name}">立创工程</a><a href="bom.csv">BOM</a><a href="power.json">供电模型</a><a href="gerber.zip">制造文件</a><a href="process-check.json">工艺检查</a></p>
<aside>一次纽扣电池，正极朝上，电池另购。严禁充电、反装和外部供电。电池座本身无防吞锁，必须另配需工具开启的防误吞电池仓。远离儿童。仅限浮地高阻表台架测试。</aside>
<h2>选型与边界</h2><p>{p['decision']}。J1 第 1 脚 V，第 2 脚 GND，输入电阻要求 ≥{plan['spec']['meter_mohm']} MΩ。R1 100 kΩ 限流，R2 为 10 kΩ NTC，C1 100 nF。B25/50 取 3380 K，3 V 时两温度端点的标称读数为 {'，'.join(f'{t} °C 约 {u:.3f} V' for t,u in plan['analog']['output_at_3v'])}。输出依赖电池电压，无绝对温度精度保证。按 99 kΩ 最小上臂和 1 µA 泄漏预算，以 225 mAh 的 55% 估算约 {p['runtime_h']:.0f} h。</p>
<table><tr><th>约束</th><th>模型</th><th>限值</th><th>余量</th></tr>{rows}</table>
<h2>版图及制造证据</h2><p>39 × 24 mm 双层 FR-4，{geo['area_mm2']} mm²，可用面积封装占比 {geo['usable_fill_percent']:.1f}%。回读 {geo['readback_count']} 个器件，PCB 复开无飞线和 DRC 错误。核对两处安装孔、两处插针孔和贴装坐标，钢网无中心负极开窗，负极阻焊打开，要求 ENIG 表面。工艺筛查{'通过' if result['passed'] else '未通过'}。</p>
<p>{len(sch['localLibraryWarnings'])} 组本地器件库匹配提醒。P_ 编号为本地键，需复核封装、正负极、防误装结构及物料。首板实测接触电阻、静态电流、端压、温度曲线、自热、漏电、表计负载影响和更换电池时的短路风险。尚未实测。</p>
<p>{links}</p><img src="schematic.png"><img src="pcb-reopen.png">"""
    (out/'report.html').write_text(page,encoding='utf8')
    return result['passed']
