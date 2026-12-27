"""AIR8 placement compiler. Component outlines include pad extensions."""
from math import dist,pi
from air8_parts import PARTS,SIZES,lands,FP,G,V,A,D,VIDEO
from packing import inspect,largest_gap,enforce

def compose(width,height):
    width-=10
    w,h=width-10,height-10
    placements={};parts=[];links=[];groups=[];flows=[];short=[];limits={};holes=[];nc=[]
    fx,fy=w-30,h-32
    def zone(name,rect):
        groups.append((name,rect,[]))
    def put(r,k,x,y,sx,sy,nets,a=0):
        pkg=PARTS[k][2]
        if not isinstance(nets,dict):nets=dict(enumerate(nets,1))
        p={str(i):n for i,n in nets.items() if n}
        placements[r]=[round(x,4),round(y,4),a]
        parts.append([r,k,sx,sy,p,0])
        groups[-1][2].append(r)
        for i,_ in enumerate(lands(pkg),1):
            if str(i) not in p:nc.append(r+'.'+str(i))
        return r
    for i in range(8):
        y=10.5+(7-i)*(h-21)/7
        sy=1800-235*i
        zone(f'0{i+1}   /   RX {i}     AC INPUT   -   LOW NOISE GAIN   -   SAR 12 BIT',[20,sy-110,1190,sy+115])
        j,c,o,r,u=f'J{i+1}',f'C{i+1}',f'U{i+2}',f'R{i+1}',f'U{i+10}'
        rx,bp,fb,vo,vin,sd=[s+str(i) for s in ('RX','BP','FB','VO','IN','SD')]

        put(c,'C57112',5.8,y-1.05,245,sy,['LIM'+str(i),bp])
        put(o,'P_OP',11,y,450,sy,[vo,G,bp,fb,A],180)
        put(r,'P_47R',15.1,y-.95,665,sy+10,[vo,vin])
        put(u,'P_ADC',20,y,870,sy+10,[A,G,vin,'SCLK'+str(i//4),sd,'CSN'+str(i//4)])
        links.extend([[bp,c+'.2',o+'.3'],[vo,o+'.1',r+'.1'],[vin,r+'.2',u+'.3']])
        flows.append([c,o,r,u])
        for net,m in [(rx,42),(bp,9),(vo,13),(fb,11),(vin,8),(sd,62)]:limits[net]=m
        for a,b,m in [(c,o,9.0),(o,r,4.5),(r,u,5.2)]:short.append([a,b,m])
        aux=[('R','P_100K',6,y-2.7,[bp,'VM'],0),('R','P_1K',7.4,y+.75,['HG'+str(i),fb],0),
             ('R','P_30K',11,y+2.25,[fb,vo],0),('C','P_68P',11,y+3.5,[fb,vo],0),
             ('C','C14663',7.9,y+2.22,[A,G],180),('C','P_CA',17.35,y-1.56,[vin,G],270),
             ('C','C14663',18.6,y+2.7,[A,G],0)]
        for t,(fam,k,x1,y1,nets,a) in enumerate(aux):
            ref=put(fam+str(100+i*10+t),k,x1,y1,150+285*(t%4),sy+(65 if t<4 else -70),nets,a)
            short.append([ref,u if t>=5 else o,[6.4,4.6,3,4,4.6,3.8,3.2][t]])
        short.append(['J1',c,31])
    zone('09   /   FPGA      GW1NR-9C   |   CONFIG   |   JTAG 1V8   |   CLOCK',[1210,700,2070,1915])
    put('U1','P_FPGA',fx,fy,1430,1300,FP,270)
    put('J17','P_H6',fx,h-2.6,1810,1800,['V18','TMS','TCK','TDI','TDO',G],180)
    for i,(net,rail) in enumerate([('MODE0',G),('MODE1',G),('JTSEL',G),('RECFG','V18')]):
        put('R'+str(200+i),'P_R4700',fx+7.8+(i%2)*3.2,fy+5.9+2*(i//2),1850,1660-55*i,[net,rail])
    put('Y1','P_CLK',fx,fy-15,1820,1340,[D,G,'XO',D])
    put('R204','P_33R',fx+3,fy-10.8,1850,1250,['XO','CLK24'])
    put('C201','C57112',fx-5.3,fy-14,1850,1180,[D,G],90)
    short.extend([['Y1','R204',5.5],['Y1','C201',5.6],['Y1','U1',16]])
    limits.update(XO=5,CLK24=19)
    for i,(x,y,power) in enumerate([(9.6,4.6,'V12'),(-7,5.6,'V12'),(-7,-5.6,'V12'),(7,-7.35,'V12'),
                         (-9,4,D),(-10,-7.3,D),(2,-9,D),(5.4,-9,D),(10,-7.4,D),(7,2.7,D),(-.85,7,'V18')]):
        ref=put('C'+str(210+i),'C14663',fx+x,fy+y,1755+185*(i%2),1090-55*(i//2),[power,G])
        short.append([ref,'U1',12.6])
    for i,n in enumerate(['SCK0','CS0','SCK1','CS1']):
        dest=('SCLK' if i%2==0 else 'CSN')+n[-1]
        put('R'+str(210+i),'P_33R',fx-13.5,fy-.6-i*1.5,1330+i*190,760,[n,dest],180)
        limits[n]=21;limits[dest]=94
    zone('10   /   TX 0 .. 7      5 V SINGLE ENDED   |   SEPARATE PIEZO ARRAY',[2090,700,3080,1915])
    for i in range(8):
        x=fx-19.5+5.85*i
        y=1800-i*145
        tx,drv,emit=[k+str(i) for k in ('TX','DRV','OUT')]
        u=put('U'+str(18+i),'P_TX',x,7,2280,y,[G,tx,G,drv,V],270)
        r=put('R'+str(20+i),'P_680R',x-.95,3.3,2470,y+10,[drv,emit],270)

        put('C'+str(20+i),'C14663',x+2.3,6,2865,y,[V,G],270)
        put('R'+str(30+i),'C25804',x,10.15,2865,y+55,[tx,G])
        links.append([drv,u+'.4',r+'.1'])
        short.extend([[u,r,4],[r,'J9',28],[u,'C'+str(20+i),3],[u,'R'+str(30+i),3.5]])
        limits[drv]=5;limits[emit]=34
    zone('11   /   VIDEO     640 x 480   |   FIXED MODE DVI',[1210,20,2060,680])
    hp=[VIDEO[0],G,VIDEO[1],VIDEO[2],G,VIDEO[3],VIDEO[4],G,VIDEO[5],VIDEO[6],G,VIDEO[7],
        None,None,None,None,G,'H5','HPD5',G,G,G,G]
    put('J18','P_HD',w-5.78,fy-3.3,1770,410,hp,90)
    for i,n in enumerate(VIDEO):
        put('R'+str(50+i),'P_TM',fx+13,fy+1.2-i*1.0,1420,570-60*i,['F'+n,n])
        limits['F'+n]=12;limits[n]=12
    put('R58','P_22K',w-14,fy-10,1360,60,['HPD5','HPD'])
    put('R59','P_39K',w-14,fy-11.8,1560,60,['HPD',G])
    put('F2','P_FUSE',w-7,fy-14,1750,65,[V,'H5'])
    put('C60','C14663',w-11,fy-14,1930,65,['H5',G])
    zone('12   /   SUPPLY    5V INPUT   |   ANALOG   |   CORE   |   VREF',[2080,20,3080,680])
    put('J19','P_PWR',w-11,h-3.6,2180,565,['VIN',G])
    put('F1','P_F1',w-16.9,h-3.3,2440,580,['VIN',V],180)
    for i,(reg,src,rail,x,y) in enumerate([('33',V,A,26,h-7),('12',D,'V12',fx,h-13),('18',D,'V18',w-9,17.5)]):
        ref=put('U'+str(26+i),'P_L'+reg,x,y,2240,435-i*95,[src,G,src,None,rail],180 if i==0 else 0)
        sign=1 if i else -1
        for k,(net,dx) in enumerate([(src,-3.7),(rail,3.7)]):
            cap=put('C'+str(70+2*i+k),'C15849',x+dx*sign,y,2470+k*245,430-i*95,[net,G],90)
            short.append([ref,cap,4])
    for i,(rail,x,y) in enumerate([(A,22,h-3),('V12',fx+6.7,h-14),('V18',w-9,14.6),(D,fx,h-6),(V,w-6,h-8)]):
        put('C'+str(80+i),'C398815',x,y,2190+190*i,160,[rail,G])
    for i,nets in enumerate([[A,'VM'],['VM',G],['VM',G],['VM',G]]):
        put(('R' if i<2 else 'C')+str(90+i),['C25804','C25804','C398815','C14663'][i],9+i*3.3,h-3,2220+210*i,90,nets)
    zone('13   /   SPI   |   AI + SYNC',[3100,20,3410,1915])
    groups[-1]=('13   /   BOARD I-O   |   BOOT',groups[-1][1],[])
    # Repack the analog bank, video and control islands around the two cable exits.
    for pos in placements.values():
        pos[0]+=10;pos[1]+=10
    w,h=width,height
    fx+=10;fy+=10
    for part in parts:part[2]+=330
    for _,box,_ in groups:
        box[0]+=330;box[2]+=330
    zone('14   /   RX FLEX   |   0.5 mm',[20,20,335,1915])
    def harness(label):return [n for i in range(8) for n in (label+str(i),G)]+[G,G]
    put('J1','P_FFC',4.25,h/2+5,165,980,harness('RX'),270)
    put('J9','P_FFC',fx+.5,4.25,3020,1280,harness('OUT'))
    groups[-1][2].remove('J9');groups[9][2].append('J9')
    # Cable tails use net labels. Each analog channel is wired from the coupling cap to the ADC.
    zone('15   /   USB-C SERIAL   |   DIGITAL SUPPLY',[3760,20,4590,1915])
    put('U29','P_33',w-19,h-10.6,3960,1740,[G,D,V,D],270)
    put('C301','C398815',w-13,h-10.6,4270,1770,[V,G],90)
    put('C302','C398815',w-24.8,h-9,4270,1680,[D,G],90)
    uy=h-20
    put('J21','P_USBC',w-3.9,uy,3950,1420,[G,'USB5',None,'CC1','DM','DP','DM','DP',None,'CC2','USB5',G,G,G,G,G],90)
    put('U30','P_UART',w-14,uy,4340,1420,['DP','DM',G,None,'U33','BR_TX','BR_RX','U33'],180)
    put('U31','P_L33',w-21,uy,3960,1120,['USB5',G,'USB5',None,'U33'])
    put('C303','C15849',w-24.6,uy,4230,1150,['USB5',G],90)
    put('C304','C15849',w-18.25,uy,4430,1150,['U33',G],90)
    put('C305','C14663',w-14.5,uy-3.9,4230,1050,['U33',G])
    put('R301','P_CC',w-8.9,uy-4,3950,875,['CC1',G],90)
    put('R302','P_CC',w-8.9,uy+4,4230,875,['CC2',G],270)
    put('R303','P_R3',w-11.6,uy-4,3950,765,['UART_TX','BR_RX'])
    put('R304','P_R3',w-11.6,uy-5.65,4230,765,['UART_RX','BR_TX'])
    put('R305','P_1K',w-8,uy-6.3,3960,635,[D,'ON'])
    put('D1','P_LED',w-4,uy-6.3,4200,635,[G,'ON'],180)
    short.extend([['J21','U30',11],['U30','C305',4.3],['U31','C303',4],['U31','C304',4],
                  ['U29','C301',6.2],['U29','C302',6.2],['J19','F1',6.2],['J18','U1',27]])
    limits.update({'BP'+str(i):(13 if i in (0,1,6,7) else 10.5) for i in range(8)})
    limits.update(DP=18,DM=18,UART_TX=80,UART_RX=80)
    # Compact integral board. Move the full analog chain, not just the flex cable.
    for i in range(8):
        yy=23.85+(7-i)*(h-32.75)/7
        dy=yy-placements[f'U{2+i}'][1]
        for ref in flows[i]+[('R' if t<3 else 'C')+str(100+i*10+t) for t in range(7)]:
            p=placements[ref];p[0]=round(p[0]-4.55,4);p[1]=round(p[1]+dy,4)
        if i in (0,1,6,7):
            for ref in [f'C{i+1}']:placements[ref][0]-=3.4
        tx=[.3,6.8,13.3,19.8,25,30,35,40][i]
        for ref in [f'U{18+i}',f'R{20+i}',f'R{30+i}',f'C{20+i}']:
            p=placements[ref];p[0]=round(p[0]+tx-(fx-19.5+5.85*i),4);p[1]-=3.9
        placements[f'R{30+i}'][1]-=.35
        placements[f'R{20+i}'][1:]=[9.95,0 if i<4 else 180]
    def move(r,x,y):placements[r][:2]=[x,y]
    move('R170',11.02,24.65);placements['R170'][2]=0;move('C8',7.85,23.85)
    move('J1',4.25,h/2+7.45);move('J9',23.5,3.9)
    for i,r in enumerate(['C70','U26','C71']):move(r,26.5-i*3.7,h-3.6)
    move('C80',15.6,h-3.4)
    for i,r in enumerate(['R90','R91','C92','C93']):move(r,9.4+(i%2)*3.3,h-5.33 if i>=2 else h-3.5)
    for i,r in enumerate(['C74','U28','C75']):move(r,29.5+i*3.7,21)
    move('C82',33.2,18)
    move('Y1',fx-3,fy-15);move('R204',fx-.3,fy-10.8);move('C201',fx-8.3,fy-14)
    move('C60',w-5,fy-13.2);move('F2',w-9.2,fy-12.1)
    move('R59',w-15.7,fy-11.8)
    move('U27',fx-11,h-14.4);move('C72',fx-14.7,h-14.4);move('C73',fx-7.3,h-14.4)
    move('C81',fx-11,h-18)
    move('C83',fx-3,h-7)
    from air8_npu import place
    place(put,zone,placements,short,limits,w,h)
    # Repitch the whole board including the local power islands. Keep left cable datum.
    for r,p in placements.items():
        if r!='J1':p[0]=round(p[0]+10,5)
    w+=10
    for r in ['R90','R91','C92','C93']:placements[r][0]-=9.25
    for i in range(8):
        y=placements['U'+str(i+2)][1]
        u=1800-235*i
        zone(f'{17+i}   /   INPUT LIMITER + GAIN   {i}',[5740,u-110,6660,u+115])
        def put_rx(ref,k,x,dy,sx,sy,nets,a=0):
            return put(ref+str(i+400),k,x,round(y+dy,4),sx,sy,nets,a)
        rx='RX'+str(i);li='LIM'+str(i);hg='HG'+str(i);lg='LG'+str(i)
        r=put_rx('R','P_1K',(5.8 if i in (0,7) else 8.3 if i in (1,6) else 11.07),.25,5840,u+15,[rx,li])
        d=put_rx('D','P_BAT',(10.25 if i in (0,7) else 12 if i in (1,6) else 14.15),.25,6080,u+15,[G,G,li],90)
        q=put_rx('Q','P_GATE',17.78,1.25,6460,u+15,['GAIN',G,lg],180)
        c=put_rx('C','P_68N',20.63,2.95,6280,u-55,[lg,hg])
        k=put_rx('R8','P_CC',20.63,1.85,6500,u-55,[lg,G])
        # Names of per-channel helper resistors are R8400..R8407.
        move('C'+str(i+1),17.76,y-1.45)
        move('R'+str(100+i*10),20.55,y-1.36)
        move('R'+str(101+i*10),22.85,y+.75)
        flows[i][:0]=[r]
        short.extend([[d,r,4.6],[d,flows[i][1],7.8],[q,c,4],[q,k,4],[c,'R'+str(101+10*i),3.2]])
        limits.update({li:12,hg:8,lg:9})
    # Reinstate a physical gate pulldown, including during FPGA configuration.
    put('R480','P_270R',41,52,5850,105,['PGA_CTL','GAIN'])
    put('R481','P_100K',44,52,6050,105,['GAIN',G])
    limits['PGA_CTL']=30;limits['GAIN']=125
    for x in (3.8,w-3.8):
        for y in (3.8,h-3.8):holes.append([x,y])
    board=dict(width_mm=w,height_mm=h,layers=4,dielectric_mm=.10,placement_mm=placements,signal_flow=flows[0],channel_flows=flows,
               short_connections_mm=short,priority_nets=list(limits),max_route_mm=limits,hole_diameter_mm=3.2,
               mounting_holes_mm=holes,passive_package='0603 + 0402 video',power_start_x=39,air_array=True,npu=True,
               locating_holes_mm=[[w-6.28,uy+i*2.89,.65] for i in (-1,1)],
               connector_drills={r:(1.02,int(k[3:]),2.54) for r,k,*_ in parts if k.startswith('P_H') and k!='P_HD'},
               density_limits=dict(max_area_mm2=6600,min_fill_percent=31,max_gap_mm2=240,max_power_gap_mm2=155))
    board['connector_drills']['J19']=(1.,2,2.5)
    return dict(parts=parts,board=board,schematic_layout=dict(links=links),floating=nc)

def measure(plan):
    b=plan['board'];w,h=b['width_mm'],b['height_mm']
    boxes={};area=0;gap=100
    for ref,k,*_ in plan['parts']:
        x,y,a=b['placement_mm'][ref]
        u,v=SIZES[PARTS[k][2]]
        if a%180:u,v=v,u
        area+=u*v
        l,r,d,t=x-u/2,x+u/2,y-v/2,y+v/2
        if min(l,d,h-t,w-r if ref not in ('J18','J21') else 1)<.3:raise ValueError('edge '+ref)
        if ref=='J18' and abs(w-r)>.01:raise ValueError('HDMI setback')
        for hx,hy in b['mounting_holes_mm']:
            if dist((max(l-hx,hx-r,0),max(d-hy,hy-t,0)),(0,0))<3.4:raise ValueError('mount '+ref)
        for key,(p,q,s,z) in boxes.items():
            g=max(l-s,p-r,d-z,q-t)
            if g<.18:raise ValueError(f'courtyard {ref} {key} {g:.3f}')
            gap=min(gap,g)
        boxes[ref]=l,d,r,t
    m=inspect(b,boxes.values(),100*area/(w*h-4*pi*3.6**2),3.6)
    # Zone containing the actual supply entry, output LDOs and bypass banks.
    m['power_gap']=largest_gap(w,h,list(boxes.values())+[(0,0,w,h-18),(0,h-18,39,h),
                        (w-7.4,h-7.4,w,h)])
    return dict(m,min_package_gap_mm=gap,package_area_mm2=area,power_zone_mm=[39,h-18,w,h])

