"""Layout checks shared by all board-generating topologies."""

from collections import Counter
from math import dist


def validate_layout(plan):
    if "board" not in plan:
        return
    if "schematic_layout" not in plan:
        raise ValueError("整板方案必须提供原理图模块和主信号连接")
    sch, board = plan["schematic_layout"], plan["board"]
    parts = {ref: (x, y, pins) for ref, _, x, y, pins, *_ in plan["parts"]}
    ownership = Counter(ref for _, _, refs in sch["modules"] for ref in refs)
    if not sch["modules"] or ownership != Counter({ref: 1 for ref in parts}):
        raise ValueError("所有器件须归入且只归入一个原理图模块")
    used_rects = []
    max_x,max_y=sch.get("sheet_bounds",(1170,825))
    for name, (left, bottom, right, top), refs in sch["modules"]:
        if not (0 < left < right < max_x and 0 < bottom < top < max_y):
            raise ValueError(f"原理图模块越界：{name}")
        if any(left < r and right > l and bottom < t and top > b for l, b, r, t in used_rects):
            raise ValueError(f"原理图模块重叠：{name}")
        used_rects.append((left, bottom, right, top))
        for ref in refs:
            x, y, _ = parts[ref]
            if not (left + 15 <= x <= right - 15 and bottom + 15 <= y <= top - 20):
                raise ValueError(f"器件未在自身原理图模块的可用区域中：{ref}")
    if not sch["links"]:
        raise ValueError("主信号链必须定义实际导线")
    link_pins = set()
    for net, a, b, *_ in sch["links"]:
        for terminal in (a,b):
            ref, pin = terminal.split(".")
            if terminal in link_pins or parts[ref][2].get(pin) != net:
                raise ValueError(f"原理图信号链连接有误：{terminal} / {net}")
            link_pins.add(terminal)

    if 'interface_contract' in plan:
        from sensor_contract import validate
        validate(plan)
    placement = board["placement_mm"]
    if placement.keys() != parts.keys() | set(board.get("controller_refs",[])):
        raise ValueError("PCB 摆放表与原理图位号不一致")
    holes = board["mounting_holes_mm"]
    ox, oy = board.get("origin_mm", (0, 0))
    keepout = board["hole_diameter_mm"] / 2 + 2.0
    if plan.get("input") == "emg5":
        if board.get("passive_package") != "0805" or max(board["width_mm"],board["height_mm"]) > 100:
            raise ValueError("肌电板要求 0805 且外包尺寸不得超过 100 mm")
        if len(holes) != 4 or any(not (ox+3 < x < ox+board["width_mm"]-3 and
                                      oy+3 < y < -3) for x,y in holes):
            raise ValueError("安装孔未落在 矩形板的可用区域")
        if any(dist(a,b)<2*keepout for i,a in enumerate(holes) for b in holes[i+1:]):
            raise ValueError("安装孔禁放区域重叠")
        if len(placement)!=90 or len(board["outline_mil"])!=11:
            raise ValueError("整板位号或矩形板框不完整")
        for a,b,d in board["controller_bounds_mm"]:
            if dist(placement[a][:2], placement[b][:2]) > d:
                raise ValueError("主控器件间距超限 "+a+" "+b)
        for i in range(1,6):
            x,y,angle = placement[f"J{i}"]
            if angle != 180 or abs(y-oy-205*.0254) > .01 or min(x-ox,ox+board["width_mm"]-x)<5.3:
                raise ValueError("耳机座方向或伸出量错误")
            if i>1 and abs(placement[f"J{i-1}"][0]-x-board["jack_pitch_mm"])>.01:
                raise ValueError("耳机座中心距错误")
        if len(board["channel_flows"]) != 10 or len(sch["links"]) != 20:
            raise ValueError("五路差分主链不完整")
    for ref, (x, y, _) in placement.items():
        if not (2 <= x-ox <= board["width_mm"] - 2 and 2 <= y-oy <= board["height_mm"] - 2):
            raise ValueError(f"PCB 摆放离板边过近：{ref}")
        if any(dist((x, y), hole) < keepout for hole in holes):
            raise ValueError(f"PCB 器件占用安装孔禁放区域：{ref}")
    from packing import require_policy, evaluate, enforce
    auto=require_policy(plan.get('spec',{}),board)
    if auto and plan.get('input') not in ('coin_ntc','eeg8','air8'):
        from envelopes import measure
        geometry = measure(board,placement,{r:c for r,c,*_ in plan["parts"]})
        for gate in geometry["gates"]:
            if gate["margin"] < 0:
                raise ValueError(f'{gate["name"]} {gate["limit"]}，当前 {gate["value"]:.3f}')
    axis = board.get("flow_axis", 0)
    flows = board.get("channel_flows", [board["signal_flow"]])
    if not flows or flows[0] != board["signal_flow"]:
        raise ValueError("主信号链缺失")
    if "path_segments" in board:
        from compact import validate_floorplan
        validate_floorplan(board)
        flows = []
    if auto:
        enforce(board,evaluate(plan))
    for flow in flows:
        if len(flow) < 2 or any(placement[a][axis] >= placement[b][axis] for a, b in zip(flow, flow[1:])):
            raise ValueError("PCB 主信号链必须沿采集方向连续向前")
        span = [placement[ref][1-axis] for ref in flow]
        if max(span) - min(span) > (12 if plan.get("input") == "eeg8" else (17 if axis else 8)):
            raise ValueError("PCB 主信号链偏离同一布置带")
    for a, b, threshold in board["short_connections_mm"]:
        if dist(placement[a][:2], placement[b][:2]) > threshold:
            raise ValueError(f"PCB 相邻器件摆放约束未满足：{a} → {b}")
    for net, a, b, start, points, exit_points in board.get("bridges", []):
        for terminal in (a,b):
            ref,pin = terminal.split(".")
            if parts[ref][2].get(pin)!=net:
                raise ValueError("跨层路径与网表不一致 "+terminal)
        if (not points or not 1<start<board["width_mm"]-1 or
                any(not (1<x<board["width_mm"]-1 and 1<y<board["height_mm"]-1)
                    for x,y in points+exit_points)):
            raise ValueError("跨层路径越界 "+net)
    priority = set(board["priority_nets"])
    if not priority or board["max_route_mm"].keys() != priority or any(
            limit <= 0 for limit in board["max_route_mm"].values()):
        raise ValueError("优先信号网络必须有线路长度上限")
    if "reference_xy_mm" in board and board["reference_xy_mm"].keys() != placement.keys():
        raise ValueError("统一位号丝印必须覆盖所有器件")
    for net, a, b, *_ in board.get("top_tracks", []):
        for terminal in (a, b):
            ref, pin = terminal.split(".")
            if net not in priority or parts[ref][2].get(pin) != net:
                raise ValueError(f"关键顶层布线与网表不一致：{terminal} / {net}")
