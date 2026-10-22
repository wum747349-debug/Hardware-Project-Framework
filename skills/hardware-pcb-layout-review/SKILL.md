---
name: hardware-pcb-layout-review
description: Guide and review PCB placement, routing, copper, return paths, and related rule preparation. Use for Layout Preflight, Interactive Placement, Interactive Routing, Layout / Routing Review, or Rule Scope / Altium Rule Priority review during Stage 5–6.
---

# PCB Layout / Routing

## 1. 目的与边界

本 Skill 用于低压嵌入式、MCU 控制、传感器采集、电源管理、模拟前端和通信接口板的 Stage 5–6 PCB Layout / Routing 协作：

1. **Mode A — Layout Preflight**：确认正式布局前的制造、机械、封装、原理图门禁和规则基线。
2. **Mode B — PCB Layout / Routing Work**：联合指导 Placement / Routing、回流、过孔与铺铜，并按任务范围执行局部或正式整板审查。
高压、射频、复杂高速数字、隔离电源、汽车、医疗、安规、HDI 或刚挠结合项目只能复用本 Skill 的通用部分，必须增加专项方法、checklist、标准和有资质的审查。

本 Skill 只维护方法、判断逻辑、风险分类、输出结论和能力边界。逐项检查使用：

- [PCB Layout Preflight Checklist](../../checklists/pcb_layout_preflight_checklist.md)
- [PCB Layout Checklist](../../checklists/pcb_layout_checklist.md)

项目规则值写入 `docs/pcb_design_rules.md`；需要跨回合追踪的 Layout / Routing 问题与 Formal Review 结论写入 `docs/pcb_review.md`。Stage 7 由 `hardware-pcb-release-review` 负责。

按 [AI Context Guide](../../docs/AI_Context_Guide.md) 的 Checklist 分层指导，将适用 Core 与当前 PCB、规则基线、官方 Layout 资料和已知风险结合，形成项目专属检查范围；在现有 `docs/pcb_review.md` 中记录范围与结果，不复制全部 domain 清单或默认新建文件。B1 / B2 仍只处理本轮问题，不要求每轮持久化或执行整板 Checklist。

## 2. 选择模式

| 用户请求                                                        | 模式                                      | 必需结论                                              |
| ----------------------------------------------------------- | --------------------------------------- | ------------------------------------------------- |
| 是否可开始布局、规则准备                                                | **Mode A — Layout Preflight**           | `批准开始正式布局` / `不批准开始正式布局`                          |
| “现在先摆什么？”、“哪些器件必须靠近？”或完成当前模块布局                   | **B1 — Interactive Placement Guidance** | 工程指导；不要求每轮给出正式阶段门结论                               |
| “下一根线先走什么？”、“完成当前模块布局布线”或解决 routing conflict                 | **B2 — Interactive Routing Guidance**，按需结合 B1 | 工程指导；不要求每轮给出正式阶段门结论                               |
| 检查某个模块、局部网络、关键走线、过孔或回流路径 | **Scoped Review**，按范围使用 B3 方法 | 当前范围内的结论、问题、动作与实质限制；无整板阶段门结论 |
| 用户明确要求正式整板 Layout / Routing 审查，或实际阶段门任务需要 | **B3 — Formal Layout / Routing Review** | `可进入 PCB Release Review` / `修改后复审` / `存在高风险，停止推进` |

跨正式审查模式的 Stage 5–6 请求按 A → B3 顺序处理并分别给出阶段门结论，后续证据不能抵消前一阶段的阻断项。B1 / B2 可在 Mode B 内的任意合理 Placement / Routing 增量中使用，不应被强制包装为 Formal Review。

Scoped Review 是既有 B3 方法的限定范围使用，不新增 Mode，也不因用户说“审查”或提供 PCB 图片就升级为 Formal Review。Stage 7 因 design delta 调用的 scoped B3 review 同样只覆盖受影响范围，制造放行职责仍由 PCB Release Skill 维护。

## 3. 最小上下文

默认、按需和禁止读取范围以 `docs/AI_Context_Guide.md` 的 Stage / Task context table 为准；本 Skill 不重复维护文件清单。

