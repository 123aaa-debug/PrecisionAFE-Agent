"""MAX31865-based passive 4-wire PT100, externally qualified probe, one-shot bias."""
from math import expm1, isfinite, floor, ceil
from layout import validate_layout
from pt100_layout import physical
from pt100_capture import resistance, temperature

BOUNDS = {
    "temp_min_c":(-100,300,"minimum probe temperature °C"),
    "temp_max_c":(-100,300,"maximum probe temperature °C"),
    "ambient_min_c":(0,60,"minimum board ambient °C"),
    "ambient_max_c":(0,60,"maximum board ambient °C"),
    "lead_ohm":(0,50,"maximum resistance of each lead in ohms"),
    "probe_error_c":(0,2,"qualified probe absolute error °C"),
    "dissipation_mw_c":(.1,100,"minimum installed probe dissipation constant mW/°C"),
    "tau_min_s":(.01,600,"minimum probe thermal time constant s"),
    "peak_ma":(.1,5.75,"probe peak excitation current ceiling mA"),
    "max_self_heat_c":(.001,2,"maximum periodic peak self-heating °C"),
    "max_error_c":(.001,10,"absolute error budget with 3x typical noise °C"),
    "max_noise_c_rms":(.001,1,"RMS noise budget °C"),
    "rate_sps":(.1,20,"requested one-shot samples/s"),
    "notch_hz":(50,60,"mains notch 50 or 60 Hz"),
    "max_power_mw":(1,100,"sensor head peak input power budget mW"),
    "instrument_power_mw":(1,945,"complete instrument input power limit mW at 5 V"),
    "board_width_mm":(49,51,"width mm"),
    "board_height_mm":(35,36,"height mm"),
}
FIELDS = {k:f"{desc} [{a}, {b}]" for k,(a,b,desc) in BOUNDS.items()}
REFERENCES = {402:"C865474",430:"C865488",499:"C865521"}
SOURCES = {
    "ADI MAX31865 Rev 3 · pp. 1–4, 8, 10, 13–16, 19–21":
    "https://www.analog.com/media/en/technical-documentation/data-sheets/MAX31865.pdf",
    "YAGEO RT 薄膜电阻系列规格书":
    "https://datasheet.lcsc.com/datasheet/pdf/46d7760c582640714d605308a25a220a.pdf?productCode=C705760",
}


