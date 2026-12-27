# STM32F030F4P6 采集固件与 RS-485 读数

本目录适用于带 U5 主控和 U6 半双工收发器的两种实验板。先核对同目录的 `build.json` 与该板 `design.json`，确认类型、R1、地址、帧格式和转换参数。**固件已编译不代表已烧录或实测。禁止把温度板固件刷给光电板，反之亦然。**

## 烧录与接线

1. 断电检查 5 V 与 3.3 V 对地阻抗，确认 BOOT0 下拉。J4 的 1–4 依次为 VIN5、GND、B、A。用限流台架电源供电，按板卡报告设置上限。RS-485 使用带自动方向的 USB 适配器，信号地与板地共地，检查两端 A/B 极性、端接与偏置。板上无隔离，限短线台架。
2. J5 的 1–5 依次为 3V3 目标电压检测、SWDIO、GND、SWCLK、NRST。接 ST-LINK 时不要用探针另一路电源反灌。先测稳压输出，再用 STM32CubeProgrammer 的 SWD 连接，选择 `sensor.hex` 烧写、校验并复位。也可将 `sensor.bin` 写至 `0x08000000`。没有引导加载程序。请勿改读保护和选项字节。必要时使用复位下连接。
3. USART1 在 PA9 TX、PA10 RX，AF1。PA4 同驱 DE 和低有效 RE，高电平发送，末字节 TC 后恢复接收。PA13/14 保留调试。主控使用 8 MHz HSI，不启用 PLL。全温时钟精度没有保证达到 ±1%。先量 TX 比特宽度，19200 对应约 52.08 µs；全温验证时基与串口误差均在 ±1% 内，必要时调 HSITRIM 并重编译。示波器再核对 DE、帧间隔、故障时序和模拟串扰。
4. 使用本目录的轮询工具。默认地址 1、19200、8N1，工具优先采用 `build.json`。8N1 是本项目常用串口配置。按 Modbus 串行规范使用 11 位字符时，可重编译为 8E1 或 8N2，两端一致。下例 COM3 换成实际端口。

```powershell
python -m pip install pyserial
python poll.py COM3 --snapshots 10 --interval 0.5
python poll.py COM3 --samples 4096 > raw.csv
```

默认读一次实时值，`value` 单位为 °C 或 nA，故障返回 null。批量模式按 32 个原始码的滚动窗口去重，起始轮询之后开始记录。失效尝试计入样本数，CSV 的 raw 留空且 valid 为 0，不能作为有效样本统计。计数跳变超过窗口、CRC 错误或超时即中止。光电板建议用 19200 或 38400，低波特率可能丢窗口。CSV 的 batch_end_start_us 对应当批最新一次采集开始时刻，不能代替每个点的独立时间戳。采样间隔峰值由板上时钟统计，另需逻辑分析仪确认绝对时基。

## 只读 Modbus RTU

仅支持功能码 04，协议地址从 0 开始。请求示例 `01 04 00 00 00 10 F1 C6` 读取前 16 个寄存器。大端字节序，多字寄存器高字在前，CRC 低字节先发。无广播回复。非法功能、地址、数量分别返回异常 01、02、03。串口帧错、间隔不合法、CRC 错误或地址不符时静默。每次响应采用一致的数据快照。

| 地址 | 定义 |
| --- | --- |
| 0 | 1 四线 PT100，2 光电 TIA |
| 1 | 状态位，下表说明。只有 0 为有效 |
| 2 | PT100 无符号 15 位码，光电有符号 16 位码。总线错误时可能为零 |
| 3–4 | int32，温度 m°C 或原始光电流 pA。无效为 0x80000000 |
| 5–6 | uint32 采集尝试计数，含失败，每次发布后加 1 |
| 7–8 | uint32 最近一次发布样本开始时间，µs，上电计时，约 71.6 分钟回绕 |
| 9–10 | uint32 相邻开始时刻间隔，µs，首次为 0 |
| 11–12 | uint32 上电后最大采样间隔，µs |
| 13–14 | uint32 失败累计次数 |
| 15 | R1。温度板单位 Ω，光电板单位 kΩ |
| 16–47 | 最近 32 次原始码，旧到新，失败为 0x8000。开机不足 32 次时只用末尾已填部分 |

