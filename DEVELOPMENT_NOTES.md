# 模拟前端设计 Agent

## 默认交付完整板卡设计

日常画板默认包含使用接口、主供电、装配、通信、调试及验收资料。内部回归工程与用户交付目录分开。设计导出、数字仿真和实物验收分项记录。

**AIR8-N 空气超声成像主板**　[交付包](out/AIR8-N-交付.zip) · [接线、装配与验证](out/AIR8-N5/report.html) · [原生工程](out/AIR8-N5/eda/AIR8-N-7c8abb3a.eprj3) · [实际内层铜区](out/AIR8-N5/planes.svg)

按 [需求文件](examples/air8.json) 复现时，用新的输出目录执行 `python agent.py --spec examples/air8.json --out out/AIR8-build`。需使用嘉立创 EDA 专业版 CLI、NumPy 和 Numba。生成后在输出目录的 fpga 下运行 `python build.py --sim` 生成新配置对应的位流，所需工具见报告。回归测试执行 `python -m unittest -v`。MCXN947VKLT 与 FPGA 直接焊在主板上。运行 neutron/model.py 并按 [Neutron 说明](firmware/neutron/README.md) 编译。NPU 目标模型与完整 MCU 固件分开验收。声学性能、视频兼容性和供电温升需上板确认。

通用传感器拓扑可通过 [sensor_contract.py](sensor_contract.py) 声明板载器件、必连端点、时钟与数据吞吐预算和局部摆放约束。可参考 air8_npu.contract 的数据结构。原理图设计、布局校验和 PCB 回读使用同一组规则。新拓扑仍需独立的输入模型、电路搜索和工艺检查。运行 `python -m unittest -v` 后，将测试记录保存为输出目录下的 tests.txt，用 `python air8_release.py 输出目录 新交付包.zip` 核验 NPU、FPGA、板内连接和导出物，生成带 SHA256 清单的交付包。

从负载、信号、环境与制造要求出发，先搜索可行电路，再生成原理图和 PCB。ECG、EMG5、PT100 和光电板保留作回归与参考。新要求不必先归到这四类。**仅限非人体台架，软件验收不代表实测达标或量产放行。**

[查看四种新信号链的验证结果](out/network-review.html) · [自然语言需求示例](examples/network-brief.txt) · [工具注册与扩展](topologies.py)

## 自动板框与紧凑度验收

没有指定宽高时，Agent 会检查拓扑是否给出板框面积上限、封装占比下限和最大连续留白上限。带独立电源区时还需单独限制电源区留白。查验以原始输入为准，不能将生成器内部的默认值当成用户要求。明确指定的尺寸保持不变。检查见 [packing.py](packing.py)、[layout.py](layout.py) 与 [回归测试](test_packing.py)。

[脑电板紧凑布局搜索](eeg_compact.py) 在整板内按组重排接口、安装孔、充电器、升压器和稳压器。先检查封装、孔位、避让与紧凑度，再按面积、电源区留白排序。搜索结果记录在 design.json 的 floorplan_search 中。只有入选方案执行原生布线和导出检查。USB-C 与 DC 版 C 的目标分别为面积 ≤2650 / 2950 mm²，封装占比 ≥35% / 39%。电源区最大连续无器件矩形 ≤65 mm²。新版安装孔已重新布置。

生成后用编辑器实际坐标复算，结果在 packing-check.json 中。留白指封装外框和安装孔禁放方框以外、两边均至少 4 mm 的最大轴对齐矩形。该值可能含走线，不能直接视作可放器件面积。输入扇入区保留给 16 条敏感线。封装占比沿用每种板型的既有禁放圆面积口径。新增自由尺寸板型必须提供相应封装数据、上下界和实际坐标回读，显式指定机械尺寸的旧板型仍保留原有布局验证。

## 板载电源与电池选择

[供电模型](onboard_power.py) 读取负载电源轨、平均电流、峰值、工作温区、目标续航和使用方式。[电源域](power_domain.py) 将入口、保险丝、保护、PowerPath、充电电流和定时设定、升压及两个 LDO 放在 EEG 主板右侧。电池包外接 J5。每种设计独立生成一个含原理图和 PCB 的立创工程，保留完整 eda 目录。

