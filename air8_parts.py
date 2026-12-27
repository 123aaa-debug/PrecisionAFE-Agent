"""AIR8 manufacturer pin order and land patterns, mm, component side, Y up."""
from eeg import PARTS as BASE
from eeg_layout import lands as base_lands, SIZES as BASE_SIZES

PARTS={k:BASE[k] for k in ['C14663','C15849','C398815','C25804','C57112','P_100K','P_R4700','P_FUSE']}
PARTS.update({
 'P_FPGA':('GW1NR-LV9QN88PC6/I5','Gowin','QN88P','GW1NR-9C'),
 'P_ADC':('ADS7883SDBVR','TI','ADC6','12bit SAR'),
 'P_OP':('OPA320AIDBVR','TI','OPA5','20MHz'),
 'P_TX':('SN74AHCT1G125DBVR','TI','BUF5','5V TTL'),
 'P_CLK':('ASV-24.000MHZ-EJ-T','Abracon','XO4','24MHz'),
 'P_HD':('HDMI 19PIN 043','Shou Han','HDMI19','HDMI-A'),
 'P_CF':('GRM1885C1H470JA01D','Murata','0603','47pF'),
 'P_CA':('GRM1885C1H102JA01D','Murata','0603','1nF'),
 'P_TM':('RC0402FR-07270RL','Yageo','0402','270R'),
})
for v in ('12','18','33'):
    PARTS['P_L'+v]=('TLV755'+v+'PDBVR','TI','LDO5',v[0]+'.'+v[1]+'V')
for k,v in [('1K','1k'),('30K','30k'),('22K','22k'),('39K','39k'),('680R','680R'),('47R','47R'),('33R','33R')]:
    PARTS['P_'+k]=('RC0603FR-07'+k+'L','Yageo','0603',v)
G='GND'
D='D33'
V='V5'
A='A33'
# U1 rotated 270 degrees. Physical pins 23..44 on west and 67..88 east.
VIDEO='D2P D2N D1P D1N D0P D0N CKP CKN'.split()
FP={**dict.fromkeys([1,22,45,66],'V12'),**dict.fromkeys([2,21,24,43,46,65,89],G),
    **dict.fromkeys([23,44,58,64,67,78],D),12:'V18',4:'JTSEL',5:'TMS',6:'TCK',7:'TDI',8:'TDO',
    9:'RECFG',87:'MODE1',88:'MODE0',52:'CLK24',35:'SCK0',36:'CS0',63:'HPD',
    17:'AI_CS',18:'AI_CLK',19:'AI_MOSI',20:'AI_MISO',41:'SYNC',42:'MARK',
    **{25+i:'SD'+str(i) for i in range(8)},
    **{n:'TX'+str(i) for i,n in enumerate([47,48,49,50,53,54,55,56])},
    **{75-i:'F'+n for i,n in enumerate(VIDEO)}}
# Additional clock and start fanout for the bottom half of the array.
FP.update({33:'PGA_CTL',39:'SCK1',40:'CS1'})
labels=[FP.get(i,'IO'+str(i)) for i in range(1,90)]
SYMBOLS={
 'QN88P':(' '.join(labels),list(range(1,45)),list(range(45,90)),80,460),
 'ADC6':('VDD GND IN SCLK SDO CS_N',[1,3,2],[6,5,4],40,32),
 'OPA5':('OUT VSS IN+ IN- VDD',[4,3,2],[1,5],35,32),
 'BUF5':('OE_N A GND Y VCC',[1,2,3],[4,5],35,32),
 'LDO5':('IN GND EN NC OUT',[1,3,2],[5,4],35,32),
 'XO4':('EN GND OUT VDD',[1,2],[4,3],35,24),
 'HDMI19':('D2+ G D2- D1+ G D1- D0+ G D0- CK+ G CK- CEC AUX SCL SDA G +5V HPD SH1 SH2 SH3 SH4',
           list(range(1,13)),list(range(13,24)),40,125),
 'F0603':('1 2',[1],[2],20,14),
}
SIZES=dict(BASE_SIZES,QN88P=(10.8,10.8),ADC6=(3.9,3.05),OPA5=(3.9,3.05),BUF5=(3.9,3.05),
           LDO5=(3.9,3.05),XO4=(8.2,5.8),HDMI19=(16,11.56))
SIZES['0402']=(1.55,.56)
for n in (2,4,6,8):
    pkg='PIN'+str(n)
    PARTS['P_H'+str(n)]=('TSW-1%02d-07-G-S'%n,'Samtec',pkg,'1x%d / 2.54'%n)
    SYMBOLS[pkg]=(' '.join(map(str,range(1,n+1))),[],list(range(1,n+1)),20,n*10+2)
    SIZES[pkg]=(2.54*n,2.54)

