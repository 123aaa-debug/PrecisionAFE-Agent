"""Assembly envelope checks in millimetres, shared by the instrument heads."""
from itertools import combinations
from math import hypot, pi, isfinite

# Extents about native 0 degree anchor, rounded outwards. LCEDA layer 48
# union all lands, supplemented by package body for PH-4, SOIC and resistors.
GROUPS = [
    ("C131339", "CONN-TH_B3B-PH-K-S", (-4.13,-1.83,4.13,2.93)),
    ("C131334", "CONN-TH_B4B-PH-K-S", (-5.13,-1.83,5.13,2.93)),
    ("C144395", "CONN-TH_B4B-XH-A-LF-SN", (-6.2,-2.35,6.2,3.4)),
    ("C124378", "HDR-TH_4P-P2.54-V-M", (5.10,1.30)),
    ("C2057648", "VSSOP-8_", (1.55,2.95)),
    ("C492402", "HDR-TH_3P-P2.54-V-M", (3.85,1.30)),
    ("C124379", "HDR-TH_5P-P2.54-V-M", (-6.36,-1.28,6.36,1.28)),
    ("C92494 C404027", "SOT-23-5_", (1.86,1.46)),
    ("C4184 C23162 C23186 C31850 C23352 C23018 C114606 C25803 C23137 C22935 C25804 C21190", "R0603", (1.16,.44)),
    ("C865474 C865488 C865521", "R0805", (1.57,.69)),
    ("C710939 C15850 C2174513", "C0805", (1.71,.68)),
    ("C14663 C15849", "C0603", (1.11,.46)),
    ("C37593", "MSOP-10_", (1.51,2.93)), ("C32908", "TSSOP-20_", (3.26,3.75)),
    ("C2671345", "SOIC-8_", (2.46,3.51)), ("C47460", "SMA_", (3.21,1.31)),
    ("C779509", "SSOP-20_", (3.61,4.54)),
]
CATALOG = {code:(foot,rect) for codes,foot,rect in GROUPS for code in codes.split()}


def envelope(code, x, y, rotation):
    if code not in CATALOG or rotation % 90 or not all(map(isfinite, (x,y))):
        raise ValueError(f"封装或朝向未验证 {code}")
    rect = CATALOG[code][1]
    if len(rect)==2:
        a,b = rect
        rect = -a,-b,a,b
    l,d,r,u = rect
    for _ in range(int(rotation % 360 // 90)):
        l,d,r,u = -u,l,-d,r
    return (l+x, d+y, r+x, u+y)


def gap(a,b):
    l,d,r,u = a
    x,y,s,t = b
    return hypot(max(0,l-s,x-r),max(0,d-t,y-u))


def measure(board, positions, codes, references=None):
    if positions.keys()!=codes.keys():
        raise ValueError("封装与坐标清单不一致")
    boxes = {ref:envelope(codes[ref],*p) for ref,p in positions.items()}
    w,h = board["width_mm"],board["height_mm"]
    holes = board["mounting_holes_mm"]
    radius = board["hole_diameter_mm"]/2+2
    if (len(holes)!=4 or any(min(x,y,w-x,h-y)<radius for x,y in holes)
            or any(hypot(x-a,y-b)<2*radius for (x,y),(a,b) in combinations(holes,2))):
        raise ValueError("安装禁放圈越界或重叠")
    checks = [
        ("封装间隙",.25,min((gap(boxes[a],boxes[b]),a+"/"+b) for a,b in combinations(boxes,2))),
        ("安装孔中心至封装",radius,min((gap(rect,(x,y,x,y)),ref) for x,y in holes for ref,rect in boxes.items())),
        ("封装至板边",.5,min((min(l,d,w-r,h-u),ref) for ref,(l,d,r,u) in boxes.items())),
    ]
    gates = [dict(domain="布局",name=name+" "+pair+" ≥",value=v,limit=limit,margin=v-limit,
                  unit="mm",source="封装本体及焊盘外接矩形 / 安装图") for name,limit,(v,pair) in checks]
    area = sum((r-l)*(u-d) for l,d,r,u in boxes.values())
    usable = w*h-len(holes)*pi*radius**2
    fill = 100*area/usable
    if "density_limits" in board:
        limits = board["density_limits"]
        if "reference_xy_mm" in board:
            refs = board["reference_xy_mm"] if references is None else references
            if refs.keys() != positions.keys():
                raise ValueError("位号丝印读回不完整")
            height = board["silk_mm"]
            labels = {}
            for ref,(x,y) in refs.items():
                half_width = .35 * len(ref) * height
                labels[ref] = (x-half_width,y-height/2,x+half_width,y+height/2)
            spacing, pair = min((gap(labels[a],labels[b]),a+"/"+b) for a,b in combinations(labels,2))
            gates.append(dict(name="位号预估间隙 "+pair+" ≥",domain="布局",value=spacing,limit=.25,
                              margin=spacing-.25,unit="mm",source="按每字符宽度为字高的 0.7 倍估算"))
        for name,value,limit,sign,unit in [
            ("板框面积 ≤",w*h,limits["max_area_mm2"],-1,"mm²"),
            ("可用面积封装占比 ≥",fill,limits["min_fill_percent"],1,"%")]:
            if not isfinite(limit) or limit <= 0:
                raise ValueError("紧凑度限制无效")
            gates.append(dict(name=name,domain="布局",value=value,limit=limit,
                              margin=sign*(value-limit),unit=unit,source="板框与封装外接矩形，扣除安装禁放圈"))
    return dict(boxes_mm=boxes,occupied_mm2=area,fill_percent=fill,
                usable_mm2=usable,gates=gates)
