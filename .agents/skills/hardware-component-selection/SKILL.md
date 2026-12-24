---
name: hardware-component-selection
description: 关键选型、替代与库件收敛。
---

# 器件选择与映射

从项目需求、系统方案、受影响的计算和资料进入。商城或已有 BOM 用于发现、库存、价格、交期和供应商编码。用[原厂资料](../hardware-datasheet-reading/SKILL.md)核后缀、温度、推荐工况、极限、容差、降额、典型应用与封装图。关键器件按工况、风险、成本和可得性有实质取舍才比较候选，向用户给推荐与改变方案的影响。唯一合理选择直接给依据，已定架构不擅换。普通外围自主计算、选值和核库。

核对 EDA 符号和封装的实际库 ID、版本、脚号、裸焊盘、Pin 1、机械尺寸、采购料号与 BOM。发现差异先隔离再核映射。记录关键决定到 docs/component_selection.md。普通外围在模块与 BOM 中记录，影响验证的型号必须收敛。采购前按需重新查库存、替代约束和日期，另核授权。MCU 另核时钟、引脚复用、定时器、DMA、并发与带宽，静态无法闭合时做有边界的固件原型。

## 常见模块检查重点

### MCU

- 工作电压
- Flash / RAM
- GPIO 数量、alternate function 与 pin-remap 约束
- ADC 通道和分辨率，以及适用的 trigger / DMA 关系
- UART / I2C / SPI / USB 数量、工作模式、clock source 与 pin allocation
- Timer channel、trigger / synchronization、DMA request / fixed-channel mapping 与 interrupt resource 是否可同时成立
- 目标数据率下的采集、搬运、buffer、memory 与输出链路预算
- SWD 调试
- 时钟、复位、BOOT、去耦要求
- 封装和焊接难度

### USB-C 与 USB 转 UART

- USB-C 仅供电还是包含 USB2.0 数据
- CC 电阻配置
- VBUS 电压范围
- D+ / D- 连接关系
- UART 逻辑电平
- 驱动支持
- 封装焊接难度
- ESD/TVS 需求

### LDO / DC-DC

- 输入电压范围
- 输出电压
- 输出电流
- 压差或效率
- 静态电流
- 输入/输出电容要求
- EN / PG / FB 引脚
- 热耗散风险

### MOSFET

- N 沟道 / P 沟道
- Vds
- Id
- Rds(on)
- Vgs(th)
- Rds(on) 对应的测试 Vgs，尤其是 2.5V / 4.5V 条件
- MCU 3.3V GPIO 是否能可靠驱动
- 栅极电阻、下拉电阻
- 感性负载续流路径
- 封装散热能力

### ADC 输入保护

- 输入电压范围
- 分压比例
- 输入阻抗
- RC 滤波
- 钳位或 TVS 漏电
- STM32 ADC 采样时间
- 过压和误接风险

### 运放

- 供电电压范围与单电源适用性
- 输入共模范围和输出摆幅是否覆盖实际信号边界
- Gain-bandwidth、带宽、压摆率与稳定性要求
- 输入失调电压、输入偏置电流和噪声对误差预算的影响
- 容性负载、输出驱动、去耦和 Layout 要求
- 封装、散热、可焊接性与替代风险

### 独立 ADC 与参考电压

- 分辨率、采样率、输入范围和接口类型
- 参考电压来源、精度、温漂、噪声与去耦要求
- 输入阻抗、采样保持时间、驱动能力和前端稳定时间
- INL / DNL、offset、gain error、有效位数和噪声是否满足验收边界
- 供电、数字电平、时钟、数据吞吐与 MCU 资源是否匹配
- 官方 Layout、接地、参考与输入滤波要求
