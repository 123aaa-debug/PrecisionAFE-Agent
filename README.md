# 窄域量产级板卡端到端自动设计 Agent

面向隔离模拟器台架的精密传感器前端。当前支持五通道肌电主控和单通道心电前端，两者都输出可编辑的嘉立创专业版文件夹工程。**工程通过软件检查后仍处于试制审查阶段。禁止接人体或音频设备。**

## 快速复现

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
python agent.py --brief examples/ecg-brief.txt --model <模型名> --out out/ecg-agent
python agent.py --spec examples/ecg-simulator.json --out out/ecg-demo-copy
python agent.py --spec examples/ecg-wide.json --out out/ecg-wide-copy
```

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