| 复现输入 | 自动选择 | 检查报告 |
| --- | --- | --- |
| [移动脑电模拟器](examples/eeg8-usb.json) | USB-C 5 V 专用隔离适配器和带保护 1S 锂电池 | [USB 版](out/EEG8-USB-C/report.html) |
| [固定工位脑电模拟器](examples/eeg8-dc.json) | 6 V 中心正圆口和带保护 1S 锂电池 | [DC 版](out/EEG8-DC-C/report.html) |
| [微功耗 NTC 分压](examples/coin-ntc.json) | CR2032 座，取消外供和充电功能 | [纽扣电池版](out/Coin-NTC-A/report.html) |

```powershell
python agent.py --spec examples/eeg8-usb.json --out out/USB-next
python agent.py --spec examples/eeg8-dc.json --out out/DC-next
python agent.py --spec examples/coin-ntc.json --out out/Coin-next
python -m unittest -v
```

供电规格 power 需要 use（portable、fixed、micropower）、runtime_h、charge、human_connection。port 与 battery 缺省为 auto。显式适配器电压优先于移动或工位偏好。支持的板载组合由拓扑限定，两个脑电样例各使用一种入口。普通 CR2032 一律禁止充电。平均及峰值电流可上调，不能低于板载负载下界。低功耗样例按宽压原始电池轨、平均 ≤0.15 mA、峰值 ≤0.20 mA 筛查。除上述两种拓扑，其他板型须先新增相应供电拓扑和验证，不能直接套用。旧 eeg8 规格省略 power 时保留外部双电源版本。

