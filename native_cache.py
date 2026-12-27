"""Optional reuse of native component records from an unchanged, matching parts list.

Only writes a fresh folder. No wires, artwork, board outlines, routes, vias or
copper zones are inherited. The editor imports changes and checks both netlists.
"""
import json
from hashlib import sha256
from uuid import uuid4
from pathlib import Path


def _rows(text,doc):
    lines=text.splitlines()
    i=next(i for i,line in enumerate(lines) if line.startswith('{"type":"DOCHEAD"') and f'"docType":"{doc}"' in line)
    result=[]
    for line in lines[i:]:
        head,body=line.removesuffix("|").split("||",1)
        if not body and json.loads(head)["type"] in ("LINE","VIA","POURED"):
            continue
        a,b=json.loads(head),json.loads(body)
        if a["type"]=="DOCHEAD" and result:
            raise ValueError("只支持单板单页组件缓存")
        result.append((a,b))
    return lines[:i],result


def _encode(lines,records):
    def dump(a):
        return json.dumps(a,ensure_ascii=False,separators=(",",":"))
    return "\n".join(lines+[dump(a)+"||"+dump(b)+"|" for a,b in records]).removesuffix("|")


def _sheet(text, parts):
    lines,rows=_rows(text,"SCH_PAGE")
    instances={a["id"]:b for a,b in rows if a["type"]=="COMPONENT"}
    ids={b["value"]:b["parentId"] for a,b in rows if a["type"]=="ATTR" and b["key"]=="Designator"}
    if set(ids)!={r for r,*_ in parts}:
        raise ValueError("缓存位号与本次 BOM 不符")
    for r,_,x,y,_,*angle in parts:
        comp=instances[ids[r]]
        if comp["rotation"]%360 != (angle or [0])[0]%360 or comp["isMirror"]:
            raise ValueError("组件朝向变化，请使用系统库重新生成")
        for a,b in rows:
            if a["type"]=="ATTR" and b["parentId"]==ids[r] and b["x"] is not None and b["y"] is not None:
                b["x"]+=x-comp["x"]
                b["y"]+=y-comp["y"]
        comp.update(x=x,y=y)
    keep=[(a,b) for a,b in rows if a["type"] in ("DOCHEAD","META","COMPONENT") or
          (a["type"]=="ATTR" and b["parentId"] in instances)]
    return _encode(lines,keep),ids


def _board(text):
    lines,rows=_rows(text,"PCB")
    keep={"DOCHEAD","META","PRIMITIVE","LAYER","LAYER_PHYS","CANVAS","ACTIVE_LAYER","RULE_TEMPLATE",
          "D3_ATTRIBUTE","PREFERENCE","PANELIZE","RULE","SILK_OPTS","NET","COMPONENT","PAD_NET"}
    components={a["id"] for a,b in rows if a["type"]=="COMPONENT"}
    return _encode(lines,[(a,b) for a,b in rows if a["type"] in keep or
                         (a["type"]=="ATTR" and b["parentId"] in components)])


def prepare(source,plan,output,project,*,pool=None):
    source=Path(source).resolve(strict=True)
    prev=json.loads((source/"design.json").read_text("utf-8-sig"))
    signature=lambda p:{r:[code,nets,*rot] for r,code,x,y,nets,*rot in p["parts"]}
    if pool:
        from component_pool import inventory, sheet, blank_board
        stock = inventory(pool)
    elif prev["input"]!=plan["input"] or signature(prev)!=signature(plan):
        raise ValueError("缓存料号、方向或引脚映射不匹配，请使用同一 BOM 或系统库")
    base=source/"eda"
    index,=base.glob("*.eprj3")
    meta=json.loads(index.read_text("utf8"))
    meta["name"]=project
    mapping={uuid:uuid4().hex[:16] for group in ("boards","schematics","sheets","pcbs","panels")
             for uuid in meta["profile"][group]}
    dst=output/"eda"
    dst.mkdir()
    record={"source":index.stem,"sha256":{},"regenerated":["schematic wiring","module labels","board geometry","routing","pours"]}
    entry=dst/(project+".eprj3")
    files=[index]
    for pattern in ("sch/*/*.esch2","sch/*/*.ecfg","pcb/*.epcb2","panel/*.epan2"):
        f,=base.glob(pattern)
        files.append(f)
    for path in files:
        raw=path.read_bytes()
        record["sha256"][path.name]=sha256(raw).hexdigest()
        text=raw.decode("utf-8-sig")
        target=dst/path.relative_to(base)
        if path==index:
            target=entry
            text=json.dumps(meta,ensure_ascii=False,indent=2)
        elif path.suffix==".esch2":
            if pool:
                record["instances"] = {}
                text,ids=sheet(text,plan["parts"],stock,record["instances"])
            else:
                text,ids=_sheet(text,plan["parts"])
        elif path.suffix==".epcb2":
            text=blank_board(text) if pool else _board(text)
        for old,new in mapping.items():
            text=text.replace(old,new)
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_text(text,encoding="utf8",newline="\n")
    (output/"component-cache.json").write_text(json.dumps(record,indent=2),encoding="utf8")
    return entry,ids
