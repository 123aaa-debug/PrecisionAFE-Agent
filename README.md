# Precision AFE Agent｜精密传感器采集前端智能设计 Agent

#嘉立创EDA AI生态热身赛

面向嘉立创 EDA 精密传感器采集前端的端到端设计工具。输入信号、范围、误差、带宽、负载、尺寸、热与制造约束；输出结构化方案、器件、原理图/PCB 生成计划、验证报告及台架验收计划。支持模型工具调用，也可使用 JSON 在无模型密钥时复现确定性计算。**当前仍处于研发，禁止将未实测工程用于人体或作为量产放行依据。**

## 项目开发阶段

| 阶段 | Git 标签 | 内容 |
|---|---|---|
| 01 | `stage-01-native-v1` | 初始 AFE、原生网表验证、抗混叠测试；保留三条真实历史提交 |
| 02 | `stage-02-emg-revc` | ECG/EMG 拓扑与原生工程生成，导入实际 RevC 归档 |
| 03 | `stage-03-emg-c3` | C3 重画布局、走线和回读验收，导入实际 C3 归档 |
| 04 | `stage-04-precision-multisensor` | 四线 PT100、光电 TIA、尺寸变体、固件及制造检查 |
| 05 | `stage-05-current-development` | 通用网络合成、EEG、电源选择、紧凑布局、多通道超声及板载 NPU 开发 |
| 06 | 当前 HEAD | 开源文档、复现命令、验收表与已核查证据 |

[真实开发记录及归档说明](docs/development-history.md)｜[目标验收表](docs/acceptance.md)｜[详细开发指南](DEVELOPMENT_NOTES.md)｜[公开素材边界](PUBLIC_ASSETS.md)

## 环境与安装

推荐 Windows / Python 3.12；在项目根目录创建虚拟环境：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe agent.py --tools
```

Linux/macOS 可将 `.venv\Scripts\python.exe` 换为 `.venv/bin/python`（纯计算模式）；原生嘉立创工程生成使用兼容版本嘉立创 EDA 专业版 CLI、合法的本地器件库和所需模板；历史全流程核验使用 V4.1.128。固件与台架工具依赖另见 `requirements-instrument.txt`、`firmware/README.md`。模型 API 密钥只作为本地环境变量，不能提交仓库。

## 至少 3 个可运行案例（本次已执行）

以下命令在没有模型密钥和 EDA 的环境中进行结构化计算，输出 `design.json`、`report.html`，每次选择未使用的输出目录。

```powershell
python agent.py --spec examples/pt100.json --out out/demo-pt100 --no-eda
python agent.py --spec examples/photo.json --out out/demo-photo --no-eda
python agent.py --spec examples/network.json --out out/demo-network --no-eda
```

| 案例 | 预期结果 | 本次实际结果 |
|---|---|---|
| 四线 PT100 | 选择参考电阻与转换器，验证误差与自热 | exit 0，49×35 mm 方案，31 个计算门槛 |
| 光电 TIA | 选跨阻、滤波与 ADC，检查动态范围 | exit 0，54×35 mm 方案，39 个门槛 |
| 通用无源网络 | 按源/负载/频响约束自动搜索 | exit 0，40×30 mm 方案，12 个门槛 |
| 通用有源网络 | 自动选择满足频响的有源结构 | exit 0，44×32 mm 方案，16 个门槛 |
| CR2032 温度采集 | 低功耗电源规划 | exit 0，39×24 mm 方案 |
| EEG8 | 隔离模拟器台架的采集与布局计划 | exit 0，56×40 mm 方案 |
| AIR8-P | 多通道空气超声台架的设计计算（开发中） | exit 0，86×75 mm 计划，不代表 EDA 完成 |
| 不可行 PT100/光电 | 在生成之前拒绝，而不是静默放宽 | exit 1，分别匹配 PT100 0.01°C 总误差预算与光电跨阻/ADC 超范围的明确拒绝原因，且无生成输出 |

一键执行上述七组可行和两组不可行规格（每次使用新临时输出目录）：

```powershell
python scripts/reproduce.py
python scripts/test_reproduce.py  # 防止崩溃或错误原因误判为通过
```

原生 EDA 生成（需要合法许可和本地库）：

```powershell
python agent.py --spec examples/pt100.json --out out/native-pt100
python agent.py --spec examples/photo.json --out out/native-photo
```

生成后检查原生工程、网表、DRC、制造证据和台架计划。`--no-eda` 不等于真实 PCB 校验。公开版不随仓库分发明确内部使用的 EMG 底稿和未确认授权的模板缓存；具体见 [公开素材边界](PUBLIC_ASSETS.md)。

## 已有真实 EDA 验证样例

下面是 12 月 25 日保存的 PT100 和光电板实际预览（非渲染示意图）。四个尺寸版本均原生重开，报告显示 DRC 0，未布线 0，工艺检查通过；固件验证为模拟，台架尚未实测。详细证据和边界见验收表。

| PT100 原生 PCB | 光电 TIA 原生 PCB |
|---|---|
| ![PT100](docs/evidence/pt100-pcb.png) | ![光电](docs/evidence/photo-pcb.png) |

[PT100 原理图](docs/evidence/pt100-schematic.png) · [光电原理图](docs/evidence/photo-schematic.png)

## 当前回归状态

本次开源快照运行全量 `python -m unittest -v`：85 项，78 通过、2 跳过、2 失败、3 错误。4 项与正在开发的 AIR8 规格/布局测试不一致，1 项需私有 EMG 底稿。详见验收表；不修改断言来制造通过结果。后续会以真实 Git 提交推进修复、外部实测及复核。
