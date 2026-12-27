"""NXP MCXN947VKLT, N94 column of MCXNP184M150F70 Table 93. All coordinates mm."""
from air8_parts import G,D,V,PARTS,SIZES,SYMBOLS
from math import dist
N='N33'
names=('P1_8 P1_9 P1_10 P1_11 P1_12 P1_13 P1_14 P1_15 RESET_N P1_30 P1_31 CORE VDD_LDO_CORE '
       'P2_0 P2_1 P2_2 P2_3 P2_4 P2_5 P2_6 P2_7 P4_0 P4_1 P4_2 P4_3 '
       'P4_4 P4_5 P4_6 P4_7 VDD_ANA VREFH VREFL VSS_P4 VDD_P4 P4_12 P4_13 P4_15 P4_16 P4_17 P4_19 '
       'P4_20 P4_21 P4_23 VDD_USB USB_DM USB_DP VDD_BAT P5_0 P5_1 P5_2 P5_3 VSS_DCDC DCDC_LX VDD_LDO_SYS SYS '
       'P3_21 P3_20 CORE VDD_P3 P3_17 P3_16 P3_15 P3_14 P3_13 P3_12 VDD_P3 P3_11 P3_10 P3_9 P3_8 P3_7 P3_6 VDD_P3 P3_1 P3_0 '
       'SWDIO SWCLK SWO P0_3 P0_4 P0_5 ISP_N VDD P0_16 P0_17 P0_18 P0_19 P0_20 P0_21 P0_22 P0_23 P1_0 P1_1 P1_2 P1_3 VDD P1_4 P1_5 P1_6 P1_7 EP_GND')
assert len(names.split())==101
nets={**dict.fromkeys((13,30,31,34,47,54,59,66,73,83,96),N),**dict.fromkeys((32,33,52,101),G),
      1:'AI_MISO',2:'AI_CLK',3:'AI_MOSI',4:'AI_CS',5:'SYNC',6:'MARK',9:'N_RST',12:'NCORE',58:'NCORE',
      44:'N_USB',55:'NSYS',76:'SWDIO',77:'SWCLK',78:'SWO',82:'N_ISP'}
PARTS.update(P_MCX=('MCXN947VKLT','NXP','HL100','Neutron NPU'),
             P_SWD=('SWD6-PROBE','PCB','SWD6','DNP / SPRING'),
             P_47U=('GRM21BR71A475KA73L','Murata','0805','4.7uF'),
             P_22U=('GRM21BR71A225KA01L','Murata','0805','2.2uF'))
SIZES.update(HL100=(17,17),SWD6=(14.2,1.5))
SYMBOLS.update(HL100=(names,list(range(1,51)),list(range(51,102)),110,525),
               SWD6=('VT SWDIO CLK SWO RST GND',[1,2,3,4,5,6],[],35,65))
def spec(s,check):
    ma=s['npu_ma']
    check('MCX design allowance mA',65,ma)
    check('MCX normal LDO core current bound mA',ma,90)
    check('MCX LDO junction estimate C',s['ambient_max_c']+190*ma*.001*(5.15-3.23),110)
    check('MCX junction conservative C',s['ambient_max_c']+70*ma*.001*3.366,100)
    check('MCX SPI bit rate MHz',s['spi_mhz'],12)
    return dict(part='MCXN947VKLT',processor='eIQ Neutron',supply='N33',current_ma=ma,spi='LP_FLEXCOMM4 ALT2 slave mode 0',boot='SWD',frame_bytes=768)

