# 迁移与恢复依据

Framework 从 cc171b2011fc5de5592f0f29fc1c1419d9a58a10 分支开发。PCB-Automation-Workspace 固定 0a0c1b5929f323745743a526fd437316ec4b138b。两仓未暂存表格调整、暂存需求、未跟踪工程和笔记均排除。方案另见[指纹](../../plans/HARDWARE-PROJECT-FRAMEWORK-V2.md)。不改变生产入口。停用评估时回原绑定及验证器，保留候选和失败证据，不移动标签。

| 来源 | 迁移位置与核对点 |
|---|---|
| 原结构、模板、Workflow、Skill 与清单 | 结构 2，保留原 V1 样例。电路和布局设计进入 pcb-engineering，审查合并，制造与测试分开 |
| PCB .agents/skills/pcb-engineering | 保留工况与状态、读图、先试布后选位、回流、增量及会话复验。单写入者。排除 easyeda-agent 全包与示例 |
| checks 与 tests | 按原测试方法名对照。冻结条件与公共段、端点多重集、局部可读性、机械锁定与孔、走线和规则命中、扣钻连通、同版交付。保留实际精度及窄段、断铜、来源、坏角度与固定冲突、同步放宽路径、坏出口与弱辐条、非零原点与真偏移 |
| vendor | 保留 studio-edul 固定提交、MIT 与只读派生说明。仅声明 gerbonara、shapely 依赖，不再分发环境 |
| 实验 | 私有输入只读、本机回放，通用模拟与历史分开。不得用模拟替代工具或实机结论 |
