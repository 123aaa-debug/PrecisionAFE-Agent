"""Visible-light detector. Physical units in names, all predictions are bench hypotheses."""

import math
import re

from afe import ADC_RANGES, SAMPLE_RATES
from ecg import RESISTORS
from layout import validate_layout

FIELDS = {
    "photo_max_na": "Maximum photocurrent at 25 C in nA including background, excluding dark",
    "min_step_na": "Smallest current step to resolve at fixed temperature in nA",
    "dark_max_na": "Qualified upper bound of reverse dark current across the temperature range in nA",
    "junction_pf": "Maximum diode capacitance at operating bias in pF",
    "cable_pf": "Maximum external cable capacitance in pF",
    "responsivity_ppm_c": "Absolute bound on responsivity drift at the working wavelength, ppm per C",
    "bandwidth_hz": "Upper edge of the analog passband starting at DC in Hz",
    "max_analog_loss_db": "Maximum permitted analog attenuation at band edge in dB",
    "min_adc_sps": "Minimum programmed ADC rate in SPS, excluding host overhead",
    "max_noise_na_rms": "Input-referred RMS noise budget per conversion in nA",
    "max_raw_error_na": "Raw DC error budget in nA including dark and temperature errors",
    "ambient_max_c": "Maximum ambient temperature in C, fixed minimum 15 C",
    "max_power_mw": "Sensor head power budget in mW, excluding host and lamp",
    "instrument_power_mw": "Complete instrument power limit at 5 V, mW",
    "board_width_mm": "PCB width 54 to 56 mm",
    "board_height_mm": "PCB height 35 to 36 mm",
}
SOURCES = {
    "Vishay BPW34 81521 pp.1–3": "https://www.vishay.com/docs/81521/bpw34.pdf",
    "TI OPA320 SBOS513F §§6–8": "https://www.ti.com/lit/ds/symlink/opa320.pdf",
    "TI ADS1115 SBAS444E §§5–7": "https://www.ti.com/lit/ds/symlink/ads1115.pdf",
    "TI SBOA055A 式 4–5": "https://www.ti.com/lit/an/sboa055a/sboa055a.pdf",
}
CF_PARTS = {1: "C2174513", 2: "C710939"}
FS = 2.048  # FSR with specified gain error, differential offset and drift
LSB = FS / 32768
VLO, VHI = 3.3 * .97, 3.3 * 1.03
RATE = 860


def checked_spec(spec):
    if (not isinstance(spec, dict) or spec.get("topology", "photo") != "photo"
            or not FIELDS.keys() <= spec.keys() or spec.keys() - FIELDS.keys() - {"topology", "name"}):
        raise ValueError("光电规格缺失、拓扑错误或包含未知字段")
    name = spec.get("name", "photo-tia")
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,39}", name):
        raise ValueError("name 须为 1–40 个英文字母、数字或中划线")
    limits = dict(photo_max_na=(1, 1e5), min_step_na=(.001, 1e5), dark_max_na=(0, 1e4),
                  junction_pf=(1, 2000), cable_pf=(0, 2000), responsivity_ppm_c=(0, 10000),
                  bandwidth_hz=(.1, 500), max_analog_loss_db=(.001, 3), min_adc_sps=(8, 860),
                  max_noise_na_rms=(1e-6, 1e3), max_raw_error_na=(1e-5, 1e5),
                  ambient_max_c=(25, 60), max_power_mw=(.1, 1000),
                  instrument_power_mw=(1,945), board_width_mm=(54, 56), board_height_mm=(35, 36))
    for key, (lo, hi) in limits.items():
        if type(spec[key]) not in (float, int) or not lo <= spec[key] <= hi:
            raise ValueError(f"{key} 必须在 [{lo}, {hi}] 内")
    if spec["min_step_na"] > spec["photo_max_na"]:
        raise ValueError("最小可分辨阶跃超出光电流量程")
    return name


