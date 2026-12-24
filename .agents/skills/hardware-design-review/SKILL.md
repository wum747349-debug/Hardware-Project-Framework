---
name: hardware-design-review
description: 原理图、PCB、局部风险、整板正式审查或独立复核。
---

# 工程审查

先定候选、范围和读写权限。局部只判相关对象及联动风险。正式审查按整板需求逐项给依据、实得、影响、处置与复验，把阻断和已接受例外分开。独审由未参与设计的新上下文先看需求、决定、原始成果，形成判断后再看自验、程序和介入。当前限同类低压单页双层小板，整板验收前仍需独立复核关键工况、机械操作、布局与功率回路、实铜、排故可读性及交付来源。

## Stage 4 原理图

用[清单](../../../checklists/schematic_checklist.md)分别核设计和实现。从需求重新推导最坏组合、默认状态、故障恢复和保证条件，重算容差与余量。按[图面](../pcb-engineering/references/schematic.md)沿真实图解释正常、故障、恢复，核整页与局部、端点多重集、物理封装和 BOM。缺独立意图只能确认实现间一致性。核实际 ERC 及例外。记录 docs/schematic_review.md，明确能否进入 PCB。

## Stage 6 PCB

用[审查清单](../../../checklists/pcb_layout_checklist.md)核机械硬边界和实际操作，复算候选试布取舍、主干与扇出、换层、邻网、热与[实铜回流](../pcb-engineering/references/copper-return.md)。核开窗和丝印。读取最终重铺后的实际检查范围、DRC 明细和飞线，追到原生规则命中。按[交付取证](../pcb-engineering/references/verification.md)另核保存、重开与可编辑性。按[流程](../../../docs/08_Project_Workflow.md)在 docs/pcb_review.md 分别判设计、工程交付和制造准备。零违规不能抵消超出保证条件。
