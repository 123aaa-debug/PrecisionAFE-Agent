"""Net, throughput and local placement contracts for custom acquisition topologies."""
from math import isfinite, dist
def validate(plan,pcb=None):
    c=plan.get('interface_contract')
    if c is None:return {}
    components={r:k for r,k,*_ in plan['parts']}
    if pcb is not None:
        pins={k:v['net'] for k,v in pcb['padLocation'].items()}
        pos={v['reference']:(v['xMm'],v['yMm']) for v in pcb['placementReadback']}
    else:
        pins={r+'.'+str(i):n for r,k,x,y,p,*_ in plan['parts'] for i,n in p.items()}
        pos=plan['board']['placement_mm']
    for ref,part in c['onboard'].items():
        if components.get(ref)!=part or ref not in pos:raise ValueError('Missing onboard device '+ref)
    for net,required in c['endpoints'].items():
        if len(set(required))<2 or any(pins.get(pin)!=net for pin in required):
            raise ValueError('Interface mismatch '+net)
    distances={}
    for dev,cap,mm in c['local_parts']:
        d=dist(pos[dev][:2],pos[cap][:2])
        if not 0<d<=mm:raise ValueError('Placement distance '+dev+' '+cap)
        distances[cap]=d
    rates={}
    for label,channels,rate,bits,link,eff in c['streams']:
        demand=channels*rate*bits
        if not all(isfinite(x) and x>0 for x in (channels,rate,bits,link,eff,demand)) or eff>1 or demand>link*eff:
            raise ValueError('Insufficient throughput '+label)
        rates[label]=dict(payload_bps=demand,spare_bps=link*eff-demand)
    return dict(passed=True,readback=pcb is not None,streams=rates,local_distance_mm=distances,checked_nets=len(c['endpoints']))