def evaluate(s, rf, nf):
    """Screen one catalog pair. Compare full corner bounds, not rounded report values."""
    gates = []

    def cap(name, value, limit, unit, source, domain="electrical"):
        gates.append(dict(name=name, value=value, limit=limit, unit=unit, margin=limit-value,
                          source=source, domain=domain))

    ta = s["ambient_max_c"]
    dt = max(10, ta - 25)
    # Allow 5 K local rise in drift budgets. Screen the thermal estimate against it below.
    hot = dt + 5
    rerr = .01 + 200e-6 * hot
    rhi, rlo = rf * (1 + rerr), rf * (1 - rerr)
    chi, clo = nf * 1.06e-9, nf * .94e-9
    cin = (s["junction_pf"] + s["cable_pf"] + 9 + 20) * 1e-12
    drift_na = s["photo_max_na"] * s["responsivity_ppm_c"] * 1e-6 * hot
    leakage_na = .05 + .5  # OPA input bias plus cleaned-board leakage allocation
    net_na = s["photo_max_na"] + drift_na + s["dark_max_na"] + leakage_na
    vos = (150 + 5 * hot + 20) * 1e-6
    excursion = net_na * 1e-9 * rhi + vos
    # Divider mismatch is correlated with supply. Check the smaller headroom at minimum VDD.
    mid_lo = VLO * (1-rerr) / 2 - vos
    mid_hi = VHI * (1+rerr) / 2 + vos
    cap("供电下限要求", 2, VLO, "V", "ADS1115 §5.3 / OPA320 §6.3")
    cap("供电上限", VHI, 5.5, "V", "ADS1115 §5.3 / OPA320 §6.3")
    cap("光电二极管反偏", mid_hi + vos, 5, "V", "项目降额，BPW34 绝对上限 60 V")
    cap("跨阻输出上轨占用", excursion, mid_lo - .15, "V", "OPA320 §6.7，留 150 mV")
    cap("下轨所需余量", .15 + vos + leakage_na*1e-9*rhi, mid_lo, "V", "含失调和漏电")
    cap("ADC 差分峰值", excursion, FS * .90, "V", "ADS1115 §5.3，预留 10%")
    cap("ADC 最低设置", s["min_adc_sps"], RATE, "SPS", "ADS1115 §5.5")
    cap("带宽十倍过采样要求", 10 * s["bandwidth_hz"], 300, "SPS", "3.10 ms 固件周期，降额到 300 SPS")

    # Eq. 4 in SBOA055A, with an engineering derating of typical GBP to 10 MHz.
    a = 2 * math.pi * rlo * 10e6
    cf_min = (1 + math.sqrt(1 + 4*a*cin)) / (2*a)
    ng = 1 + cin / clo
    cl = cin * chi / (cin + chi) + 20e-12
    cap("两倍补偿电容下限", 2*cf_min*1e12, clo*1e12, "pF", "SBOA055A 式 4，10 MHz 假设")
    cap("高频等效电容负载", cl*1e12, 300, "pF", "OPA320 §7.3.8，项目筛查值")
    # R2 isolates the 1 uF ADC reservoir. Account separately for X5R derating and drift.
    f1 = 1 / (2 * math.pi * rhi * chi)
    f2 = 1 / (2 * math.pi * 1000 * (1+rerr) * 1.30e-6)
    band = s["bandwidth_hz"]
    loss = sum(10 * math.log10(1 + (band/f)**2) for f in (f1, f2))
    cap("模拟通带损失", loss, s["max_analog_loss_db"], "dB", "R1∥C1 与 R2/C2 两极点上偏角")

    # RC2 upper ENBW bounds the white terms at the filtered signal input.
    enbw = 1 / (4 * 1000 * (1-rerr) * .60e-6)
    kt = 1.380649e-23 * (273.15 + ta + 5)
    rms_uv = dict(
        shot=math.sqrt(2 * 1.602176634e-19 * net_na*1e-9 * enbw) * rhi*1e6,
        feedback=math.sqrt(4 * kt * rhi * enbw) * 1e6,
        output_r=math.sqrt(4 * kt * 1000 * (1+rerr) * enbw) * 1e6,
        opa_current=.6e-15 * rhi * math.sqrt(enbw) * 1e6,
        opa_voltage=.0085 * ng * math.sqrt(enbw),
        low_frequency_allowance=3, reference_allowance=10, adc_typ=LSB*1e6)
    noise_na = math.hypot(*rms_uv.values()) * 1e3 / rlo
    cap("输入等效噪声估算", noise_na, s["max_noise_na_rms"], "nA RMS", "ADS1115 表 6-1 与独立噪声均方和")
    cap("阶跃所需信号", 6 * math.sqrt(2) * noise_na, s["min_step_na"], "nA", "两次独立读数之差，6σ")

    # Keep multiplicative errors on the entire peak. ADC impedances are typical, not limits.
    loading_v = 1000*(1+rerr) * (VHI/6e6 + excursion/4.9e6)
    errors = dict(
        diode_dark=s["dark_max_na"], optical_drift=drift_na, leakage=leakage_na,
        rf=net_na*rerr, opa_offset=vos*1e9/rf, adc_load=2*loading_v*1e9/rf,
        adc_gain=excursion*(.0015 + 40e-6*hot + 80e-6*.1)*1e9/rf,
        adc_offset_inl_quantization=(3 + 2 + .5 + .005*hot + .1) * LSB*1e9/rf,
        residual_allowance=.1e-3*1e9/rf, noise_3sigma=3*noise_na)
    cap("未扣暗直流误差预算", sum(errors.values()), s["max_raw_error_na"], "nA",
        "BPW34 外部筛选条件、OPA320 §6.7、ADS1115 §5.5、项目余量")
    # Derate thermal resistance estimates for two-layer natural convection.
    power_opa = VHI * (1.85 + 2)
    power_adc = VHI * (.30 + .40)
    power_mw = 2*power_opa + power_adc + VHI**2 * (2/10 + 1/20) / (1-rerr)
    cap("前端供电功耗估计", power_mw, s["max_power_mw"], "mW", "含两路上拉、分压和负载预算", "thermal")
    for part, power, theta in (("OPA320 DBV", power_opa, 219.3), ("ADS1115 DGS", power_adc, 182.7)):
        rise = power * theta * 1.5 / 1000
        cap(part+" 局部温升", rise, 5, "K", "数据表 θJA × 1.5 估算", "thermal")
        cap(part+" 结温估计", ta+rise, 85, "°C", "项目降额，待样机确认", "thermal")
    cap("外接探测器电耗", (mid_hi+vos)*net_na*.001, 100, "µW", "不含光源热辐射", "thermal")
    cap("R1 耗散", excursion**2 / rlo * 1e3, 50, "mW", "0603 100 mW 降额一半", "thermal")
    return gates, dict(gain_total=rf, transimpedance_ohm=rf, feedback_nf=nf,
                       summing_node_pf=cin*1e12, minimum_cf_pf=cf_min*1e12,
                       high_frequency_noise_gain=ng, feedback_pole_min_hz=f1,
                       output_pole_min_hz=f2, passband_loss_db=loss, bias_v=1.65,
                       bias_limits_v=[mid_lo, mid_hi], max_out_v=mid_hi + excursion,
                       peak_differential_v=excursion, dark_limit_na=s["dark_max_na"],
                       noise_terms_uv_rms=rms_uv, noise_na_rms=noise_na,
                       dynamic_range_db=20*math.log10(s["photo_max_na"]/noise_na),
                       raw_dc_error_terms_na=errors, raw_dc_error_na=sum(errors.values()),
                       board_power_mw=power_mw)