def lands(pkg):
    if pkg in ('CLAMP','GAIN'):
        for x,y in [(-.95,-1.05),(.95,-1.05),(0,1.05)]:yield x,y,.85,1.15,0
    elif pkg=='HL100':
        for edge in range(4):
            for i in range(25):
                x,y,w,h=-7.75,6-.5*i,1.5,.27
                for j in range(edge):x,y,w,h=-y,x,h,w
                yield x,y,w,h,0
        yield 0,0,6,6,0
    elif pkg=='SWD6':
        for i in range(6):yield (i-2.5)*2.54,0,1.5,1.5,0
    elif pkg=='QN88P':
        for edge in range(4):
            for i in range(22):
                x,y,w,h=-4.95,4.2-.4*i,.85,.2
                for _ in range(edge):x,y,w,h=-y,x,h,w
                yield x,y,w,h,0
        yield 0,0,6.8,6.8,0
    elif pkg=='FH16':
        for i in range(16):yield -3.75+i*.5,2.8,.3,1.3,0
        for x in (-5.65,5.65):yield x,-.45,1.8,2.2,0
    elif pkg=='USBC':
        # Origin 3.9 mm behind edge, cable points to -Y.
        for x in (-3.2,-2.4,-1.75,-1.25,-.75,-.25,.25,.75,1.25,1.75,2.4,3.2):
            yield x,3.455,.6 if abs(x)>2 else .3,1.15,0
        for y,h in [(2.88,2.1),(-1.3,1.8)]:
            for x in (-4.32,4.32):yield x,y,1,h,.6
    elif pkg=='SO8':
        for side in (-1,1):
            for i in range(4):yield side*2.7,side*(i-1.5)*1.27,1.6,.65,0
    elif pkg=='DCY':
        for x in (-2.3,0,2.3):yield x,-3.15,1.3,2.4,0
        yield 0,3.15,3.6,2.4,0
    elif pkg=='LED6':
        for x in (-.75,.75):yield x,0,.9,1,0
    elif pkg=='HDMI19':
        for i in range(19):yield 4.5-.5*i,4.48,.30,2.6,0
        for y,h in [(3.72,3.30),(-2.24,2.30)]:
            for x in (-7.25,7.25):yield x,y,1.5,h,.9
    elif pkg=='XO4':
        for x,y in [(-2.54,-1.27),(2.54,-1.27),(2.54,1.27),(-2.54,1.27)]:
            yield x,y,2,1.8,0
    elif pkg.startswith('PIN'):
        n=int(pkg[3:])
        for i in range(n):yield 2.54*(i-(n-1)/2),0,1.7,1.7,1.02
    elif pkg=='0402':
        for x in (-.5,.5):yield x,0,.55,.56,0
    elif pkg=='ADC6':
        for s in (-1,1):
            for i in range(3):yield s*1.4,s*(i-1)*.95,1.1,.55,0
    else:yield from base_lands('DBV5' if pkg in ('OPA5','BUF5','LDO5') else pkg)

def pads(plan):
    result={}
    for ref,k,_,_,nets,*_ in plan['parts']:
        a,b,angle=plan['board']['placement_mm'][ref]
        for i,(x,y,w,h,d) in enumerate(lands(PARTS[k][2]),1):
            for _ in range(angle//90):x,y,w,h=-y,x,h,w
            result[f'{ref}.{i}']=[nets.get(str(i),''),round(a+x,5),round(b+y,5),w,h,d]
    return result


PARTS.update({
    'P_FFC':('FH12-16S-0.5SH(55)','Hirose','FH16','FFC 16P'),
    'P_USBC':('USB4105-GF-A','GCT','USBC','USB-C'),
    'P_UART':('CH340N','WCH','SO8','USB UART'),
    'P_33':('TLV1117LV33DCYR','TI','DCY','3.3V 1A'),
    'P_PWR':('B2B-XH-A-GU','JST','XH2','5V / 1A'),
    'P_LED':('LTST-C190KGKT','Lite-On','LED6','GREEN'),
    'P_CC':BASE['P_R5100'],
    'P_F1':('0467001.NR','Littelfuse','F0603','1A'),
    'P_R3':BASE['P_R3300'],
})
SYMBOLS.update({
    'FH16':(' '.join(map(str,range(1,17)))+' M1 M2',[17,18],list(range(1,17)),30,170),
    'USBC':('G VB S2 CC1 DM2 DP1 DM1 DP2 S1 CC2 VB G SH SH SH SH',[1,2,3,4,5,6,7,8],[9,10,11,12,13,14,15,16],40,85),
    'SO8':('DP DM GND RTS VCC TXD RXD V3',[1,2,3,4],[8,7,6,5],40,45),
    'DCY':('GND OUT IN TAB',[3,1],[2,4],40,26),
    'XH2':('5V GND',[],[1,2],30,25),
    'LED6':('K A',[1],[2],20,14)
})
SIZES.update(FH16=(13.4,7.1),USBC=(9.9,8),SO8=(7.1,5.2),DCY=(7.2,9.3),LED6=(2.4,1.1))
FP.update({37:'UART_TX',38:'UART_RX'})


PARTS.update(P_BAT=('BAT54S,215','Nexperia','CLAMP','Dual limiter'),
 P_GATE=('BSS138BK,215','Nexperia','GAIN','Gain select'),
 P_68P=('GRM1885C1H680JA01D','Murata','0603','68pF'),
 P_68N=('GRM1885C1H682JA01D','Murata','0603','6.8nF'),
 P_47K=('RC0603FR-0747KL','Yageo','0603','47k'),
 P_270R=('RC0603FR-07270RL','Yageo','0603','270R'))
SYMBOLS.update(CLAMP=('A1 K2 K1A2',[1,2],[3],35,25),GAIN=('G S D',[1,2],[3],35,25))
SIZES.update(CLAMP=(2.95,3.25),GAIN=(2.95,3.25))

