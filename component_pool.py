"""Offline part inventory from trusted, verified single-page LCEDA outputs.

Only library documents and symbol instances are reused. The editor creates all
wiring, net assignments and PCB instances by importing the new schematic.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from native_cache import _rows, _encode


def _library(lines):
    docs = {}
    for line in lines:
        if line.startswith('{"type":"DOCHEAD"'):
            header = json.loads(line.split("||",1)[1].removesuffix("|"))
            if header["docType"] not in ("SYMBOL","DEVICE","FOOTPRINT","BLOB"):
                raise ValueError("组件池源含非库文档")
            block = docs[header["uuid"]] = []
        block.append(line)
    return docs


def inventory(sources):
    """Index reusable instances by exact LCSC number, rotation and reference family."""
    stock = {}
    for source in sources:
        root = Path(source).resolve(strict=True)
        def read(name):
            return json.loads((root/(name+".json")).read_text("utf-8-sig"))
        check = read("eda-check")
        if not (check["netlistVerified"] and check["actual"]==check["expected"]
                and not check["unexpectedChecks"] and read("reopen-check")["passed"]
                and read("manufacturing-check")["passed"]):
            raise ValueError("组件来源未通过工程与导出复核")
        file, = (root/"eda"/"sch").glob("*/*.esch2")
        digest = sha256(file.read_bytes()).hexdigest()
        if (root/"sha256.json").exists() and read("sha256")[file.relative_to(root).as_posix()]!=digest:
            raise ValueError("源原理图摘要与交付记录不符")
        lines,rows = _rows(file.read_text("utf-8-sig"),"SCH_PAGE")
        docs = _library(lines)
        items = {a["id"]:(a,b,[]) for a,b in rows if a["type"]=="COMPONENT"}
        for a,b in rows:
            if a["type"]=="ATTR" and b["parentId"] in items:
                items[b["parentId"]][2].append((a,b))
        verified = {v["props"]["Designator"]:v["props"]["Supplier Part"]
                    for v in check["netlist"]["components"].values()}
        for head,body,attrs in items.values():
            props = {b["key"]:b["value"] for _,b in attrs}
            ref = props.get("Designator")
            if ref not in verified or body["isMirror"]:
                continue
            dev = props["Device"]
            meta, = [json.loads(line.split("||",1)[1].removesuffix("|")) for line in docs[dev]
                     if line.startswith('{"type":"META"')]
            device = meta["attributes"]
            if device["Supplier Part"]!=verified[ref] or props["Symbol"]!=device["Symbol"]:
                raise ValueError("原生库与已读回器件不符 "+ref)
            selected = {key:docs[key] for key in (dev,device["Symbol"],device["Footprint"])}
            key = (verified[ref],ref.rstrip("0123456789"),body["rotation"]%360)
            stock.setdefault(key,((head,body,attrs),selected,dict(project=check["project"],
                              schematic_sha256=digest,reference=ref,code=verified[ref])))
    return stock


def sheet(text, parts, stock, provenance):
    lines,rows = _rows(text,"SCH_PAGE")
    docs = _library(lines)
    old = {b["parentId"] for a,b in rows if a["type"]=="ATTR" and b["key"]=="Designator"}
    frames = {a["id"] for a,b in rows if a["type"]=="COMPONENT"} - old
    if len(frames)!=1:
        raise ValueError("需要一个原生图框")
    keep = [(a,b) for a,b in rows if a["type"] in ("DOCHEAD","META")
            or (a["type"]=="COMPONENT" and a["id"] in frames)
            or (a["type"]=="ATTR" and b["parentId"] in frames)]
    ids = {}
    for i,(ref,code,x,y,_,*rotation) in enumerate(parts,1):
        key = code,ref.rstrip("0123456789"),(rotation or [0])[0]%360
        if key not in stock:
            raise ValueError(f"组件池缺少 {ref} / {code} / {key[-1]}°")
        instance,extra,proof = stock[key]
        for uid,block in extra.items():
            if uid in docs and docs[uid]!=block:
                raise ValueError("库文档标识冲突 "+uid)
            docs[uid] = block
        a,b,attrs = deepcopy(instance)
        ids[ref] = a["id"] = uuid4().hex[:16]
        dx,dy = x-b["x"],y-b["y"]
        b.update(x=x,y=y,zIndex=i)
        keep.append((a,b))
        for h,attr in attrs:
            h["id"] = uuid4().hex[:16]
            attr["parentId"] = ids[ref]
            if attr["key"]=="Designator":
                attr["value"] = ref
            elif attr["key"]=="Unique ID":
                attr["value"] = "gge"+str(i)
            if attr["x"] is not None and attr["y"] is not None:
                attr["x"] += dx
                attr["y"] += dy
            keep.append((h,attr))
        provenance[ref] = proof
    return _encode([line for doc in docs.values() for line in doc],keep),ids


def blank_board(text):
    lines,rows = _rows(text,"PCB")
    settings = {"DOCHEAD","META","PRIMITIVE","LAYER","LAYER_PHYS","CANVAS","ACTIVE_LAYER",
                "RULE_TEMPLATE","D3_ATTRIBUTE","PREFERENCE","PANELIZE","RULE","SILK_OPTS"}
    return _encode(lines,[(a,b) for a,b in rows if a["type"] in settings])

