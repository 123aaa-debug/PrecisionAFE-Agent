"""Assemble the signal, power and mechanical groups before selecting an outline."""
from copy import deepcopy
from packing import enforce

def place(plan,w,h,dx=0):
    from power_domain import mods_refs,lands
    b=plan['board']
    usb=plan['power']['port']=='usb_c'
    pos=b['placement_mm']
    extra=set(mods_refs(plan))
    for r,(x,y,a) in list(pos.items()):
        if r not in extra:
            pos[r]=[x,round(y+(h-b['height_mm'])/2,3),a]
    pos['J3'][1]=h-2.8
    pos['J4'][1]=3
    def group(refs,origin,x,y):
        u,v=pos[origin][:2]
        for r in refs.split():
            i,j,a=pos[r]
            pos[r]=[round(i-u+x,3),round(j-v+y,3),a]
    # Switch cell and charger are stacked instead of extending the board length.
    group('U4 L1 D1 C43 C44 C45 C46 C47 R33 R34 R35','U4',60.4+dx,28 if usb else 30.7)
    group('U3 C40 C41 C42 R30 R31 R32','U3',61.6 if usb else 65.65,15.55 if usb else 22)
    group('U5 C48 C49','U5',54.7,8.3)
    group('U6 C50 C51','U6',56.0,11.8)
    pos['J5']=[w-3.35,pos['U3'][1],270]
    if usb:
        group('J2 R28 R29 D2 F1','J2',63.6,3)
        pos['D2']=[68.2,8.65,0]
        b['special_drills']=[[63.6+x,3+y,d] for x,y,_,_,d in lands('USB6') if d]
    else:
        pos['J2']=[w-9.2,8,0]
        pos['F1']=[58.55,15,90]
        pos['D2']=[56.25,17,270]
        b['locating_holes_mm']=[[w-9.2,2,2]]
    b.update(width_mm=w,height_mm=h,power_start_x=51.4,
        density_limits=dict(max_area_mm2=2650 if usb else 2950,min_fill_percent=35 if usb else 39,
                            max_gap_mm2=205,max_power_gap_mm2=65),
        mounting_holes_mm=[[15,3.5],[15,h-3.5],[55,3.4],[w-3.4,h-3.4]],
        planes=[['GND',15,.5,w-.5],['AV5',16,22.3,28.75],['D3V3',16,29.25,58.5]])
    return plan

def choose(plan):
    from packing import evaluate
    usb=plan['power']['port']=='usb_c'
    trials=[]
    choices=[]
    for w in (range(70,75) if usb else range(75,80)):
        for h in (range(34,38) if usb else range(35,40)):
            for shift in (0,-.5):
                candidate=place(dict(plan,board=deepcopy(plan['board'])),w,h,shift)
                p=candidate['board']['placement_mm']
                row=dict(width_mm=w,height_mm=h,boost_offset_mm=shift)
                trials.append(row)
                try:
                    metrics=enforce(candidate['board'],evaluate(candidate))
                    row.update(power_gap_mm2=metrics['power_gap']['area_mm2'],
                               largest_gap_mm2=metrics['largest_gap']['area_mm2'])
                    if any(min(x,y,w-x,h-y)<2.01 for x,y,a in p.values()):raise ValueError('中心至板边')
                except ValueError as e:
                    row['reject']=str(e)
                    continue
                row['fill_percent']=metrics['fill_percent']
                choices.append(((w*h,row['power_gap_mm2'],abs(shift)),candidate))
    if not choices:raise ValueError('无可行紧凑布局 '+str(trials[-3:]))
    best=min(choices,key=lambda c:c[0])[1]
    best['floorplan_search']=trials
    return best
