"""Geometric delays, bus constraints and independent synthetic point-target check."""
from math import hypot
from pathlib import Path
import numpy as np
from air8_parts import FP
import shutil,json

def elements(s):
    # Deliberately non-periodic spacing; both acoustic rows share X coordinates.
    offsets=np.array([0,1,4.5,7,9,13.5,15.5,16.5])
    return (np.arange(8)-3.5)*s['pitch_mm']+offsets-8.25

def delays(s):
    x=np.linspace(-95,95,32)
    z=np.linspace(80,s['max_range_mm'],24)
    elem=elements(s)
    # Two parallel arrays with 14 mm centre separation on an external fixture.
    d=np.sqrt((x[None,:,None]-elem)**2+z[:,None,None]**2+49)*600/343
    if d.max()*2+35>=1600:raise ValueError('time of flight exceeds acquisition window')
    return x,z,d

def simulate(s,test=(10,21)):
    x,z,d=delays(s)
    lut=np.rint(d).astype(int)
    tau=d[test][:,None]+d[test][None,:]+30
    t=np.arange(1600)-tau[:,:,None]
    raw=np.round(2048+150*np.cos(2*np.pi*t/15)*np.exp(-.5*(t/12)**2)).astype(int)
    cube=np.zeros((2,24,32),dtype=int)
    for i in range(8):
        for j in range(8):
            n=lut[:,:,i]+lut[:,:,j]+30
            cube+=raw[i,j,n[None,:,:]+np.array([0,4])[:,None,None]]-2048
    energy=np.hypot(cube[0],cube[1])
    mag=np.clip(energy//64,0,255).astype(int)
    mag=np.minimum(255,(mag*(24+np.arange(24)[:,None]))//32)
    peak=np.unravel_index(energy.argmax(),energy.shape)
    return dict(expected_pixel=list(test),iq_peak=list(map(int,peak)),rtl_luma_peak=list(map(int,np.unravel_index(mag.argmax(),mag.shape))),
                target_mm=[float(x[test[1]]),float(z[test[0]])],peak_error_mm=hypot(x[peak[1]]-x[test[1]],z[peak[0]]-z[test[0]]),
                source='One ideal stationary reflector, no hardware or acoustic calibration',luma=mag.tolist())

def generate(s,root):
    root.mkdir(exist_ok=True)
    src=Path(__file__).parent/'firmware'/'air8'
    for file in src.glob('*.*'):
        if file.suffix in ('.v','.py','.md','.sdc','.sv','.do'):shutil.copy2(file,root/file.name)
    _,_,d=delays(s)
    rom=np.zeros(8192,dtype=int);rom[:6144]=np.rint(d).flatten()
    (root/'delay.hex').write_text(''.join(f'{v:03x}\n' for v in rom))
    names={'gain_hi':'PGA_CTL','clk':'CLK24','txd':'UART_TX','rxd':'UART_RX','sync':'SYNC','mark':'MARK','hpd':'HPD',
           'ai_cs':'AI_CS','ai_clk':'AI_CLK','ai_mosi':'AI_MOSI','ai_miso':'AI_MISO'}
    for bus,n in [('sd',8),('tx',8),('sck',2),('cs',2)]:
        for i in range(n):names[f'{bus}[{i}]']=bus.upper()+str(i)
    pins={name:num for num,name in FP.items() if name in names.values() or name.startswith(('FD','FCK'))}
    rules=[]
    for port,net in names.items():
        pull={'rxd':'UP','ai_miso':'DOWN'}.get(port,'NONE')
        rules.extend([f'IO_LOC "{port}" {pins[net]};',f'IO_PORT "{port}" IO_TYPE=LVCMOS33 PULL_MODE={pull};'])
    for l,n in enumerate(['D0','D1','D2','CK']):
        rules.append(f'IO_LOC "plus[{l}]" {pins["F"+n+"P"]};')
        rules.append(f'IO_LOC "minus[{l}]" {pins["F"+n+"N"]};')
        rules.append(f'IO_PORT "minus[{l}]" IO_TYPE=LVCMOS33 PULL_MODE=NONE DRIVE=8;')
        rules.append(f'IO_PORT "plus[{l}]" IO_TYPE=LVCMOS33 PULL_MODE=NONE DRIVE=8;')
    (root/'air8.cst').write_text('\n'.join(rules)+'\n')
    (root/'air8.sdc').write_text('create_clock -name clk24 -period 41.666 [get_ports {clk}]\n')
    # Stimulus for a pin-level ADC serial model, shot-major then sample then channel.
    _,_,geo=delays(s)
    delay=geo[10,21]
    with (root/'stimulus.hex').open('w') as stim:
        for t0 in delay:
            dt=np.arange(1600)[:,None]-t0-delay[None,:]-30
            vals=np.round(2048+150*np.cos(2*np.pi*dt/15)*np.exp(-.5*(dt/12)**2)).astype(int)
            for row in vals:stim.write(''.join(f'{v:03x}' for v in reversed(row))+'\n')
    (root/'expected.hex').write_text(''.join(f'{v:02x}\n' for row in simulate(s)['luma'] for v in row))
    (root/'simulation.json').write_text(json.dumps(simulate(s),indent=2))

