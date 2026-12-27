# AIR8-N 片上 Neutron 接入

U32 为 MCXN947VKLT，使用内部 FRO、LDO_CORE 与 LDO_SYS。关闭 DC/DC，LX 留空，禁止直接沿用开发板外部晶体或电感配置。引脚 54 共用 LDO_SYS 输入和 VDD_DCDC。上电前检查 U32 裸焊盘接地，测 N33、NSYS、NCORE。J22 为调试探针焊盘，不装连接器。

## 模型和现有证据

运行 model.py 需 Python、NumPy、flatbuffers、tflite 和 ai-edge-litert。echo.tflite 对 24 × 32 单通道帧右移一位后进行 INT8 卷积和 ReLU，输出四种方向响应。权重是手工滤波器。四条 CPU 用例只检查接口和滤波器输出。没有训练数据、目标识别准确率或芯片吞吐量结论。

## 目标端集成

1. 用与 SDK 匹配的 NXP Neutron Compiler 3.3.1 执行 `neutron_compiler --input echo.tflite --output echo_mcxn94x.tflite --target mcxn94x --dump-header-file-output --dump-kernel-names-file --run-after-import --run-after-generate`。核对转换报告中卷积由 NeutronGraph 执行。没有映射时不可用 CPU 回退来报告 NPU 通过。
2. 采用 [NXP eIQ 的 MCXN94x 运行时和注册流程](https://github.com/nxp-mcuxpresso/mcuxsdk-examples/blob/main/eiq_examples/tflm_kws/readme.md)，选择 VKLT 封装，链接目标模型，初始化 NPU 和 TFLM，注册 Neutron 自定义算子，分配张量。用自有板级启动配置，不运行语音示例。调用 air8::start，核对输入、输出、量化零点与比例。
3. 开启 PORT1、GPIO1、LP_FLEXCOMM4 时钟，P1_8、P1_9、P1_10、P1_11 设 ALT2，分别接 SOUT、SCK、SIN、PCS0。SPI4 为模式 0 从机。P1_12 设 GPIO 上升沿中断，清标志后调用 sync_irq。P1_13 是首像素标记。Flexcomm4 接收中断调用 spi_irq，前台循环调用 poll。按器件 SDK 版本验证 FIFO 水位与中断向量。先启动 U32，后向 FPGA 发 S。
4. 每帧接收 768 字节，推理结果在随后传输中返回，高位触发顶部绿条，低 7 位是峰值，阈值 32。用逻辑分析仪核对同步、有效载荷、回传延迟和丢帧计数。比较 NPU 输出和 CPU 参考，检查 eIQ 性能计数器。

此目录提供模型和接口源文件。若存在 compiler.log，请以日志及对应目标头文件为准。NPU 微码随模型封装，不可直接作为 MCU 程序烧录。尚缺板级启动工程和链接后的 MCU 固件，未做上板实测。编译器默认主频为零时给出的无穷大耗时不可用。
