"""Supply search. All currents in mA, resistances in ohms and temperatures in C."""
from math import isfinite, exp

SCHEMA = {
    "type":"object", "additionalProperties":False,
    "description":"Integrated power only. Dedicated isolated adapter, simulator bench. Auto selects a connector and cell.",
    "required":["use","runtime_h","charge","human_connection"],
    "properties":{
        "use":{"enum":["portable","fixed","micropower"],"type":"string"},
        "runtime_h":{"type":"number","exclusiveMinimum":0},
        "charge":{"type":"boolean"},
        "human_connection":{"type":"boolean"},
        "port":{"type":"string","enum":["auto","usb_c","barrel","none"]},
        "battery":{"type":"string","enum":["auto","cr2032","liion_1s"]},
        "adapter_v":{"type":"number"},"adapter_ma":{"type":"number"},
        "capacity_mah":{"type":"number"},"protected_pack":{"type":"boolean"},
        "pack_ntc":{"type":"boolean"},"min_temp_c":{"type":"number"},
        "peak_ma":{"type":"number"},"average_ma":{"type":"number"},
    }
}
SOURCES = {
    "charger":"https://www.ti.com/lit/ds/symlink/bq24074.pdf",
    "boost":"https://www.ti.com/lit/ds/symlink/tps61085.pdf",
    "dual_ldo":"https://www.ti.com/lit/ds/symlink/tps7a20.pdf",
    "usb":"https://gct.co/files/drawings/usb4125.pdf",
    "coin":"https://energy.panasonic.com/dam/master/pdf/en/datasheet/lithium/CR2032_Datasheet_EN.pdf",
    "enclosure":"https://www.cpsc.gov/Safety-Education/Safety-Education-Centers/Button-Cell-Coin-Battery-Information-Center",
    "pack_review":"https://webstore.iec.ch/en/publication/32662",
    "medical_excluded":"https://webstore.iec.ch/en/publication/2606",
}

def validate(p):
    if not isinstance(p,dict) or not set(SCHEMA['required'])<=p.keys()<=SCHEMA['properties'].keys():
        raise ValueError('供电规格字段缺失或未知')
    for name,v in p.items():
        field=SCHEMA['properties'][name]
        if field['type']=='number':
            if type(v) not in (int,float) or not -100<=v<=1e7 or (name!='min_temp_c' and v<=0):
                raise ValueError('无效供电数值 '+name)
        elif field['type']=='boolean':
            if type(v)!=bool:raise ValueError('供电字段须为布尔值 '+name)
        elif v not in field['enum']:raise ValueError('不支持 '+name)
    if p['human_connection']:
        raise ValueError('不支持人体连接。电池、充电口、SWD、串口及示波器地均不构成人体隔离')
    if p.get('battery')=='cr2032' and p['charge']:
        raise ValueError('一次锂电池 CR2032 禁止充电')

def gate(name,value,limit,unit,source,minimum=False):
    margin=value-limit if minimum else limit-value
    if not isfinite(margin) or margin<0:
        raise ValueError(f'{name} {value:.5g} {unit} 超出边界 {limit:.5g}')
    return dict(name=name+(' ≥' if minimum else ' ≤'),value=value,limit=limit,unit=unit,
                source=source,margin=margin,domain='thermal' if unit=='°C' else 'power')