充电设计需匹配 4.20 V 电芯包、独立保护、10 kΩ B3435 热敏电阻和正确接线。采用 [BQ24074](https://www.ti.com/lit/ds/symlink/bq24074.pdf) 分配系统与充电电流。检查 power.json 中的估算、余量和淘汰记录。USB-C 版只接专用电源，不提供通信或高压 PD。外部适配器、串口、示波器和 SWD 共地。**所有版本均禁止接人体，纯电池模式也不具备医疗隔离。** 纽扣电池需另配防误吞电池仓。所有版本需实测后再评估是否投产。

布线器先布输入与控制区，再以 0.05 mm 网格布置电源区，继承相邻过孔禁布范围。对照原生走线、Gerber、飞针、钻孔与编辑器回读，核验敏感输入与电源入口、充电及升压域的跨层距离。SW、FB 及差分输入禁止换层。低噪声稳压后的供电进入芯片区，另查内层覆铜边界及输入净距。报告分别列出电气估算、版图与制造证据、实物验证项目。新建本地器件以 P_ 标识，需核对厂商图纸、采购型号和样件。

## EEG8 脑电模拟器采集板 · 外部双电源兼容版

`python agent.py --spec examples/eeg8.json --out out/EEG8-next`

使用未占用的输出路径。可加 `--no-eda` 仅运行模型。输入规格见 [eeg8.json](examples/eeg8.json)。[计算器](eeg.py) 根据差模峰值与直流偏移、共模端点、每端源阻、通带、采样率及环境上限筛选增益、RC 和输出速率。固定接口为 8 对有源差分模拟器输入、外部稳压 5 V 和 3.3 V、USART3 与 SWD，启动由命令控制。仅供模拟器台架使用，禁止连接人体。没有随板固件。

[eeg_layout.py](eeg_layout.py) 描述 56 × 40 mm 四层板与分区原理图，[eeg_route.py](eeg_route.py) 按焊盘顺序扇入并在双外层布线。第二层地，第三层分别给模拟和数字电源铺铜。无外加偏置反馈，模拟器负责共模与回路。按 [TI 手册](https://www.ti.com/lit/ds/symlink/ads1299.pdf) 和 [ST 手册](https://www.st.com/resource/en/datasheet/stm32f405rg.pdf) 建立两颗 64 引脚器件。离线 `eeg_forms.zip` 从紧凑 ECG 的通用文件结构提取空图纸设置、基础符号及图元字段模板。[本地器件生成器](eeg_library.py) 重新分配标识、引脚和焊盘，未继承旧板网表、板框、器件布局、布线或铺铜。编辑和检查通过官方 CLI 的 schematic.js、pcb.js 和 reopen.js 执行。

查看输出的 `report.html`、`assembly.svg` 及 `eda` 中的工程。应完整保留 `eda` 目录。工程使用本地封装，保留 ATTRMATCHCODE 提示，物料属性和坐标核验不替代下单前的封装、方向与实物复核。程序不写入用户已有工程。回归用 `python -m unittest -v`。

## 从新需求开始

自然语言例子见 [电平监测需求](examples/network-brief.txt)。已配置支持工具调用的模型时，使用 `python agent.py --brief examples/network-brief.txt --model <模型名> --out out/level-01`。模型只提交结构化参数。没有模型也可以直接用 JSON。每次都指定一个新目录，运行完整流程需要匹配的 LCEDA 专业版和系统库。

```powershell
python -m pip install -r requirements.txt
python agent.py --tools
python agent.py --spec examples/network.json --out out/level-estimate --no-eda
python agent.py --spec examples/network.json --out out/level-02
python agent.py --spec examples/network-active.json --out out/gain-01
python -m unittest -v
```

[无源规格](examples/network.json)要求 0～5 V 输入衰减到记录仪范围并抑制 2 kHz。[有源规格](examples/network-active.json)要求低频放大约两倍并抑制 5 kHz。两例均只给目标、接口和边界，未指定电路顺序或料号。实际工程检查见 [无源报告](out/general-check-02/passive/report.html) 和 [有源报告](out/general-check-02/active/report.html)。

### 可组合的模拟网络

- `drive` 为 `voltage` 或 `current`。相应的 `bias` 和 `amplitude` 用 V 或 A，分别代表直流偏置和单音峰值。电压源串联内阻，电流源并联内阻。输出接纯电阻。每个 `targets` 元素限定一个频点的幅值增益，电压输入用 V/V，电流输入用 V/A。0 Hz 代表直流。至少有一个非零增益下限。
- `source_ohm` 和 `load_ohm` 可填数值或递增的双元素数组。范围取两端与中点，彼此交叉，再与元件容差组合核算。`hz` 也可给区间，每段抽查 9 点，起点为直流时等间距，否则按对数取点。标称曲线取源和负载中点。参见 [电流转电压](examples/network-current.json) 和 [交流耦合](examples/network-ac.json)。
- `structures` 用 `["auto-passive"]` 自动搜索无源网络，或 `["auto-active"]` 搜索含运放的网络。允许两种接口时可同时列出。自动模式组合至多两节 RC、可选电流输入负载和一个有源级，搜索至多四个信号阻容。也可提供结构字符串，如 `["CrRc","Rrc","RcA"]`。大写 R、C 串入主链，小写 r、c 从当前节点接地，A 是同相放大，B 是跟随器。显式结构最多四级主链，每节点至多两条支路，共至多五个信号阻容。每个有源级另配去耦。
- [计算器](network.py) 从负载向前递推复导纳，再向后算各节点电压和损耗。先筛标称，再核对独立容差端点。按最小相对裕量、功耗和结构长度排序，逐个尝试不同封装布局。原始搜索统计和淘汰原因见 `design.json` 的 `search`。结构搜索受料库和模型限制，无解仅说明当前范围没有通过的候选。
- `theta_c_w` 是输入的整板总耗散到热点的等效热阻上界假设。按最高环境温度加总耗散乘热阻检查，另限热点 70 °C。运放按 [TI OPA320 数据手册](https://www.ti.com/lit/ds/symlink/opa320.pdf) 的 DBV 热参数和静态电流作初筛，要求稳压 3.3 V ±3%。实际热阻需结合铜面积、外壳和通风复核。理想运放、分立频点和容差角点无法证明连续频带、稳定性、失调、噪声、瞬态或极限温升。估算假设和实测计划见报告与 `bench.csv`。
- [布局编译](network_layout.py) 支持宽 30～100 mm、高 28～90 mm 的双层矩形板，四个 Ø3.2 mm 孔内缩 4 mm，具体可行尺寸还取决于主链。J1、J2 的 2 脚传信号，端部其余脚接地，有源板 J2.1 为供电。程序核对主链直连、反馈和旁路位置、原生网表、复开、DRC、阻容实际库值、BOM、孔位、贴装和 Gerber，按项目工艺检查线距、环宽和输入至电源走线投影距离。没有 ADC 或固件时不生成相应文件。

### 从本地工程提取器件

系统库不可用时，`AFE_COMPONENT_POOL` 可以列出多个已核对的双层单板工程，Windows 下用分号分隔。只指定可信的本工具生成目录，勿与 `AFE_COMPONENT_CACHE` 同时使用。首个目录提供图框和板层设置，其余目录可补充料号。程序按实际读回的供应商料号、符号类型及方向匹配，为每个实例分配新标识，保留器件出处和原理图摘要。新工程不沿用原网络、焊盘连接、布局、走线和铺铜。仍需启动本机编辑器做原理图连线、PCB 导入和检查。缺少需要的器件或方向时会停止。

```powershell
$env:AFE_COMPONENT_POOL = 'out/general-check-02/passive;out/general-check-02/active'
try {
    python agent.py --spec examples/network-current.json --out out/current-01
} finally { Remove-Item Env:AFE_COMPONENT_POOL }
```

### 复核任意数量的工程

`python review_cases.py out/check-01.html general-check-02/passive general-check-02/active` 可在新文件中汇总工程目录，路径相对于汇总页。可组合不同数量、不同功能的工程。对采用双层交付流程的工程，先检查交付摘要与复开记录，按当前计算器重新核算原理图、板图和约束，再检查实际导出物。输入文件发生变化、复算不一致或文件缺失时停止。心电和肌电工程保留各自的历史检查口径。汇总程序只读取现有工程，未启动新的编辑器会话。

### 扩展到新的器件和板型

在 [topologies.py](topologies.py) 中登记受维护的 `Topology`。字段可用数值说明或嵌套的 JSON Schema，计算和交付函数由本地 Python 提供。`--tools`、`--brief` 和 `--spec` 共用注册项。外部模型与规格文件不能执行脚本。新功能需要补齐相应的电气及热模型、器件和封装证据、网络和布局约束、工艺核查、可行及越界测试。无法建模的要求需明确指出，禁止静默放宽。当前不支持由命令行自动发明任意器件模型、层叠、开关电源或高速数字接口。

## 参考板与回归

## PT100 和光电采集

本次交付从 [对比页](out/Precision-Boards/index.html) 进入，点击板图查看编辑器重开截图。各板的 `eda` 目录包含一个可编辑的 `.eprj3`、板图、原理图、配置和库数据。请保留完整目录结构。旧工程、未通过项和迭代目录均留在原位置，交付目录只包含通过验收的四块板。

| 规格文件 | J1 输入和目标 | 自动选型 | 板框 mm |
|---|---|---|---|
| pt100.json | 四线 PT100，−30～120 ℃，50 Hz 陷波 | MAX31865，402 Ω 比率参考 | 49 × 35 |
| pt100-wide.json | −50～200 ℃，60 Hz，峰值电流上限 3.7 mA | 499 Ω，偏置占空比下降 | 51 × 36 |
| photo.json | 外接 BPW34，0～1 µA，直流至 10 Hz | OPA320，1 MΩ 并联 2 nF，ADS1115 | 54 × 35 |
| photo-wide.json | 0～3.5 µA，直流至 30 Hz | 330 kΩ 并联 1 nF | 56 × 36 |

- 输入边界见 `pt100.BOUNDS` 和 `photo.checked_spec`。矩形板支持 PT100 宽 49～51 mm，光电宽 54～56 mm，高均为 35～36 mm。四个直径 3.2 mm 的安装孔距相邻两边各 4 mm，半径 3.6 mm 内禁放。改变参数后需重新跑全流程。未覆盖任意壳体、任意孔位、不同层叠和其他主控。
- PT100 采用间歇偏置和四线比率转换。光电板测反偏光电二极管的电流，光源用低功率 LED。J1 温度板依次为 F+、S+、S−、F−，光电板为 K、A、屏蔽。光电流和照度需通过探头和光路标定换算。选型假设、额定值、温漂、噪声与误差分项见每块板的报告及官方数据手册链接。
- J4 为 5 V ±5%、地、B、A，外部供电限流 180 mA。两端各接外部 120 Ω 终端，短线共地。电源与总线隔离由台架提供，板上没有电气隔离，未通过工业浪涌、EMC、环境或长期可靠性试验。信号输入仅限规定的无源探头。J5 的电压脚仅作调试参考。
- 每个目录的 [固件说明](firmware/README.md) 包含烧录、协议和读数方法。地址 1，19200，8N1，功能 04。两板同地址，默认分开接入。温度采样调度 505.5 / 1011 ms，光电 ADC 单次转换设为 860 SPS，固件目标间隔 3.1 ms，约 323 次/s。实际转换率、有效数据率、时基、误差和噪声均待验证。不同 R1 的固件不能互换。
- 固件使用授权 Arm Compiler 6.16 构建。设置 `ARMCLANG_BIN` 指向包含 armclang、armlink、fromelf 的目录，也可使用 PATH。完整环境需 Windows、Python 3.12、运行中的嘉立创专业版 4.1.128 半离线客户端和匹配的 `lceda-pro`。Unicorn 对链接镜像执行指令级仿真及模拟总线，用 pyserial 读实板。没有 Unicorn 时仿真字段为空。

### 复现与模型集成

```powershell
python -m pip install -r requirements.txt -r requirements-instrument.txt
python agent.py --tools
python agent.py --spec examples/pt100.json --out out/estimate-01 --no-eda
python agent.py --spec examples/pt100.json --out out/rt-01
python agent.py --spec examples/photo.json --out out/pd-01
python agent.py --spec examples/pt100-wide.json --out out/rt-02
python agent.py --spec examples/photo-wide.json --out out/pd-02
python -m unittest -v
```

每次使用空缺的新输出路径。默认通过嘉立创系统库检索精确料号，网络不稳定时可用下面的本地组件路径。此路径只读取匹配的既有工程，为新工程重建标识、器件位置、连接、分区、板框、钻孔、走线及铺铜。新文件直接写入交付目录，在编辑器中独立打开、校验、导出、关闭与复开。料号、方向或引脚网络变化时拒绝复用。仅使用自己信任的单板单页工程。请顺序执行，减少窗口和库请求超时。

```powershell
foreach ($case in 'pt100','pt100-wide','photo','photo-wide') {
    $env:AFE_COMPONENT_CACHE = "out/Precision-Boards/$case"
    try {
        python agent.py --spec "examples/$case.json" --out "out/replay-01/$case"
        if ($LASTEXITCODE -ne 0) { throw "检查输出 $case" }
    } finally { Remove-Item Env:AFE_COMPONENT_CACHE }
}
```

`--tools` 导出注册的计算工具和独立批准工具。模型从 `examples/*-brief.txt` 提取有单位的数值，计算工具返回候选、ADC、热设计、孔位和检查摘要。失败后旧候选失效，缺参须补齐，不可自行放宽指标。JSON 复现可按字段集合唯一判型，建议保留 topology。模型只负责规格提取和选择，EDA 和验证由本地工具执行。请对照原需求审核 `design.json`。配置授权服务时可用下文自然语言入口并把 brief 换成 pt100 或 photo。此次通过了本机 HTTP 模拟服务的工具协议、失败恢复及失效候选拒绝，未运行真实 DeepSeek 或其他云模型。

- `--no-eda` 只检查计算与布局计划。用 `examples/pt100-impossible.json` 或 `examples/photo-impossible.json` 替代正常规格会在创建工程前拒绝。工具从有限料库选择，拒绝仅适用于当前器件和拓扑。
- `layout.py` 与 `compact.py` 验证二维主链、装配外接框、安装圈、阻容阵列、去耦、反馈及线长。PT100 的 SPI 与 RX 走指定跨层路径，DIR 锁定顶层。光电高阻反馈在顶层闭合，检查跨层走线投影。外接框来源和取整值见 `envelopes.py`，不包括插头线束弯曲半径。走线投影不等价于电磁仿真。
- `process_audit.py` 用实际 Gerber、DRL、钢网、飞针和原生网络核对工艺。XH 钻孔与铜盘中心导出差约 0.00007 mm，按类型与 0.0002 mm 内最近中心匹配，单侧环宽减去全部偏心。设计按双层 FR-4、1.6 mm、外铜 1 oz 筛查，下单参数和 DFM 需厂商确认。严格格式检查仅按精确诊断补缺失的偏好和显示字段，原始检查及变更保留。
- `release.json` 的 verified 表示设计和软件交付通过，实测字段留空，production_released 保持 false。先复制 `bench.csv` 再填写真实记录，保留原文件用于摘要核对。供电、稳态温升、标准电阻、暗噪声、过冲、误差、故障和总线串扰需按表验收。建议先测 PT100 误差和宽量程光电板的稳压器温升。
- `sensor_review.py` 接受新输出文件夹、包含两个 D3 目录的旧验证根目录及四个新案例路径，顺序同上表。它重新核对交付摘要、当前计算、原生检查记录和制造导出，再生成同尺度对比页。历史 D3 原始报告未改动。

## 肌电与心电样例复现

本机验证环境为 Windows、Python 3.12.4、嘉立创 EDA 专业版 4.1.128 半离线模式。要求 `lceda-pro` 可用，系统器件库能检索到指定料号。完整工程包括 `eda` 内的工程入口、原理图、PCB 和配置，需整目录保留。每次指定一个新的输出路径。

```powershell
python -m pip install -r requirements.txt
python -m unittest -v
python agent.py --spec examples/emg5.json --out out/my-emg
python agent.py --spec examples/emg5-offset.json --out out/my-offset
python agent.py --spec examples/emg5.json --out out/calc-only --no-eda
```

自然语言入口使用 [DeepSeek 工具调用](https://api-docs.deepseek.com/guides/tool_calls/)。本机设置环境变量 `DEEPSEEK_API_KEY` 后可执行下列命令。只提交需求文本、工具定义和计算结果给服务端。API 密钥从进程环境读取。工具回合中的推理字段仅在会话内回传。没有密钥时仍可运行上面的 JSON 复现路径。

```powershell
python agent.py --brief examples/emg5-brief.txt --base-url https://api.deepseek.com --model deepseek-flash --out out/my-deepseek
```

模型负责提取规格、解释失败并选择候选。Python 工具执行约束计算、布局检查与走线求解，官方 CLI 脚本执行原理图编辑、PCB 导入、放置、布线、铺铜、检查、导出和复开。自然语言解析仍需核对 `design.json` 中的规格。测试覆盖模拟工具调用和失败后重新选择，未用真实密钥验证模型服务。

将同一输出根目录下的多个已验收工程汇总成离线网页，可用 `python review_cases.py out/index.html my-emg my-offset`。参数中的目录相对网页所在位置。

## 五路直连 Rev C

| 示例 | 矩形板框 | 最大绝对偏置 | 450 Hz 损失上限 | 自动选择 |
|---|---|---|---|---|
| emg5 | 60 × 80 mm | 100 mV | 0.5 dB | PGA 12、2 nF、8000 SPS |
| emg5-offset | 64 × 85 mm | 200 mV | 0.139 dB | PGA 8、1 nF、8000 SPS |

- 输入字段以 JSON 样例为准，含差模峰值与偏置、共模窗口、每臂源阻抗、带宽、衰减、最低采样率、宽高、电池上限、负载及 LDO 热边界。支持宽 60–100 mm、高 80–100 mm 的矩形。五个插座间距固定 10.922 mm，中心对齐，前端伸出约 2.45 mm。安装孔直径 3.2 mm，左右边距各 4.064 mm，上排距顶边 3.683 mm，下排距底边约 20.19 mm。暂不支持用户任意指定孔坐标、异形外壳或更换主芯片。0805 已满足尺寸，没有启用 0603 降级。
- 本地 `emg_seed.zip` 内含用户设计派生的原理图和板层设置，限项目内部使用。默认无需访问原工程。显式设置 `EMG_TEMPLATE` 时可从经哈希核对的原工程目录重建相同底稿。导入前断言元件、走线、过孔为空。P4 的十个输入支路均用实际导线连接，原理图 71 个网络须与 `emg_nets.json` 一致。旧软排线输入已移除。插座 1 经 R26 接 RLD，2 接正端，3 接负端。先核对实物触点及线束，严禁将参考端接地。
- `emg_floorplan.py` 维护 90 个位号中的主控布局，`emg.py` 生成五路滤波和连接器位置。`emg_router.py` 用焊盘几何构造 20 个敏感网络的顶层路径，保留内层 GND、3.3 V，优先处理晶振、基准、反馈、去耦和关键电源，再用双面网格搜索布线。板面简化丝印，`assembly.html` 可按位号和通道定位。完整铜长含插座重复焊盘分支，滤波后长度差另计。
- [ADS1298 数据手册](https://www.ti.com/lit/ds/symlink/ads1298.pdf) 为配置复核依据。模拟器电源模型假定 3.3 V、2.4 V 参考，仅覆盖电池供电与关闭充电时的 LDO。信号模型使用每臂 2.2 kΩ，电阻和电容分别按 +1% 和 +10% 校核，估算差分 RC 与 sinc³ 衰减。`simulation.json` 以理想 RC 稳态正弦及三级滑动平均复算。实际滤波模式、参考设置、时钟精度、抗混叠、SPI 帧与整板热行为需要样机确认。`adc-config.json` 是参数建议，不含主控固件。
- 原工程若干文字与属性不一致，按图中标注采用 R7/R11 22 Ω、R12 1 MΩ、R14 10 Ω、U2 10 µH。请对照原物料及实物。U3 的 EN 接 VOUT，按 [PW5100 数据表](https://unagidojyou.com/document/2023/03/PW5100_Datasheet_www.pwchip.com%28PW33%29.pdf) 复核器件版本和启动条件。46 个登记的未接脚保留原理图提示，包含复位、未用输入和 USB 外壳。充电热设计、接口静电防护、器件批次和插拔承力均需进一步评估。

## 交付与放行

先打开 `report.html`。检查 `eda-check.json`、`pcb-check.json`、`reopen-check.json`、`format-check.json`、`manufacturing-check.json` 和 `copper-check.json`。导出文件会在最终验收之前出现，失败目录中的文件不可作为投产依据。成功的肌电工程带 `release.json` 与 `sha256.json`。软件核验覆盖原生网表、DRC、飞线、尺寸、孔位、贴片角度、料号比对、过孔与钢网开窗筛查。与板厂确认 DFM，按 `bench.csv` 留存真实波形、热测试和试产结果，再决定是否放行。程序不会自动下单或声明量产合格。

## 心电 Agent

使用支持工具调用的 OpenAI 兼容模型。通过环境变量 `OPENAI_API_KEY` 配置密钥，`OPENAI_BASE_URL` 可指定兼容服务的 API 基地址。自然语言输入会发送给所配置的模型服务，样例只包含台架规格。

```powershell
python agent.py --brief examples/ecg-compact-brief.txt --model <模型名> --out out/ecg-agent
python agent.py --spec examples/ecg-compact.json --out out/ecg-compact-copy
python agent.py --spec examples/ecg-compact-wide.json --out out/ecg-compact-wide-copy
```

省略板宽和板高时，ECG 默认采用 36 × 26 mm，四个 Ø3.2 mm 安装孔的中心距为 28 × 18 mm。指定外形时须同时提供两维。紧凑版支持 36–38 × 26–27 mm，按封装、间距和布线核验。旧样例 `ecg-simulator.json` 和 `ecg-wide.json` 明确要求大板，仅用于复现指定外形。紧凑版在生成前和编辑器读回后检查板面积上限 1030 mm² 和可用面积封装占比下限 16%。可用面积扣除四个安装禁放圈，封装按本体与焊盘外接矩形统计。布局与工艺结果分别见 `layout-check.json` 和 `process-check.json`。

后两条命令是离线复现入口，使用同一个确定性设计器。宽版样例同时改变了差分偏置上限、低通目标和板框尺寸。每次使用新的输出目录。打开输出目录中的 `report.html` 浏览指标、BOM 和工程。首版心电链路可在器件库里选择 INA333 的增益电阻、OPA320 二级增益、滤波电阻和电容，以及 ADS1115 的量程和采样配置。偏置由分压和缓冲得到，ADS1115 差分测量调理输出相对偏置的变化。

| 环节 | 样例结果 |
| --- | --- |
| INA333 差分输入与一级放大 | 6 倍，包含最大输入直流偏置时，名义输出范围 0.72–2.58 V |
| 隔直与二级放大 | 高通拐点约 0.48 Hz，二级约 26.6 倍，总增益约 159.8 倍 |
| 偏置与输出低通 | 1.65 V，低通拐点约 40.8 Hz |
| ADC | AIN0–AIN1，±1.024 V，单次转换，250 SPS 配置，触发字 0x87A3 |

以上是名义计算。单次转换的启动与轮询有开销，实际采样间隔以记录的时间戳为准。原理图供台架心电模拟器测试用。输入回路、恢复时间、抗混叠、噪声与增益误差待硬件验证。

`board_width_mm` 与 `board_height_mm` 为矩形 PCB 外形，当前布局支持 50–80 mm × 36–60 mm。布局沿输入、模拟放大、采样和数字接口分组；四个直径 3.2 mm 的安装孔距相邻板边各 4 mm。Agent 用嘉立创 CLI 同步原理图与 PCB，核对网络，再运行布线和 PCB DRC。报告保留未布连线和 DRC 结果，通过路由、零未布连线和 PCB DRC 后才尝试导出 Gerber 与贴片坐标。

在原理图上，输入、差分放大、滤波与后级放大、ADC、偏置及去耦各有明确范围。信号主线用实际导线连接。PCB 将输入、放大、滤波、ADC 与 I²C 沿同一布置带排列，偏置电路放在主链下方。生成器核对了位号归属、信号顺序、关键器件距离与安装孔禁放范围。实际摆放坐标、优先网络的线长以及底层地铜的重建结果均记录在 PCB 报告中。新增板型接入出板流程时须提供同样的布局约束。

Rev B 根据封装实际引脚方向摆放 INA333、OPA320 和 ADS1115。六条主信号路径先按焊盘坐标在顶层以 45° 转折生成并锁定，自动布线只补其余分支和网络。平台完成布线后，再用锁定走线的实际坐标核对六条路径的连通性。丝印使用统一朝向、可追溯到器件位号的位置和两端接口引脚标签。布局依据 [TI 仪表放大器布板建议](https://e2e.ti.com/blogs_/archives/b/precisionhub/posts/how-to-layout-a-pcb-for-an-instrumentation-amplifier)。

制造文件检查会从 Gerber 和钻孔文件读回板框、孔径和孔位，并将坐标文件中的位号与 PCB 交叉核对。嘉立创 4.1.128 为此样板生成的 PCB 文件会触发严格格式检查中的字段提示，详情保存在 `pcb-format-check.json`；同一工程可在官方客户端重新打开并再次执行 PCB DRC。

上述验证用于产生可审阅的样板工程。量产验收还包括板厂工艺复查、器件供货和封装确认，以及样板的电气性能、温升和生产测试。

将 `adc_capture.py` 和生成的 `adc-config.json` 复制到支持 MicroPython 的台架控制器，向 `samples(i2c, profile, count)` 传入已按控制器引脚初始化的 `machine.I2C`。返回值包含时间戳、带符号 ADC 码和换算后的差分电压。

## 通用电压链复现

在嘉立创 EDA 专业版桌面客户端打开半离线模式。确认 `lceda-pro` 在 PATH 中，再执行：

```powershell
lceda-pro doctor
python afe.py examples/pressure.json --out out/pressure-demo --eda
python afe.py examples/ecg-replay.json --out out/ecg-demo --eda
python afe.py examples/temperature.json --out out/temperature-demo --eda
python -m unittest -v
```

每次指定一个新的输出目录。去掉 `--eda` 可只运行规格核算。脚本只在自己启动的隐藏会话里生成工程。会话关闭后，把本次新建的工程转移到 `out/<案例>/eda/`，保留这一份。生成后可双击该目录下的 `.eprj3`。旧电压链入口目前仍仅用于复现原理图。

- `design.json` 包含输入规格、所选料号、名义 RC 响应、ADC 量程与采样配置。
- `eda-check.json` 包含期望连接、EDA 读回的网表和原理图规则检查结果。脚本逐项核对器件料号和引脚网络。规则检查中，U1 的 ALERT/RDY、AIN2、AIN3 悬空是预期结果。

## 旧电压链支持的电气范围

单通道，3.3 V 供电，ADS1115 后端。电压输入支持单端或差分，源阻抗每端 0–100 Ω。输入字段使用 SI 单位。差分 `min_v/max_v` 是两引脚之差，包含信号和偏置的极值。`common_mode_min_v/common_mode_max_v` 是两引脚电压的平均值范围。单端 `min_v/max_v` 相对于板上 GND。`bandwidth_hz` 是需保留的最高频率。

脚本选择一阶无源 RC、ADC 内部可编程增益和每秒采样数，检查 ADC 引脚电压及增益裕量。RC 结果为名义小信号估算。报告中的输出奈奎斯特频率衰减用于了解候选滤波方案，完整带外抑制、ADC 数字滤波、噪声和精度须另行验证。

| 接口 | 引脚 |
| --- | --- |
| J1 | 1 模拟输入正端，2 差分负端或单端地，3 地 |
| J2 | 1 供电 3.3 V，2 地，3 SDA，4 SCL |

样例参数为合成规格。压力样例假设桥式传感器已由外部电路激励，心电样例用于低阻抗信号回放，温度样例假设模块已输出模拟电压。首版工程用于台架测试。

器件与接口参考 [TI INA333](https://www.ti.com/product/INA333)、[TI OPA320](https://www.ti.com/product/OPA320)、[TI ADS1115](https://www.ti.com/lit/ds/symlink/ads1115.pdf)、[嘉立创专业版 CLI 文档](https://prodocs.lceda.cn/cn/api/guide/cli.html)。
