"""Compile orthogonal, connected schematic trees. Cross only at straight spans."""
from collections import defaultdict
from heapq import heappush,heappop
from pathlib import Path
import json,numpy as np
from numba import njit

@njit(cache=True)
def walk(grid,tree,x,y):
    dist=np.full(grid.shape,9999999,np.int32)
    prev=np.zeros(grid.shape,np.int32)
    q=[(0,x,y)]
    dist[x,y]=0
    while q:
        d,x,y=heappop(q)
        if d!=dist[x,y]:continue
        if tree[x,y]:
            path=[(x,y)]
            while d:
                v=prev[x,y];x,y=v//10000,v%10000
                path.append((x,y));d=dist[x,y]
            return path
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
            a,b=x+dx,y+dy
            cost=10
            if d:
                t=prev[x,y]
                if (x-t//10000)*dy!=(y-t%10000)*dx:cost+=34
            while grid[a,b]==(2 if dx else 1) and not tree[a,b]:
                a+=dx;b+=dy;cost+=85
            if not tree[a,b] and grid[a,b]:continue
            if grid[a-dy,b-dx]!=0 or grid[a+dy,b+dx]!=0:cost+=9
            if d+cost>=dist[a,b]:continue
            prev[a,b]=x*10000+y
            dist[a,b]=d+cost
            heappush(q,(d+cost,a,b))
    return [(-1,-1)]

def compile_module(parts,specs,size,where,external):
    width,height=size
    x0,y0=where
    def pt(p):return [x0+p[0]*5,y0+p[1]*5]
    grid=np.zeros((width//5+1,height//5+1),np.int8)
    grid[:3,:]=grid[-3:,:]=grid[:,:3]=grid[:,-8:]=3
    pins=defaultdict(list)
    for ref,k,x,y,nets,rot in parts:
        x=(x-x0)//5;y=(y-y0)//5
        l,r,w,h=specs[k]
        grid[x-w//5-1:x+w//5+2,y-h//5-2:y+h//5+5]=3
        for side,seq in ((-1,l),(1,r)):
            for j,i in enumerate(seq):
                v=y+2*(len(seq)-1-2*j)
                u=x+side*(w//5+3)
                n=nets.get(str(i))
                end=u+side*(5 if n else 1)
                grid[min(u,end):max(u,end)+1,v]=3
                if n:pins[n].append(((u,v),(end,v),f'{ref}.{i}'))
    wires=[];trees=[]
    for n,seq in sorted(pins.items(),key=lambda p:(len(p[1]),p[0])):
        seg=defaultdict(set)
        def add(a,b):
            u,v=a
            dx=int(b[0]>u)-int(b[0]<u);dy=int(b[1]>v)-int(b[1]<v)
            assert not dx*dy
            while (u,v)!=b:
                u1,v1=u+dx,v+dy
                seg[u,v].add((u1,v1));seg[u1,v1].add((u,v))
                u,v=u1,v1
        mask=np.zeros_like(grid)
        a,b,ref=seq[0];add(a,b)
        mask[b]=1;left=seq[1:]
        while left:
            key=min(range(len(left)),key=lambda i:min(abs(left[i][1][0]-p[0])+abs(left[i][1][1]-p[1]) for p in seg))
            c,d,label=left.pop(key)
            path=walk(grid,mask,*d)
            if path[0][0]<0:raise ValueError(f'No wire {n} {label} {d} in {where}')
            add(c,d)
            for p,q in zip(path,path[1:]):add(p,q)
            for p in path:
                mask[p]=1
                if len(seg[p])>=3:mask[p]=0
        ends={p for p,q in seg.items() if len(q)!=2}
        for p,neigh in seg.items():
            idx=1 if all(t[1]==p[1] for t in neigh) else 2 if all(t[0]==p[0] for t in neigh) else 3
            grid[p]=3 if grid[p] or p in ends else idx
        shown=False
        for p in sorted(ends):
            for q in sorted(seg[p]):
                points=[pt(p)];u=p
                while q not in ends:
                    v=next(k for k in seg[q] if k!=u)
                    if v[0]!=u[0] and v[1]!=u[1]:points.append(pt(q))
                    u,q=q,v
                if p>=q:continue
                points.append(pt(q))
                vis=not shown and n in external and pt(a) in (points[0],points[-1])
                wires.append([n,points,pt(b) if vis else None])
                shown|=vis
        trees.append([n,[c[2] for c in seq]])
    return wires,trees

def primitives(layout,uid):
    forms=json.loads(Path(__file__).with_name('schematic_forms.json').read_text())
    result=[]
    def record(t,**kw):
        i=uid();ticket=len(result)+5000
        b=dict(forms[t],**kw)
        if 'zIndex' in b:b['zIndex']=ticket
        result.append((dict(type=t,id=i,ticket=ticket),b))
        return i
    for n,path,visible in layout['wires']:
        group=record('WIRE')
        for (x,y),(u,v) in zip(path,path[1:]):
            record('LINE',lineGroup=group,startX=x,startY=y,endX=u,endY=v)
        record('ATTR',parentId=group,value=n,valueVisible=bool(visible),fontSize=9,
               x=(visible or path[0])[0],y=(visible or path[0])[1],rotation=0)
    for label,(a,b,c,d),refs in layout['modules']:
        record('RECT',dotX1=a,dotY1=b,dotX2=c,dotY2=d)
        record('TEXT',x=a+12,y=d-22,value=label)
    return result

