---
name: pcb-engineering
description: 在本工作区进行电路方案、嘉立创专业版原理图绘制或评审、PCB 机械预排与布局布线、铺铜、制造数据核对、同板变更或交付复验时使用。先判断只读或实施范围。纯 Git、跨仓规划和安装工具无需使用。
---

# PCB 工程执行

以项目为事实源，在验证过的绑定快照根运行工具。按 AGENTS.md 核权限，README.md 定阶段，以当次批准的需求、设计源和真实工程为准。先回答要做的工程判断，再决定调用哪些工具。只读审查不得改图、重铺、保存或试写。

1. 继承已定方案，按[流程](../../../docs/08_Project_Workflow.md)核阶段和授权。新板从需求进入，局部变更只追受影响对象和关联风险。遇冲突回到原始资料。
2. 先从需求、计算、BOM 和机械基线固定应查工况、端点、源宿与限值，再采工程实得。按[检查器适用范围](../../../checks/README.md)取证。完整联合检查用 `--full` 和独立 `--basis`，纯离线模型按可验证项复核，局部按影响选节。AI 组装输入，示例和旧板参数不带入设计。
3. 边设计边验证。出图后实际查看渲染，锁位前按[预布局](references/placement.md)试布并保存当时结果。对遮挡、硬冲突、绕行或热风险主动在授权内改位或改线并复查，普通优化无需逐项请示。
4. 先自主补证。交付说明版本、实得、缺口和处置。已知失败持续可见，试排、实际实现、自验、独审和实测分开判断。

| 任务 | 方法与完成条件 |
|---|---|
| 电路、器件、保护 | [设计与故障分析](references/design.md) · 状态覆盖，保证值与假设分开 |
| 绘图、改网、排故 | [原理图工程](references/schematic.md) · 图面可读与真实端点各自核验 |
| 机械、板框、元件位置 | [预布局](references/placement.md) · 孔、接口、热区和回流可行后再铺开布线 |
| 规则、走线、丝印、DFM | [布线与铜](references/routing.md) · 意图、实际配置和最终铜逐项对照 |
| EDA 会话、同步、检查、交付 | [执行与复验](references/verification.md) · 同 Board、保存、重开与实际输出 |
| 实铜与回流 | [双面扣钻与返回](references/copper-return.md) |
| 局部改图与同板更新 | [变更和定向复验](references/engineering-change.md) |

按需转[选型](../hardware-component-selection/SKILL.md)、[资料核对](../hardware-datasheet-reading/SKILL.md)、[设计审查](../hardware-design-review/SKILL.md)或[制造审查](../hardware-manufacturing-review/SKILL.md)。Stage 5 从[PCB 前置部分](../../../checklists/pcb_layout_checklist.md)进入。[丝印取舍](references/routing.md)优先防误接，普通标识让位于电气、机械和装配。

官方接口及边界见 [工具链](../../../references/toolchain.md)。外部 easyeda-agent 仅在需要具体参考方法时查阅，不推定其 CLI、连接器或 daemon 可用。
