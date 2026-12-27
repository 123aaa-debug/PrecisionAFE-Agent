"""Eight simultaneous differential simulator channels, unipolar ADS1299, SPI2, HSI."""
import math
import re

FIELDS={k:v for k,v in zip(
    "peak_uv offset_mv source_ohm_per_leg common_mode_min_v common_mode_max_v bandwidth_hz max_loss_db ambient_max_c min_sample_sps".split(),
    ("Peak AC differential uV","Absolute DC differential offset mV","Max ohms per leg","Minimum CM V","Maximum CM V",
     "Passband upper Hz","Max RC + sinc3 droop dB","Maximum ambient C","Minimum actual SPS/channel"))}
ADS=("IN8N IN8P IN7N IN7P IN6N IN6P IN5N IN5P IN4N IN4P IN3N IN3P IN2N IN2P IN1N IN1P "
     "SRB1 SRB2 AVDD AVSS AVDD AVDD AVSS VREFP VREFN VCAP4 NC VCAP1 NC VCAP2 RESV1 AVSS "
     "DGND DIN PWDN# RESET# CLK START CS# SCLK DAISY_IN GPIO1 DOUT GPIO2 GPIO3 GPIO4 DRDY# DVDD "
     "DGND DVDD DGND CLKSEL AVSS1 AVDD1 VCAP3 AVDD AVSS AVSS AVDD BIASREF BIASINV BIASIN BIASOUT RSV").split()
MCU=("VBAT PC13 PC14 PC15 PH0 PH1 NRST PC0 PC1 PC2 PC3 VSSA VDDA PA0 PA1 PA2 "
     "PA3 VSS VDD PA4 PA5 PA6 PA7 PC4 PC5 PB0 PB1 PB2 PB10 PB11 VCAP1 VDD "
     "PB12 PB13 PB14 PB15 PC6 PC7 PC8 PC9 PA8 PA9 PA10 PA11 PA12 PA13 VCAP2 VDD "
     "PA14 PA15 PC10 PC11 PC12 PD2 PB3 PB4 PB5 PB6 PB7 BOOT0 PB8 PB9 VSS VDD").split()
SPI={39:(33,'CS_N'),40:(34,'SCLK'),43:(35,'MISO'),34:(36,'MOSI'),47:(37,'DRDY'),36:(38,'RST_N')}
# Ordered for the directly wired schematic, independent of physical pad sequence.
RIGHT=[*SPI]+[i for i in range(17,65) if i not in SPI]
LEFT=[a for a,n in SPI.values()]+[i for i in range(1,33) if i not in [a for a,n in SPI.values()]][:26]
OTHER=[i for i in range(1,65) if i not in LEFT]
PARTS={
 'C476817':('ADS1299IPAGR','TI','TQFP64','8ch 24bit'),
 'C15742':('STM32F405RGT6','ST','LQFP64','STM32F405'),
 'C5368737':('2.0mm-16P ZZ','SHOU HAN','HDR16','1x16 2mm'),
 'C124378':('B-2100S04P-A110','Ckmtw','HDR4','1x4 2.54mm'),
 'C23018':('0603WAF3901T5E','Uniroyal','0603','3.9kΩ'),
 'C4184':('0603WAF2002T5E','Uniroyal','0603','20kΩ'),
 'C25804':('0603WAF1002T5E','Uniroyal','0603','10kΩ'),
 'C57112':('0603B103K500NT','FH','0603','10nF'),
 'C14663':('CC0603KRX7R9BB104','Yageo','0603','100nF'),
 'C15849':('CL10A105KB8NNNC','Samsung','0603','1uF'),
 'C23630':('CL10A225KO8NNNC','Samsung','0603','2.2uF'),
 'C398815':('CL21A226MOCLRNC','Samsung','0805','22uF'),
 'C23742':('CL32A107MPVNNNE','Samsung','1210','100uF')}

from power_domain import PARTS as POWER_PARTS
PARTS.update(POWER_PARTS)

