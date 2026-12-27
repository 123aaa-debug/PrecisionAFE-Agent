"""Board-level power domains. LOCAL keys identify manufacturer parts, not supplier inventory."""
from math import dist
from onboard_power import select

PARTS={
 'P_CELL':('BC-2003','MPD','BC2003','CR2032'),
 'P_OUT':('B2B-XH-A','JST','XH2','SENSE'),
 'P_NTC':('NCP18XH103F03RB','Murata','0603','NTC 10k'),
 'P_100K':('RC0603FR-07100KL','Yageo','0603','100kΩ'),
 'P_CHG':('BQ24074RGTR','TI','RGT16','PowerPath'),
 'P_BOOST':('TPS61085PWR','TI','PW8','Boost'),
 'P_5V':('TPS7A2050PDBVR','TI','DBV5','5.0V'),
 'P_3V':('TPS7A2033PDBVR','TI','DBV5','3.3V'),
 'P_USB':('USB4125-GF-A-0190','GCT','USB6','USB-C'),
 'P_DC':('PJ-036AH-SMT','CUI Devices','JACK','DC jack'),
 'P_PACK':('B3B-PH-K-S','JST','PH3','1S NTC'),
 'P_FUSE':('0467.750NR','Littelfuse','F0603','750mA'),
 'P_L':('XAL5050-682MEC','Coilcraft','XAL5050','6.8uH'),
 'P_D':('SS24-E3/52T','Vishay','SMB','SS24'),
 'P_TVS':('SMF6.0A','Littelfuse','SOD123FL','TVS'),
 'P_DREV':('SS14-E3/61T','Vishay','SMA','SS14'),
 'P_COMP':('GRM1885C1H332JA01D','Murata','0603','3.3nF'),
 'P_HI':('RT0603BRD0764K9L','Yageo','0603','64.9kΩ'),
 'P_LO':('RT0603BRD0718K2L','Yageo','0603','18.2kΩ'),
}
for value,mpn in [(5100,'5K1'),(3300,'3K3'),(68000,'68K'),(13000,'13K'),(6800,'6K8'),
                  (5600,'5K6'),(4700,'4K7'),(4300,'4K3'),(3900,'3K9')]:
    PARTS['P_R'+str(value)]=('RC0603FR-07'+mpn+'L','Yageo','0603',f'{value/1000:g}kΩ')

SIZES={'BC2003':(26.41,20.4),'XH2':(7.5,5.8),'RGT16':(3.4,3.4),'PW8':(7.2,3.2),'DBV5':(3.9,3.05),'USB6':(10.4,7.6),
       'JACK':(16.8,18),'PH3':(8,5.2),'XAL5050':(5.6,5.7),'F0603':(2.6,1.1),
       'SMA':(5.6,2.9),'SMB':(6.2,3.8),'SOD123FL':(4.1,1.95)}
TWO={'F0603':(.85,.9,1.1),'XAL5050':(1.655,1.18,4.7),'SMA':(2.0,1.6,1.8),
     'SMB':(2.25,1.7,2.4),'SOD123FL':(1.45,1.2,1.45)}

def lands(pkg):
    if pkg=='BC2003':
        yield 11.905,0,2.6,5.56,0
        yield 0,0,17.8,17.8,0
        yield -11.905,0,2.6,5.56,0
    elif pkg=='XH2':
        for x in (-1.25,1.25):yield x,0,1.75,1.75,1
    elif pkg=='RGT16':
        for k in range(4):
            for i in range(4):
                x,y,w,h=-1.4,.75-i*.5,.60,.252
                for _ in range(k):x,y,w,h=-y,x,h,w
                yield x,y,w,h,0
        yield 0,0,1.68,1.68,0
    elif pkg=='PW8':
        for side in [-1,1]:
            for i in range(4):yield side*2.9,side*(i-1.5)*.65,1.4,.38,0
    elif pkg=='DBV5':
        for x,y in [(-1.4,.95),(-1.4,0),(-1.4,-.95),(1.4,-.95),(1.4,.95)]:
            yield x,y,1.1,.6,0
    elif pkg=='USB6':
        for x,w in zip([-2.75,-1.52,-.5,.5,1.52,2.75],[.8,.76,.7,.7,.76,.8]):
            yield x,3,w,1.2,0
        # Oversize round plated holes replacing slotted shield cutouts. Verify fit on first article.
        for y in (2.92,-.88):
            for x in (-4.32,4.32):yield x,y,1.64,1.64,1.1
    elif pkg=='JACK':
        yield .7,6.8,3.3,4.4,0
        for x in (-6.45,6.45):yield x,-2.2,3.9,6.2,0
    elif pkg=='PH3':
        for x in (-2,0,2):yield x,0,1.5,1.5,.85
    else:
        d,w,h=TWO[pkg]
        yield -d,0,w,h,0
        yield d,0,w,h,0

