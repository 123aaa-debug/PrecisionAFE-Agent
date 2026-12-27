"""Shared operating envelope for the 5 V STM32 / half-duplex RS-485 boards."""

from math import isfinite


SOURCES = {
    "ST STM32F030x4 DS9773 · 表 25、26、35、46、63":
        "https://www.st.com/resource/en/datasheet/stm32f030f4.pdf",
    "TI THVD1410 SLLSEY3E · §§7.4–7.7":
        "https://www.ti.com/lit/ds/symlink/thvd1410.pdf",
    "TI TLV755P SBVS320D · §§5.3–5.5":
        "https://www.ti.com/lit/ds/symlink/tlv755p.pdf",
    "Vishay SS14 · 88746 pp. 1–2":
        "https://www.vishay.com/docs/88746/ss12.pdf",
}


def evaluate(plan):
    """Return additional report fields. Out-of-budget designs are rejected before EDA."""
    s = plan["spec"]
    budget = s.get("instrument_power_mw")
    if type(budget) not in (int, float) or not 0 < budget < float("inf"):
        raise ValueError("instrument_power_mw 必须为正数，单位 mW")
    ambient = s["ambient_max_c"]
    key = {"pt100": "power_mw", "photo": "board_power_mw"}[plan["input"]]
    afe_mw = plan["analog"][key]
    if not 0 <= ambient <= 60 or not 0 < afe_mw < float("inf"):
        raise ValueError("板环境上限须在 0–60 ℃ 内且前端功耗须为正数")
    gates = []

    def check(name, value, limit, unit, source, *, minimum=False, domain="electrical"):
        margin = value-limit if minimum else limit-value
        op = " ≥" if minimum else " ≤"
        if not isfinite(margin) or margin < 0:
            raise ValueError(f"{name} {value:.5g} {unit} 超出约束{op} {limit:g} {unit}")
        gates.append(dict(name=name+op, value=value, limit=limit, unit=unit,
                          margin=margin, source=source, domain=domain))

    # Current in mA, power in mW. Use a valid, doubly terminated link without contention.
    vlo, vhi = 3.201, 3.399
    vin_lo, vin_hi = 4.75, 5.25
    feed_drop, diode_drop = .05, .60
    check("U7 输入上限", vin_hi, 5.5, "V", "TLV755P §5.3，忽略 D1 压降")
    headroom = vin_lo-feed_drop-diode_drop-vhi
    check("U7 压差", headroom, .500, "V", "TLV755P §5.5，按线性调整测试留量，压差规格 238 mV", minimum=True)
    check("D1 反向阻断电压需求", vin_hi, 40, "V", "Vishay 88746，稳态电源反接")
    check("共用电源下限", vlo, 3.0, "V", "THVD1410 §7.4，STM32F030 最低 2.4 V", minimum=True)
    check("共用电源上限", vhi, 3.6, "V", "STM32F030 表 21")
    logic_margin = min(vlo-.4-2, .8-.4, vlo-.4-.7*vhi, .3*vlo-.4)
    check("TX、RX 与方向控制最小静态裕量", logic_margin, .20, "V",
          "THVD1410 §§7.4、7.7，STM32F030 §6.3.14，项目留 200 mV", minimum=True)
    check("终端稳态驱动电流", 3500/59, 60, "mA", "THVD1410 §§7.4、7.7，3.5 V / 59 Ω")
    check("每只外部终端功率", 3500*3.5/(120*.99), 125, "mW",
          "120 Ω ±1%，额定 250 mW，按 50% 降额", domain="thermal")
    baud = plan["controller"]["baud"]
    check("总线速率", baud/1000, 500, "kbps", "THVD1410 §7.4")
    brr = (8_000_000+baud//2)//baud
    baud_error = max(abs(8_000_000*f/(brr*baud)-1) for f in (.99, 1.01))*100
    check("本端波特率偏差估计", baud_error, 1.25, "%", "HSI 实测校准至 ±1% 后，含分频误差")

    currents = dict(afe=afe_mw/vlo, stm32=5.6+.105+2, direction=vhi/9.8,
                    thvd1410=3+60+2)
    load = sum(currents.values())
    # Ground and EN current reserve under load. The 40 µA table maximum is at no load.
    ground = .10
    total_ma = load+ground
    power = vin_hi*total_ma
    check("U7 负载", load, 500, "mA", "TLV755P §5.3，另查结温")
    check("J4 工作电流", total_ma, 180, "mA", "外部电源限流值，启动浪涌另测")
    check("整机持续发送输入功耗", power, budget, "mW",
          "instrument_power_mw，5.25 V × 满载输入电流", domain="thermal")

    # 1.5% initial error, twice typical line and load regulation, then copper and ripple.
    rail_error_mv = 3300*.015 + 2*(2+.060*load) + .15*load + 15
    check("3V3 偏差预算", rail_error_mv, 99, "mV", "TLV755P §5.5 与 3% 前端供电边界")

    # Each junction uses its own worst electrical corner. Do not sum the independent maxima.
    parts = {
        "U5": ("STM32F030 TSSOP20", vhi*(currents["stm32"]+currents["direction"]), 76, 95),
        "U6": ("THVD1410 SOIC8", vhi*currents["thvd1410"], 114.3, 120),
        "U7": ("TLV75533 DBV", (vin_hi-vlo)*load+vin_hi*ground, 231.1, 115),
        "D1": ("SS14 SMA", diode_drop*total_ma, 88, 120),
    }
    junction = {}
    for ref, (name, mw, theta, ceiling) in parts.items():
        rise = mw*theta*1.5/1000
        tj = ambient+5+rise
        junction[ref] = dict(power_mw=mw, theta_estimate_k_w=theta*1.5, rise_k=rise,
                             junction_c=tj, limit_c=ceiling)
        check(f"{ref} {name} 结温估算", tj, ceiling, "℃", "封装热阻 ×1.5，互热预留 5 K，项目降额",
              domain="thermal")

    return dict(
        gates=gates, sources=SOURCES.copy(),
        thermal=dict(input_power_mw=power, input_current_ma=total_ma, rail_current_ma=currents,
                     rail_error_mv=rail_error_mv, ambient_max_c=ambient, junctions=junction),
        notes=[
            "J4 的 1–4 依次为 +5 V、GND、B、A。仅接隔离且限流 180 mA 的稳压电源，插座端 4.75–5.25 V。"
            "断电接线。通信与输入共地，D1 只串在正电源上，不能承受 24 V、带电插拔或地线误接。"
            "J5 的 1–5 依次为 3V3 电平参考、SWDIO、GND、SWCLK、NRST，禁止从调试器反向供电。",
            "A、B 用双绞线，两端各外接 120 Ω ±1% 且额定至少 0.25 W，计入节点后总差模负载须 ≥59 Ω。"
            "台架限短线、无冲突，收发器自带总线 ESD 防护，整机隔离、浪涌、EMC 与故障耗散未验证。",
            f"按 8 MHz HSI、PLL 关闭计算。U5 数字取系列 5.6 mA，模拟 0.105 mA，I/O 另留 2 mA，"
            f"方向下拉按 9.8 kΩ。U6 持续发送按 3 + 60 + 2 mA，含开关余量。"
            f"前端按 {afe_mw:.2f} mW / 3.201 V，U7 地电流预留 0.10 mA，整机预计 {power:.1f} mW。"
            "不含启动瞬态、外接光源及主机，电流预留值需复测。",
            "D1 数据表为 25 ℃、1 A 脉冲下 0.5 V，估算按全温 0.6 V，板内输入压降另留 50 mV。"
            "U7 输出初差 1.5%，线性及负载调整取典型值两倍，再计 0.15 Ω 供电回路和 15 mV 峰值纹波。"
            "C16、C17 各 10 µF X5R，须验证偏压与温度下各自有效容量 ≥1 µF，输出总电容 ≤200 µF。",
            "结温按双层板底层地铜、自然对流估算，未做热场仿真。U6 保守地将终端功耗也计入芯片，"
            "U7 估热取 D1 压降为零。D1 手册热阻基于 5 × 5 mm 铜焊区，板上小焊盘热阻须实测。"
            "前端环境上限指采集区实测局部环境，主控和电源传热导致超限时需降额。",
            "STM32F030 表 35 的全温 HSI 精度为典型 ±5%。采样和通信判定以实测校准至 ±1% 为前提，"
            "仍需验证各温点波特率、转换等待和故障处理，超差禁止放行。",
        ],
        bench=[
            ["稳压与启动", "限流 180 mA，扫 J4 电压与环境端点。示波器记录启动、满载发帧时 D1、U7 与 ADC 供电。",
             f"冷启动无复位循环，D1 压降 ≤0.60 V，输入走线压降 ≤50 mV，3.201–3.399 V，纹波峰值 ≤15 mV，"
             f"稳态不触发限流且功耗 ≤{budget:g} mW"],
            ["整机热稳态", "高温满载轮询，记录功率、前端局部环境和各封装顶温，直至 10 分钟变化 <1 K。"
             "结合实板热标定复核结温，不能直接以壳温代替。",
             f"采集区环境 ≤{ambient:g} ℃，U5/U6/U7/D1 结温依次 ≤95/120/115/120 ℃"],
            ["总线与时钟", "终端接妥，跨温度和电源端点记录 TX 位宽与采样时间戳。对照静默及连续查询各 1000 帧。",
             f"负载 ≥59 Ω，稳态差分幅度 ≥1.5 V，HSI 偏差 ≤1%，{baud} bit/s 偏差 ≤1.25%，无错帧与采集超时"],
        ],
    )