执行时仍按第 2 节选择 Layout Preflight、B1、B2 或 B3，并按下文对应方法、证据边界和 checklist 完成工作。

## 4. 能力与证据边界

- `.PcbDoc` 是 PCB 权威实现源文件。没有可靠解析器、脚本或自动化接口时，不声称读取其内部对象、网络、规则、层、铺铜、尺寸或属性。
- PCB 图片只支持视觉判断，不能证明网络、精确间距、线宽、孔径、环宽、规则命中、铺铜状态、未布线数量或 DRC 通过。
- 不声称运行 Altium Designer、配置规则、布线、Repour、Batch DRC 或导出制造文件。
- 实际规则配置、Rule Scope / Altium Rule Priority 核对、布局布线、Repour、DRC 和导出均由用户执行。
- 无法由当前证据确认的实现项标记为 `待 EDA 核对`。
- 始终区分“文档已定义”“用户确认 AD 已配置”“用户提供 DRC 结果”三种状态。

## 5. 模式 A 方法：Layout Preflight

使用 Preflight Checklist 核对输入与前置条件，再根据已确认的制造、机械、封装和器件约束形成项目规则基线。区分板厂制造能力、项目设计默认值和制造极限；按下述方法选择 Scope 与 Altium Rule Priority，由用户确认实际配置及匹配范围，最后记录阻断项与结论。

### Rule Necessity 与 Minimum Effective Rule Set

采用 **Minimum Effective Rule Set**：用尽可能简单、可准确检查、违反后真正值得处理的 DRC Rules 守住制造、电气、安全、机械及其他真实硬约束；其余设计意图通过 Placement、Routing 和 Layout Review 实现，在满足硬约束后尽量保留 Layout / Routing freedom。这不追求 Rule 数量绝对最少：删除一条会明显增加真实错误漏检风险，继续增加则主要增加配置、维护或 nuisance violations。

对拟进入 Rule 的约束依次做两道判断（Rule Necessity Test，不是新增 Stage / Gate）：

1. **Gate 1 — Enforcement Worthiness**：违反后是否通常应要求用户修正，或经过明确审查后豁免？制造要求、电气硬限值、安全 / 隔离、载流、机械硬边界、强制 impedance / length / topology / interface requirement，以及简单且真实有价值的 project-wide default guardrail 可以满足此条件。仅仅更理想、更漂亮、一般建议、可能略微改善 EMI / coupling 或 functional zoning preference，默认不足以建立 DRC Rule。
2. **Gate 2 — DRC Suitability**：Altium Rule 能否准确检查，且 Rule 是否是控制该问题的正确手段？例如 minimum trace width、minimum electrical clearance、可准确检查的 mechanical keepout 通常适合；敏感模拟区远离开关区、switching loop 紧凑、reference path 安静，通常作为 Placement Guidance、Routing Guidance 或 Layout Review Criterion，除非当前 Project 有更具体且可准确检查的硬性 requirement。

仅 `Gate 1 = YES + Gate 2 = YES` 才成为 DRC Rule candidate；否则优先转为 Guidance / Review Criterion。真实硬约束即使不适合 DRC，也必须通过适用的实现与核对手段守住。

**DRC 是 enforcement system，不是 engineering-intent database。** 保持 `DRC violation ≈ 用户真正应处理、核对或明确豁免的问题`：不让 soft layout / ideal routing preference 或 arbitrary extra margin 大量产生 violation，不为“保险”机械增加特殊 Clearance / Width / Via / Priority；也不得削弱必要的 manufacturing / electrical / safety / mechanical constraints。

### Rule organization 与 Scope

通过 Rule Necessity 判断后，先判断简单 Project Default 能否覆盖，再判断是否需要 Exception，最后选择最简单准确的 Scope：

