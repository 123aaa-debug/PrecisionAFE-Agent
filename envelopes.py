"""Assembly envelope checks in millimetres, shared by the instrument heads."""
from itertools import combinations
from math import hypot, pi, isfinite

# Extents about native 0 degree anchor, rounded outwards. LCEDA layer 48
# union all lands, supplemented by package body for PH-4, SOIC and resistors.
GROUPS = [
    ("C131339", "CONN-TH_B3B-PH-K-S", (-4.13,-1.83,4.13,2.93)),
    ("C131334", "CONN-TH_B4B-PH-K-S", (-5.13,-1.83,5.13,2.93)),
    ("C144395", "CONN-TH_B4B-XH-A-LF-SN", (-6.2,-2.35,6.2,3.4)),
    ("C124379", "HDR-TH_5P-P2.54-V-M", (-6.36,-1.28,6.36,1.28)),
    ("C92494 C404027", "SOT-23-5_", (1.86,1.46)),
    ("C114606 C25803 C23137 C22935 C25804 C21190", "R0603", (1.16,.44)),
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


def measure(board, positions, codes):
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
    return dict(boxes_mm=boxes,occupied_mm2=area,fill_percent=100*area/usable,
                usable_mm2=usable,gates=gates)