def evaluate(s, r):
    gates = []
    def cap(name,value,limit,unit,source,domain="electrical"):
        gates.append(dict(name=name+" ≤", value=value, limit=limit, margin=limit-value,
                          unit=unit, source=source, domain=domain))

    # Allow 5 K local heating. Include the tolerance cross term.
    excursion = max(abs(s["ambient_min_c"]-25),abs(s["ambient_max_c"]-25))+5
    drift = 25e-6*excursion
    frac = 1.001*(1+drift)-1
    rlo,rhi = r*(1-frac),r*(1+frac)
    low,high = s["temp_min_c"],s["temp_max_c"]
    a = resistance(low-s["probe_error_c"])
    b = resistance(high+s["probe_error_c"]+s["max_self_heat_c"])
    slope = .39083 - .0001155*max(0,high+12)
    # 100 ohms is an engineering reserve for internal switch path resistance.
    # Derate VBIAS by the full quoted load-regulation slope.
    vmin = 1.95 - .030*5.75
    imax = 2060/(rlo+a)+.00025
    imin = 1000*vmin/(rhi+b+2*s["lead_ohm"]+100)
    vref_fraction = rlo/(rlo+b+2*s["lead_ohm"]+100)
    cap("探头峰值电流",imax,s["peak_ma"],"mA","2.06 V，最短线")
    cap("短路偏置电流",2060/rlo+.00025,5.75,"mA","ADI p.3")
    cap("参考压降最低占比的倒数",1/vref_fraction,1/.3,"倍","ADI p.3 INL 条件")
    cap("ADC 量程利用",100*b/rlo,90,"%","15 bit，留 10%")
    conversion = 66 if s["notch_hz"]==50 else 55
    on = (conversion+19)*.001
    period = 1/s["rate_sps"]
    cap("单次偏置时间预算",on*1000,period*1000,"ms","ADI p.3，含启动、故障检查与主机余量")
    settle = 10.5*(rhi+b+4*s["lead_ohm"]+100)*160e-9
    cap("10.5 τ 建立时间",settle*1e3,12,"ms","ADI 注 4，含线缆的总差模电容 ≤160 nF")
    peak_mw = (2060/(rlo+b)+.00025)**2*b/1000  # P increases for Rpt < Rref
    tau = s["tau_min_s"]
    peak_heat = peak_mw/s["dissipation_mw_c"]*expm1(-on/tau)/expm1(-period/tau)
    cap("探头周期峰值自热",peak_heat,s["max_self_heat_c"],"°C","单热容周期稳态上界","thermal")
    cap("R1 短路耗散",2060**2/rlo/1000,62.5,"mW","RT0805 125 mW 降额 50%","thermal")
    power = 3.399*(3.5+2060/rlo+.001+2+.35)
    cap("采集前端峰值功耗",power,s["max_power_mw"],"mW","含短路偏置、接口余量与上拉","thermal")
    rise = power*84*1.5/1000
    cap("板上温升估计",rise,5,"K","SSOP θJA × 1.5，全功耗集中估算","thermal")
    cap("芯片结温估计",s["ambient_max_c"]+rise,100,"°C","项目降额，绝对上限 150 °C","thermal")
    noise = 150e-6/(imin*.001*slope)
    cap("单次典型输入噪声折温",noise,s["max_noise_c_rms"],"°C RMS","ADI p.3，150 µV RMS")
    lsb = r/32768
    terms = dict(probe=s["probe_error_c"], self_heat=peak_heat, adc_fs=.0005*r/slope,
                 quantization=.5*lsb/slope, reference_tolerance=b*.001/(1-frac)/slope,
                 reference_tc=b*drift*1.001/(1-frac)/slope, noise_3sigma=3*noise,
                 leakage_pullup=(2.06/9.8e6+2*5e-9)*(b+2*s["lead_ohm"])/(imin*.001*slope),
                 reference_trace=b*.05/rlo/slope, parasitic_allowance=.05)
    error = sum(terms.values())
    cap("总误差预算",error,s["max_error_c"],"°C","误差绝对值相加，含 3 倍典型噪声")
    return gates,dict(reference_ohm=r, resistance_bounds_ohm=[a,b], current_ma=[imin,imax],
        lsb_ohm=lsb, worst_lsb_c=lsb/slope, min_vref_v=imin*rlo/1000, noise_c_rms=noise,
        peak_rtd_mw=peak_mw, average_rtd_mw=peak_mw*on/period, peak_heat_c=peak_heat,
        on_ms=round(on*1000), duty=on/period, power_mw=power, error_terms_c=terms,error_c=error)