- 采用 `Broad Default → 少数真正不同的对象 → Minimal Specific Exception`；只有默认规则确实不能满足其必要约束时才增加 exception rule，并在与默认规则重叠时明确 Altium Rule Priority；不要创建行为完全相同的重复 Rule。
- 单个特殊 Net 或少数仅被一条 Rule 使用的对象，优先 simple Explicit Scope、`InNet()` 或简单 Custom Query；不要为一个 Net 创建单成员 Class，也不要仅因工具支持复杂 Query 就增加复杂度。
- **Net Class / Object Class 是 Rule scope reuse 工具，不是功能标签系统。** 默认建 Class 应同时具备多个稳定成员、当前确实共享相同 Rule behavior、至少一个当前实际 Rule consumer；不要求被多个 Rule 使用。没有 consumer 默认不建；仅能命名为 `REFERENCE`、`ADC_DIGITAL`、`ANALOG_SENSITIVE` 或 `POWER` 不构成理由，不先建立大量 functional Class 再为其寻找 Rule。

### Initial baseline 与 Incremental Configuration

当当前任务意图主要是 PCB rule preparation、EDA rule preparation、Altium rule configuration 或 Layout Preflight rule baseline 时，Mode A 默认采用 configuration-first 输出：先给出已知的 manufacturer / stackup baseline，再给出当前证据可支持、可直接配置的规则表示，随后补充简短工程依据、例外和真正未决项；若制造与 stackup baseline 已明确，不机械重复完整背景说明。不要先长篇解释全部 rule category，也不要因为 EDA tool 或 checklist 中存在某类 rule 就逐项展开。

规则表示优先使用紧凑表格或等价结构，使用户不需要从散文中重新拼装配置。字段可按规则类型调整，通常应让 `Rule`、`Scope`、`Value / Range / Setting`（含单位）、`Why it exists`、`Exception / Priority / Note` 清楚可见；使用 Net Class、Differential Pair Class 或 Object Class 时，列出当前可靠 evidence 已确认的实际 members，无法可靠确认的成员标记为 `待 Project / netlist / EDA evidence 核对`，不得猜测。存在重叠规则时，应明确 default rule、exception rule 及其覆盖 / priority 关系；不要求所有规则使用数字 Priority，也不要求所有规则都建立 Class。

第一次建立 rule baseline 时，可以一次性给出完整的 **minimal applicable rule set**，不要求 one-rule-per-turn。只展开当前项目真正适用且通过 Rule Necessity 判断的约束。普通项目中 Clearance、Width、Routing Via Style、Component Clearance，以及使用 polygon / copper pour 时的 Polygon Connect Style 等可能常见；Differential Pair、Impedance、Length / Matched Length、creepage / isolation、Board Outline / mechanical clearance、hole / drilling、mask / paste / silkscreen 或其他特殊制造约束只在项目需求、资料或制造基线实际触发时展开。这些只是 examples，不是固定分类或强制清单。

后续 Incremental Configuration 默认只回答 `Current decision + 必要理由 + 直接受影响的 exception / existing rule`；例如用户只问 Default Width 能否调整，不重新输出无关的 Clearance、Via、Polygon、Board Edge 或 power / reference rules。仅在用户要求一步一步、当前 UI 状态不清楚、Scope 命中异常、Priority / overlap 冲突、截图操作判断或配置需要 feedback loop 时，采用逐步交互。

Rule Preparation 默认回答 `What / Why / Directly relevant exceptions`，不主动输出菜单、Query / Priority 设置步骤或 click-by-click UI tutorial；只有用户明确询问设置位置、Query 写法、Priority 调整或根据截图下一步操作时，才展开 UI guidance。单纯 Rule Preparation 也不自动扩展到 placement、routing sequence、GND stitching、polygon geometry、copper shape 或铺铜实现建议，除非规则定义本身依赖这些内容，或用户明确询问。

继承 [AI Context Guide](../../docs/AI_Context_Guide.md) 的 Engineering Conclusion Inheritance：用户已经确认并实际配置的 Class / Rule / Scope / 数值属于当前 Working Baseline；没有该指南定义的有效 re-evaluation trigger 时，不得仅因 AI 下一回合想到另一种方案就重新设计。

Layout Preflight 不要求初始 DRC。用户可以使用 Altium 在线规则检查或临时检查，但不得把 DRC 结果作为批准开始正式布局的默认仓库门禁。

## 6. 模式 B 方法

### 联合施工与合理工作单元

