"""Compact ECG family. Keep mounting and connector access around the analog strip."""

DEFAULT_SIZE = (36, 26)


def board_plan(w, h):
    if not (36 <= w <= 38 and 26 <= h <= 27):
        raise ValueError("紧凑 ECG 支持 36–38 × 26–27 mm，固定大板支持 50–80 × 36–60 mm")
    # Add extra width between the analog stages, never in the input pair.
    extra = w - 36
    u = 18.55 + extra/2
    v = 26.7 + extra
    y = h/2
    pos, silk = {}, {}

    def put(ref, x, dy, angle=0, label=1.5, shift=0):
        pos[ref] = [round(x,3),round(y+dy,3),angle]
        silk[ref] = [round(x+shift,3),round(y+dy+label,3)]

    put("J1",4,0,90,5)
    put("J2",w-4,0,90,-6.1,-2.8)
    put("U2",10.5,.35,270,2.1)
    put("U3",u,-1.25,90,2.75)
    put("U1",v,.55,270,2.1)
    put("C1",15+extra/4,.05,0,1.6)
    put("R7",v-4.95,.05,0,1.6)

    for ref,x in (("R2",7.2),("R3",10.5),("C4",13.8),("R4",u-1.55)):
        put(ref,x,4.15)
    put("R8",v-2.05,4.15,180)
    put("R9",v+1.05,4.15,180)
    # The extended analog segment leaves an escape lane above the gain resistor.
    if extra >= 1:
        for ref in ("R2","R3","C4","R4","R8","R9"):
            silk[ref][1] = round(y+6.75,3)
        silk["R7"][0] += .45
        silk["C1"][1] += .25
    else:
        silk["R7"][0] += 1
    put("R1",7.2,-3.6,0,-1.5)
    put("R5",u,-4.65,180,-1.5,.85)
    put("R6",u-3.45,-3.6,0,1.5)
    put("C5",u+3.2,-3.6,0,1.5)
    put("C2",v-2.05,-3.6,0,1.5)
    put("C7",v+1.05,-3.6,180,1.5)

    put("R10",u-8.55,-7.2)
    put("R11",u-5.35,-7.2)
    put("C3",u-5.35,-10.3,0,-1.45)
    put("U4",u-1.3,-8.8,90,-2.8)
    put("C6",u+2.2,-10.3,0,-1.45)

    routes = [
        ["ECG_P","J1.1","U2.3",0,[[4.3,y-2.54],[6.865,y+.025]]],
        ["ECG_N","J1.2","U2.2",0,[[4.85,y],[5.525,y+.675]]],
        ["INA_OUT","U2.6","C1.1"], ["HP_OUT","C1.2","U3.3"],
        ["AMP_OUT","U3.1","R7.1"], ["ADC_P","R7.2","U1.4",1.0],
    ]
    limits = dict(ECG_P=13, ECG_N=13, INA_OUT=5, HP_OUT=12,
                  AMP_OUT=12, ADC_P=11, FB=12)
    return dict(width_mm=w,height_mm=h,placement_model="linear",compact_ecg=True,
        density_limits={"max_area_mm2":1030,"min_fill_percent":16,"max_gap_mm2":200},
        hole_diameter_mm=3.2,mounting_holes_mm=[[4,4],[w-4,4],[4,h-4],[w-4,h-4]],
        placement_mm=pos,reference_xy_mm=silk,silk_mm=1.02,
        connector_drills={"J1":[1.1,3,2.54],"J2":[1.1,4,2.54]},
        signal_flow=["J1","U2","C1","U3","R7","U1","J2"],
        short_connections_mm=[
            ["J1","U2",7],["U1","J2",5.6],["U2","R1",5.5],["U2","R2",5.5],
            ["U2","R3",4],["U2","C4",5.2],["U3","C1",4.6],["C1","R4",5.2],
            ["U3","R5",3.6],["U3","R6",4.3],["U3","C5",4.1],
            ["U4","C6",4],["U4","C3",4.5],["U1","R7",5.6],["U1","C2",4.8],
            ["U1","C7",4.5],["U1","R8",4.3],["U1","R9",4]],
        pad_proximity=[["U2.7","C4.1",4],["U3.5","C5.1",2.5],["U4.5","C6.1",2.5],
                       ["U1.8","C7.1",4.4],["U3.4","R5.2",2.5],["U3.4","R6.1",3.6],
                       ["U1.4","C2.1",4],["C1.2","R4.1",4.5]],
        priority_nets=list(limits),max_route_mm=limits,top_tracks=routes,
        keepaway_mm=[[net,other,gap] for net in ("ECG_P","ECG_N")
                     for other,gap in [(["SDA","SCL"],10),(["VDD_3V3"],.5)]],
        silkscreen=[["ECG  AFE",w/2,h-3.1,1.7],["REV C",w-10.5,3.4,1.05],
                    ["G",1.5,y+2.54,1.05],["-",1.5,y,1.05],["+",1.5,y-2.54,1.05],
                    ["SCL",w-1.42,y+3.81,1.02],["SDA",w-1.42,y+1.27,1.02],
                    ["G",w-1.4,y-1.27,1.02],["3V3",w-1.42,y-3.81,1.02]])

