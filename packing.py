"""Shared physical compactness gates. Use millimetres and actual package envelopes."""
from math import isfinite

def largest_gap(w,h,rectangles):
    """Largest axis-aligned component-free rectangle with both sides at least 4 mm.
    Sweep across exact envelope edges with a monotone histogram, ignoring narrow aisles.
    """
    boxes=[(max(0,l),max(0,d),min(w,r),min(h,u)) for l,d,r,u in rectangles]
    xs=sorted({0,w}|{x for l,d,r,u in boxes for x in (l,r)})
    ys=sorted({0,h}|{y for l,d,r,u in boxes for y in (d,u)})
    heights=[0.]*(len(xs)-1)
    best=(0,0,0,0,0)
    for bottom,top in zip(ys,ys[1:]):
        blocked=set()
        for l,d,r,u in boxes:
            if d<top and u>bottom:
                blocked.update(range(xs.index(l),xs.index(r)))
        stack=[]
        for i,x in enumerate(xs):
            if i<len(heights):
                heights[i]=0 if i in blocked else heights[i]+top-bottom
                v=heights[i]
            else:v=0
            start=x
            while stack and stack[-1][1]>v:
                start,a=stack.pop()
                if min(a,x-start)>=4:
                    best=max(best,((x-start)*a,start,top-a,x,top))
            if v and (not stack or stack[-1][1]<v):stack.append((start,v))
    return dict(area_mm2=best[0],bounds_mm=list(best[1:]))

def inspect(board,rectangles,fill_percent,hole_radius):
    w,h=board['width_mm'],board['height_mm']
    obstacles=list(rectangles)+[(x-hole_radius,y-hole_radius,x+hole_radius,y+hole_radius)
                              for x,y in board['mounting_holes_mm']]
    gap=largest_gap(w,h,obstacles)
    result=dict(area_mm2=w*h,fill_percent=fill_percent,largest_gap=gap)
    if 'power_start_x' in board:
        result['power_gap']=largest_gap(w,h,obstacles+[(0,0,board['power_start_x'],h)])
    return result

def evaluate(plan):
    b=plan['board']
    if plan['input']=='air8':
        from air8_layout import measure
        return measure(plan)
    codes={r:k for r,k,*_ in plan['parts']}
    if plan['input'] in ('coin_ntc','eeg8'):
        if plan['input']=='coin_ntc':
            from coin_ntc import measure
        else:
            from eeg_layout import measure
        m=measure(plan,b['placement_mm'])
        rects=[(x-w/2,y-h/2,x+w/2,y+h/2) for x,y,w,h in m['boxes'].values()]
        return inspect(b,rects,m['usable_fill_percent'],3)
    from envelopes import measure
    m=measure(b,b['placement_mm'],codes)
    return inspect(b,m['boxes_mm'].values(),m['fill_percent'],b['hole_diameter_mm']/2+2)

def require_policy(spec,b):
    """Look at the original request before defaults are applied."""
    fixed='board_width_mm' in spec and 'board_height_mm' in spec
    if fixed and (spec['board_width_mm'],spec['board_height_mm'])!=(b['width_mm'],b['height_mm']):
        raise ValueError('指定板框面积或长宽与实际尺寸不一致')
    if fixed and 'density_limits' not in b:return False
    keys={'max_area_mm2','min_fill_percent','max_gap_mm2'}
    if 'power_start_x' in b:keys.add('max_power_gap_mm2')
    limits=b.get('density_limits')
    if not isinstance(limits,dict) or any(type(limits.get(k)) not in (float,int) or
        not isfinite(limits[k]) or limits[k]<=0 for k in keys):
        raise ValueError('未指定板框时必须声明紧凑度约束，包含面积、封装占比和最大连续留白')
    return True

def enforce(board,m):
    limits=board['density_limits']
    checks=[('板框面积','max_area_mm2',m['area_mm2'],1),
            ('封装占比','min_fill_percent',m['fill_percent'],-1),
            ('连续留白','max_gap_mm2',m['largest_gap']['area_mm2'],1)]
    if 'power_start_x' in board:
        checks.append(('电源区连续留白','max_power_gap_mm2',m['power_gap']['area_mm2'],1))
    for name,k,v,sign in checks:
        if not isfinite(v) or sign*(v-limits[k])>1e-6:
            raise ValueError(f'{name} {v:.2f} 超过允许范围，约束值 {limits[k]}')
    return dict(m,limits=limits,passed=True)

def readback(plan,pcb):
    b=plan['board']
    pos={p['reference']:[p['xMm'],p['yMm'],p['angle']] for p in pcb['placementReadback']}
    if pos.keys()!=b['placement_mm'].keys() or len(pos)!=len(pcb['placementReadback']):
        raise ValueError('紧凑布局回读缺失或位号重复')
    measured=dict(plan,board=dict(b,placement_mm=pos))
    result=enforce(b,evaluate(measured))
    if plan['input']=='air8': result['proposed']=enforce(b,evaluate(plan))
    return result
