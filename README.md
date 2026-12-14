# PrecisionAFE Agent

Windows 开发目录中的开发版。当前已支持结构化需求预检、可选大模型需求提取、理想前端分级设计、理想 SPICE 网表、CSV 台架结果核对。**尚不能交付实际器件级原理图或 PCB。** 理想网表、解析计算和实测分开记录。

## 运行

```powershell
python -m unittest -v
python afe.py design example.json --out out-demo
```

输出目录必须是新的，避免覆盖历史记录。设计报告会区分缺参数、指标冲突、超出当前模块支持范围和理想设计可行。示例电压与噪声指标是测试输入，不是保证值。

用大模型提取规格时，先设置 AFE_MODEL_URL（兼容 chat/completions 的 API 前缀，例如本地测试服务的 /v1）、AFE_MODEL 和按需设置 AFE_API_KEY。该模式只发送指定的需求文本，不发送台架数据。模型输出落在 requirements.json，核对后可作为设计输入复用。不配置模型也能跑结构化请求。

```powershell
python afe.py agent prompt.txt --out out-agent
python afe.py bench example.json bench.csv
```

台架 CSV 标题：freq_hz,vin_rms_v,vout_rms_v,vout_min_v,vout_max_v 。单位 Hz、V；RMS 取去直流后的基波，用正弦。测 20、100、450 Hz 的增益，再在报告 peak_hz 附近以规定满幅测输出上下限。这里只测窗口，不测 THD；噪声暂不判定。先用信号源与假负载，不接人体。后续实测可另留输入端实际电压、信号源内阻、供电和环境记录。

## 下一阶段

从专用前端器件的数据手册和模型核对共模/摆幅，做器件级模拟；在独立嘉立创工程中绑定实际器件、封装和连线，保存后重开并回读网表，然后再做 PCB、制造文件与台架验收。EDA 冒烟脚本只用空白独立会话，不是产品设计导出器。


## 嘉立创原生网表复核

原生验证入口：python eda_export.py PROJECT.eprj3 PAGE_UUID NEW_OUTPUT.net --verify-probe

此脚本在独立会话中重开指定工程，等待工程树和原理图就绪，再导出 Protel2；输出文件必须是新文件。RC 测试样例的已知页 UUID 是 b177901381047e2a。--verify-probe 仅适用于这个两元件测试电路：严格比较引脚分组，同时核对料号、阻容值和封装。它不是器件级 SPICE 网表，也不等同于 PCB、DRC 或整板验收。运行 python -m unittest -v 可检查解析、错接拦截和首级偏置回归。
