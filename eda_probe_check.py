"""Conservative persisted-wire check for the two-part EasyEDA integration fixture."""
import json
import sys
from collections import defaultdict
from pathlib import Path

def check(text):
    atoms=[]
    for line in text.splitlines():
        if "||" not in line:
            continue
        header,body=line.split("||",1)
        h=json.loads(header)
        if h.get("type") not in {"COMPONENT","ATTR","LINE"} or not body.rstrip("|").strip():
            continue
        atoms.append((h,json.loads(body.rstrip("|"))))
    parts={v["parentId"]:v["value"] for h,v in atoms
           if h.get("type")=="ATTR" and v.get("key")=="Designator"}
    actual=sorted((parts[h["id"]],v["partId"],v["x"],v["y"],v["rotation"])
                  for h,v in atoms if h.get("type")=="COMPONENT" and parts.get(h["id"]) in {"R1","C1"})
    expected=[("C1","CC0603KRX7R9BB104.1",500,400,90),("R1","0603WAF1002T5E.1",300,400,0)]
    if actual!=expected:
        raise ValueError("Fixture devices or pin geometry changed")
    anchors={(280,400):"R1.1",(320,400):"R1.2",(500,380):"C1.1",(500,420):"C1.2"}
    labels=defaultdict(list)
    for h,v in atoms:
        if h.get("type")=="ATTR" and v.get("key")=="NET":
            labels[v["parentId"]].append(v["value"])
    wires=defaultdict(list)
    for h,v in atoms:
        if h.get("type")=="LINE" and v.get("lineGroup"):
            wires[v["lineGroup"]].append(((v["startX"],v["startY"]),(v["endX"],v["endY"])))
    points_by_net={}
    for group,labels_for in labels.items():
        if len(labels_for)!=1 or labels_for[0] in points_by_net:
            raise ValueError("Ambiguous fixture labels")
        g=defaultdict(set)
        for a,b in wires[group]:
            if a==b or (a[0]!=b[0] and a[1]!=b[1]):
                raise ValueError("Invalid segment")
            g[a].add(b);g[b].add(a)
        if not g: raise ValueError("Empty named wire")
        pts=set()
        stack=[next(iter(g))]
        while stack:
            pos=stack.pop()
            if pos not in pts:
                pts.add(pos);stack.extend(g[pos]-pts)
        if pts!=set(g): raise ValueError("Disconnected named wire")
        if any(pts & other for other in points_by_net.values()):
            raise ValueError("Named wire endpoints overlap")
        points_by_net[labels_for[0]]=pts
    got={k:sorted(anchors[p] for p in coords if p in anchors) for k,coords in points_by_net.items()}
    expected_nets={"VIN_TEST":["R1.1"],"LP_OUT":["C1.2","R1.2"],"BIAS_REF":["C1.1"]}
    if got!=expected_nets:
        raise ValueError(f"Unexpected pin map: {got}")
    return got

if __name__=="__main__":
    raw=Path(sys.argv[1]).read_text(encoding="utf-8-sig")
    print(json.dumps(check(raw),indent=2))
    if not "--self-test" in sys.argv[2:]: sys.exit()
    broken=raw.replace('"endX":500,"endY":420','"endX":500,"endY":425',1)
    if broken==raw: raise AssertionError("negative test edit missing")
    try: check(broken)
    except ValueError: print("Wrong endpoint rejected")
    else: raise AssertionError("wrong endpoint passed")