状态位可叠加。bit 0 等待首次采样，1 总线失败，2 配置回读失败，3 转换或偏置超时，4 原始值越界，5 MAX31865 故障，6 实际调度比固件目标周期慢超过 180 µs。高八位保留 MAX31865 的 07h 故障寄存器。累计错误增长时检查接线、电源和时序，清除故障后复位再采集，勿用之前的读数填补空值。

## 采集行为及边界

- PT100 用 PA5/6/7 的 SPI1 AF0，模式 1，500 kHz。PA3 为低有效 CS，PA2 读取低有效 DRDY。每次检查门限回读，开偏置清故障，等 12.2 ms，自动故障检测等 1 ms，启动单次转换后等最大转换时间再加 1 ms，读取状态与原始码，关偏置并确认回读。按 `ceil(1011000 / rate_sps)` µs 调度，约比标称慢 1.1%，为 ±1% 时基误差留出自热余量。温度用分段 CVD 每 1 °C 建表并插值，未经探头校准。
- 光电板以 PA5 SCL 和 PA6 SDA 开漏软件 I²C 访问 0x48。ADS1115 配置字 0x85E3，AIN0 对 AIN1、±2.048 V、860 SPS 单次转换，1.36 ms 后检查 OS 与配置，再读有符号结果。调度周期 3100 µs，目标约 323 次/s，需实测上升时间、位率及最大间隔。原始电流 pA 约为码值乘 62500000 再除以 R1 的 Ω 值，未扣暗电流。传感器断开可能与无光难以区分。校准、扫频和阶跃用独立参考。
- 独立看门狗使用 LSI，名义约 10 ms。复位后温度板尝试立即关闭偏置。调试暂停、时钟异常、SPI 损坏或主控失效仍可能导致持续激励，软件无法提供硬件级保护。出现超时、异常发热或偏置不断开时应断电。
- 尚待验证烧录、实际 HSI/LSI、RS-485 端接及互操作、传感器波形和供电温升。主机轮询不替代板卡报告中的物理验收。

## 复现

在 Agent 根目录使用 Python 3.12 与 Arm Compiler 6。默认从 PATH 或 E:/keil/ARM/ARMCLANG/bin 查找工具。每次选择新目录。可选的 Unicorn 测试执行链接后 BIN 中的转换和 RTU 应答函数，并用模拟寄存器检查 SPI 或 I²C 读、写及超时或无应答。未仿真电气波形和真实时序。

```powershell
$env:ARMCLANG_BIN='E:\keil\ARM\ARMCLANG\bin'
python -m firmware.build out/my-board/design.json out/my-firmware --address 1 --baud 19200 --framing 8N1 --trim 16
python -m pip install unicorn
python -m firmware.verify out/my-firmware/firmware
python -m unittest -v test_firmware
```

地址 1–247，波特率 9600、19200 或 38400，HSITRIM 0–31。输出子目录含 C 源码、配置头、散装加载文件、AXF、MAP、HEX、BIN、轮询程序及构建记录。也可在该子目录按 `build.json` 中的命令重编译已生成的配置。编译脚本检查目标引脚、入口向量、Flash 边界与 HEX/BIN 一致性，未调用烧录工具。

依据 [ST DS9773 表 11、12、35](https://www.st.com/resource/en/datasheet/stm32f030f4.pdf)、[ST RM0360](https://www.st.com/resource/en/reference_manual/DM00091010.pdf)、[ADI MAX31865](https://www.analog.com/media/en/technical-documentation/data-sheets/MAX31865.pdf)、[TI ADS1115](https://www.ti.com/lit/ds/symlink/ads1115.pdf) 和 [Modbus 串行规范及应用协议](https://www.modbus.org/modbus-specifications)。
