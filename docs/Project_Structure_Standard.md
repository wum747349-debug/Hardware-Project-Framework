# 结构版本 2

V2 新项目采用 `Project Structure Version: 2`，反映必需文件、启动路径和阶段文档启用条件的不兼容变化。原结构版本 1 的项目继续使用原绑定和验证器。新项目建立六个业务文件及本地隔离配置。项目根 `AGENTS.md` 只写启动路径和必要的本地约束。通用规则从绑定版本取得，项目确有大量特殊要求时才另设 `PROJECT_RULES.md`。

| 初始化文件 | 唯一职责 |
| --- | --- |
| `AGENTS.md` | 识别项目、读取绑定和当前状态、定位适用方法，说明本地授权边界。 |
| `FRAMEWORK.md` | Framework 身份、版本和完整提交 SHA、项目结构版本、初始化来源与状态。开发评估与正式发布绑定分开。 |
| `README.md` | 项目身份、唯一当前阶段、硬件版本、工程入口和下一步。 |
| `requirements.md` | 产品用途、范围、工程边界、可验证的产品验收要求与未决事项。保留已确认原文和有用的中文结构。 |
| `design_notes.md` | 功能框图、能量与信号流、整板方案和跨模块约定。复杂框图可独立成文件。 |
| `references.md` | 关键资料的来源、版本、用途和待核实内容。 |

按实际活动启用下列内容，不预建空报告或只为保留目录而存在的 README。

| 路径 | 记录内容 |
| --- | --- |
| `docs/component_selection.md` | 影响方案的器件选择、工程依据、替代限制和决定。普通阻容不逐件写选型报告。 |
| `docs/module_design/*.md` | 电路原理、适用工况、关键参数计算、容差和余量、重要假设、特有布局约束与待测项。简单模块可合写。 |
| `docs/schematic_review.md` | 同版电路设计与原理图实现的审查结论、缺口、整改及复验。 |
| `docs/pcb_design_rules.md` | 机械与制造边界、选定基线、规则目标、适用对象、例外及依据。 |
| `docs/pcb_review.md` | 关键取舍、设计质量、工程交付、未决风险及适用时的制造决定。 |
| `hardware/` | 受控设计源或私有云工程的可追溯身份与版本、同版 BOM、预览、必要输出。大包和私有证据按项目保密范围另存。 |
| `docs/bringup_log.md`、`test_report.md`、`revision_history.md` | 在实际装配、测试或硬件改版发生时记录条件、结果、异常和影响。 |
| `references/datasheets/`、`firmware/` | 按需保存允许本地使用的资料及本项目固件。 |

**设计意图与实际连接分别取证。** Stage 3 绘制或改线前，AI 从已定电路、模块计算、器件资料和引脚定义提取预期连接，保留出处、版本及允许差异。可用机器可读的端点表保存，改图时只更新受影响部分。模块文档保留公式、输入、选值、余量及采样位置、默认状态、必须直连等关键意图，无需逐脚抄网表。

实际引脚、网络和连接以原理图为准，位姿、布线、规则配置与实铜以对应 PCB 和输出为准。分别取得设计意图、原理图网表和同板 PCB 焊盘，按物理脚号、网络和多重性核对。源文件难以读取时补取同版网表、图纸或映射。缺独立意图时仅报告可核实的实现一致性，设计符合性保留 UNVERIFIED。

## 身份与状态

绑定字段见[模板](../templates/hardware_project_template/FRAMEWORK.md)。仓库为 wum747349-debug/Hardware-Project-Framework。正式版本 hardware-project-framework-vX.Y.Z 对应已发布标签，开发评估 development-vX.Y.Z 另核获准的完整提交。首次版本与状态不因后续更新丢失。结构、绑定、硬件版次和 Git 提交分别追溯。

README 单行字段 Project、Hardware Revision、EDA、Current Stage、Next，阶段取 Stage 1 至 Stage 8。初始化后首次进入 Stage 2 之前由 Bootstrap Draft 转 Initialized。已有项目回退保留 Initialized，在 requirements.md 写明变更、影响、失效结论与恢复验证。每次转换同步更新 README 并按[流程](08_Project_Workflow.md)验证最终态。按实际活动建档，退出选型后须有选型依据，退出绘制后须有模块记录、受控源身份和 BOM，退出正式审查后须有对应结论，完成 PCB 设计后须有规则。合同例外和证据内容由工程审查核对。

首次建项时，当前阶段只能在根 README 的 Current Stage 正式声明一次。旧字段 Current Project Stage、当前阶段等不能并列或分散到其他文件。需求可描述验收条件和未测项，禁止提前单列 DRC Result、Test Status 等通过声明。以上限制也适用于表格里的字段与值。状态字段在根文件中各占一行，更新时保留原有分隔符与排版。已有项目回退时保留历史结果并注明适用版本和失效范围。

### Stage 3 退出时的工程入口

在根 README 增加两个单行字段，均对应 Hardware Revision。受控源可指向工程文件或能定位一组源文件及其版本的受控索引。私有云可直接给出不含密钥的项目、文档身份及冻结版本，例如 `Design Source: cloud:project-id/document-id@revision-id`。BOM 指向同版清单。项目内路径从根目录的 hardware/ 开始，文件名和格式由项目决定。

~~~text
Design Source: hardware/design/main.json
BOM: hardware/assembly/parts.tsv
~~~

结构检查只核字段、云身份格式和本地独立非空文件，不能鉴别实际源、版本符合性或 BOM 内容。审查时另核可访问性、可编辑性、版本及器件映射。

本地 .tools/ 由 .gitignore 隔离。绑定快照与项目分开存放。原结构 1 保留原验证器。禁止用本版脚本就地改造既有项目。