按工程耦合关系、已知信息和风险选择施工单元：默认一次给出当前证据支持、完整连贯且可执行的工作，可覆盖相关 cluster、整个模块或跨模块关键路径，不机械限定为一个器件、一条线或一个 Via，也不要求每轮完成整个模块。用户明确要求细步操作、关键事实未决或实际冲突需要反馈时，再缩小相关施工单元。

施工规划贯穿 B1 / B2，按当前进度使用以下方法，不要求每轮从整板重新开始：

1. **整板规划**：根据已确认机械锚点、连接器、功能分区、主要信号流与电源架构确定宏观布局。
2. **提前识别关键约束**：使用下文既有 Routing Criticality / Dominant Constraint 与 `Reserve globally, route locally`，识别关键电流环路、敏感路径、参考面和跨模块走线空间，在摆放相关器件前预留它们。
3. **模块联合施工**：把锚定器件与相关支持器件的布局、关键布线、必要 GND / Via、局部回流及铜形状一起规划；实际布线暴露耦合冲突时，按 Placement reopen 局部调整。符合预留约束的普通器件和附近 Ordinary routes 可一起完成。
4. **跨模块连接**：利用已预留空间连接模块并完成其他网络，保护关键路径与 reference / return continuity。
5. **整板收尾与 Review**：完成适用的 GND / polygon、由用户 Repour、处理铜岛、细颈及局部冲突，再按请求范围审查设计质量。局部施工依赖铜连接时可提前局部检查，不必等到收尾才发现回流问题。

以上是连续工程方法，不新增 Stage 或 Gate，不改变 Workflow 的 Stage 5/6/7 进入、退出及授权转换条件。规划可提前覆盖后续耦合，实际施工遵循当前阶段权限；具体 topology、Datasheet 与工程约束优先，不强制所有模块采用相同顺序。

### Datasheet 驱动的主动约束识别

指导当前模块前，先使用已有有效 Project facts 与 Layout 结论识别特殊约束；仅对当前决策尚需核实的部分按需读取该实际器件的官方 Datasheet / Application Note / Layout Guidelines。不要等用户完成施工后才检查影响布局的关键路径、空间和接地要求。

将资料中的要求转为“约束及来源 → 工程原因 → 具体布局 / 布线 / GND / Via 动作 → 完成后需核对的对象”，说明作用于哪些已确认器件或路径。区分资料明确要求与当前设计的工程建议；不止说“靠近”“缩短”“注意回流”，也不凭通用经验猜测器件 Pin/Net 或强制接地方式。下文 archetype 只是识别提示，不是所有项目必做的专项 Checklist，不为每颗芯片另建 Skill。

### 证据使用与交互节奏

证据充分性、失效触发、结论继承与受限继续统一按 [AI Context Guide](../../docs/AI_Context_Guide.md) 第 7–8 节执行。B1 / B2 / Scoped Review 先复用仍有效的层叠、连接、当前截图、用户确认和已接受布局结论，直接给出有依据的动作；不把“下一张截图”或重复确认已关闭事项作为固定回合步骤。

仅当缺失信息实质影响当前决策、具体连接、风险验证或正式验收，且无法从已有来源取得时，集中说明当前可识别的最小相关证据需求及用途；截图只是可选证据形式。关键 topology / Pin/Net 未决时，暂缓依赖它的具体指令，同时推进可靠的空间预留、几何指导或其他不受影响部分。完成后说明真正需要核对的对象，不把施工建议当作实现已验证。

### B1 — Interactive Placement Guidance

适用于用户询问当前先摆什么、模块内部如何摆、哪些器件必须靠近、哪些可以稍远、下一步移动什么、哪些先不要动，或要求一步一步完成布局。它是基于用户提供的当前事实、截图和器件/资料的工程指导，不替代 `.PcbDoc`、不证明 EDA 实现，也不要求每轮形成正式审查结论。

按联合施工方法，从当前尚未解决的布局关系推进；机械锚点、连接器、功能区与关键模块位置确定后可暂定宏观布局冻结。“暂定宏观布局冻结”不是永久锁定；出现机械、关键环路、热或布线冲突时，按 Placement reopen 处理，不要求全部普通器件摆完才考虑关键布线。

指导具体模块时，优先明确：