def design_pt100(spec):
    if not isinstance(spec,dict) or spec.get("topology","pt100")!="pt100" or set(spec)-{"topology"}!=FIELDS.keys():
        raise ValueError("四线 PT100 字段缺失或未知，请按 examples/pt100.json 填写")
    for k,(a,b,_) in BOUNDS.items():
        v=spec[k]
        if type(v) not in (float,int) or not a<=v<=b or not isfinite(v):
            raise ValueError(f"{k} 必须在 [{a},{b}] 内")
    if (spec["temp_min_c"]>=spec["temp_max_c"] or spec["ambient_min_c"]>spec["ambient_max_c"]
            or spec["notch_hz"] not in (50,60)):
        raise ValueError("温区须有序，陷波只支持 50 或 60 Hz")
    candidates,valid=[],[]
    for r in REFERENCES:
        gates,analog=evaluate(spec,r)
        failed=[g for g in gates if g["margin"]<0]
        candidates.append(dict(reference_ohm=r,failed=failed))
        if not failed:
            valid.append((r,gates,analog))
    if not valid:
        best=min(candidates,key=lambda c:len(c["failed"]))
        raise ValueError(f"PT100 无可行参考电阻，最少违规 {best['reference_ohm']} Ω，"+
            "，".join(f"{g['name']} {g['limit']} {g['unit']}，计算 {g['value']:.5g}" for g in best["failed"]))
    r,gates,a=valid[0]
    notch=int(spec["notch_hz"]==50)
    low,high=spec["temp_min_c"],spec["temp_max_c"]
    adc=dict(part="MAX31865AAP+T",reference_ohm=r,rate_sps=spec["rate_sps"],notch_hz=spec["notch_hz"],
        spi_mode=1,spi_hz=500000,bias_clear=0x82|notch,auto_fault=0x84|notch,
        one_shot=0xA0|notch,off=notch,on_budget_ms=a["on_ms"],conversion_ms=66 if notch else 55,
        low_code=floor(resistance(low-spec["max_error_c"]-1)*32768/r),
        high_code=ceil(resistance(high+spec["max_error_c"]+1)*32768/r))
    table=[]
    for t in sorted({low,high,(low+high)/2,*[x for x in (0,25,100) if low<=x<=high]}):
        ohm=resistance(t)
        code=round(ohm*32768/r)
        table.append([t,ohm,code,temperature(code*r/32768)])
    plan=dict(name="pt100",input="pt100",spec=spec,supply_v=3.3,adc=adc,analog=a,
        gates=gates,candidates=candidates,sources=SOURCES,transfer=table,
        scope="实验室四线 PT100 温槽与无源标准电阻台架。禁止接人体、带电回路或现场长线。",
        **physical(spec["board_width_mm"],spec["board_height_mm"],REFERENCES[r]))
    plan["notes"]=[
        "J1 的 1–4 为 F+、S+、S−、F−，同极只在探头处相接。MAX31865 与主控共用 3.3 V ±3% 内部电源。",
        f"R1 选满足约束的最小参考阻值 {r} Ω，优先降低量化步长。R = 15 位码 × R1 / 32768。温度用 IEC α≈0.00385 的 Callendar–Van Dusen 分段式反解，含负温三次修正。电压偏置随阻值改变电流，四线只消除理想引线串阻。",
        f"SPI 模式 1，500 kHz。先清错开偏置，等待 12 ms，启动自动故障检查，等 1 ms，再单次转换。每次偏置限 {a['on_ms']} ms，占空比上限 {a['duty']:.1%}。故障位或超时丢弃，主机卡死时应断电。禁止连续激励。",
        "FORCE2 接地，20 脚 NC。10 MΩ 上拉帮助识别断开的 S+，C1 跨感测端。芯片指定输入有 ±45 V 故障保护，板上无工业浪涌、隔离及反接防护。只用无源探头，禁止注入故障电压。阈值含误差及 1 °C 余量，无法检测所有错线。",
        "误差用满量程 0.05% 包络 ADC，另计半码、R1 初差 0.1%、25 ppm/K、串阻 50 mΩ、R3 与漏电、寄生预留 0.05 °C、探头、自热和 3 倍典型噪声。典型噪声与预留值尚待复测。未含老化及温槽不均匀性。",
        "估算假设内部开关等效串阻 ≤100 Ω，参考局部温升 ≤5 K，线缆与 C1 总差模电容 ≤160 nF。按数据表偏置下限再扣 5.75 mA × 30 mV/mA。复测 VREF、电流和建立波形确认假设。",
        "热模型采用探头在实际介质中的最低耗散系数和最短热时间常数，峰升温为连续升温乘 (1−exp(−ton/τ))/(1−exp(−T/τ))。底层地铜自然散热，SSOP 四层板热阻 84 K/W 乘 1.5 作为双层估算。接口电流预留 2 mA，CS 上拉另计。"
    ]
    plan["bench"]=[
        ["来料与接线","断电核对 R1、四线连续性、外接探头证书和线缆电容",f"R1 {r} Ω ±0.1%，每线 ≤{spec['lead_ohm']} Ω，探头误差 ≤{spec['probe_error_c']} °C"],
        ["偏置与参考","用差分探头跨 R1 测压，扫最低与最高标准阻值，记录开关时序",f"VREF ≥{a['min_vref_v']:.3f} V，电流 ≤{spec['peak_ma']} mA，偏置 ≤{a['on_ms']} ms"],
        *[[f"{t:g} °C 等效电阻",f"四端标准电阻 {ohm:.5f} Ω，重复 256 次，理想码 {code}，再串入各引线最大电阻",f"均值偏差 ≤{a['error_c']-spec['probe_error_c']-a['peak_heat_c']:.3f} °C，标准差 ≤{spec['max_noise_c_rms']} °C"] for t,ohm,code,_ in table],
        ["温槽与自热","与溯源温度计同深度，端点和中点稳定后对比低占空及工作占空，记录峰值与温槽不确定度",f"自热 ≤{spec['max_self_heat_c']} °C，总误差 ≤{spec['max_error_c']} °C"],
        ["电热与串扰","扫环境和供电端点，30 分钟运行并改变 SPI 活动，记录壳温与采样时间戳",f"前端峰耗 ≤{spec['max_power_mw']} mW，温升 ≤5 K，复核结温 ≤100 °C，采样目标 {spec['rate_sps']} SPS，周期预留 1.1% 时钟保护"],
        ["故障注入","断电后逐根断线，另测探头短路，分别复电读取 07h","故障码或越界，禁止输出有效温度，恢复接线清错后正常"]]
    from controller import qualify
    qualify(plan)
    validate_layout(plan)
    return plan