# Schematic names, pin sequence on each side, half-width, half-height.
SYMBOLS={
 'BC2003':('P1 NEG P2',[],[1,2,3],30,35),
 'XH2':('OUT GND',[1,2],[],30,25),
 'RGT16':('TS BAT BAT CE# EN2 EN1 PG# VSS CHG# OUT OUT ILIM IN TMR ITERM ISET EP',
          [13,2,3,1,4,5,6,8,17],[10,11,12,16,14,15,7,9],55,95),
 'PW8':('COMP FB EN PGND SW IN FREQ SS',[6,3,7,4],[5,2,1,8],50,45),
 'DBV5':('IN GND EN NC OUT',[1,3,2],[5,4],40,35),
 'USB6':('B12 B9 A5 B5 A9 A12 SH1 SH2 SH3 SH4',[],list(range(1,11)),30,105),
 'JACK':('TIP SLEEVE NC',[],[1,2,3],35,35),
 'SMA':('K A',[2],[1],15,10),
 'PH3':('BAT+ NTC GND',[],[1,2,3],35,35),
 'F0603':('1 2',[1],[2],15,10),
 'XAL5050':('1 2',[1],[2],15,10),
 **{pkg:('K A',[1],[2],15,10) for pkg in ('SMB','SOD123FL')}
}

