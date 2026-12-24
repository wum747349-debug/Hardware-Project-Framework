# 上下文与任务路由

项目启动沿 `AGENTS.md → FRAMEWORK.md → README.md → 绑定版本的适用规则及 Skill → 项目事实与证据` 进入。按仓库身份、版本和完整 SHA 定位快照，核实实际加载的规则、Skill、验证器和工程工具来自该提交。离线目录按从该提交生成的文件清单与摘要核对。自动发现缺失或命中其他版本时直接读取正确快照。无法取得相符版本时说明限制，继续不依赖它的工作，不静默切换到 Framework 主线。 完整项目、局部改图、只读审查和规则维护分别按需取用上下文。

当前有效的项目事实和证据优先于交接与会话记忆。已有结论仍适用就继承。用户指出疑点、输入变化、来源冲突或证据不足时回源复核，纠正受影响结论。仅在切换工作集确有需要时保留简短交接。

日常默认中文，术语与正式字段保留原文。文档面向使用者，先写结论、条件、限制与下一步，数值注明单位、版本和来源。交接只带目标、范围、冻结决定、未决风险与下一步。用户报错先停用受疑结论，回到当前权威证据，报告 Confirmed、Corrected 或 Unresolved，追踪受影响结论并定向复验。无新依据不重开有效结论。

## 读取顺序

项目身份和边界来自项目根目录。[规则](../PROJECT_RULES.md)、[结构](Project_Structure_Standard.md)和[阶段退出条件](08_Project_Workflow.md)来自已核验快照。再取所需方法和项目事实、同版证据，缺少自动发现直接打开下表文件。规划只转交目标、已确认决定、项目和授权。严禁把父目录或其他版本发现的方法覆盖到当前项目。维护、历史、示例与实验不进入普通工作集。

| 任务 | 方法 | 取用的事实 |
|---|---|---|
| 建项、需求、Gate 1.5 | [初始化](../.agents/skills/hardware-project-initialization/SKILL.md) | 需求、范围、确认和影响 |
| 关键参数、选型、换料 | [资料](../.agents/skills/hardware-datasheet-reading/SKILL.md) · [选型](../.agents/skills/hardware-component-selection/SKILL.md) | 适用工况、资料与映射 |
| 电路、画图、PCB、增量、交付 | [工程设计](../.agents/skills/pcb-engineering/SKILL.md) | 模块意图、端点、同板源、机械与规则、相关输出 |
| 局部风险或整板审查 | [设计审查](../.agents/skills/hardware-design-review/SKILL.md) | 对应版本的需求、设计与实际实现 |
| 打样、生产变更 | [制造审查](../.agents/skills/hardware-manufacturing-review/SKILL.md) | 最终候选、工艺、实际提交数据与批准 |
| 装配、调试 | [测试](../.agents/skills/hardware-bringup-test/SKILL.md) | 硬件版次、测试边界和实测 |
| 固件 | [固件开发](../.agents/skills/hardware-firmware-development/SKILL.md) | 接口、构建环境与运行证据 |

按模块增补 [电源](../checklists/power_board_safety_checklist.md)、[模拟](../checklists/analog_frontend_checklist.md)、[STM32](../checklists/stm32_board_checklist.md)。局部工作只读影响范围。按网指导须有本版可靠连接依据。截图仅供视觉判断。先自主补证，仍缺时说明受阻结论和最小缺项。交付及门禁结论在项目记录中保留版本、范围、依据、差异、处置与复验。
