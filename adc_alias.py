"""Compare separate wanted and alias-tone ADC captures. No hardware claims."""
import argparse
import csv
import json
import math
from pathlib import Path

def load(path):
    y=[]
    with Path(path).open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=["sample_index","voltage_v"]:
            raise ValueError("CSV header must be sample_index,voltage_v")
        for i,r in enumerate(reader):
            value=float(r["voltage_v"])
            if int(r["sample_index"])!=i or not math.isfinite(value):
                raise ValueError("Capture must contain consecutive indices and finite volts")
            y.append(value)
    return y

def tone(samples,f,fs):
    n=len(samples)
    cycles=n*f/fs
    if n<16 or not 0<f<fs/2 or cycles<3 or abs(cycles-round(cycles))>1e-6:
        raise ValueError("Record at least three whole cycles, away from DC and Nyquist")
    dc=math.fsum(samples)/n
    w=math.tau*f/fs
    c=math.fsum((y-dc)*math.cos(w*i) for i,y in enumerate(samples))
    s=math.fsum((y-dc)*math.sin(w*i) for i,y in enumerate(samples))
    return 2*math.hypot(c,s)/n

def compare(wanted_file,nuisance_file,fs,wanted_hz,nuisance_hz,wanted_in_peak_v,nuisance_in_peak_v,min_rejection_db):
    knobs=(fs,wanted_hz,nuisance_hz,wanted_in_peak_v,nuisance_in_peak_v,min_rejection_db)
    if not all(math.isfinite(x) and x>0 for x in knobs) or min_rejection_db>120:
        raise ValueError("Use positive finite settings; rejection limit must be at most 120 dB")
    if not wanted_hz<fs/2<nuisance_hz:
        raise ValueError("Wanted tone must be below and interference above Nyquist")
    folded=abs(nuisance_hz-round(nuisance_hz/fs)*fs)
    if not math.isclose(folded,wanted_hz,rel_tol=0,abs_tol=1e-8*fs):
        raise ValueError("Choose a nuisance tone that folds onto the wanted tone")
    if Path(wanted_file).samefile(nuisance_file):
        raise ValueError("Wanted and nuisance stimuli require separate captures")
    w=tone(load(wanted_file),wanted_hz,fs)/wanted_in_peak_v
    a=tone(load(nuisance_file),folded,fs)/nuisance_in_peak_v
    if not math.isfinite(w) or not math.isfinite(a) or w<=0:
        raise ValueError("Invalid normalized levels; confirm input stimulus and captured voltages")
    ratio=a/w
    if a==0 or ratio<1e-14:
        status="unresolved"
    else:
        status="pass" if ratio<=10**(-min_rejection_db/20) else "fail"
    return dict(status=status,fs_hz=fs,wanted_hz=wanted_hz,nuisance_hz=nuisance_hz,
                folded_hz=folded,wanted_gain_v_v=w,alias_gain_v_v=a,
                rejection_db=(-20*math.log10(ratio) if ratio>=1e-14 else None),
                minimum_rejection_db=min_rejection_db,
                scope="Only the specified alias pair; depends on measured loaded stimuli and verified sampling rate")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("wanted_csv")
    p.add_argument("nuisance_csv")
    for k in ("fs","wanted-hz","nuisance-hz","wanted-in-peak-v","nuisance-in-peak-v","min-rejection-db"):
        p.add_argument("--"+k,type=float,required=True)
    v=p.parse_args()
    try: report=compare(v.wanted_csv,v.nuisance_csv,v.fs,v.wanted_hz,v.nuisance_hz,
                        v.wanted_in_peak_v,v.nuisance_in_peak_v,v.min_rejection_db)
    except (ValueError,OSError,TypeError) as e: p.error(str(e))
    print(json.dumps(report,indent=2))
    raise SystemExit({"pass":0,"fail":1,"unresolved":2}[report["status"]])

