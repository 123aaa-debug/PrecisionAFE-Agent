"""Reopen an EasyEDA .eprj3, export the selected sheet, and optionally verify the RC probe."""
import argparse, json, subprocess
from pathlib import Path

SCRIPT=Path(__file__).with_name("eda-export.js")
def call(*args):
    proc=subprocess.run(["lceda-pro",*map(str,args)],capture_output=True,encoding="utf-8",timeout=100)
    try: result=json.loads(proc.stdout.strip())
    except ValueError as e: raise RuntimeError("CLI produced no JSON: "+proc.stderr.strip()) from e
    if proc.returncode or not result.get("ok"):
        raise RuntimeError(str(result.get("error",result)))
    return result["value"]

def export(project,page):
    project=Path(project).resolve(strict=True)
    if project.suffix.lower()!=".eprj3": raise ValueError("Use the project .eprj3 file")
    manifest=json.loads(project.read_text(encoding="utf-8-sig"))
    if page not in manifest.get("profile",{}).get("sheets",{}):
        raise ValueError("Page UUID missing from saved project manifest")
    s=call("open","--path",project,"--headless","true")["sessionId"]
    try:
        return call("invoke","--session",s,"--code-file",SCRIPT,
                    "--args",json.dumps({"page":page}),"--timeout","85000")
    finally:
        call("session","close","--session",s,"--destroy")

def parse_protel(text):
    if not text.startswith("PROTEL NETLIST 2.0"):
        raise ValueError("Not native Protel2")
    mode=None
    block=[]
    parts={}
    nets={}
    for line in text.splitlines()[1:]:
        if mode is None and line in ("[","("):
            mode=line
            block=[]
        elif mode=="[" and line=="]":
            if "DESIGNATOR" not in block: raise ValueError("Missing designator")
            ref=block[block.index("DESIGNATOR")+1]
            if ref in parts: raise ValueError("Duplicate designator")
            keys=("Value","PARTTYPE","FOOTPRINT","Supplier Part")
            parts[ref]={k:block[block.index(k)+1] if k in block else None for k in keys}
            mode=None
        elif mode=="(" and line==")":
            if len(block)<2: raise ValueError("Empty net group")
            name=block[0].strip()
            if name in nets: raise ValueError("Duplicate net group")
            pins=[tuple(q.split()[0].rsplit("-",1)) for q in block[1:] if q.strip()]
            if not all(len(t)==2 for t in pins) or len(set(pins))!=len(pins):
                raise ValueError("Invalid pin group")
            nets[name]=set(pins)
            mode=None
        elif mode is not None:
            block.append(line)
    if mode is not None or not parts or not nets: raise ValueError("Incomplete native netlist")
    allpins=[pin for group in nets.values() for pin in group]
    if len(set(allpins))!=len(allpins) or any(ref not in parts for ref,pin in allpins):
        raise ValueError("Pin assigned twice or references unknown part")
    return parts,nets

def verify_probe(text):
    parts,nets=parse_protel(text)
    want={frozenset({("C1","2"),("R1","2")}),frozenset({("R1","1")}),frozenset({("C1","1")})}
    if set(map(frozenset,nets.values()))!=want: raise ValueError("Native pin topology mismatch")
    actual={k:(v["Value"],v["FOOTPRINT"],v["Supplier Part"]) for k,v in parts.items()}
    if actual!={"R1":("10kΩ","R0603","C25804"),"C1":("100nF","C0603","C14663")}:
        raise ValueError("Native part/footprint/value mismatch: "+str(actual))
    return {k:sorted(".".join(pin) for pin in v) for k,v in nets.items()}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("project")
    p.add_argument("page")
    p.add_argument("output",type=Path)
    p.add_argument("--verify-probe",action="store_true")
    a=p.parse_args()
    data=export(a.project,a.page)
    if a.verify_probe: print(json.dumps(verify_probe(data)))
    with a.output.open("x",encoding="utf-8",newline="") as f: f.write(data)