def design(spec):
    if isinstance(spec,dict) and 'power' in spec:
        from power_domain import add_eeg
        base=design({k:v for k,v in spec.items() if k!='power'})
        base['spec']=spec
        return add_eeg(base,spec['power'])
    if set(spec)-{'name','topology'}!=set(FIELDS) or spec.get('topology','eeg8')!='eeg8':
        raise ValueError('EEG specification fields')
    name=spec.get('name','EEG8')
    if not isinstance(name,str) or not re.fullmatch('[A-Za-z0-9-]{1,32}',name): raise ValueError('name')
    for k in FIELDS:
        if type(spec[k]) not in (int,float) or not 0<=spec[k]<=1e6: raise ValueError(k)
    ac,off,z,lo,hi,f,loss,ta,fs=[spec[k] for k in FIELDS]
    if not (0<ac and lo<=hi and 0<f and 0<fs and 0<loss<=3 and ta<=65 and z<=1000):
        raise ValueError('EEG simulator corners')
    peak=ac*1e-6+off*.001
    cases=[]
    for gain in [24,12,8,6,4,2,1]:
        cm=min(lo,4.9-hi)-.3-peak*gain/2
        head=4.5*.99*.9/gain-peak
        if min(cm,head)<0: continue
        for rate in [250,500,1000,2000]:
            slow,fast=rate*.975,rate*1.025
            if slow<max(fs,2*f): continue
            uart=450000-32*10*fast
            time=1e6/fast-216/1.9-20
            if min(uart,time)<0: continue
            x=math.pi*f/slow
            for r,code in [(3900,'C23018'),(10000,'C25804')]:
                pole=1/(4*math.pi*(1.01*r+z)*11e-9)
                db=10*math.log10(1+(f/pole)**2)-60*math.log10(math.sin(x)/x)
                if db<=loss:
                    cases.append(dict(gain=gain,rate=rate,r=r,code=code,pole_min_hz=pole,
                                      loss_db=db,span_margin_v=head,cm_margin_v=cm,uart_free_bps=uart,spi_free_us=time))
    if not cases: raise ValueError('EEG range, rate or droop infeasible')
    choice=min(cases,key=lambda a:(-a['gain'],a['rate'],a['r']))
    gain,rate=choice['gain'],choice['rate']
    thermal=dict(afe_budget_w=.060,mcu_budget_w=3.399*.080,afe_tj_c=ta+46.2*.060,mcu_tj_c=ta+46*3.399*.080,
                 total_budget_w=5.1*.012+3.399*.090)
    gates=[dict(name=k,value=v,limit=l,margin=v-l) for k,v,l in [
        ('Input range V',choice['span_margin_v'],0),('Common mode V',choice['cm_margin_v'],0),
        ('Passband margin dB',loss-choice['loss_db'],0),('UART reserve bit/s',choice['uart_free_bps'],0),
        ('SPI spare us',choice['spi_free_us'],0),('Sampling SPS',rate*.975,fs),
        ('U1 to 85C',85-thermal['afe_tj_c'],0),('U2 to 85C',85-thermal['mcu_tj_c'],0)]]
    adc=dict(part=PARTS['C476817'][0],rate_sps=rate,gain=gain,nominal_lsb_v=4.5/gain/(2**23-1),
             CONFIG1=hex(0x96-[250,500,1000,2000].index(rate)),CONFIG2='0xc0',CONFIG3='0xe0',
             CH1SET_to_CH8SET=hex([1,2,4,6,8,12,24].index(gain)<<4),MISC1='0x00',frame_bytes=27)
    from eeg_layout import synthesize
    return dict(input='eeg8',name=name,spec=spec,analog=choice,candidates=cases,adc=adc,gates=gates,
                thermal=thermal,scope='Externally biased differential simulator only. No isolation. No human connection.',
                controller=dict(part=PARTS['C15742'][0],clock='HSI 16 MHz',spi2='mode 1, 2 MHz',usart3='457143 8N1'),
                **synthesize(choice['code']))

def build(plan,output,without_eda,audit):
    from eeg_build import generate
    return generate(plan,output,without_eda,audit)
