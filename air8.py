"""Air-coupled 40 kHz bench, discrete Gowin FPGA and HDMI-A."""
from math import pi,sqrt,isfinite
import re
import air8_npu
from air8_layout import compose,measure,enforce
FIELDS={k:k.replace('_',' ') for k in ('tx_channels rx_channels carrier_hz tx_cap_nf echo_peak_mv source_ohm min_gain sample_sps pitch_mm max_range_mm ambient_max_c core_ma npu_ma layers pixel_mhz spi_mhz board_width_mm board_height_mm').split()}
FIELDS['human_connection']={'type':'boolean','enum':[False]}

def design(spec):
    s={k:v for k,v in spec.items() if k not in ('name','topology')}
    fixed='board_width_mm' in s
    if set(s)!=set(FIELDS)-(set() if fixed else {'board_width_mm','board_height_mm'}):raise ValueError('Incomplete AIR8 brief')
    name=spec.get('name','AIR8')
    if not re.fullmatch('[A-Za-z0-9-]{1,40}',name) or s['human_connection'] is not False:raise ValueError('Air bench only')
    for k,v in s.items():
        if k!='human_connection' and (type(v) not in (int,float) or not isfinite(v) or not 0<v<1e7):raise ValueError(k)
    for k,v in dict(tx_channels=8,rx_channels=8,carrier_hz=40000,sample_sps=600000,layers=4,pixel_mhz=25.2,spi_mhz=3).items():
        if s[k]!=v:raise ValueError('Unsupported '+k)
    gates=[]
    def check(k,v,l):
        gates.append(dict(name=k,value=v,limit=l,margin=l-v))
        if v>l:raise ValueError(k)
    npu=air8_npu.spec(s,check)
    f=s['carrier_hz'];c=s['tx_cap_nf']*1e-9
    check('TX peak mA',5250/(680*.99),8)
    check('TX 10-90% us',2.2*750*c*1e6,5.6)
    from air8_front import evaluate as evaluate_rx
    check('last sample with 50mm aperture allowance',(2*s['max_range_mm']+50)*600/337,1600)
    check('minimum aperture target',180,s['max_range_mm'])
    check('source impedance',s['source_ohm'],5000)
    best,options=evaluate_rx(s,check)
    check('core design floor mA',125,s['core_ma'])
    check('5V load mA including 55mA HDMI',8*(5+3+5.25*c*f*1000)+55+10,350)
    check('3V3 load mA',s['core_ma']+200,600)
    losses=[(5.25-3.234)*.064,(3.366-1.176)*s['core_ma']/1000,(3.366-1.764)*.03]
    tj=s['ambient_max_c']+max(losses)*190
    check('LDO junction estimate C',tj,110)
    check('FPGA junction estimate C',s['ambient_max_c']+55*(1.224*s['core_ma']/1000+.36),85)
    check('ADC clock MHz',12,32)
    check('SPI image payload Mbps with overhead',32*24*8*10*1.25/1e6,s['spi_mhz'])
    check('raw history BSRAM bits',8*2048*12+2*1024*8+8192*10+1024*36,468*1024)
    check('main LDO junction estimate C',s['ambient_max_c']+95*(5.15-3.23)*(s['core_ma']+200)/1000,110)
    check('5V continuous mA',s['core_ma']+200+8*(5+3+5.25*c*f*1000)+65+s['npu_ma'],750)
    trials=[];valid=[]
    for x,y in ([(s['board_width_mm'],s['board_height_mm'])] if fixed else [(84,72),(86,75),(86,76),(87,76)]):
        if not 84<=x<=88 or not 72<=y<=76:raise ValueError('outline outside placement family')
        try:
            p=compose(x,y)
            m=enforce(p['board'],measure(p))
            valid.append((m['area_mm2'],m['power_gap']['area_mm2'],p))
        except ValueError as exc:m=dict(passed=False,error=str(exc))
        trials.append(dict(width=x,height=y,metrics=m))
    if not valid:raise ValueError(str(trials))
    from air8_sheet import arrange
    p=arrange(min(valid)[2])
    for row in p['parts']:
        if row[1]=='P_30K':row[1]='P_'+str(best['rf']//1000)+'K'
    return dict(p,name=name,input='air8',spec=s,analog=best,candidates=options,gates=gates,
        floorplan_search=trials,adc=dict(part='ADS7883',bits=12,rate_sps=600000,channels=8,raw_mbps=57.6),
        thermal=dict(ldo_w=losses,theta_assumed=190,junction_c=tj),
        power=dict(external='J19 regulated 5V +/-3%, 1A limited. J21 USB-serial only',rail_budget_ma=[750,400]),
        interface_contract=air8_npu.contract(),npu=npu,scope='AIR BENCH ONLY',controller=dict(part='GW1NR-LV9QN88PC6/I5'))

def build(plan,out,without_eda,audit):
    from air8_build import generate
    return generate(plan,out,without_eda,audit)