def place(put,zone,pos,short,limits,w,h):
    x,y=w-15.6,16.6
    zone('16   /   MCXN947   |   NEUTRON NPU   |   SWD',[4610,20,5710,1915])
    put('U32','P_MCX',x,y,4870,1270,nets)
    put('J22','P_SWD',w-3,17,5380,1730,[N,'SWDIO','SWCLK','SWO','N_RST',G],270)
    put('U33','P_L33',x,3.2,5330,1490,[V,G,V,None,N])
    put('C321','C15849',x-3.65,3.2,5540,1545,[V,G],90)
    put('C322','C15849',x+3.65,3.2,5540,1430,[N,G],90)
    short.extend([['U33','C321',4],['U33','C322',4],['J22','U32',14],['U32','U1',35]])
    # LDO_CORE set by the on-chip SPC, independent of the FPGA core supply.
    bypass=[
       ('NCORE','P_47U',-11.65,.6,90),('NCORE','C14663',-9.65,.6,90),
       (N,'C14663',-9.65,-2.2,90),(N,'C14663',-4.5,-9.7,0),
       (N,'C14663',-1.55,-9.7,0),(N,'C14663',5.1,-9.7,0),
       (N,'C15849',9.7,-5.45,90),('NSYS','P_22U',9.7,-2.35,90),
       ('NCORE','C14663',9.7,.75,90),(N,'C14663',9.7,3.45,90),
       (N,'C14663',9.7,6.15,90),(N,'C14663',2.65,9.65,0),(N,'C14663',-3.75,9.65,0),
       ('N_RST','C14663',-11.65,4.2,90)]
    for i,(rail,k,u,v,a) in enumerate(bypass):
        r=put('C'+str(330+i),k,x+u,y+v,4770+(i%4)*245,595-(i//4)*120,[rail,G],a)
        short.append([r,'U32',13])
    for i,(pin,rail,u,v,a) in enumerate([('N_USB',G,2.2,-9.7,0),('N_ISP',N,6.2,9.7,0),
                                        ('N_RST',N,-9.65,4.2,90),('AI_CS',N,-9.65,7.05,90)]):
        put('R'+str(330+i),'C25804',x+u,y+v,5390,1200-i*140,[pin,rail],a)
    limits.update(AI_MOSI=65,AI_MISO=65,AI_CLK=58,AI_CS=60,SYNC=82,MARK=75,NCORE=50,NSYS=10)


def contract():
    links={n:['U1.'+str(a),'U32.'+str(b)] for n,a,b in [
        ('AI_CLK',18,2),('AI_MOSI',19,3),('AI_MISO',20,1),('AI_CS',17,4),('SYNC',41,5),('MARK',42,6)]}
    links.update(N33=['U33.5','J22.1']+['U32.'+str(i) for i,k in nets.items() if k==N],
                 NCORE=['U32.12','U32.58','C330.1','C331.1','C338.1'],NSYS=['U32.55','C337.1'],
                 SWDIO=['J22.2','U32.76'],SWCLK=['J22.3','U32.77'],N_RST=['U32.9','J22.5'],
                 GND=['U32.101','U32.52','J22.6','U33.2'],V5=['F1.2','U33.1','U33.3'])
    for i in range(8):
        links['SD'+str(i)]=[f'U{10+i}.5',f'U1.{25+i}']
        k=i+400;t=100+10*i
        links['RX'+str(i)]=[f'J1.{2*i+1}',f'R{k}.1']
        links['LIM'+str(i)]=[f'R{k}.2',f'D{k}.3',f'C{i+1}.1']
        links['BP'+str(i)]=[f'C{i+1}.2',f'R{t}.1',f'U{i+2}.3']
        links['HG'+str(i)]=[f'C{k}.2',f'R{t+1}.1']
        links['LG'+str(i)]=[f'C{k}.1',f'Q{k}.3',f'R8{k}.1']
        links['FB'+str(i)]=[f'U{i+2}.4',f'R{t+1}.2',f'R{t+2}.1',f'C{t+3}.1']
        links['VO'+str(i)]=[f'U{i+2}.1',f'R{t+2}.2',f'C{t+3}.2',f'R{i+1}.1']
        links['IN'+str(i)]=[f'R{i+1}.2',f'C{t+5}.1',f'U{i+10}.3']
        links['GND'] += [f'J1.{2*i+2}',f'J9.{2*i+2}',f'Q{k}.2',f'D{k}.1',f'D{k}.2',f'R8{k}.2']
        links.setdefault('VM',[]).append(f'R{t}.2')
        links['OUT'+str(i)]=[f'J9.{2*i+1}',f'R{20+i}.2']
    links.update(PGA_CTL=['U1.33','R480.1'],GAIN=['R480.2','R481.1']+[f'Q{i+400}.1' for i in range(8)])
    return dict(onboard={'U1':'P_FPGA','U32':'P_MCX','U33':'P_L33','J18':'P_HD','U30':'P_UART'},
                endpoints=links,local_parts=[['U32','C'+str(i),13] for i in range(330,344)],
                streams=[['SAR',8,600000,12,8*12000000,.75],['image_SPI',768,10,8,3000000,.8],
                         ['serial_ceiling',772,10,8,115200,.8]])