def design_photo(spec):
    name = checked_spec(spec)
    candidates, feasible = [], []
    for rf in (1000000, 330000, 100000):
        for nf in (2, 1):
            gates, analog = evaluate(spec, rf, nf)
            failed = [g for g in gates if g["margin"] < 0]
            candidates.append(dict(rf_ohm=rf, cf_nf=nf, failed=failed))
            if not failed:
                feasible.append((rf, nf, gates, analog))
    if not feasible:
        closest = min(candidates, key=lambda item: len(item["failed"]))
        causes = "，".join(f"{g['name']} {g['value']:.5g} > {g['limit']:.5g} {g['unit']}"
                           for g in closest["failed"])
        raise ValueError(f"光电 6 组候选均失败。最少违规方案 R1={closest['rf_ohm']} Ω、"
                         f"C1={closest['cf_nf']} nF，{causes}。请核对输入边界或扩充器件库。")
    rf, nf, gates, analog = feasible[0]
    config = (ADC_RANGES.index(FS) << 9) | (SAMPLE_RATES.index(RATE) << 5) | 0x0103
    adc = dict(part="ADS1115IDGSR", mode="single-shot", differential="AIN0-AIN1",
               full_scale_v=FS, rate_sps=RATE, i2c_address="0x48", config_register="0x01",
               config_word=f"0x{config:04X}", trigger_word=f"0x{config | 0x8000:04X}",
               lsb_v=LSB, current_na_per_code=LSB*1e9/rf)
    from photo_layout import layout_photo
    plan = dict(name=name, input="photo", spec=spec, supply_v=3.3, gates=gates, adc=adc, analog=analog,
                scope="低功率可见光 LED 与外接 BPW34 的电流测量台架。禁止接人体或激光，未标定照度。",
                sources=SOURCES, candidates=candidates, notes=notes(spec, analog, adc),
                bench=bench(spec, analog))
    plan.update(layout_photo(spec["board_width_mm"], spec["board_height_mm"],
                             RESISTORS[rf], CF_PARTS[nf]))
    from controller import qualify
    qualify(plan)
    validate_layout(plan)
    return plan


