"""Independent native geometry review and numerical bench predictor for Rev C."""
import csv
import json
import math
from pathlib import Path
from emg_template import records


def inspect_copper(path,plan,pcb):
    tail=path.read_text("utf8").rsplit('{"type":"DOCHEAD"',1)[1]
    objects=list(records('{"type":"DOCHEAD"'+tail))
    priority=set(plan["board"]["priority_nets"])
    seen,planes,lengths=set(),set(),{}
    vias=[]
    for a,b in objects:
        if not b:
            continue
        net=b.get("netName")
        if a["type"]=="LAYER_FILL":
            planes.update((f["layerId"],f["netName"]) for f in b["fill"])
        if a["type"]=="VIA":
            if net in priority or min(b["holeDiameter"],b["viaDiameter"]/2)<11.99:
                raise ValueError("过孔尺寸或输入层限制 "+net)
            vias.append((net,b["centerX"],b["centerY"]))
        if a["type"]!="LINE":
            continue
        x,y,u,v=[b[k] for k in ("startX","startY","endX","endY")]
        if min(y,v)<-2000 and net not in priority|{"RLD_BUS"}:
            raise ValueError("输入区内存在其他网络 "+net)
        if net=="5V" and max(x,u)>860 and min(y,v)<-245:
            raise ValueError("5 V 穿过时钟或数字核心区")
        if net in priority:
            if not b["locked"] or b["layerId"]!=1 or b["width"]!=8:
                raise ValueError("敏感信号走线层或宽度异常 "+net)
            dx,dy=abs(x-u),abs(y-v)
            if min(dx,dy,abs(dx-dy))>.005:
                raise ValueError("非 45 度转角 "+net)
            lengths[net]=lengths.get(net,0)+math.hypot(dx,dy)*.0254
            seen.add(net)
    if seen!=priority or planes!={(15,"GND"),(16,"3.3V")}:
        raise ValueError("输入网络或电源平面异常")
    if sorted(vias)!=sorted(map(tuple,pcb["vias"])):
        raise ValueError("持久化过孔与计划不符")
    for net,length in lengths.items():
        if abs(length-pcb["lengths"][net])>.01:
            raise ValueError("保存后的长度与编辑器回读不一致 "+net)
    delta=[abs(lengths[f"CH{i}P"]-lengths[f"CH{i}N"]) for i in range(1,6)]
    if max(delta)>.7:
        raise ValueError("ADC 端差分走线长度差超限")
    return dict(passed=True,plane_nets=sorted(planes),via_count=len(vias),input_vias=0,
                locked_input_lengths_mm=lengths,post_filter_pair_difference_mm=delta,
                input_region_other_tracks=0,boost_avoids_clock=True)


def simulate(plan):
    """Sample a first-order RC and apply three boxcars. No IC or PCB parasitic model."""
    import numpy as np
    a,s=plan["analog"],plan["spec"]
    f,rate=s["bandwidth_hz"],plan["adc"]["rate_sps"]
    # 64 points per output sample. Evaluate the steady-state RC sinusoid at each point.
    m=64
    count=max(40,math.ceil(4*rate/f))
    phase=2*np.pi*f*np.arange((count+4)*m)/(rate*m)
    x=f/a["worst_rc_pole_hz"]
    wave=(np.sin(phase)-x*np.cos(phase))/(1+x*x)
    for _ in range(3):
        acc=np.cumsum(np.r_[0.,wave])
        wave=(acc[m:]-acc[:-m])/m
    times=np.arange(count)*m
    design=np.column_stack([np.sin(phase[times]),np.cos(phase[times])])
    coeff=np.linalg.lstsq(design,wave[times],rcond=None)[0]
    loss=-20*math.log10(math.hypot(*coeff))
    estimate=a["estimated_band_loss_db"]
    if abs(loss-estimate)>.002 or loss>s["max_loss_db"]:
        raise ValueError("理想数字滤波时域复算不一致")
    return dict(model="稳态一阶差分 RC 正弦叠加三级滑动平均，64 倍过采样近似",
                frequency_hz=f,loss_db=loss,calculated_db=estimate,samples=count,
                tolerance_db=.002,measured=False,passed=True)


def bench_sheet(output,plan):
    s=plan["spec"]
    with (output/"bench.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["项目","台架条件","设计目标或判定方式","实测值","数据文件","状态"])
        def row(*values):w.writerow([*values,"","","待实测"])
        row("断电通断","插座逐个插拔，核对线束与插头触点","焊盘 1 RLD、2 正、3 负，无相邻短路")
        row("电源","限流供电，断开 USB 和充电输入","按器件规格核对 3.3 V、5 V、参考及纹波")
        for i in range(1,6):
            row(f"J{i} 极性与余量",f"隔离模拟器 ±{s['peak_mv']} mV，偏置两极性 {s['offset_mv']} mV","通道正确，无反相或削顶")
            row(f"J{i} 带边",f"等幅低频基准与 {s['bandwidth_hz']} Hz 正弦对比",f"衰减 ≤ {s['max_loss_db']} dB")
            row(f"J{i} 噪声与串扰","输入短接及仅相邻通道激励，分别切换升压与无线","记录输入等效 RMS、50 Hz 谱线、通道隔离度，限值待定")
        row("采样","逻辑分析仪核对 DRDY 和 SPI 帧",f"每通道 {plan['adc']['rate_sps']} SPS，216 位全帧，无丢帧")
        row("温升",f"环境 {s['ambient_c']} °C，电池 {s['battery_max_v']} V，负载 {s['rail_load_ma']} mA",
            f"记录稳态壳温及推算方法，LDO 结温目标 ≤ {s['max_junction_c']} °C")
        row("工艺","开短路、焊接、机械干涉、插拔和试产良率","结合实际供应商 DFM 和试产记录复审")

