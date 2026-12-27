"""Rev C deterministic two-surface escape routing. Units mil, grid 4 mil.
The analog fan is constructed analytically. L2 and L3 are dedicated planes.
"""
import json
import math
import heapq
from pathlib import Path
from collections import defaultdict
import numpy as np
from numba import njit

GRID=4
LANDS=json.loads(Path(__file__).with_name("emg_lands.json").read_text("utf8"))
def geometry(board,nets):
    mapping={pin:k for k,pins in nets.items() for pin in pins}
    pads=defaultdict(list)
    shapes=[]
    for ref,(x,y,r) in board["placement_mm"].items():
        for pin,dx,dy,w,h,angle,z in LANDS[ref]:
            for _ in range(int(r//90)):
                dx,dy=-dy,dx
            if (r+angle)%180:
                w,h=h,w
            key=ref+"."+pin
            a,b=round(x/.0254+dx,4),round(y/.0254+dy,4)
            net=mapping.get(key,"")
            pads[key].append((a,b))
            shapes.append((net,z,a,b,w,h,key))
    for x,y in board["mounting_holes_mm"]:
        shapes.append(("",12,x/.0254,y/.0254,252,252,"MH"))
    return pads,shapes


def inputs(board,pads):
    """Matched 45 degree escapes in pin order. Mirror the two outer wings."""
    traces=[]
    def line(net,*points):
        for (x,y),(u,v) in zip(points,points[1:]):
            if math.hypot(u-x,v-y)>.01:
                traces.append([net,1,x,y,u,v,8])
    rail=[]
    for i in range(1,6):
        j=f"J{i}"
        x,y,_=board["placement_mm"][j]
        x,y=x/.0254,y/.0254
        for sign,s,pin,cap in [(1,'P',2,2),(-1,'N',3,1)]:
            r=f"R{14+2*i+(sign<0)}"
            a,b=pads[f"U7.{18-2*i-(sign<0)}"][0]
            c,d=pads[f"C{38+i}.{cap}"][0]
            dy=abs(a-c)
            start=-1890-(4.5-abs((3-i)*2+sign*.5))*12
            line(f"CH{i}{s}",(a,b),(a,start),(c,start-dy),(c,d),pads[r+".2"][0])
            e,f=pads[r+".1"][0]
            tx=x+sign*58
            dest=y+226
            direction=1 if tx>e else -1
            gap=abs(tx-e)
            # Wider leg begins its sideways sweep first. Staggered corners keep the pair disjoint.
            drop=min(gap,246 if sign==direction else 304)
            sweep=gap-drop
            step=drop/2
            head=-2400
            path=[(e,f),(e,head),(e+direction*step,head-step),
                  (e+direction*(step+sweep),head-step),(tx,head-drop),(tx,dest if sign>0 else dest-15)]
            low,high=sorted(pads[f"{j}.{pin}"])
            net=f"IN{i}{s}"
            if sign>0:
                line(net,*path,(tx+20,dest-20),(x+185,dest-20),(x+215,dest-50),
                     (x+215,high[1]+30),(x+185,high[1]),high,low)
            else:
                line(net,*path,(tx-28,dest-43),(low[0]+30,dest-43),
                     (low[0],dest-73),low)
                line(net,(tx,dest-15),(tx+28,dest-43),(high[0]-30,dest-43),
                     (high[0],dest-73),high)
        for a,b in pads[j+".1"]:
            rail.append((a,y-171))
            line("RLD_BUS",(a,b),(a,y-171))
    rail.sort()
    line("RLD_BUS",*rail)
    # Return along left perimeter. No vias or digital nets in the input field.
    x,y=pads["R26.2"][0]
    a,b=rail[0]
    guard=round(board["outline_mil"][0]+62.102,3)
    # The left mounting column moves with width. Complete the diagonal before the hole row.
    line("RLD_BUS",(x,y),(x,y-34),(61,y-34-(x-61)),(guard,y-34-(x-61)),
         (guard,b+50),(guard+50,b),(a,b))
    return traces

@njit(cache=True)
def stamp(mask,x,y,u,v,w,h,rad,lo,hi,rect):
    # mask planes 0 and 1 are track exclusions, 2 is a via exclusion
    nx,ny=mask.shape[1:]
    dx,dy=u-x,v-y
    length=max(dx*dx+dy*dy,1.e-9)
    for i in range(max(0,int((min(x,u)-w-rad)/GRID)),min(nx,int((max(x,u)+w+rad)/GRID)+1)):
        for j in range(max(0,int((min(y,v)-h-rad)/GRID)),min(ny,int((max(y,v)+h+rad)/GRID)+1)):
            a,b=i*GRID-x,j*GRID-y
            if rect:
                d=max(abs(a)-w,0.)**2+max(abs(b)-h,0.)**2
            else:
                q=max(0.,min(1.,(a*dx+b*dy)/length))
                d=(a-q*dx)**2+(b-q*dy)**2
            if d<rad*rad:
                for k in range(lo,hi):
                    mask[k,i,j]=1

@njit(cache=True)
def search(mask,sx,sy,tx,ty,power,through):
    nx,ny=mask.shape[1:]
    costs=np.full((2,nx,ny),1<<29,dtype=np.int32)
    prev=np.full((2,nx,ny),-1,dtype=np.int8)
    steps=((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1),(0,0))
    costs[0,sx,sy]=0
    queue=[(0,0,0,sx,sy)]
    while queue:
        _,cost,z,x,y=heapq.heappop(queue)
        if cost!=costs[z,x,y]:
            continue
        if (power and not mask[2,x,y]) or (not power and x==tx and y==ty and (not z or through)):
            result=[(z,x,y)]
            while prev[z,x,y]>=0:
                dr=prev[z,x,y]
                dx,dy=steps[dr]
                x-=dx
                y-=dy
                if dr==8:z=1-z
                result.append((z,x,y))
            return result
        last=prev[z,x,y]
        for direction in range(8 if power else 9):
            dx,dy=steps[direction]
            a,b=x+dx,y+dy
            l=z
            if direction==8:
                if mask[2,x,y]:continue
                l=1-z
                inc=380
            else:
                if mask[l,a,b]:continue
                inc=14 if direction%2 else 10
                if last>=0 and last!=8 and direction!=last:
                    inc+=40 if (direction-last)%8 in (1,7) else 110
            c=cost+inc
            if c>=costs[l,a,b]:continue
            costs[l,a,b]=c
            prev[l,a,b]=direction
            dx,dy=abs(tx-a),abs(ty-b)
            h=0 if power else max(dx,dy)*10+min(dx,dy)*4
            heapq.heappush(queue,(c+h,c,l,a,b))
    return [(0,0,0)][:0]

def generate(board,nets):
    pads,shapes=geometry(board,nets)
    traces=inputs(board,pads)
    vias=[]
    lands={key:(n,z,x,y) for n,z,x,y,w,h,key in shapes if n}
    def connect(k,target,width):
        n,_,x,y=lands[k]
        end=lands[target] if target else (n,1,x,y)
        assert end[0]==n
        mask=np.zeros((3,591,540),np.uint8)
        mask[:,:6,:]=mask[:,-6:,:]=mask[:,:,:6]=mask[:,:,-6:]=1
        if n=="5V":
            # Keep the boosted header feed clear of the oscillator on both surfaces.
            stamp(mask,1550.,1220.,1550.,1220.,690.,975.,24.,0,3,True)
        for name,z,a,b,w,h,key in shapes:
            if b < -2460:continue
            if name!=n:
                stamp(mask,a,-b,a,-b,w/2,h/2,6.4+width/2,0,2 if z==12 else 1,True)
            stamp(mask,a,-b,a,-b,w/2,h/2,19. if name!=n or z==12 else 15.,2,3,True)
        for name,z,a,b,c,d,w in traces:
            if max(b,d)<-2210:continue
            if name!=n:
                stamp(mask,a,-b,c,-d,0.,0.,6.4+(w+width)/2,z-1,z,False)
                stamp(mask,a,-b,c,-d,0.,0.,19.+w/2,2,3,False)
        for name,a,b in vias:
            if name!=n:stamp(mask,a,-b,a,-b,0.,0.,19.+width/2,0,2,False)
            stamp(mask,a,-b,a,-b,0.,0.,31. if name!=n else 27.,2,3,False)
        path=search(mask,round(x/GRID),round(-y/GRID),round(end[2]/GRID),
                    round(-end[3]/GRID),target is None,end[1]==12)
        if not path:raise ValueError(f"无法完成布线 {n} {k} {target}")
        path.reverse()
        last=None
        points=[]
        for z,i,j in path:
            p=(z+1,i*GRID,-j*GRID)
            if points:
                direction=tuple(a-b for a,b in zip(p,points[-1]))
                if direction==last:points.pop()
                last=direction
            points.append(p)
        for (z,a,b),(l,c,d) in zip(points,points[1:]):
            if z!=l:vias.append([n,a,b])
            else:traces.append([n,z,a,b,c,d,width])
        if not target:vias.append([n,points[-1][1],points[-1][2]])

    def group(n):
        keys=list(nets[n])
        def distance(a,b):return math.dist(lands[a][2:],lands[b][2:])
        tree=[keys.pop(0)]
        while keys:
            _,a,b=min((distance(a,b),a,b) for a in tree for b in keys)
            if lands[a][1]==12:a,b=b,a
            width=14 if n in ("VIN","BAT","VCCUSB","5V","$1N4","$1N18") else 8
            connect(a,b,width)
            key=a if a in keys else b
            tree.append(key)
            keys.remove(key)

    first=["$3N89","$3N90","$2N126","$2N82","参考电极","$2N43","$2N46","$2N49",
           "$2N50","$2N76","$3N84","$3N85","SWCLK","$2N54","$2N61","$1N4","$1N23","$1N24","VIN","BAT","VCCUSB","$1N18"]
    for n in first:group(n)
    for k in sorted(nets["GND"]+nets["3.3V"],key=lambda k:not k.startswith(("U7.","U9."))):
        if lands[k][1]==1:connect(k,None,8 if k.startswith(("U7.","U9.")) else 12)
    skip=set(first+["GND","3.3V","RLD_BUS"]+board["priority_nets"])
    for n in nets:
        if n not in skip:group(n)
    return dict(traces=traces,vias=vias,pads=pads)