def notes(s, a, adc):
    return [
        "J1 接独立采购的 Vishay BPW34，1 阴极 K，2 阳极 A，3 屏蔽层单端接地。SDA、SCL 接板载 STM32。"
        "断电插拔，禁止有源电压源接入 J1。高阻节点未加 TVS，探头无反接、热插拔或现场浪涌防护。",
        "BPW34 在 25 ℃、10 V 的暗电流上限为 30 nA，零偏结电容典型值为 70 pF。"
        "本设计采用约 1.65 V 反偏。须在实际波长、反偏及温度下筛选探头，确认规格中的暗电流、结电容和响应度温漂。"
        "不把手册的 950 nm 温漂典型值用于可见光保证。环境下限固定 15 ℃，温漂按距 25 ℃ 最远端再加 5 K。",
        f"按可行候选中的最大跨阻、再取最大反馈电容，R1 为 {a['gain_total']/1000:g} kΩ、C1 为 {a['feedback_nf']} nF。"
        f"U4 缓冲半电源供 U2 和 ADC 负端共用，光电流增大会抬高 U2 输出。ADC 触发 {adc['trigger_word']}，"
        f"原始电流约为有符号码 × {adc['current_na_per_code']:.6g} nA，遮光归零后用码差代替原始码。",
        "内部 3.3 V ±3% 供电。R 按 ±1% 与 200 ppm/K 筛选，C1 按 C0G ±5% 再留 1%，C2 有效容量要求 0.60–1.30 µF。"
        "分压初始误差在差分读取中共用。ADC 输入负载按两倍典型导纳，非线性预留 2 LSB，失调与增益采用 ±2.048 V 档表值。"
        "速率、温度与电源条件超出表值条件的误差项须复测。",
        f"求和点计入 9 pF 运放输入与 20 pF 板级寄生，高频噪声增益约 {a['high_frequency_noise_gain']:.2f}。"
        "稳定性按降额单极点模型筛查，R2 隔离储能电容。实际相位裕量、过冲及高频振荡需实测。不得用普通示波器探头直接加载 PD_K。",
        f"动态范围估算 {a['dynamic_range_db']:.1f} dB，定义为满光电流与单次输入等效 RMS 噪声之比。"
        "白噪声项按 R2/C2 最大等效噪声带宽积分，低频与参考分别留 3、10 µV RMS，ADC 表值已含量化效应。"
        "直流误差另含 3σ、暗电流、温漂及 0.5 nA 板面漏电预算。噪声和误差分项见 design.json 的 analog。",
        "860 SPS 为转换率设置。按 3.3 V I²C、400 kHz、总线电容不超过 30 pF 设计，10 kΩ 上拉需验证上升时间。"
        "单次触发需记录实际时间戳。模拟通带筛查不含数字滤波与混叠，光源应限带并避开 PWM 和市电闪烁。",
        "热估算按双层板、底层地铜自然散热，θJA 为数据表值乘 1.5。每个运放按 1.85 mA 静态及 2 mA 负载，"
        "ADC 按 0.30 mA 并留 0.40 mA 接口余量。探头避开光源热传导。供电电流、漏电、实际热阻和结温尚未实测。"
    ]