1. Anchor device、must-stay-close cluster，以及每个关键 capacitor / resistor / support component 对应的 pin 或功能。
2. 必须最短的 current loop / sensitive path、noisy side 与 quiet side。
3. 所需的相对 placement envelope、关键布线通道、GND / Via 落点与回流空间，以及可一起完成或确需后置的 ordinary support components。
4. 当前保持固定与需联合调整的器件、关键路径及实施顺序；仅在确有依赖时说明哪些后做或暂不移动。

Placement envelope 只根据 footprint、机械间隙、布线空间、热要求与装配/探测可达性做相对或粗略判断；不得虚构具体毫米尺寸。布局敏感支持器件应早摆，普通非敏感支持器件可后摆。常见前者包括去耦电容、反馈电阻、补偿 RC、bootstrap 电容、电流采样电阻、栅极电阻、晶振负载电容、端接和 ESD / protection 器件。

电气/机械关系优先于视觉对齐/对称，后者又优先于飞线外观。飞线可作为辅助信息，但不得为缩短或整齐飞线而破坏去耦、反馈、关键电流环路、保护位置、晶振 cluster 或高阻模拟 cluster。

已接受且仍有效的布局关系暂定保留；当前施工单元的相关器件、关键布线与回流可联合指导，不以逐器件截图确认作为进入下一项的条件。

相对位置难以文字表达时，可使用 top-view ASCII PCB sketch 或模块内部 Placement sketch；它们仅为 conceptual、not to scale、not EDA evidence，只表达相对位置、方向和功能关系，不能证明实际间隙、线宽、网络连通、DRC 或机械尺寸。

通用 Placement archetype（具体 pinout 与资料要求仍以当前项目事实为准）：

| 区域 | 优先关系 |
|---|---|
| Switching regulator | 将 Power IC、input capacitor、switching / energy-storage components 与 output capacitor 按当前 topology / datasheet 组织成紧凑 critical loop；控制 hot-loop、switch-node area、pin-specific 去耦与 quiet feedback path。 |
| Charger / power-path IC | 输入、储能/去耦、功率路径与电池/负载端按功能流向紧凑；保留热与大电流布线空间。 |
| Load switch / eFuse | 保护/控制器靠近受保护电源路径；输入/输出去耦和电流路径短、直接。 |
| Protected external interface | 连接器入口先经过 ESD / protection；保护回路短，并与内部敏感区域分开。 |
| Precision analog / ADC / reference / high-impedance region | 按实际 ADC、参考源、运放或仪表放大器资料核对输入、反馈、参考驱动、滤波与去耦路径；结合采样瞬态、耦合或漏电风险组织局部回路，预留安静参考与回流，不默认分割模拟地。 |
| Clock / crystal region | 按实际振荡器及芯片资料组织晶体、load capacitors 与局部回流，限制环路和噪声耦合；保留所需禁布空间。 |
| Differential / high-speed interface | 按实际接口约束预留成对路径、参考面和换层回流，避免参考中断；不默认给所有数字网络增加等长或阻抗要求。 |
| RF module antenna region | 对实际模组（如 ESP32 模组）按官方天线位置、板边与各层禁布要求预留空间，避免铜或器件影响天线；特殊 Via / Ground 要求按具体资料处理，不外推为通用规则。 |

### B2 — Interactive Routing Guidance

适用于逐步决定下一根线、当前模块 routing 顺序、冲突让路、short crossover、routing corridor、GND 时机或是否局部重开 Placement。它提供工程施工指导，不要求每轮形成 Formal Findings table、Stage Gate 或 PCB Release 结论。

#### Evidence before specificity

具体 net / pin-to-pin routing 指令必须遵守 `docs/AI_Context_Guide.md` 的 context / evidence boundary，并有足够可靠的 connectivity evidence。只有 PCB 视觉证据时，指导限于视觉或几何 routing review，明确不推断 connectivity 或 net function；不得根据 PCB screenshot 与丝印猜测 pad net、pin function 或 feedback、enable、threshold、sensing 等分类。

#### Routing Criticality 与 Dominant Constraint

