"""40 kHz front-end calculations. Passive head, bounded small-signal operating model."""
import cmath, math, itertools, csv,json
import numpy as np

def gain(freq,rf,source,high=True,e=(1,1,1,1,1,1)):
    j=2j*math.pi*freq
    r,g,cf,ch,cin,b=e
    zin=100000*b
    inp=zin/(zin+source+1000*r+1/(j*10e-9*cin))
    zf=rf*r/(1+j*rf*r*68e-12*cf)
    zg=1000*g+1/(j*6.8e-9*ch)+(6 if high else 5100*g/(1+j*5100*g*30e-12))
    acl=1+zf/zg
    return inp*acl/(1+j*acl/(2*math.pi*20e6))/(1+j*47*1e-9)
def evaluate(s,check):
    if s['pitch_mm']!=11.5:raise ValueError('Head minimum spacing must match fixture')
    check('TX element + 200 pF lead allowance nF',3.26,s['tx_cap_nf'])
    check('Housing max OD plus web mm',11.2,s['pitch_mm'])
    check('TGC digital mute samples',220,math.floor(160*600/353))
    check('RX clamp series current at assumed 5 V pulse mA',5/.99,6)
    check('TGC gate FET assumed on resistance ohm',6,10)
    opts=[]
    for rf in [30000,39000,47000]:
        corners=list(itertools.product((.99,1.01),(.99,1.01),(.95,1.05),(.95,1.05),(.9,1.1),(.99,1.01)))
        lo=min(abs(gain(40000,rf,s['source_ohm'],True,e)) for e in corners)
        hi=max(abs(gain(f,rf,0,True,e)) for e in corners for f in range(20000,70001,1000))
        pk=hi*s['echo_peak_mv']/1000
        opts.append(dict(rf=rf,gain_min=lo,upper_peak_v=pk,feasible=lo>=s['min_gain'] and pk<=1.34))
    valid=[x for x in opts if x['feasible']]
    if not valid:raise ValueError('input gain/headroom')
    a=valid[-1].copy()
    for mode in (True,False):
        a['high' if mode else 'low']=abs(gain(40000,a['rf'],s['source_ohm'],mode))
    # Resistor thermal noise plus assumed input-voltage noise and ADC quantization.
    noise=math.sqrt(4*1.380649e-23*(273.15+s['ambient_max_c'])*(s['source_ohm']+2000)+(7e-9)**2)*math.sqrt(80000)
    adc=3.3/4096/math.sqrt(12)/a['high']
    a.update(analog_rms_uv=noise*1e6,quant_rms_uv=adc*1e6,min_echo_mv=.25,
             small_signal_snr_db=20*math.log10(.00025/math.sqrt(2)/math.hypot(noise,adc)))
    check('RX input noise budget uV rms',math.hypot(noise,adc)*1e6,12)
    check('RX minimum 40 kHz gain',s['min_gain'],a['gain_min'])
    check('RX high gain peak swing V',a['upper_peak_v'],1.34)
    check('RX low gain peak swing for 150 mV V',a['low']*.15,1.34)
    return a,opts

def response(plan,out):
    with (out/'response.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['Hz','low_V/V','high_V/V','low_deg','high_deg'])
        for hz in range(1000,301000,1000):
            z=[gain(hz,plan['analog']['rf'],plan['spec']['source_ohm'],v) for v in (False,True)]
            w.writerow([hz,*map(abs,z),*[math.degrees(cmath.phase(i)) for i in z]])