def add_eeg(plan,request):
    s=plan['spec']
    power=select(request,rails='5V+3V3',avg_ma=102,peak_ma=102,ambient_c=s['ambient_max_c'])
    plan['power']=power
    plan['gates'].extend(power['gates'])
    b=plan['board'];layout=plan['schematic_layout']
    pos=b['placement_mm'];mods=layout['modules']
    pos.pop('J2');mods[2][2].remove('J2')
    b['connector_drills'].pop('J2')
    plan['parts']=[p for p in plan['parts'] if p[0]!='J2']
    usb=power['port']=='usb_c'
    b['passive_package']='0603 / 0805 / 1210 + power packages'
    # Positions below define local groups only. The floorplan search places them on the PCB.
    layout['sheet_bounds']=[1820,825]
    mods.extend([['06   INPUT   /   POWER PATH   /   PACK',[1160,445,1800,805],[]],
                 ['07   BOOST   /   650 kHz',[1160,205,1800,440],[]],
                 ['08   LOW NOISE REGULATORS',[1160,40,1800,200],[]]])
    def add(g,r,k,x,y,angle,sx,sy,ns):
        pins={str(i):n for i,n in enumerate(ns.split(),1) if n!='-'}
        plan['floating'].extend(r+'.'+str(i) for i,n in enumerate(ns.split(),1) if n=='-')
        mods[g][2].append(r)
        pos[r]=[x,y,angle]
        plan['parts'].append([r,k,sx,sy,pins,0])
    if usb:
        add(5,'J2','P_USB',76,3,0,1220,645,'GND VBUS CC1 CC2 VBUS GND GND GND GND GND')
        add(5,'R28','P_R5100',74.9,8.4,90,1350,625,'CC1 GND')
        add(5,'R29','P_R5100',77.1,8.4,90,1350,580,'CC2 GND')
        add(5,'D2','P_TVS',79.9,9.35,90,1350,530,'ADP GND')
        add(5,'F1','P_FUSE',73.1,8.6,90,1410,715,'VBUS ADP')
        layout['links'].append(['VBUS','J2.2','F1.1'])
    else:
        add(5,'J2','P_DC',81,8,0,1220,695,'JACKP GND -')
        add(5,'F1','P_FUSE',71.4,14.2,90,1350,715,'JACKP FUSED')
        add(5,'D2','P_DREV',68.5,13.4,270,1435,715,'ADP FUSED')
        layout['links'].extend([['JACKP','J2.1','F1.1'],['FUSED','F1.2','D2.2'],['ADP','D2.1','U3.13']])
    add(5,'J5','P_PACK',0,0,270,1220,490,'PACK TS GND')
    add(5,'U3','P_CHG',76.5,23,180,1580,635,
        'TS PACK PACK GND GND SYS - GND - SYS SYS ILIM ADP TIMER - ISET GND')
    if usb:layout['links'].append(['ADP','F1.2','U3.13'])
    add(5,'C40','C23630',75.5,19.5,270,1420,760,'ADP GND')
    add(5,'C41','C398815',80.05,23,0,1435,480,'PACK GND')
    add(5,'C42','C398815',73.0,23.95,180,1730,760,'SYS GND')
    add(5,'R30','P_R3300',73.0,21.5,180,1730,660,'ILIM GND')
    add(5,'R31','P_R'+str(power['iset_ohm']),78.9,19.5,270,1730,610,'ISET GND')
    add(5,'R32','P_R68000',77.2,19.5,270,1730,560,'TIMER GND')
    add(6,'U4','P_BOOST',61,23,0,1350,335,'COMP FB SYS GND SW SYS GND SS')
    add(6,'L1','P_L',68.75,20.1,0,1520,365,'SW SYS')
    add(6,'D1','P_D',62.5,19,0,1520,315,'PRE SW')
    add(6,'C43','C398815',66.2,24.85,90,1230,255,'SYS GND')
    add(6,'C44','C398815',60.3,15.35,270,1710,380,'PRE GND')
    add(6,'C45','C398815',58.4,15.35,270,1710,340,'PRE GND')
    add(6,'C46','C14663',63.85,25.8,0,1710,245,'SS GND')
    add(6,'R33','P_HI',56.35,22.7,90,1510,275,'PRE FB')
    add(6,'R34','P_LO',56.35,20,270,1510,230,'FB GND')
    add(6,'R35','P_R13000',58.2,25.6,0,1340,255,'COMP RC')
    add(6,'C47','P_COMP',58.2,27.2,0,1710,290,'RC GND')
    layout['links'].append(['SW','U4.5','L1.1'])
    for i,(n,y,k) in enumerate([('AV5',10,'P_5V'),('D3V3',32,'P_3V')]):
        x=59.5
        add(7,'U'+str(5+i),k,x,y,180,1320+i*310,105,'PRE GND PRE - '+n)
        add(7,'C'+str(48+2*i),'C23630',x+3.1,y,90,1225+i*310,65,'PRE GND')
        add(7,'C'+str(49+2*i),'C23630',x-3.1,y,90,1430+i*310,65,n+' GND')
    b['connector_drills']['J5']=[.85,3,2]
    b['special_drills']=[]
    b['short_connections_mm'] += [('C40','U3',4),('C41','U3',4),('C42','U3',4),
        ('L1','U4',8.5),('D1','U4',5),('R33','U4',5.5),('R34','U4',6),
        ('C43','U4',6),('C44','D1',4.5),('C45','D1',6),
        *[('C'+str(i),'U'+str(5+(i-48)//2),3.5) for i in range(48,52)]]
    b['power_nets']=['SW','SYS','PRE','ADP','PACK']+(['VBUS','CC1','CC2'] if usb else ['JACKP','FUSED'])
    b['max_route_mm'].update(SW=10,FB=9,ADP=26,PACK=24,SYS=55,PRE=65)
    b['priority_nets']=list(b['max_route_mm'])
    b['keepaway_mm'] += [(n,b['power_nets'],30) for n,_,_ in b['keepaway_mm']]
    b['keepaway_mm'] += [('REF',b['power_nets'],23)]
    b['power_flow']=['J2','F1']+([] if usb else ['D2'])+['U3','L1','D1','U5']
    from eeg_compact import choose
    return choose(plan)


def validate(plan,pos):
    b=plan['board']
    parts={r:(c,n) for r,c,_,_,n,*_ in plan['parts']}
    power=plan['power']
    if power['battery']!='liion_1s' or not power['onboard']:raise ValueError('EEG 电源接口')
    if parts['U3'][1]!={'1':'TS','2':'PACK','3':'PACK','4':'GND','5':'GND','6':'SYS','8':'GND',
                         '10':'SYS','11':'SYS','12':'ILIM','13':'ADP','14':'TIMER','16':'ISET','17':'GND'}:
        raise ValueError('充电保护网络不完整')
    if parts['J5'][1]!={'1':'PACK','2':'TS','3':'GND'} or parts['R31'][0]!='P_R'+str(power['iset_ohm']):
        raise ValueError('电池温度检测或电流设定不符')
    if power['port']=='usb_c':
        if parts['J2'][0]!='P_USB' or any(parts['R'+str(28+i)]!=('P_R5100',{'1':'CC'+str(i+1),'2':'GND'}) for i in range(2)):
            raise ValueError('USB-C CC 电阻不完整')
    elif parts['J2'][0]!='P_DC' or parts['D2'][1]!={'1':'ADP','2':'FUSED'}:
        raise ValueError('DC 反接保护')
    for r,pins in {
        'F1':('VBUS ADP' if power['port']=='usb_c' else 'JACKP FUSED'),
        'J2':('GND VBUS CC1 CC2 VBUS GND GND GND GND GND' if power['port']=='usb_c' else 'JACKP GND -'),
        'D2':('ADP GND' if power['port']=='usb_c' else 'ADP FUSED'),
        'D1':'PRE SW','L1':'SW SYS','U4':'COMP FB SYS GND SW SYS GND SS',
        'U5':'PRE GND PRE - AV5','U6':'PRE GND PRE - D3V3',
        'R33':'PRE FB','R34':'FB GND','R31':'ISET GND','R32':'TIMER GND'
    }.items():
        if parts[r][1]!={str(i):v for i,v in enumerate(pins.split(),1) if v!='-'}:
            raise ValueError('电源引脚或极性不符 '+r)
    for r,k in {'F1':'P_FUSE','R33':'P_HI','R34':'P_LO','U5':'P_5V','U6':'P_3V','R32':'P_R68000',
                'D2':'P_TVS' if power['port']=='usb_c' else 'P_DREV'}.items():
        if parts[r][0]!=k:raise ValueError('电源物料与计算不符 '+r)
    for r in mods_refs(plan):
        if pos[r][0]<b['power_start_x']:raise ValueError('电源器件进入信号区 '+r)
    if pos['J2'][2]!=0 or pos['J5'][2]!=270:raise ValueError('电源入口朝向')
    if max(pos['U3'][1],pos['U4'][1])-pos['J2'][1]<12:raise ValueError('电源方向')
    for a,c in zip(b['power_flow'],b['power_flow'][1:]):
        if not (set(parts[a][1].values())&set(parts[c][1].values())-{'GND'}):
            raise ValueError('电源主链中断 '+a)
    if any(dist(pos[r][:2],pos['U1'][:2])<30 for r in ['U3','U4','D1','L1','F1','J2','J5']):
        raise ValueError('开关电源靠近敏感输入')
    if any(p[1]==16 and p[2]<22.29 for p in b['planes']):raise ValueError('电源平面覆盖输入')

def mods_refs(plan):
    return [r for _,_,refs in plan['schematic_layout']['modules'][5:] for r in refs]
