"""Shared acceptance rules for segmented signal paths and physical groups."""
from math import dist
from envelopes import measure


def validate_floorplan(board):
    pos = board["placement_mm"]
    geometry = measure(board,pos,board["package_codes"])
    for g in geometry["gates"]:
        if g["margin"]<0:
            raise ValueError(f"{g['name']} {g['limit']} mm，当前 {g['value']:.3f} mm")
    segments = board["path_segments"]
    path = []
    for refs, axis, direction, cross in segments:
        if len(refs)<2 or (path and path[-1]!=refs[0]):
            raise ValueError("PCB 分段主链不连续")
        path.extend(refs[bool(path):])
        if any((pos[b][axis]-pos[a][axis])*direction<=0 for a,b in zip(refs,refs[1:])):
            raise ValueError("PCB 分段主链方向错误")
        other = [pos[r][1-axis] for r in refs]
        if max(other)-min(other)>cross:
            raise ValueError("PCB 分段主链横向跨度过大")
    if path!=board["signal_flow"] or len({axis for _,axis,_,_ in segments})<2:
        raise ValueError("PCB 主链须按二维路径分段")
    if sorted(sum(board["zones"].values(),[]))!=sorted(pos):
        raise ValueError("布局分区遗漏或重复")
    for bank in board["aligned_banks"]:
        if (all(len({pos[r][axis] for r in bank})>1 for axis in (0,1))
                or len({pos[r][2]%180 for r in bank})!=1):
            raise ValueError(f"阻容阵列未对齐 {bank}")
    for ref in board["connector_drills"]:
        x,y,_ = pos[ref]
        if min(x,y,board["width_mm"]-x,board["height_mm"]-y)>7:
            raise ValueError(f"接口未靠板边 {ref}")


def audit_layout(plan, pcb):
    """Accept only read-back geometry. A pad gap is not routed copper length."""
    b = plan["board"]
    pos = {p["reference"]:[p["xMm"],p["yMm"],p["angle"]] for p in pcb["placementReadback"]}
    linear = b.get("placement_model")=="linear"
    if not linear:
        validate_floorplan(b)
    else:
        from layout import validate_layout
        validate_layout({**plan, "board":{**b, "placement_mm":pos}})
    if pos.keys()!=b["placement_mm"].keys():
        raise ValueError("布局读回不完整")
    references = None
    if "density_limits" in b and "reference_xy_mm" in b:
        references = {p["reference"]:[p["xMm"],p["yMm"]] for p in pcb.get("silkReadback",[])}
    geometry = measure(b,pos,{r:c for r,c,*_ in plan["parts"]},references)
    gates = geometry.pop("gates")
    def check(name, value, limit, unit="mm", source="PCB 焊盘坐标"):
        gates.append(dict(domain="布局",name=name+" ≤",value=value,limit=limit,
                          margin=limit-value,unit=unit,source=source))

    for first,last,bound in b["pad_proximity"]:
        a,c = [pcb["padLocation"][pin] for pin in (first,last)]
        if not a["net"] or a["net"]!=c["net"]:
            raise ValueError("近端焊盘网络错误 "+first+" / "+last)
        check(first+" → "+last, .0254*dist([a["x"],a["y"]],[c["x"],c["y"]]), bound)
    for bank in b.get("aligned_banks",[]):
        delta=min(max(pos[r][i] for r in bank)-min(pos[r][i] for r in bank) for i in (0,1))
        check("/".join(bank)+" 轴线偏差",delta,.02,source="元件中心读回")
    for net,limit in b["max_route_mm"].items():
        check(net+" 总铜长",.0254*pcb["analogLengths"][net],limit,source="PCB 网络读回")
    w,h = b["width_mm"], b["height_mm"]
    usable = geometry["usable_mm2"]
    if linear:
        for ref in b["connector_drills"]:
            x,y,_ = pos[ref]
            check(ref+" 接口到板边",min(x,y,w-x,h-y),7,source="元件中心读回")
        return dict(passed=all(g["margin"]>=0 for g in gates), gates=gates, area_mm2=w*h, **geometry,
                    notes=["封装、接插件位置、近端焊盘距离与优先网铜长按编辑器读回核对。"])
    m1 = (80 if plan["input"]=="pt100" else 82)*46
    check("相对首版面积",w*h/m1*100,80,"%", "M1 同功能板框，规划至少压缩 20%")
    notes = [f"四个功能区，{len(pos)} 件。扣除四处安装孔半径加 2 mm 禁放圈，可用面积 {usable:.1f} mm²，"
             f"每 1000 mm² 约 {len(pos)*1000/usable:.1f} 件。较 M1 减少 {(1-w*h/m1)*100:.1f}% 板面积。"
             f"封装本体和焊盘外接矩形占可用面积 {geometry['fill_percent']:.1f}%，不表示铜覆盖率。"
             "焊盘中心距离用于去耦、基准及反馈布局筛查，实际回流与寄生参数仍待实测。"]
    return dict(passed=all(g["margin"]>=0 for g in gates),gates=gates,notes=notes,
                **geometry,area_mm2=w*h,parts_per_1000mm2=len(pos)*1000/usable,zones=b["zones"])
