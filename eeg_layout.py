"""Coordinate conventions: mm, Y up, pin 1 at upper left for QFP, CCW numbering."""
from math import dist,pi
from eeg import PARTS, SPI

PADS={'0603':(.75,.8,.85),'0805':(.95,1,1.3),'1210':(1.5,1.3,2.55)}
SIZES={'TQFP64':(12.8,12.8),'LQFP64':(12.8,12.8),'HDR16':(32,2),'HDR4':(10.16,2.54),
       **{k:(2*d+w,h) for k,(d,w,h) in PADS.items()}}
import power_domain
SIZES.update(power_domain.SIZES)
def lands(package):
    if package in power_domain.SIZES:
        yield from power_domain.lands(package)
        return
    if package.endswith('64'):
        for edge in range(4):
            for i in range(16):
                x,y,w,h=-5.65,3.75-.5*i,1.5,.28
                for _ in range(edge): x,y,w,h=-y,x,h,w
                yield x,y,w,h,0
    elif package.startswith('HDR'):
        n,p,d,h=(16,2,1.45,.9) if package=='HDR16' else (4,2.54,1.7,1.1)
        for i in range(n): yield (i-(n-1)/2)*p,0,d,d,h
    else:
        delta,w,h=PADS[package]
        for i in (-1,1): yield i*delta,0,w,h,0

def measure(plan,pos):
    b=plan['board']
    boxes={}
    for r,code,*_ in plan['parts']:
        x,y,a=pos[r]
        w,h=SIZES[PARTS[code][2]]
        if a%180: w,h=h,w
        boxes[r]=(x,y,w,h)
    gaps=[]
    for r,(x,y,w,h) in boxes.items():
        if r=="J2" and plan.get("power"):
            if abs(y-(3 if plan['power']['port']=='usb_c' else 8))>.02: raise ValueError("入口伸出量")
            # The mating face extends beyond the milled edge.
            gaps.append((min(x-w/2,b['width_mm']-x-w/2,b['height_mm']-y-h/2),r,'edge'))
        else: gaps.append((min(x-w/2,b['width_mm']-x-w/2,y-h/2,b['height_mm']-y-h/2),r,'edge'))
        for a,c in b['mounting_holes_mm']:
            gaps.append((dist((max(abs(a-x)-w/2,0),max(abs(c-y)-h/2,0)),(0,0))-3,r,'M2 clearance'))
        for s,(u,v,j,k) in boxes.items():
            if s<r: gaps.append((max(abs(u-x)-(j+w)/2,abs(v-y)-(k+h)/2),r,s))
    area=b['width_mm']*b['height_mm']
    fill=sum(w*h for x,y,w,h in boxes.values())/(area-4*pi*3**2)
    if min(gaps)[0]<.20:raise ValueError(('封装间隙不足',min(gaps)))
    if plan.get("power"):
        power_domain.validate(plan,pos)
    if len(b['channel_flows'])!=16: raise ValueError('Missing differential legs')
    for i,flow in enumerate(b['channel_flows']):
        j,r,c,adc,mcu=flow
        if flow!=['J1',f'R{i+1}',f'C{i//2+1}','U1','U2'] or abs(pos[r][1]-pos[c][1])>.76:
            raise ValueError('EEG differential pair placement')
    for r in b['connector_drills']:
        x,y,a=pos[r]
        if min(x,y,b['width_mm']-x,b['height_mm']-y)>4: raise ValueError('Connector '+r)
    # A part on the opposite side of the IC can pass a centre-to-centre test.
    from eeg_route import pads
    points=pads(dict(plan,board=dict(b,placement_mm=pos)))
    bypass={}
    for i in range(9,40):
        ref=f'C{i}'
        n,x,y,*_=points[ref+'.1']
        target='U1.' if i<29 else 'U2.'
        distance,pin=min((dist((x,y),(u,v)),pin) for pin,(net,u,v,*_) in points.items()
                         if pin.startswith(target) and n==net)
        limit=10 if i in (25,28,39) else 5.8 if i in (12,13,16) else 5
        if distance>limit: raise ValueError('Bypass pad separation '+ref)
        bypass[ref]=dict(pin=pin,gap_mm=distance,limit_mm=limit)
    return dict(bypass_pad_centers=bypass,area_mm2=area,usable_fill_percent=100*fill,minimum_box_gap_mm=min(gaps),boxes=boxes)

