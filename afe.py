"""Precision sensor front end: requirements, analytical design, SPICE and bench checks."""
import argparse, csv, json, math, os, sys
from pathlib import Path
from urllib.request import Request, urlopen

FIELDS = dict(input_peak_mv="差分输入单边峰值mV", input_dc_max_mv="差分直流偏置上限mV",
             gain="参考频率增益V/V", ref_hz="参考频率Hz", hp_hz="高通单极点Hz",
             lp_hz="低通单极点Hz", adc_min_v="允许ADC最低电压V",
             adc_max_v="允许ADC最高电压V", bias_v="输出偏置V",
             pre_swing_v="首级保证线性单边摆幅V", tolerance_pct="增益容差%",
             noise_budget_uvrms="输入等效噪声预算µVrms，可缺省")
def numeric(k, v):
    if isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v):
        raise ValueError(f"{k}: 需要有限数值")
    return float(v)
def response(f, lo, hi):
    return 1/(math.hypot(1,lo/f)*math.hypot(1,f/hi))
def design(raw):
    if not isinstance(raw,dict) or raw.keys()-FIELDS.keys():
        raise ValueError("规格须为对象且只使用受支持的字段")
    missing=[FIELDS[k] for k in FIELDS if k!="noise_budget_uvrms" and raw.get(k) is None]
    if missing:
        return dict(status="needs_input",questions=missing)
    s={k:numeric(k,v) for k,v in raw.items() if v is not None}
    x,dc=s["input_peak_mv"]/1000,s["input_dc_max_mv"]/1000
    lo,f,hi=(s[k] for k in ("hp_hz","ref_hz","lp_hz"))
    amin,mid,amax=(s[k] for k in ("adc_min_v","bias_v","adc_max_v"))
    g,tol,pre=s["gain"],s["tolerance_pct"]/100,s["pre_swing_v"]
    if not (x>0 and dc>=0 and 0<lo<f<hi and amin<mid<amax and
            g>0 and 0<tol<1 and pre>0 and s.get("noise_budget_uvrms",1)>0):
        raise ValueError("频率、电压窗口、幅度、摆幅、容差或噪声规格异常")
    room=min(mid-amin,amax-mid)
    result=dict(spec=s, scope="理想分块模型，不是实际电路或仿真通过证明",
                adc_single_sided_headroom_v=room, maximum_ref_gain_without_margin=room/x)
    if x*g*(1-tol)>room:
        return dict(result,status="infeasible",why="最低允许增益在参考频率下也超出ADC可用窗口",
                    nominal_required_vpp=2*x*g,available_vpp=2*room)
    gain=g/response(f,lo,hi)
    pk=math.sqrt(lo*hi)
    pg=gain*response(pk,lo,hi)
    peak=x*pg*(1+tol)
    if peak>.95*room:
        return dict(result,status="redesign_required",why="带内峰值未留足增益容差和5% ADC余量")
    split=[p for p in (1,2,5,10,20,50,100) if 1<=gain/p<=100 and (x+dc)*p*(1+tol)<=.8*pre]
    if not split:
        return dict(result,status="unsupported",why="首级摆幅及后级增益档无可用组合")
    p=max(split)
    return dict(result,status="concept_ready",topology="差分前级→隔直高通→后级增益→低通→偏置ADC",
                pre_gain=p,post_gain=gain/p,peak_hz=pk,peak_gain=pg,
                pre_worst_peak_v=(x+dc)*p*(1+tol),adc_worst_low_v=mid-peak,adc_worst_high_v=mid+peak,
                unverified=["器件/输入共模范围","真实噪声与容差","ADC动态负载与抗混叠","嘉立创工程与实物"])
def deck(r):
    s=r["spec"]
    return f"""Precision AFE ideal blocks, not a physical circuit
Vin in 0 AC 1
E1 a 0 in 0 {r['pre_gain']:.12g}
C1 a h {1/(2*math.pi*10000*s['hp_hz']):.12g}
R1 h 0 10000
E2 b 0 h 0 {r['post_gain']:.12g}
R2 b l 10000
C2 l 0 {1/(2*math.pi*10000*s['lp_hz']):.12g}
E3 out bias l 0 1
Vbias bias 0 DC {s['bias_v']:.12g}
.ac dec 160 {s['hp_hz']/10:.12g} {s['lp_hz']*10:.12g}
.print ac vm(out)
.end
"""
def extract(prompt, url, model, key):
    if not url.startswith(("https://","http://localhost:","http://127.0.0.1:")):
        raise ValueError("模型地址须为 HTTPS 或本地开发地址")
    system=("你是精密传感器前端 Agent 的需求澄清模块。只返回JSON对象。"
            "只提取有明确单位和定义的用户规格；未知返回null。不猜默认值。"
            "峰峰值换算为单边峰值，RMS须明确波形才转换。字段："+json.dumps(FIELDS,ensure_ascii=False))
    data=json.dumps(dict(model=model,messages=[dict(role="system",content=system),
                  dict(role="user",content=prompt)])).encode()
    headers={"Content-Type":"application/json"}
    if key: headers["Authorization"]=f"Bearer {key}"
    with urlopen(Request(url.rstrip("/")+"/chat/completions",data=data,headers=headers),timeout=45) as res:
        content=json.load(res)["choices"][0]["message"]["content"].strip()
    fence=chr(96)*3
    if content.startswith(fence) and content.endswith(fence):
        content=content.split("\n",1)[1][:-3].strip()
    return json.loads(content)