只对真正需要特殊保护的 route 使用以下轻量分级。已有足够 Project evidence 可判断当前 route 的 connectivity、function 与 applicable constraints 时，未被识别为 Critical 或 Constrained 的 routing 才默认按 **Ordinary** 处理；evidence-unknown / function-unknown routing 不得仅因未分类而视为 Ordinary。开始 Stage 6 前仍不要求建立全网完整分级表。

- **Critical**：存在 topology、datasheet、safety、power integrity、signal integrity、noise 或 measurement 等明确关键约束，明显恶化 routing geometry 会产生实际工程风险。
- **Constrained**：存在明确 routing preference / constraint，但通常可在不违反自身 mandatory constraint 的情况下向 Critical routing 让路。
- **Ordinary**：没有特殊 routing geometry requirement。

Routing Criticality 是 engineering routing decision，与用于 Width、Clearance、Polygon 等规则覆盖关系的 **Altium Rule Priority** 不同，不得混用。

对 Critical 及必要的 Constrained route，同时说明其 **Dominant Constraint**，即该 route 为何重要，例如 critical loop area、current capacity / voltage drop、quiet sensing / reference、high impedance / noise coupling、continuous return/reference、matched geometry 或 datasheet-defined path。这是工程描述，不建立额外编码 taxonomy。只有长期有价值时，才在 Project `docs/pcb_design_rules.md` 记录具体 Critical / Constrained route 与 dominant constraint；Ordinary nets 不需要持久化完整表格。

Topology- 或 datasheet-defined routing constraints 在适用时覆盖 generic routing order，例如 switching hot loop、Kelvin sensing、high-speed differential、RF、crystal 与 precision reference；不得把这些示例固化为 universal Criticality ranking。

#### Reserve globally, route locally

采用 `Reserve critical constraints globally; execute routing locally.`：开始或继续 routing 前，先识别全板的重要 critical corridors、跨模块关键 route、关键 loop / return geometry、reference-plane needs，以及 Ordinary nets 不应占用的空间；实际人工施工仍以 module、local functional block 或 local cluster 为单位。

典型局部顺序为 current local Critical → current local Constrained → nearby Ordinary。Global reservation 不要求先完成全板每一条 Critical route 才能进行局部 routing；相邻 Ordinary route 只要不占用尚未解决的 critical routing space，也不破坏关键 return/reference geometry，就可以在当前 local block 一起完成。

#### Conflict resolution

Routing conflict 按以下顺序处理：

1. **Mandatory constraint**：不得为 routing convenience 牺牲 safety、required clearance、manufacturing requirement、mandatory datasheet / topology constraint 或其他 hard project requirement。
2. **Routing Criticality**：较低关键度 routing 让路，但不能因此违反其自身 mandatory constraint。
3. **Dominant electrical / return-reference constraint**：同一 Routing Criticality 时，优先保持 dominant electrical constraint 与 return / reference continuity。
4. **Optimization tie-break**：多个方案都满足上述要求后，再权衡 unwanted coupling、reference-plane disruption、via count、route length 与 routing simplicity；视觉整齐最后考虑。

Via count 与 route length 没有固定先后；若其中一项本身就是某 route 的 dominant constraint，则按前一层工程约束处理。不得为了让较低关键度网络少一两个 via 而明显恶化更关键的 route。

#### Layer、reference 与 return planning

遵循 Project layer / copper strategy，不预设 Bottom = GND 或固定的 Top routing / Bottom ground plane。当某层主要用于保持连续 reference plane 时，应控制该层 signal routing，避免实质割裂预期 return/reference path。需要且电气合理时允许 short crossover；保持其合理短小、避免长 slot / barrier、保护较高关键度 return path，并在可行时回到 primary routing layer。复杂高速、RF、HDI 等继续使用专项方法。

Return planning is early; GND implementation is flexible。若 local GND via、critical reference connection 或 critical current return 本身属于 critical loop / reference geometry，应与该 critical route 同步实现，不机械推迟到统一 GND pass。其他普通 component GND vias、stitching vias、bulk ground completion 与 polygon completion 可在 dedicated GND pass 完成，但所需 return geometry、via landing 与 reference continuity 必须提前规划并保留。

#### Placement reopen