def synthesize(rc):
    pos={}; parts=[]; links=[]; groups=[[] for _ in range(5)]
    def add(g,r,code,sch,p,nets,angle=0):
        groups[g].append(r);pos[r]=p
        parts.append([r,code,*sch,{str(k):v for k,v in nets.items()},angle])
    ag='AV5'; dg='D3V3'; gnd='GND'
    u={i:gnd for i in [17,18,20,23,25,31,32,33,38,41,49,51,53,57,58,60,62]}
    u.update({i:ag for i in (19,21,22,54,56,59)})
    u.update({24:'REF',26:'VC4',28:'VC1',30:'VC2',35:'PD_N',42:'IO1',44:'IO2',45:'IO3',46:'IO4',
              48:dg,50:dg,52:'CLKSEL',55:'VC3'})
    m={i:dg for i in (1,13,19,32,48,64)}
    m.update({12:gnd,18:gnd,63:gnd,7:'NRST',29:'TX',30:'RX',31:'MC1',46:'SWDIO',47:'MC2',49:'SWCLK',60:'BOOT'})
    for a,(b,n) in SPI.items():
        m[b]=u[a]=n
        links.append([n,f'U1.{a}',f'U2.{b}'])
    flows=[]; priority={}; j1={}
    for i in range(16):
        pin=i+1; ch=8-i//2; suffix=str(ch)+'NP'[i%2]
        raw='E'+suffix; n='A'+suffix
        y=755-60*(i//2)-40*(i%2)
        u[pin]=n;j1[pin]=raw
        r='R'+str(pin);c='C'+str(i//2+1)
        add(0,r,rc,(165,y),(8.6,20+(7.5-i)*1.5,0),{1:raw,2:n})
        if i%2==0:
            add(0,c,'C57112',(245,y-20),(11,20+(3.5-i//2)*3,270),{1:n,2:'A'+str(ch)+'P'},270)
        links.extend([[raw,'J1.'+str(pin),r+'.1'],[n,r+'.2','U1.'+str(pin),[[245,y]]]])
        flows.append(['J1',r,c,'U1','U2'])
        priority.update({raw:9,n:17})
    add(0,'J1','C5368737',(65,525),(2.5,20,270),j1)
    add(1,'U1','C476817',(410,525),(26,20,0),u)
    add(1,'U2','C15742',(760,525),(45,20,180),m)
    for i,(p,ns) in enumerate([((30,37,0),[ag,gnd,gnd,dg]),((44,37,0),['TX','RX',gnd,'NRST']),
                                ((44,3,0),['SWDIO','SWCLK',gnd,dg])],2):
        add(2,'J'+str(i),'C124378',(1080,705-145*(i-2)),p,dict(enumerate(ns,1)))
    # Pin-local capacitors. Pin 1 faces its load.
    caps=[('1',ag,20.3,11.4,270),('1',ag,21.75,11.4,270),('1',ag,23.2,11.4,270),
          ('22','REF',25.2,8.3,270),('22','REF',23.5,8.3,270),('01','REF',24.75,11.4,270),
          ('1','VC4',26.3,11.4,270),('100','VC1',28.6,7.6,270),('1','VC2',29.8,11.4,270),
          ('1',ag,22.2,28.1,90),('1',ag,23.7,28.1,90),('1','VC3',26.75,28.1,90),
          ('01','VC3',27,31,90),('1',ag,25.15,28.1,90),('1',dg,30.4,28.1,90),('1',dg,34.3,24.6,0),
          ('22',ag,24,34,0),('01',ag,23.5,31,90),('01',dg,32.3,27.9,90),
          ('22',dg,35.6,33.5,0),('01',dg,53.2,23.3,0),('01',dg,53.2,21.8,0),('1',dg,53.2,25,0),
          ('01',dg,47.8,28.2,90),('01',dg,41,28.2,90),('2','MC1',42.6,28.2,90),
          ('01',dg,41,11.8,270),('2','MC2',37.1,16.8,180),('01',dg,49,11.8,270),
          ('01','NRST',53.2,19,0),('22',dg,46,31,0)]
    pulls=[('IO1',gnd,34.3,19.3),('IO2',gnd,34.3,20.6),('IO3',gnd,34.3,21.9),('IO4',gnd,34.3,23.2),
           ('PD_N',dg,34.3,16.1),('RST_N',gnd,37.1,14.9),('CS_N',dg,36.9,25.6),
           ('CLKSEL',dg,29.1,30.7),('BOOT',gnd,46,11.7)]
    limits=[]
    for i,(key,n,x,y,angle) in enumerate(caps):
        r='C'+str(i+9)
        g=3 if i<20 else 4
        k=i if g==3 else i-20
        code={'1':'C15849','01':'C14663','22':'C398815','100':'C23742','2':'C23630'}[key]
        add(g,r,code,(105+(k//5)*140+(565 if g==4 else 0),230-(k%5)*40),(x,y,angle),{1:n,2:gnd})
        limits.append((r,'U1' if i<20 else 'U2',18 if key=='22' else 13))
    for i,(n,t,x,y) in enumerate(pulls):
        r='R'+str(i+17)
        k=i+11
        add(4,r,'C4184' if i<8 else 'C25804',(670+(k//5)*135,230-(k%5)*40),(x,y,0),{1:n,2:t})
        limits.append((r,'U1' if i<8 else 'U2',14))
    for r,n,y,v in [('R26','MOSI',22.4,300),('R27','SCLK',23.85,340)]:
        add(1,r,'C4184',(860,v),(37.1,y,180),{1:n,2:gnd})
        limits.append((r,'U2',10))
    for i in range(8):
        limits.extend([('R'+str(i*2+j),'C'+str(i+1),2.7) for j in [1,2]])
        limits.append(('C'+str(i+1),'U1',18.5))
    modules=[['01   DIFFERENTIAL INPUTS   /   8 PAIRS',[20,275,312,805]],
             ['02   ADS1299    /    SPI2    /    STM32F405',[315,275,935,805]],
             ['03   BENCH I/O',[940,275,1150,805]],
             ['04   REFERENCE    /    AFE SUPPLIES',[20,40,595,270]],
             ['05   MCU SUPPLIES    /    STRAPS',[600,40,1150,270]]]
    for j,mod in enumerate(modules): mod.append(groups[j])
    priority.update({n:25 for a,n in SPI.values()})
    priority.update(REF=15,VC1=10,VC2=8,VC3=10,VC4=8,MC1=8,MC2=8)
    holes=[[11,3.5],[11,36.5],[52.8,3.5],[52.8,36.5]]
    board=dict(width_mm=56,height_mm=40,layers=4,
        density_limits=dict(max_area_mm2=2240,min_fill_percent=28,max_gap_mm2=225),passive_package='0603 / 0805 / 1210',
        mounting_holes_mm=holes,hole_diameter_mm=2.4,placement_mm=pos,
        keepaway_mm=[(net,['MISO','MOSI','SCLK','CS_N','DRDY','RST_N','AV5','D3V3'],1.0)
                     for net in priority if net[0] in 'AE' and net[1].isdigit()],
        signal_flow=flows[0],channel_flows=flows,short_connections_mm=limits,priority_nets=list(priority),
        max_route_mm=priority,connector_drills={'J1':[.9,16,2],**{'J'+str(i):[1.1,4,2.54] for i in (2,3,4)}})
    return dict(parts=parts,board=board,schematic_layout=dict(modules=modules,links=links),
                floating=[f'{r}.{i}' for r,n in [('U1',u),('U2',m)] for i in range(1,65) if i not in n])