def bench(raw,path):
    r=design(raw)
    if r["status"]!="concept_ready": raise ValueError("规格还未通过设计预检")
    s=r["spec"]
    lo,f,hi=(s[k] for k in ("hp_hz","ref_hz","lp_hz"))
    cols=("freq_hz","vin_rms_v","vout_rms_v","vout_min_v","vout_max_v")
    rows={}
    with Path(path).open(encoding="utf-8-sig",newline="") as src:
        reader=csv.DictReader(src)
        if tuple(reader.fieldnames or ())!=cols: raise ValueError("CSV列须为 "+",".join(cols))
        for row in reader:
            fr,vi,vo,l,h=(numeric(k,float(row[k])) for k in cols)
            if min(fr,vi,vo)<=0 or fr in rows or l>=h: raise ValueError("CSV频率/RMS/摆幅无效或频率重复")
            rows[fr]=(vi,vo,l,h)
    checks={}
    for name,fr in (("hp_point",lo),("gain_at_ref",f),("lp_point",hi)):
        if fr not in rows:
            checks[name]=dict(freq_hz=fr,status="unmeasured")
            continue
        vi,vo,_,_=rows[fr]
        expected=s["gain"]*response(fr,lo,hi)/response(f,lo,hi)
        checks[name]=dict(freq_hz=fr,target=expected,measured=vo/vi,
                          status="pass" if abs(vo/vi/expected-1)<=s["tolerance_pct"]/100 else "fail")
    target_rms=s["input_peak_mv"]/1000/math.sqrt(2)
    pk=r["peak_hz"]
    full=min(rows,key=lambda x:abs(x-pk),default=None)
    if full is None or abs(full/pk-1)>.002:
        checks["full_scale_window"]=dict(freq_hz=pk,status="unmeasured")
    else:
        vi,_,low,high=rows[full]
        checks["full_scale_window"]=dict(freq_hz=full,target_rms=target_rms,
            vin_rms=vi,vout_min=low,vout_max=high,status="pass" if abs(vi/target_rms-1)<=.02
            and s["adc_min_v"]<=low<high<=s["adc_max_v"] else "fail")
    return dict(status="partial_bench_report",checks=checks,
                noise=dict(status="unmeasured",budget_uvrms=s.get("noise_budget_uvrms")),
                note="只验电压窗口，不替代波形失真检查或实测扫频")
def main():
    p=argparse.ArgumentParser()
    sp=p.add_subparsers(dest="cmd",required=True)
    for name in ("design","agent"):
        q=sp.add_parser(name); q.add_argument("file"); q.add_argument("--out",required=True)
    q=sp.add_parser("bench");q.add_argument("file");q.add_argument("csv")
    a=p.parse_args()
    text=Path(a.file).read_text(encoding="utf-8-sig")
    if a.cmd=="bench":
        print(json.dumps(bench(json.loads(text),a.csv),ensure_ascii=False,indent=2))
        return
    if a.cmd=="agent":
        if not os.getenv("AFE_MODEL_URL") or not os.getenv("AFE_MODEL"):
            p.error("配置 AFE_MODEL_URL 和 AFE_MODEL；运行后需求文本会发送到该模型")
        raw=extract(text,os.environ["AFE_MODEL_URL"],os.environ["AFE_MODEL"],os.getenv("AFE_API_KEY"))
    else:
        raw=json.loads(text)
    r=design(raw)
    out=Path(a.out)
    out.mkdir(parents=True,exist_ok=False)
    for name,data in (("requirements",raw),("report",r)):
        (out/(name+".json")).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if r["status"]=="concept_ready": (out/"ideal.cir").write_text(deck(r),encoding="ascii")
    print(r["status"])
if __name__=="__main__":
    try: main()
    except (ValueError,OSError,IndexError,KeyError) as exc: sys.exit(str(exc))

