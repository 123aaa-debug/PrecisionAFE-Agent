"""Compile a ladder into one schematic and its corresponding physical constraints."""
from collections import Counter

from envelopes import measure
from layout import validate_layout

# Only parts with known passive value, symbol, pad orientation and footprint.
R = {1000: "C21190", 3900: "C23018", 10000: "C25804", 100000: "C25803",
     330000: "C23137", 1000000: "C22935"}
C = {2e-9: "C710939", 100e-9: "C14663", 1e-6: "C15849", 10e-6: "C15850"}
HEADER = "C492402"
AMP = "C92494"


def compile_board(w, h, chain, values):
    active = any(t in "AB" for t in chain)
    count = sum(t.isupper() for t in chain)
    spacing = (w-10)/(count+1)
    if spacing < (8 if active else 5.5):
        raise ValueError("板宽不足以布置主链和近端支路")
    mid = round(h*.53, 2)
    parts, modules, links = [], [], []
    placement, labels, lengths, pad_bounds = {}, {}, {}, []
    flow, short, values_by_ref = [], [], {}
    serial = Counter()
    step = 1080/(count+2)
    group = 0
    pins = []
    vdd = "VDD_3V3"
    gnd = "GND"
    nets = ["IN"] + [f"N{i}" for i in range(1,count)] + ["OUT"]

    def section(title):
        nonlocal group, sx, x
        l = round(40 + step*group)
        r = round(40 + step*(group+1))-5
        group += 1
        sx = round((l+r)/10)*5 - 20
        x = round(5 + spacing*(group-1), 3)
        modules.append([f"0{group}  {title}", [l,240,r,735], []])

    def add(prefix, code, mapping, sy, px, py, rotation, dy, sch_rotation=0):
        serial[prefix] += 1
        ref = prefix + str(serial[prefix])
        parts.append([ref, code, sx, sy, mapping, sch_rotation])
        modules[-1][2].append(ref)
        placement[ref] = [px, py, rotation]
        labels[ref] = [px, py+dy]
        return ref

    def passive(t, value, a, b, sy, px, py, angle=0, dy=1.6):
        code = (R if t=="R" else C)[value]
        ref = add(t, code, {"1":a, "2":b}, sy, px, py, angle, dy)
        values_by_ref[ref] = value
        return ref

    def main(ref, left, right):
        flow.append(ref)
        if left:
            links.append([nets[len(links)], pins[-1], ref+"."+left])
        if right:
            pins.append(ref+"."+right)

    sx = x = 0
    section("INPUT")
    main(add("J", HEADER, {"1":gnd, "2":"IN", "3":gnd}, 610, x, mid, 90, 5, 180), None, "2")
    j = branch = 0
    it = iter(values)
    for t in chain:
        if t.islower():
            # Place shunts on the quiet side of the signal strip, above their driving node.
            anchor = flow[-1]
            dx = 3.7 if anchor.startswith("J") else 1.5
            offset = 4.5 + 3.4*branch
            sy = 345 if anchor.startswith("U") else 490
            ref = passive(t.upper(), next(it), nets[j], gnd, sy-65*branch,
                          x+dx, mid+offset, 0, 1.6)
            short.append([anchor,ref,offset+2])
            pad_bounds.append([pins[-1],ref+".1",offset+2])
            branch += 1
            continue
        branch = 0
        a,b = nets[j:j+2]
        j += 1
        section({"R":"SERIES R","C":"COUPLING","B":"BUFFER","A":"GAIN"}[t])
        if t in "RC":
            main(passive(t, next(it), a, b, 610, x, mid, dy=-1.65), "1", "2")
            continue
        fb = f"FB{j}" if t=="A" else b
        u = add("U", AMP, {"1":b,"2":gnd,"3":a,"4":fb,"5":vdd}, 610,
                x, mid, 90, 2.9)
        main(u, "3", "1")
        # Keep the upper input/output corridor clear of feedback and supply pads.
        bypass = passive("C", 100e-9, vdd, gnd, 410, x+3.4, mid-2, 270, -2.3)
        short.append([u,bypass,5])
        pad_bounds.append([u+".5",bypass+".1",3.6])
        if t=="A":
            rf = passive("R", next(it), b, fb, 515, x, mid-3.4, 180, -1.6)
            rg = passive("R", next(it), fb, gnd, 460, x-3.4, mid-2, 270, -2.3)
            short.extend([[u,rf,4],[u,rg,5]])
            pad_bounds.extend([[u+".4",rf+".2",3.6],[u+".4",rg+".1",4]])
            lengths[fb] = 12
    section("OUTPUT")
    main(add("J", HEADER, {"1":vdd if active else gnd,"2":"OUT","3":gnd},
             610,x,mid,90,5), "2", None)
    for a,b in zip(flow,flow[1:]):
        short.append([a,b,spacing+.1])
    for net in nets:
        lengths[net] = spacing+5+sum(10 for ref,_,_,_,m,*_ in parts
                                     if ref not in flow and net in m.values())
    board = dict(placement_model="linear",width_mm=w,height_mm=h,placement_mm=placement,reference_xy_mm=labels,
        hole_diameter_mm=3.2,mounting_holes_mm=[[4,4],[w-4,4],[4,h-4],[w-4,h-4]],
        connector_drills={k:[1.1,3,2.54] for k in ("J1","J2")},
        priority_nets=list(lengths),max_route_mm=lengths,signal_flow=flow,
        short_connections_mm=short,pad_proximity=pad_bounds,top_tracks=[row[:] for row in links],
        keepaway_mm=[["IN",[vdd],1.0]] if active else [],
        silk_mm=1.05,silkscreen=[["IN",5,mid-5,1.05],["OUT",w-5,mid-5,1.05],
        ["3V3" if active else "GND",w-8.6,mid-2.54,1.05],
        ["GND",8.6,mid-2.54,1.05],
        ["AFE  /  "+chain,w/2,h-3,1.2]])
    result = dict(board=board,parts=parts,schematic_layout=dict(modules=modules,links=links),
                  floating=[],values_si=values_by_ref)
    validate_layout(dict(result,spec=dict(board_width_mm=w,board_height_mm=h)))
    geometry = measure(board,placement,{r:c for r,c,*_ in parts})
    for gate in geometry["gates"]:
        if gate["margin"] < 0:
            raise ValueError(gate["name"]+" 未达装配间隙")
    return result

