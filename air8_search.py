"""Two outer signal layers, L2 continuous reference, L3 shaped supply islands."""
from collections import defaultdict
from math import dist
from numba import njit
import numpy as np
from heapq import heappop,heappush
from air8_parts import pads,VIDEO,G,V,D,A

@njit(cache=True)
def search(grid,tag,start,goal,box,top,visited,back):
    sx,sy=start;gx,gy=goal
    lo,bot,hi,up=box
    plane=gx<0
    visited.fill(2147483647)
    visited[0,sx,sy]=0
    queue=[(0,0,0,sx,sy)]
    while queue:
        _,g,z,x,y=heappop(queue)
        if g!=visited[z,x,y]:continue
        if ((plane and lo<=x<=hi and bot<=y<=up and grid[2,x,y]==0)
            or (not plane and x==gx and y==gy and z==0)):
            path=[(x,y,z)]
            while g:
                k=back[z,x,y]
                z,x,y=k//1000000,k//1000%1000,k%1000
                g=visited[z,x,y]
                path.append((x,y,z))
            return path[::-1]
        for dx,dy in ((0,1),(0,-1),(1,0),(-1,0),(-1,-1),(1,1),(-1,1),(1,-1),(0,0)):
            u,v=x+dx,y+dy;t=z
            if dx==dy==0:
                if plane or top or grid[2,x,y]:continue
                t=1-z;cost=190
            else:
                cost=14 if dx and dy else 10
                if g and back[z,x,y]!=z*1000000+(x-dx)*1000+y-dy:cost+=17
            if grid[t,u,v]!=0 and grid[t,u,v]!=tag:continue
            alt=g+cost
            if alt>=visited[t,u,v]:continue
            if plane:a,b=max(lo-u,u-hi,0),max(bot-v,v-up,0)
            else:a,b=abs(gx-u),abs(gy-v)
            score=13*max(a,b)+5*min(a,b)+175*t
            visited[t,u,v]=alt;back[t,u,v]=z*1000000+x*1000+y
            heappush(queue,(alt+score,alt,t,u,v))
    return [(-1,-1,-1)]