def select(p, *, rails, avg_ma, peak_ma, ambient_c):
    """rails identifies the actual load interface, not a value inferred from the application name."""
    validate(p)
    avg=p.get('average_ma',avg_ma)
    peak=p.get('peak_ma',max(peak_ma,avg))
    if not 0<avg_ma<=avg<=peak or peak<peak_ma or not isfinite(peak):
        raise ValueError('不能降低板级负载预算，平均电流须小于等于峰值')
    low=p.get('min_temp_c',10)
    if not 0<=low<=ambient_c<=60:raise ValueError('温区超出模型')
    battery=p.get('battery','auto')
    port=p.get('port','auto')
    result=dict(request=p,load=dict(rails=rails,average_ma=avg,peak_ma=peak),
                ambient_c=[low,ambient_c],onboard=True,sources=SOURCES,hardware_qualified=False)
    if not p['charge']:
        if battery=='liion_1s' or port not in ('none','auto') or set(p)&{'adapter_v','adapter_ma','protected_pack','pack_ntc'}:
            raise ValueError('一次电池方案仅支持无外部供电和无充电路径')
        if rails!='raw_2V_3V3' or p.get('capacity_mah',225)!=225:
            raise ValueError('CR2032 无法直接满足指定电源轨或容量')
        # Conservative project screening limits, not cell vendor pulse guarantees.
        hours=225*.55/avg
        gates=[gate('CR2032 持续电流',avg,.15,'mA','项目降额'),
               gate('CR2032 峰值',peak,.2,'mA','不使用脉冲放宽'),
               gate('电池末端负载电压',2.2-peak*.2,2,'V','末端 2.2 V，内阻预算 200 Ω',True),
               gate('最低温度',low,10,'°C','容量估算范围',True),
               gate('最高温度',ambient_c,40,'°C','容量估算范围'),
               gate('估算续航',hours,p['runtime_h'],'h','225 mAh × 55%',True)]
        return dict(result,gates=gates,battery='cr2032',capacity_mah=225,port='none',
                    runtime_h=hours,charge_ma=0,decision='低功耗宽压负载，使用一次纽扣电池，物理取消外部供电及充电支路',
                    safety=['电池仓须用工具开启，避免误吞。严禁外部电压、充电或反灌。仅接浮地高阻测量端。'])
    if rails!='5V+3V3' or battery=='cr2032' or port=='none':
        raise ValueError('充电路径要求 1S 保护包和受支持的板载稳压接口')
    if not p.get('protected_pack',True) or not p.get('pack_ntc',True):
        raise ValueError('拒绝裸电芯及无 NTC 电池包')
    if port=='auto':
        port=('barrel' if p.get('adapter_v')==6 or ('adapter_v' not in p and p['use']=='fixed') else 'usb_c')
    vin=5 if port=='usb_c' else 6
    if p.get('adapter_v',vin)!=vin:raise ValueError('入口与适配器电压不匹配，禁止直入市电或未知 PD 电压')
    supply=p.get('adapter_ma',1000)
    if not 500<=supply<=2000:raise ValueError('使用独立限流 0.5–2 A 适配器')
    # 5 V at Type-C socket ±2%, or regulated 6 V ±3% followed by a reverse diode.
    lo,hi=(4.9-.12,5.1) if vin==5 else (5.82-.55-.12,6.18)
    # 64.9k / 18.2k 0.1% divider. Includes FB bias and 80 mV ripple/wiring target per extreme.
    vmin=1.230*(1+64.9*.999/(18.2*1.001))-.09
    vmax=1.246*(1+64.9*1.001/(18.2*.999))+.09
    efficiency=.79
    batt_v=3.2-.10-.06
    def draw(i,v): return (i+.5)*vmax/(v*efficiency)+1
    run=draw(avg,batt_v); surge=draw(peak,batt_v); external=draw(peak,4.2)+1.5
    ripple=6.5/(4*480000*6.8e-6*.8)
    switch=surge+500*ripple
    tboost=ambient_c+5+(peak+.5)*vmax/1000*(1/efficiency-1)*183.3*1.15
    tldo=ambient_c+5+(vmax-3.201)*peak/1000*187.1*1.15
    gates=[gate('适配器低端',lo,4.63,'V','BQ24074 VIN-DPM 最大值',True),
           gate('高端输入',hi,10.2,'V','BQ24074'),
           gate('升压下限',vmin,5.3,'V','TPS7A20 误差规格',True),
           gate('升压上限',vmax,6,'V','TPS7A20'),
           gate('5 V 总误差',75+20,100,'mV','1.5% 与 20 mV 压降纹波预算'),
           gate('3.3 V 总误差',49.5+35,99,'mV','1.5% 与 35 mV 压降纹波预算'),
           gate('开关管峰值',switch,1600,'mA','TPS61085 最小限流 2 A 降额'),
           gate('单路 LDO 峰值',peak,300,'mA','TPS7A20'),
           gate('升压结温估计',tboost,110,'°C','PW，效率下限是假设，热阻放大 15%'),
           gate('数字 LDO 结温估计',tldo,110,'°C','DBV，全部负载计入数字端'),
           gate('电池包放电',surge,500,'mA','电池包最低持续能力'),
           gate('最低环境温度',low,10,'°C','充电台架',True),
           gate('最高环境温度',ambient_c,40,'°C','充电台架')]
    # Worst TS bias and thresholds. Independent pack protection remains mandatory.
    for temp in (low,ambient_c):
        r=10000*exp(3435*(1/(273.15+temp)-1/298.15))
        gates.extend([gate(f'TS {temp}°C 低端',.97*r*72e-6,.33,'V','NTC 阻值曲线误差 ±3%',True),
                      gate(f'TS {temp}°C 高端',1.03*r*78e-6,2,'V','NTC 阻值曲线误差 ±3%')])
    candidates=[];rejected=[]
    for cap in (400,600,800,1000,1200):
        if p.get('capacity_mah',cap)!=cap:continue
        for resistor in (6800,5600,4700,4300,3900):
            imin=797000/(resistor*1.01); imax=975000/(resistor*.99)
            hours=cap*.75/run
            tj=ambient_c+5+(imax*(hi-2.9)+external*(hi-4.2)+hi*1.5)*.001*44.5*1.5
            try:
                checks=[gate('电池续航',hours,p['runtime_h'],'h','电量折算 75%，按最低工作电压',True),
                        gate('充电电流',imax,.5*cap,'mA','要求电池允许至少 0.5C 充电'),
                        gate('输入含同时供电和充电',external+imax,440,'mA','USB500 模式下限 450 mA 预留 10 mA'),
                        gate('充电时长预算',1.3*cap/imin,10*68*.99*36/3600,'h','68k TMR，含 30% 恒压时长预留'),
                        gate('充电结温估计',tj,110,'°C','BQ24074 热阻放大 50%，预留互热 5 K')]
            except ValueError as e:
                rejected.append([cap,resistor,str(e)])
                continue
            candidates.append(dict(capacity_mah=cap,iset_ohm=resistor,charge_ma=890000/resistor,
                                   charge_range_ma=[imin,imax],runtime_h=hours,charger_tj_c=tj,checks=checks))
    if not candidates:raise ValueError('电池容量、续航、适配器余量或充电温升无可行解 '+str(rejected[:1]))
    best=min(candidates,key=lambda c:(c['capacity_mah'],c['charge_ma']))
    return dict(result,**{k:v for k,v in best.items() if k!='checks'},battery='liion_1s',port=port,
                decision='按整板功耗排除一次纽扣电池。优先最小可行容量，再选低发热充电档。'+
                    ('移动使用 5 V USB-C 专用电源' if vin==5 else '固定工位 6 V 中心正圆口'),
                gates=gates+best['checks'],alternatives=len(candidates),rejected=rejected,
                adapter_v=vin,adapter_ma=supply,boost_v=[vmin,vmax],battery_peak_ma=surge,
                system_ma=external,boost_tj_c=tboost,ldo_tj_c=tldo,
                safety=['仅台架模拟器，禁止接人体。USB、串口、调试器与测量仪器共地，电池模式也无人体隔离。',
                        '只允许隔离限流适配器。电池包必须有独立过充、过放、过流、短路与温度保护，10 kΩ B3435 NTC，防呆插头，严禁反接或裸电芯。',
                        '要求电池包接受 4.20 V CC/CV 及 4.23 V 极限，允许 ≥0.5C 充电、≥500 mA 放电。使用容量和温区需按选定电池规格书核实。'])