遵守 B1 的“暂定宏观布局冻结”（provisional placement freeze）。只有 routing-critical constraint 无法合理满足，或小范围移动能显著降低 electrical、thermal 或 mechanical risk 时，才局部 reopen placement；不要为了一个 Ordinary via、视觉整齐或略短的 Ordinary route 频繁重开 Placement。

### B3 — Layout / Routing Review

先按第 2 节区分 Scoped Review 与 Formal Review。局部请求只检查目标及实质影响它的相邻耦合、参考面或回流；从下列方法和 Core Checklist 选择适用内容，不默认从板框查起，不输出完整 Checklist 或整板阶段门结论。只报告当前可支持的结论、已确认问题及依据、具体修改动作，以及实质影响判断的未核对项。发现范围外依赖时明确受影响判断与必要证据，不擅自扩大为整板审查。

正式整板 B3 使用完整适用的 PCB Layout Checklist：

1. 先确认审查对象、PCB / Git 版本、视图类型和证据限制。
2. 从板框、安装孔、连接器、机械边界和功能分区开始检查布局。
3. 结合项目需求检查关键电源、模拟、晶振、高速、MOSFET、保护、热和测试可达性。
4. 检查关键电流环路、敏感路径、回流连续性、换层、过孔、细颈和铺铜策略。
5. 用户在相关修改后执行 Repour；按 AI Context Guide 判断已有证据与必要增量是否足以支持当前复审结论，不机械重取全部视图。
6. 将需要跨回合追踪的重要问题写入 `docs/pcb_review.md`，普通即时建议不强制沉淀。

本正式 Review 不要求 DRC 作为默认输入，也不要求保存中间 DRC 记录。具体逐项顺序以 PCB Layout Checklist 为准。

## 7. 风险分类

- **高风险**：可能损坏硬件、造成不安全使用、反接/短路、关键连接失效、不可制造，或使关键规则/DRC 证据不可信；阻断当前阶段门。
- **中风险**：可能影响功能、信号/电源完整性、热、装配、可靠性、机械适配或造成高返工成本；制造前解决，或经合理豁免。
- **低风险**：主要影响可读性、丝印、探测便利或维护性；记录并安排处理。

证据不足不自动改变问题的电气严重性，但会限制问题关闭或当前 Formal Review 结论。

## 8. 输出格式

### B1 / B2 — 工程施工指导

按实际施工单元组织输出，可合并布局与布线说明；以下是提示，不是每轮必填字段：

```text
Current work unit / objective

Critical constraints / reasons / space to reserve

Coordinated placement / routing actions
<Keep fixed, move / route now, relevant order or conflict resolution>

GND / via / return / copper plan

Placement reopen — only if needed, with reason

Completion checks / material limitations

Minimum missing evidence — only if a current decision or verification needs it
```

需要时可附概念 sketch。无关字段省略，不要求 Formal Findings table、Stage Gate result、full-board checklist 或每轮持久化。

### Scoped Review

简洁输出“当前范围与可支持结论 → 已确认问题及依据 → 具体施工动作 → 实质限制 / 必要证据”。无问题可明确说明，但不得将局部未见问题升级为整板通过；不要求正式审查表格。

### Formal Review（A、B3）

### 当前结论

给出与模式匹配的结论，并紧接说明证据范围和限制。

### 输入与版本

| 输入 | 版本 / 日期 | 用途 | 追溯风险 |
|---|---|---|---|

### 问题

| ID | 区域 | 问题 | 风险 | 依据 | 所需动作 | 责任人 | 状态 |
|---|---|---|---|---|---|---|---|

建议状态：`待决策`、`待修改`、`待核对`、`待 EDA 核对`、`待用户确认`、`已修改 / 待复核`、`已关闭`、`已豁免`。

### 阶段门与下一步

先列阻断项，再列用户 EDA 动作、需要补充的证据和允许进入的下一阶段。

## 9. 禁止事项

- 不复制其他项目的数值、网络名、封装、尺寸、下单参数、问题或豁免。
- 不把参考项目当作默认规则集。
- 不虚构板厂能力、规则配置、Repour、DRC 结果或验证状态。
- 不为得到零违规而放宽、关闭或删除必要规则。
- 不把视觉整洁等同于电气正确或可制造。
- 不把未制造、未装配、未上电或未测试的状态描述为已完成。
