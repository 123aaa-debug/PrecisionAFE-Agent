"""Serviceable schematic: one circuit per channel and connected digital/power modules."""
from module_wires import compile_module
from air8_npu import SYMBOLS,PARTS
from collections import Counter

def arrange(p):
    parts={r:v for v in p['parts'] for r in [v[0]]}
    groups=[]
    def block(title,x,y,w,h,items):
        refs=[]
        for r,a,b in items:
            parts[r][2:4]=[x+a,y+b]
            refs.append(r)
        groups.append([title,[x,y,x+w,y+h],refs])
    for i in range(8):
        t=100+10*i
        block(f'0{i+1}    RX {i}    /    LIMITER    +    AC COUPLING    +    SWITCHED FEEDBACK    +    SAR',20,20+380*(7-i),1600,365,[
            (f'R{400+i}',120,165),(f'D{400+i}',235,75),(f'C{1+i}',365,165),(f'R{t}',470,85),
            (f'U{i+2}',815,165),(f'R{t+1}',610,235),(f'R{t+2}',840,245),(f'C{t+3}',840,295),
            (f'Q{400+i}',180,255),(f'R8{400+i}',305,300),(f'C{400+i}',430,235),
            (f'C{t+4}',930,80),(f'R{i+1}',1040,175),(f'C{t+5}',1155,95),
            (f'U{i+10}',1330,175),(f'C{t+6}',1195,270)])
    block('09    TX DRIVERS    /    40 kHz    5 V    +    FLEX',1640,1510,1050,1535,
          [('J9',905,745)]+[(r,x,1395-180*i+dy) for i in range(8) for r,x,dy in
          [(f'R{30+i}',155,0),(f'U{18+i}',390,0),(f'R{20+i}',610,10),(f'C{20+i}',555,-65)]])
    block('10    VIDEO    /    DVI RGB    +    HPD',1640,765,1050,730,
          [('J18',530,385),('F2',755,245),('C60',875,170),('R58',715,95),('R59',895,95)]+
          [(f'R{50+i}',205,635-65*i) for i in range(8)])
    block('11    ARRAY INPUT    /    RX FLEX    +    GAIN CONTROL',1640,20,1050,730,
          [('J1',300,395),('R480',660,375),('R481',830,310)])
    block('12    FPGA    /    BOOT    +    CLOCK    +    JTAG 1V8    +    SAR CLOCKS',2710,1510,1320,1535,
          [('U1',660,775),('J17',120,1135),('Y1',905,540),('R204',1080,530),('C201',1110,615)]+
          [(f'R{200+i}',345,1190-70*i) for i in range(4)]+
          [(f'R{210+i}',345,535-65*i) for i in range(4)]+
          [(f'C{210+i}',160+180*(i%6),175-70*(i//6)) for i in range(11)])
    block('13    MCXN947    /    NEUTRON    +    SPI    +    SWD',4050,1510,1350,1535,
          [('U32',665,815),('J22',1135,845),('U33',235,685),('C321',120,770),('C322',395,685)]+
          [(f'R{330+i}',(1050 if i in (0,1) else 305),[460,1070,1155,1265][i]) for i in range(4)]+
          [(f'C{330+i}',125+180*(i%7),160-70*(i//7)) for i in range(14)])
    block('14    POWER    /    5 V INPUT    +    REGULATORS    +    VM',2710,20,1320,1475,
          [('J19',130,1350),('F1',345,1360),('C84',520,1330),('U29',710,1290),('C301',485,1210),('C302',910,1280),('C83',1090,1280)]+
          [(r,x,1035-255*i+dy) for i in range(3) for r,x,dy in
              [(f'U{26+i}',640,0),(f'C{70+2*i}',390,20),(f'C{71+2*i}',855,10),(f'C{80+i}',1055,10)]]+
          [('R90',245,255),('R91',460,255),('C92',680,255),('C93',895,255),('R305',455,100),('D1',690,100)])
    block('15    USB TYPE C    /    UART 115200    +    USB 3V3',4050,20,1350,1475,
          [('J21',325,1020),('U30',860,1020),('U31',640,425),('C303',435,445),('C304',850,435),('C305',1080,755),
           ('R301',145,865),('R302',515,1145),('R303',1120,1040),('R304',1120,960)])
    counts=Counter(n for _,_,refs in groups for n in {n for r in refs for n in parts[r][4].values()})
    external={n for n in counts if counts[n]>1}
    specs={k:SYMBOLS[PARTS[k][2]][1:] if PARTS[k][2] in SYMBOLS else ([1],[2],5,12) for r,k,*_ in parts.values()}
    wires=[];trees=[]
    for title,(l,b,r,t),refs in groups:
        w,a=compile_module([parts[q] for q in refs],specs,(r-l,t-b),(l,b),external)
        wires+=w;trees+=a
    p['schematic_layout'].update(modules=groups,sheet_bounds=[5420,3070],wires=wires,trees=trees)
    return p