def bench(s, a):
    return [
        ["断电检查", "核对极性与反馈料号，清洗烘干。用静电计在等效工作偏压测裸板漏电。",
         f"R1={a['gain_total']} Ω ±1%，C1={a['feedback_nf']} nF ±5%，漏电 ≤0.5 nA"],
        ["探头筛选", "按实际 LED 波长、1.55–1.75 V 反偏和全温范围测暗电流、结电容与固定辐照响应。",
         f"暗电流 ≤{s['dark_max_na']} nA，结电容 ≤{s['junction_pf']} pF，线缆 ≤{s['cable_pf']} pF，"
         f"响应度漂移 ≤{s['responsivity_ppm_c']} ppm/K"],
        ["供电及温升", f"遮光，限流启动。15、25、{s['ambient_max_c']} ℃ 扫供电端点和满光，运行 30 分钟。",
         f"内部电源 3.201–3.399 V，VMID 在 {a['bias_limits_v'][0]:.4f}–{a['bias_limits_v'][1]:.4f} V，"
         f"前端功耗 ≤{s['max_power_mw']} mW。记录壳温和局部温升，复核结温 ≤85 ℃"],
        ["增益与误差", f"校准光源使 25 ℃ 对应 0、25%、50%、75%、100% × {s['photo_max_na']} nA，"
         "固定辐照后全温复测，各点保存 1000 码和独立参考。", f"单调不削顶，原始均值相对 25 ℃ 参考偏差 ≤{s['max_raw_error_na']} nA"],
        ["噪声和分辨力", "遮光及满光各采集 4096 码，比较 I²C 低负载和高负载。用小阶跃重复测 100 次。",
         f"标准差 ≤{s['max_noise_na_rms']} nA，{s['min_step_na']} nA 阶跃均值差 ≥6 倍差分读数标准差"],
        ["通带与稳定性", "用限带可调 LED 和参考探测器扫频，经高阻有源探头看 ADC_P、TIA_OUT，比较最大线缆与短线阶跃。",
         f"模拟端 {s['bandwidth_hz']} Hz 损失 ≤{s['max_analog_loss_db']} dB，过冲 ≤10%，无持续振荡。另存 ADC 频响与混叠谱"],
        ["采样和串扰", "记录时间戳与 I²C 波形，重复遮光和扫频，测量数字活动引起的额外纹波。",
         f"0x48，应答正常，上升时间 ≤300 ns，采样最大间隔 ≤{100/s['bandwidth_hz']:.4g} ms，噪声仍在预算内"]
    ]
