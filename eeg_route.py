"""Fanout in pin order, then obstacle-aware outer layer escape to L2/L3 and point-to-point routing."""
from collections import defaultdict
from heapq import heappop,heappush
from math import dist
import numpy as np
from eeg import PARTS
from eeg_layout import lands

def pads(plan):
    res={}
    for ref,code,_,_,nets,*_ in plan['parts']:
        a,b,angle=plan['board']['placement_mm'][ref]
        for n,(x,y,w,h,d) in enumerate(lands(PARTS[code][2]),1):
            for _ in range(angle//90): x,y,w,h=-y,x,h,w
            res[f'{ref}.{n}']=[nets.get(str(n),''),round(a+x,5),round(b+y,5),w,h,d]
    return res

def route(plan):
    locations=all_pads=pads(plan)
    powered=bool(plan.get('power'))
    if powered:
        from power_domain import mods_refs
        extra=set(mods_refs(plan))
        locations={r:v for r,v in all_pads.items() if r.split('.')[0] not in extra}
    lines=[];vias=[]
    route_zone(plan,locations,lines,vias,False)
    first_power=len(lines)
    if powered:
        route_zone(plan,{r:v for r,v in all_pads.items() if r.split('.')[0] in extra},lines,vias,True)
    return dict(lines=lines,vias=vias,pads=all_pads,first_power=first_power)

def route_zone(plan,locations,lines,vias,power):
    powered=bool(plan.get('power'))
    scale=20 if power else 10
    half=.115 if power else .081
    pins=defaultdict(list)
    b=plan['board']
    W,H=(b['width_mm']*scale if power else 560),b['height_mm']*scale
    # Each cell holds the only net allowed, 0 for open, -1 for forbidden.
    grid=np.zeros((3,W+1,H+1),dtype=np.int16)
    grid[:,:8,:]=grid[:,-8:,:]=grid[:,:,:8]=grid[:,:,-8:]=-1
    if power:grid[:,:round(b['power_start_x']*scale),:]=-1
    nets=defaultdict(lambda:len(nets)+1)
    def stamp(z,net,x,y,w,h,rad):
        left=max(0,int((x-w/2-rad)*scale));right=min(W,int((x+w/2+rad)*scale)+1)
        bottom=max(0,int((y-h/2-rad)*scale));top=min(H,int((y+h/2+rad)*scale)+1)
        u=np.maximum(abs(np.arange(left,right+1)/scale-x)-w/2,0)
        v=np.maximum(abs(np.arange(bottom,top+1)/scale-y)-h/2,0)
        mask=u[:,None]**2+v[None,:]**2<rad*rad
        target=grid[z,left:right+1,bottom:top+1]
        tag=nets[net] if net else -1
        target[mask]=np.where((target[mask]==0)|(target[mask]==tag),tag,-1)
    if power:
        for ref,(net,x,y,w,h,d) in pads(plan).items():
            if ref in locations or x<48:continue
            stamp(0,None,x,y,w,h,.31)
            if d:stamp(1,None,x,y,w,h,.31)
            stamp(2,None,x,y,w,h,.5)
        for net,z,x,y,u,v in lines:
            if max(x,u)<50:continue
            steps=int(dist((x,y),(u,v))*8)+1
            for i in range(steps+1):
                ax=x+(u-x)*i/steps;ay=y+(v-y)*i/steps
                stamp(z-1,None,ax,ay,0,0,.39)
                stamp(2,None,ax,ay,0,0,.59)
        for net,x,y in vias:
            if x<50:continue
            for z in (0,1):stamp(z,None,x,y,0,0,.61)
            stamp(2,None,x,y,0,0,.8)
    for x,y in plan['board']['mounting_holes_mm']:
        if not power and x>59:continue
        for z in range(3): stamp(z,None,x,y,0,0,2.65)
    for ref,(net,x,y,w,h,d) in locations.items():
        if net:pins[net].append(ref)
        stamp(0,net,x,y,w,h,.184+half)
        if d:stamp(1,net,x,y,w,h,.184+half)
        stamp(2,None,x,y,w,h,.49)
    def point(ref):return locations[ref][1:3]
    def line(net,z,a,b):
        if dist(a,b)<.001:return
        lines.append((net,z+1,*a,*b))
        dx,dy=b[0]-a[0],b[1]-a[1]
        if abs(dx*dy)<1.e-6:
            for layer,r in [(z,.183+2*half),(2,.484+half)]:
                stamp(layer,net if layer==z else None,a[0]+dx/2,a[1]+dy/2,abs(dx),abs(dy),r)
        else:
            n=int(dist(a,b)*8)+1
            for i in range(n+1):
                x,y=a[0]+dx*i/n,a[1]+dy*i/n
                stamp(z,net,x,y,0,0,.188+2*half);stamp(2,None,x,y,0,0,.484+half)
    def via(net,x,y):
        vias.append([net,x,y])
        for z in [0,1]:stamp(z,net,x,y,0,0,.494+half)
        stamp(2,None,x,y,0,0,.8)
    def wire(net,pts):
        for a,b in zip(pts,pts[1:]):line(net,0,a,b)
    for i in range(0 if power else 16):
        a='J1.'+str(i+1);b=f'R{i+1}.1';c=f'R{i+1}.2';d=f'C{i//2+1}.{i%2+1}';e=f'U1.{i+1}'
        u,v=point(a),point(b)
        wire(locations[a][0],[u,[3.6,u[1]],[3.6+abs(u[1]-v[1]),v[1]],v])
        u,v=point(d),point(e)
        wire(locations[e][0],[point(c),u,[11.75,u[1]],[11.75+abs(u[1]-v[1]),v[1]],v])
    def snap(ref):
        x,y=point(ref)
        return round(x*scale),round(y*scale),0
    access=defaultdict(set)
    def path(net,start,finish=None):
        tag=nets[net];sx,sy,_=start
        free=(grid==0)|(grid==tag)
        if finish:
            gx,gy,gz=finish
            free[:,:max(0,min(gx,sx)-46),:]=False;free[:,max(gx,sx)+46:,:]=False
            free[:,:,:max(0,min(gy,sy)-46)]=False;free[:,:,max(gy,sy)+46:]=False
        def score(x,y,z):
            if not finish: return 0
            a,b=abs(x-gx),abs(y-gy)
            return 10*max(a,b)+4*min(a,b)+(145 if z!=gz else 0)
        q=[(0,0,start)]
        best={start:0}; prev={start:None}
        while q:
            _,g,p=heappop(q)
            if best[p]!=g:continue
            x,y,z=p
            if finish: done=p==finish
            else:
                inside=(net=='GND' or (net=='AV5' and (226 if powered else 198)<x<284) or (net=='D3V3' and x>298))
                done=p in access[net] or (inside and free[2,x,y])
            if done:
                seq=[]
                while p is not None:seq.append(p);p=prev[p]
                return seq[::-1]
            for dx,dy in ((0,1),(1,0),(0,-1),(-1,0),(1,1),(1,-1),(-1,1),(-1,-1),(0,0)):
                if dx==dy==0:
                    if not finish or (power and net in ('SW','FB')) or not free[2,x,y]:continue
                    t=(x,y,1-z);cost=155
                else:
                    t=(x+dx,y+dy,z)
                    if not free[z,x+dx,y+dy]:continue
                    last=prev[p]
                    cost=(14 if dx and dy else 10)+(12 if last and (x-last[0],y-last[1])!=(dx,dy) else 0)
                alt=g+cost
                if alt>=best.get(t,10**9):continue
                prev[t]=p;best[t]=alt;heappush(q,(alt+score(*t)*(1.3 if power else 1),alt,t))
        raise ValueError(f'No route for {net} {start} {finish}')
    def connect(net,r,s=None):
        seq=path(net,snap(r),snap(s) if s else None)
        def xy(t):return [t[0]/scale,t[1]/scale]
        if s is None:
            if seq[-1] not in access[net]:via(net,*xy(seq[-1]))
            access[net].update(seq)
        last=seq[0]
        for i,p in enumerate(seq[1:],1):
            if i+1<len(seq) and all(seq[i+1][k]+seq[i-1][k]==2*p[k] for k in range(3)): continue
            if p[2]!=last[2]:via(net,*xy(p))
            else: line(net,p[2],xy(last),xy(p))
            last=p
    def tree(n):
        tree=[next((r for r in pins[n] if r.startswith('U')),pins[n][0])]
        rest=set(pins[n])-set(tree)
        while rest:
            _,a,b=min((dist(point(a),point(b)),a,b) for a in tree for b in rest)
            connect(n,a,b);rest.remove(b);tree.append(b)
    if power:
        for x,y,diam in plan['board'].get('locating_holes_mm',[]):
            for z in range(3): stamp(z,None,x,y,0,0,diam/2+.55)
        for net,reg,cap in [('AV5','U5.5','C49.1'),('D3V3','U6.5','C51.1')]:
            x=point(cap)[0]
            y=point(reg)[1]
            landing=(x,round(y-(.7 if net=='D3V3' else .85),3))
            if not grid[2,round(x*scale),round(landing[1]*scale)]==0:
                raise ValueError('稳压输出过孔受阻 '+net)
            wire(net,[point(reg),(x,y),landing])
            via(net,*landing)
            if net=='AV5':
                line(net,1,landing,(x,1.1))
                line(net,1,(x,1.1),(27,1.1))
                via(net,27,1.1)
        # Exposed VSS paddle bonds to the two low straps and two outboard ground vias.
        a,b=point('U3.17')
        node=(a+.75,b+.75)
        wire('GND',[point('U3.17'),node])
        for i,q in [(4,(a+1.4,b+1.6)),(5,(a+.75,b+2.3))]:
            wire('GND',[node,point('U3.'+str(i)),q])
            via('GND',*q)
        for n in ('SW','FB','COMP','RC','SS','ISET','TIMER','ILIM','TS','PACK','CC1','CC2','FUSED','JACKP','VBUS'):
            if n in pins:tree(n)
        for r in sorted(pins['GND'],key=lambda r:(not r.startswith('U'),r)):
            if not locations[r][-1] and r not in ('U3.17','U3.4','U3.5'):connect('GND',r)
        for n in ('ADP','SYS','PRE'):tree(n)
        if any(n in ('FB','SW') for n,x,y in vias):raise ValueError('Switch and feedback require top routing')
        return
    order=['VC1','VC2','VC3','VC4','REF','MC1','MC2','IO1','IO2','IO3','IO4','PD_N','BOOT']
    for n in order:tree(n)
    for n in ['GND','AV5','D3V3']:
        for r in sorted(pins[n],key=lambda r:(not r.startswith('U'),r)):
            if not r.startswith('J'):connect(n,r)
    for n in ['CLKSEL','MISO', 'CS_N', 'MOSI', 'DRDY', 'SCLK', 'RST_N','SWDIO','SWCLK','TX','RX','NRST']:tree(n)
    assert set(pins)=={l[0] for l in lines}
