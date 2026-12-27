"""Two outer signal layers, L2 continuous reference, L3 shaped supply islands."""
from collections import defaultdict
from math import dist
from numba import njit
import numpy as np
from heapq import heappop,heappush
from air8_parts import pads,VIDEO,G,V,D,A

from air8_search import search

def route(plan):
    loc=pads(plan);b=plan['board'];w,h=b['width_mm'],b['height_mm']
    fx,fy,_=b['placement_mm']['U1']
    W,H=round(w*10),round(h*10)
    grid=np.zeros((3,W+1,H+1),np.int16)
    grid[:,:7,:]=grid[:,-7:,:]=grid[:,:,:7]=grid[:,:,-7:]=-1
    cost=np.empty(grid.shape,np.int32);back=np.empty_like(cost)
    tags=defaultdict(lambda:len(tags)+1);pins=defaultdict(list)
    lines=[];vias=[];widths=[]
    def stamp(z,n,x,y,u,v,r):
        l=max(0,int((x-u/2-r)*10));t=min(W,int((x+u/2+r)*10)+1)
        lo=max(0,int((y-v/2-r)*10));hi=min(H,int((y+v/2+r)*10)+1)
        dx=np.maximum(abs(np.arange(l,t+1)*.1-x)-u/2,0)
        dy=np.maximum(abs(np.arange(lo,hi+1)*.1-y)-v/2,0)
        mask=dx[:,None]**2+dy[None,:]**2<r*r
        a=grid[z,l:t+1,lo:hi+1];k=tags[n] if n else -1
        a[mask]=np.where((a[mask]==0)|(a[mask]==k),k,-1)
    for x,y in b['mounting_holes_mm']:
        for z in range(3):stamp(z,None,x,y,0,0,2.85)
    for x,y,d in b['locating_holes_mm']:
        for z in range(3):stamp(z,None,x,y,d,d,.50)
    for ref,(n,x,y,u,v,d) in loc.items():
        if n:pins[n].append(ref)
        stamp(0,n,x,y,u,v,.252)
        if d:stamp(1,n,x,y,u,v,.252)
        stamp(2,None,x,y,u,v,.485)
    def via(n,x,y):
        vias.append([n,x,y])
        for z in (0,1):stamp(z,n,x,y,0,0,.555)
        stamp(2,None,x,y,0,0,.80)
    def line(n,z,a,b):
        if dist(a,b)<.001:return
        lines.append([n,z+1,*a,*b]);widths.append(12 if n=='VIN' else 6.3)
        dx,dy=b[0]-a[0],b[1]-a[1]
        if abs(dx*dy)<1e-6:
            stamp(z,n,a[0]+dx/2,a[1]+dy/2,abs(dx),abs(dy),.335)
            stamp(2,None,a[0]+dx/2,a[1]+dy/2,abs(dx),abs(dy),.561)
        else:
            steps=int(dist(a,b)*8)+1
            for i in range(steps+1):
                x,y=a[0]+dx*i/steps,a[1]+dy*i/steps
                stamp(z,n,x,y,0,0,.34);stamp(2,None,x,y,0,0,.567)
    def point(r):return loc[r][1:3]
    def xy(r):return tuple(round(c*10) for c in point(r))
    def wire(n,pts):
        for p,q in zip(pts,pts[1:]):line(n,0,p,q)
    # Matched order, no crossover or layer changes. Pin 2,5,8,11 escape behind connector.
    for i,n in enumerate(VIDEO):
        a=point('U1.'+str(75-i));d=point('R'+str(50+i)+'.1')
        x=fx+5.8+min(i,7-i)*.68
        wire('F'+n,[a,(x,a[1]),(x+abs(d[1]-a[1]),d[1]),d])
        a=point('R'+str(50+i)+'.2');d=point(pins[n][0])
        x=fx+14.7+min(i,7-i)*.55
        wire(n,[a,(x,a[1]),(x+abs(d[1]-a[1]),d[1]),d])
    escape={}
    for pin in [*range(25,34),35,36,37,38,39,40,*range(47,51),53,54,55,56,63,52,*range(4,10),17,18,19,20,41,42,87,88]:
        ref='U1.'+str(pin)
        n,x,y,*_=loc[ref]
        ax=(fx-6.3 if 23<=pin<=44 else fx+6.3 if pin>=67 else x)
        ay=(fy+8.4 if 4<=pin<=9 else fy+6.25 if pin<23 else fy-6.25 if 45<=pin<67 else y)
        line(n,0,(x,y),(ax,ay))
        escape[ref]=(round(ax*10),round(ay*10))
    def path(n,r,s=None,box=(0,0,999,999),top=False):
        seq=search(grid,tags[n],escape.get(r,xy(r)),escape.get(s,xy(s)) if s else (-1,-1),box,top,cost,back)
        if seq[0][0]<0:raise ValueError(f'no route {n} {r} {s} {point(r)}')
        def mm(p):return (p[0]*.1,p[1]*.1)
        last=seq[0]
        for i,p in enumerate(seq[1:],1):
            if i+1<len(seq) and all(seq[i+1][k]+seq[i-1][k]==2*p[k] for k in range(3)):continue
            if last[2]==p[2]:line(n,p[2],mm(last),mm(p))
            else:via(n,*mm(p))
            last=p
        if not s:via(n,*mm(last))
    done={G,A,D,V,'N33'}
    def tree(n,top=False):
        first=next((r for r in pins[n] if r.startswith('U1.')),pins[n][0])
        rest=set(pins[n])-{first};used=[first]
        while rest:
            _,r,s=min((dist(point(r),point(s)),r,s) for r in used for s in rest)
            path(n,r,s,top=top)
            rest.remove(s);used.append(s)
        done.add(n)
    for n in VIDEO:done.update([n,'F'+n])
    for i in range(8):
        for k in ['HG','LG','BP','FB','VO','IN','DRV','LIM']:tree(k+str(i),True)
    bonded=set()
    for r in ['J1','J9']:
        land=[]
        for i in range(2,17,2):
            label=f'{r}.{i}';x,y=point(label)
            p=(x-1.6,y) if r=='J1' else (x,y-1.6)
            line(G,0,(x,y),p);land.append(p);bonded.add(label)
            if i in (2,8,14):via(G,*p)
        line(G,0,land[0],land[-1])
    for i in (0,7,1,6,2,5,3,4):
        for n in ['RX','OUT']:tree(n+str(i),True)
    cx,cy=point('J21.5')
    # USB4105 PCB pattern from GCT, order B7/A6/A7/B6.
    wire('DM',[(cx,cy),(cx+1.1,cy),(cx+1.1,cy+1),(cx,cy+1)])
    wire('DP',[(cx,cy+.5),(cx-1.1,cy+.5),(cx-1.1,cy+1.5),(cx,cy+1.5)])
    path('DP','J21.6','U30.1',top=True)
    path('DM','J21.5','U30.2')
    done.update(['DP','DM'])
    for n in ('BR_RX','BR_TX','USB5','CC1','CC2','U33'):tree(n)
    # Connect SMD pads to planes with independent fanouts. Through holes already join their plane.
    def plane(r):
        n,x,y,_,_,drill=loc[r]
        if drill and (n==G or n==V):return
        if n==G:box=(0,0,W,H)
        if n==A:box=(13,161,316 if y>h-7 else 373,H-12)
        if n==D:box=(391,161,572,H-62) if y<28 else (391,286,W-43,H-62)
        if n=='N33':box=(591,54,W-43,268)
        if n==V:
            if y<18:box=(13,12,572,143) if x<58 else (13,12,W-12,36)
            elif y>h-12:box=(336,H-46,W-12,H-12)
            else:box=(W-25,12,W-12,H-12)
        path(n,r,box=box)
    for r in pins[G]+pins[V]:
        if r.split('.')[0] in [k+str(i+o) for i in range(8) for k,o in [('U',18),('R',30),('C',20)]]:
            plane(r);bonded.add(r)
    for r in pins[G]+pins[D]:
        if r.startswith('U1.') or r in ('Y1.4','Y1.1','Y1.2','C201.1','U28.1','C74.1','U28.2','U28.3','C74.2','C75.2','C201.2','C82.2'):plane(r);bonded.add(r)
    for n in ['SCK0','CS0','SCK1','CS1']:tree(n)
    for i in range(8):
        r=f'U{i+10}.5'
        n,x,y,*_=loc[r]
        line(n,0,(x,y),(38.3,y))
        escape[r]=(383,round(y*10))
    for n in ['SD7', 'SD6', 'SD5', 'SD4', 'PGA_CTL', 'SD3', 'SD2', 'SD1', 'SD0', 'SCLK0', 'CSN1', 'SCLK1', 'CSN0']:tree(n)
    # Keep digital returns outside the last analog channel's projection.
    tree('CLK24');tree('XO')
    shadow=grid.copy()
    for n,z,x,y,u,v in lines:
        if n in ('BP7','LIM7','RX7'):
            for zi in range(3):stamp(zi,None,(x+u)/2,(y+v)/2,abs(x-u),abs(y-v),6.2 if zi<2 else 6.5)
    li,vi=len(lines),len(vias)
    for i in [0,1,2,3,7,6,5,4]:tree('TX'+str(i))
    grid=shadow
    ls,vs=lines[li:],vias[vi:]
    del lines[li:],widths[li:],vias[vi:]
    for n,z,x,y,u,v in ls:line(n,z-1,(x,y),(u,v))
    for n,x,y in vs:via(n,x,y)
    for r in pins['N33']+[p for p in pins[G] if p.startswith(('C33','C34','R33','U32.'))]:
        plane(r);bonded.add(r)
    for n in ['MODE0','MODE1','TDI','TCK','TMS','TDO','JTSEL','RECFG','V12','HPD','AI_CS', 'AI_CLK', 'AI_MISO', 'AI_MOSI']:tree(n)
    plane('C220.2');bonded.add('C220.2')
    for n in ['V18','MARK', 'UART_TX', 'UART_RX', 'SYNC','NSYS','NCORE']:tree(n)
    for n in (A,G,D,V,'N33'):
        for r in sorted(pins[n],key=lambda r:(not r.startswith('U'),r)):
            if not r.startswith('U1.') and r not in bonded:plane(r)
    for n in ['VM','VIN','GAIN','H5','HPD5']:tree(n)
    for n in pins:
        if n not in done:tree(n)
    return dict(pads=loc,lines=lines,widths_mil=widths,vias=vias,planes=[
        [G,15,.5,w-.5],[A,16,.5,37.9],[D,16,38.4,w-3.6],['N33',16,58.4,w-3.6,4.8,27.45],[V,16,.5,w-.5]],
        plane_paths={
        A:[.5,15.4,'L',37.9,15.4,37.9,h-5.5,32.4,h-5.5,32.4,h-.5,.5,h-.5,.5,15.4],
        D:[38.4,15.4,'L',57.9,15.4,57.9,27.95,w-3.6,27.95,w-3.6,h-5.5,38.4,h-5.5,38.4,15.4],
        V:[.5,.5,'L',w-.5,.5,w-.5,h-.5,32.9,h-.5,32.9,h-5,w-3.1,h-5,w-3.1,4.3,57.9,4.3,57.9,14.9,.5,14.9,.5,.5]})
