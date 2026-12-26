# PCB 工程检查器与使用手册

从仓库根目录运行。联合检查只读传入数据并输出到终端。离线预览工具按指定路径创建新图。均不连接云端。由执行者从项目现有资料和 EDA 回读构造本次输入，用户无需手工维护第二份设计。先按 [工程入口](../.agents/skills/pcb-engineering/SKILL.md) 确定适用检查。

## 本机与新检出

Python 3.12+，完整检查安装[固定依赖](requirements.txt)。使用干净环境。输入路径相对工作目录，实际数据与输出放快照外的项目 .tools/，在快照根执行。导出清单只读，运行时禁用字节码缓存。

~~~text
python -m pip install -r checks/requirements.txt
python -B -m checks.example ../job
python -B -m checks ../job/manifest.json --full ../job/scope.json --basis ../job/decision.json --json
~~~

[模拟组装器](example.py)演示独立依据、模拟原生回读与制造输出的关联，仅写新目录。示例故意保留无法证明的会话、工艺与工程判断，完整命令预计退出 2。局部可仅提交受影响节并省略 --full 与 --basis。

| 退出码 | 含义 |
|---|---|
| 0 PASS | 仅输入中声明的检查成立。未提交的节不参与结论 |
| 1 FAIL | 出现给定约束的反例或差异 |
| 2 UNVERIFIED | 缺少输入、依赖、证据，或格式不支持。参数错误也返回 2 |
| 3 REVIEW | 需要工程复核，如标签跳转、回流截线或估算超预算 |

多个状态并存时退出码按 1、2、3、0 优先，保留全部明细。INFO 为测量或范围。任何意外异常或程序终止都不能视为通过。检查器不证明输入真实，也不能代替真实 ERC、DRC、DFM、独审或实测。合成样例和工程证据必须分开。

## 出图自检

- [SVG 渲染](render.cjs)仅供受控本地图纸。在快照根执行 `node checks/render.cjs <源.svg> <新图.png>`，输出到快照外。需已有可用的 sharp。按实际渲染包围盒提示文字重叠和同排易连读的相邻标注。相对字高仅用于筛查，AI 复读处置 REVIEW 和 UNVERIFIED，不用作工艺限值。复杂变换、字形替代和文字与导线等相交需另查。普通渲染成功退出只表示已生成图片，仍需读取诊断。无此依赖时可用现有渲染器或原生视图，无需为此安装工具。
- 需对照首版且无现成历史时，改用 `node checks/render.cjs <源.svg> <项目内隔离区的新目录> --keep-source`，一次生成 source.svg 和 preview.png，拒绝覆盖。关联原始设计版本。渲染失败仍可保留源，不能把缺图算作已读图。
- 对可确定重生成的图，用 `node checks/render.cjs --check <从当前设计另生成的.svg> <交付.svg> [交付.png]` 只读比较整张 SVG（仅归一 CRLF），可选在相同 sharp 环境按像素核 PNG。SVG 单独比较无需 sharp。两份交付图分别以重生成源为准，逐项报告。差异返回 REVIEW（3），定位过期输出或环境、元数据差异后复核。输入错误或依赖缺失返回 1 并提示 UNVERIFIED，同时保留其他已检出的差异。不能用交付图的副本代替重生成。
- 已有同面矢量几何时，可用 `checks.probes.silk_clearance(name, ink, openings, emit, minimum=硬限, preferred=目标)` 核实际字形与开窗净距（mm，Shapely 多边形）。压窗或低于硬限报 FAIL，单独偏离目标报 REVIEW。目标可省略，开窗未知用 None，确认无开窗用空列表。坏字形或坏开窗按索引报 UNVERIFIED，仍检查有效对象并保留已知违规。部分数据不能证明整体满足净距。按项目另核字高、笔画、字隙、裁切及操作含义。
- [铜形核对](preview.py)采用同一坐标系的 Shapely 二维多边形，单位 mm。source 和 drawn 都是层名到几何或几何列表的映射。source 独立给出应画各层的焊盘、走线、铜区，drawn 取真实送绘几何。holes 为贯通孔槽轮廓列表，已知无孔传空列表，未知传 None。盲埋孔需按适用层分别调用。缺层留待补证，确认空层显式给空列表。

~~~python
from checks.preview import copper_for_layer, inspect
top = copper_for_layer(source["Top"], holes)
# 将 top 交给绘图程序，再取实际送绘的各层几何 drawn。
inspect(source, drawn, holes, print)
~~~

面积容差 area_tol_mm2 默认 0，若有量化误差按精度说明依据。比较只能判断传入铜形差异，不能证明渲染后孔芯、层别和比例正确。检查最终图及关键局部，勿用同一份预期数据冒充绘制回读。试布过程见[候选留证](../docs/Project_Initialization_Guide.md)。

## 工程依据与声明比较

先按委托和工程类型划定范围，复用现有设计决定、项目记录和同版结果，AI 自行组装，用户无需重填。

- 真实工程完整候选执行联合检查，用 `--full`，另以 `--basis` 指定从批准决定、计算和原始资料冻结的独立摘录。不要从 manifest、scope 或最终布局倒推依据。旧清单可回放，缺独立依据保留 UNVERIFIED。来源真实性和完整性另核。
- 只交付离线模型时，按独立依据核工况、物理端点、可见连线、机械与试布、扣钻连通、回流、标识和同版输出。优先复用支持的检查节，格式不支持时用项目复算或实际读图补查，注明覆盖及剩余缺口。分节通过不得宣称联合通过。真实工程缺回读不能降格为纯模型。
- 局部变更只查影响范围。委托明确排除的工作标明不适用，适用但缺输入的保留 UNVERIFIED，已知 FAIL 同时保留。不得用模拟回读或虚构制造包补齐。

| 字段 | 来源与含义 |
|---|---|
| version、decision、target | 格式版本 1、批准决定及版本说明、五项身份和候选 revision。合法改版另存决定、允许差异与新绑定 |
| sources、archive_sha256 | sources 每项给 file、location 和 sha256，使用本地可信路径和原资料版本。另绑当前批次制造包。内容摘要只能核内容 |
| devices | 按当前位号冻结 part（厂商料号）和 footprint（封装名称）。每个字段分别核对 pins.devices 的三份申报、原理图网表 Manufacturer Part 与 FootprintName、PCB parts 的料号与封装名。可比值冲突为 FAIL，缺字段、缺回读或缺冻结依据为 UNVERIFIED，其他字段继续检查。封装名称相符仍须核实体落脚图。 |
| rules | 同 requirements 格式。分别与 scope、申报和可解析原生值对账。线宽仅支持适用的网络直线和单一 Track 表，区域优先级另核 |
| routes | 每行按网络、源脚、宿脚、主干宽度、扇出下限、最长连续窄段排列，尺寸用 mm。按有向源宿身份分别核 scope 和 manifest。限值不同为 FAIL，缺独立路径、缺表项或无法解析为 UNVERIFIED |
| mechanical | outline 为左下原点 x、y、宽、高。holes 按孔名给工具 radius、孔径 diameter 及冻结 at 或试排 limits。parts 按位号给 fixed、固定中心 at、从元件原点到外廓中心的局部 offset、外廓 rot 为零时对应的原生角度 zero_deg、顶视操作区宽高 access。单位 mm，底面先镜像局部 X 再旋转 |
| placement.current（待检） | 各件另给 native_rot、native_lock、side（top 或 bottom）。locked 表示用户固定意图。access 按位号列顶视操作区宽高。投影相交需复核高度、方向、实装。非矩形板、任意角外廓另核 |
| conditions | 每个工况按名称给 unit、mode、window、observed、guaranteed 和版本 version，conditions 子对象列实际控制模式、温度等适用条件。与 safety 同名项逐值比较。禁止从可工作范围推出精度 |
| loads | 按同时存在的负载给 amps 和有序 supply、return，每段为 [网络, 源脚, 宿脚]。公共段使用相同方向和端点以求和。不同工况分开计算，峰值和热另核。分流点在铜面或无物理脚时另做路径分析 |

完整模式中，手填的连接模式、辐条及保证标记不能证明观测。按独立目标核原生设置、正片制造层的区域、闪孔、直线、扣钻截线和实际连通。独立连接或辐条要求对应的焊盘须列入 exits，缺项为 UNVERIFIED，单条出口无法解析时继续核其余焊盘。独立铜区判读使用制造闪孔和贴近盘边的截线，手填 bounds、offset 仅用于示意截线。缺区域、平行线叠加或无法确定连接模式时留待复核。单截线不能签核热性能或焊接。精度对照限有原生段号、四位小数 mil 和同批次 Gerber 的直线。图形增量单列。文字、图元、端点和读者实读分别验收。

来源逐项核验。部分来源缺失、损坏或摘要不符时，逐项保留有效 decision-v1 所列分节与冻结决定、申报及回读间的差异。其他资料即使摘要正确也不能代替缺失的决定，批次绑定和无依据分节仍为 UNVERIFIED。不能据剩余来源推定全部依据充分。没有有效来源时不使用该冻结决定签核或判定冲突。

## 完整任务与局部任务

按[阶段衔接](../docs/08_Project_Workflow.md)分别判定设计、工程交付和制造准备。Stage 6 仅交付工程时，完整检查仍如实列出缺失的制造包。若缺项只关系生产提交，说明本次不涉及制造即可，无需为清除提示提前制作生产资料或请求批准。依赖该数据的实铜、钻孔或回流判断须补取同版有效证据，缺证仍阻断相应结论。Stage 7 核实际提交数据，复用仍有效的同版完整 DRC。

先独立冻结检查范围。缺清单或不支持的格式保留未验证，确实不适用需提供独立理由。

- basis 记录来源及冻结版本，target 绑定五项身份和候选 revision。parts 取 BOM，keepouts 取机械基线，faults 为工况名，local 为无向直连对，routes 每行按网络、源脚、宿脚、主干目标、扇出下限、最长连续窄段（mm），rules 逐对象给项目要求。完整模式要求八节、器件绑定、机械基线和全量制造包。遗漏逐项列在 coverage。程序只能与已冻结的要求对账，不能证明其来源独立或没有遗漏。
- --full 独立核 成对 value 格式的 nr → Physics.Track → 单表 mm 最小值，以及全网原生直线最小宽度（误差 0.00001 mm）。只用在确认没有区域专例的同一作用域。默认宽度不能冒充最小宽度。分区、差分、层别表、网络类继承和跨区优先级须另查。checks.probes.region 只模拟单层矩形覆盖，不接实机。
- delivery.current 与 reopened 各增加 readback 两路径，顺序同 pins.readback，分别重算 full_digest 并与 content、目标版本核对。另比较 SVG 文字多重集、位置、属性和祖先变换，忽略生成 ID 和独立文字排列顺序。内容变化 FAIL，位置或样式变化 REVIEW。非文本图元、CSS、遮挡、叠放和字体渲染须看图。没有两批来源不能证明重开。示例 simulation 仅校验两组模拟对象的排序 JSON 摘要，不可用于交付。
- 自动程序不能签核本版尚未采集的工程判断。完整检查即使结构对账相符，仍明确列出来源、装配、视觉、区域、热与实机等缺口，不能据退出码宣布工程通过。保留全部 FAIL，再分别记录实证、人工复核和未完成项。
- [probes](probes.py) 的 overlap 用同坐标系可见框，crossings 查原生线段内部穿脚，trial 按线半宽和净距筛单面折线。copper.returns 给 name、net、side、points，检查所给参考走廊在扣钻后起点铜块上的中断。按端点核起点铜块归属，另核真实回流和替代层。exits 可给 thermal 的 goal（mm）、heat 和 paste（证据出处），单截线偏窄时提示，出处须另核。

## 联合检查

- 单项任务可只交一节。联合检查 pins、schematic、placement、copper、rules、delivery 或多条路径时，各节及每条路径分别附 target，含 project、board、schematic、page、pcb 和候选版本 revision。用对应回读或导出批次的实际来源绑定，禁止事后批量填相同值掩盖来源缺口。safety 独立于工程身份。缺少可核身份或版本时联合结论为 UNVERIFIED，已知矛盾仍报 FAIL。
- 有 pins.pcb 时，按物理脚号、网络和多重性核对铜端点，检查布局缺件、原理图局部端点和路径网络。若 PCB 表提供坐标，需给全，铜坐标按 mm 保留六位小数对账。脚号相同的多个焊盘可重复，同脚异网报冲突。
- 铜检查默认全量。只查局部时仍提交完整 pins.pcb，并在 copper.include_nets 列明具名网络，铜焊盘表需覆盖这些网络的全部端点。输出列出排除数量，排除网及 NC 与选中网之间的短路未覆盖。交付前应跑全量。
- 单项资料不足时继续核对其他独立证据。以全部明细和退出码为准，单节 PASS 不覆盖 consistency 的失败或缺证据。

## 输入约定

- **safety** 是待核工况数组。name、basis、unit 给出来源和单位，observed 和 window 是同单位闭区间。inside 要求完全落入，avoid 要求完全分离，边界接触也算相交。guaranteed 仅在依据充分时为 true。数值由独立计算或实际输入提供。例子可见故障注入测试，测试窗口不表示真实电池限制。
- **pins** 用 intent、schematic、pcb 三份独立端点。每项 ref、num、n 依次为位号、物理脚号、网络名，确认 NC 为留空字符串。保持多重性，明确合并脚、同脚多盘和非电气孔。rename 可传旧位号到新位号的映射。可选 devices 以更新后位号为键，每项含 intent、schematic、pcb 三个对象，均给实际 part 和 footprint 标识。未提供时只比端点。实体落脚图另查。
- 支持用 jlc_netlist 文件路径替代 schematic 端点数组。当前仅支持 逐行括号、网名、位号-脚号及后续属性的文本子集，不接受有歧义的复合连字符。另传 explicit_nc 数组作为无网证据。没有它时有 NC 的设计只比较具名端点，并报告未验证。
- **schematic** 用 nets 声明实际端点网络，wires 为可见实连边，两端为脚或结点标识。local 是应可直接沿线追踪的端点对。跨页、共享电源等合理标签不列入 local。只凭图片不补造导线。检查仅覆盖已声明的回路。
- **placement** 的 current 和可选 baseline 兼容[上游](vendor/README.md)核心格式。以 mm、顶视、Y 向上、旋转前宽高和外廓中心表示。固定器件在独立基线内标 locked。板框及命名禁布区一并监视。容差 tol_mm、tol_deg 缺省为 0，按源分辨率明确设置。自由孔变更先作为试排比较，获认可后才更新基线。矩形用两角，圆形用圆心和半径。
- required.parts、required.keepouts 为独立清单。先核缺件、未归属焊盘和机械包络。仅在轮廓、孔、工具和插拔等输入已确认时设 confirmed_envelopes。近距 near 设 max，安全间距 apart 设 min。上游经验间距已关闭，强制间距必须逐对提供。上游类别豁免只认独立 baseline 中的类别和悬出许可，当前类别不授予豁免。输出按面裁剪的矩形包络并集，未扣操作禁区。非正交与异形边界需人工复核。
- **routes** 是独立指定的实际源宿路径，有序 segments 两端为 [x,y,层]，同层段给 width，换层在同一点传 via 为 true。直线按 mm 计算，弧线先离散。min_width 为主干目标，neck_floor、allow_neck_mm 为允许最窄值与最长连续窄段，缺省不允许收窄。effective_min 必须来自生效规则。detour 仅提示。current_a、sheet_mohm、budget_mv 一起给出时估算单条走线压降。排除并联、焊盘、回流、过孔和接点损耗，不据此判载流能力。
- **copper** 可用 archive、sha256 加 pads，或像样例一样给出 top/bottom 两层 WKT、pth/npth 钻孔文本与 pads。每个焊盘给 ref、num、n、x、y、layer，通孔加 d 为 true。按各层最终铜独立求连通，扣除钻孔后仅金属化孔连层，检查端点缺铜、合网、断网及 NC。exits 可选 pin 和外扩 offset，默认定位贴片焊盘闪孔，也可明确提供 bounds。截线包含同一连通域经过测量周线的所有交段，需结合局部图确认出口方向、热路径和可达孔。
- **rules** 以网络、分段或焊盘为键，requirements 给项目约束，effective 给适用范围与优先级解析后的实际规则，observed 给导出或实铜测量。支持 min_width、min_clearance、min_mask_web、min_spoke_width、min_spokes、min_via_drill、min_via_outer 和 connection。尺寸以 mm 给出，辐条数按条。连接方式填 solid 或 thermal，实测可填 isolated，勿用铜区填充方式替代焊盘连接。规则过松提示复核，成品几何违反已定约束判失败。此项比对提供的证据，不自动推断厂商阈值或识别辐条。
- **delivery** 核 target、current、reopened 的五项身份，current 与 reopened 另给 airwires 与实际归一化摘要 content。另交两批 readback，见上文。其余布尔值按样例逐项提供，必须有证据。缺项按未验证，禁止复制示例 true。编辑器的运行结果由执行者核实，工具只比较输入。

### 机械和路径复验

- 基线 near、apart 即使从 current 消失仍按当前几何复算，跨面约束也保留。板框左下角用 board.origin = [x,y]。缺省支持旧 board.x、board.y，各坐标默认 0。两种表示并存时按 origin 对账，冲突坐标另报 FAIL。禁布面省略即 both，不接受 null。只有基线圆形禁布的 movable 为 true 才允许调整孔心并转 REVIEW，仍核直径、面别、例外与当前位置冲突。另核板边约束放宽、额外悬出豁免与基线指定区域。
- 每条路径声明 net、source 和 sink。源宿各给 pin（如 J1.1）与独立取得的 at 坐标 [x,y,层]，顶底层用 1、2。当前模型按焊盘中心核对，边缘入盘和铜面分流需另核。缺锚点仍可测量，完整路径未验证。允许收窄也必须满足生效下限。rules 中同名网络或同名路径的 min_width 视为全段下限，存在局部专例时按同一规则作用范围分段提交，避免把主干目标当全网下限。

## 只读采集

使用 python -B -m checks --normalize <文件> 转换单页 rs/rp 回读。输出到终端，仅表示格式及关联可解读。

在实际清单中仅提供 pins.intent、可选 rename 和 pins.capture 文件路径，即可直接对账。capture 与手填的 pcb、schematic、jlc_netlist、target 互斥。转换校验同板身份、单页与符号脚覆盖，读取具名网表、器件位姿、封装引用、焊盘和直线段，PCB mil 转 mm。暂不推断 NC、合并脚、实际面别、焊盘外形、主路径顺序或生效规则。网表不全时用独立的显式端点输入。

转换结果对上述字段和五项身份排序后计算 SHA-256，作为该回读的 target.revision。只在确认同一快照的其他证据上引用该值。部分摘要含 outline、可见 wires，未覆盖其他铜、规则及完整图面，不能直接充当 delivery.content。仅在获准本地目录处理真实工程数据。

[采集脚本](read_placement.js) 是官方 CLI invoke 的函数体，不是独立 Node 程序。仅在目标私有工程获准读取、身份确认、PCB 已激活且本机 help/doc 核实接口后使用。传入 __CLI__.args.target，字段同 delivery.target，必须是完整标识。脚本前后检查 [活动文档](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_selectcontrol.getcurrentdocumentinfo.html) 和 [Board 关联](https://prodocs.lceda.cn/cn/api/reference/pro-api.dmt_board.html)，不打开、切换或保存文档。执行者另核用户、空间、私有属性与模式。

返回值为 placement 草案。ID 前缀、层号、mil 单位、旋转与壳体外扩均须按客户端验证。遇到归属歧义、未知层或不支持的焊盘几何时停止采集，按真实接口核对。非正交保留 rot_actual。补齐 required、外壳与板框实际轮廓、孔槽、工具与线束禁区，逐一解释 omitted 和 unassignedPads 后移除已核对的提示。bareHoles 列出未归属的圆形非金属孔，保留 unassignedPads 提示，仍须与完整钻孔对账。采集器仅有模拟验证，新环境需另验。

制造筛查只适用已确认的双层、正片、mm、非拼板包。要求单一 GTL、GBL、Drill_PTH_Through.DRL、Drill_NPTH_Through.DRL。嘉立创独立 Via 文件不重复计数。Gerbonara 读取铜层，特定钻孔适配器仅处理已核的公制显式小数绝对坐标、圆孔与 G85 直槽。曲线和圆形用多边形近似。位于极限的细缝、盲埋孔、特殊极性、热模型、外形与完整工艺须另行验证。不得仅凭该程序输出提交制造。

## 原生回读

- 单页双层原生数据给 pins.readback 两个文件路径，依次为原理图和 PCB 的 value 回读，另给目标、实际两表和独立意图。与 单页 capture 格式互斥。用 capture.full_digest 计算 target.revision 和此范围的 delivery.content，覆盖符号、线组、可见属性、网表、PCB 对象、板框、规则和层叠。沿用 成对 value 的精度和排除项，仅支持该导出结构、整数角及未使用差分规则的板。完整图面、ERC、DRC 和制造输出独立复核。身份由取证人核实，摘要不能验证文件出处。
- 声明 devices 时使用 Manufacturer Part 和封装 name，另核 UID、供应商件号及封装 UUID。按完整脚表遍历可见连通组，实线只按同组显式四元坐标边构建。路径按同网、层、直线段逐条匹配，可反向，端点容差 0.002 mm，宽度 0.00001 mm。拆段、弧线、平面路径先人工核实适用性。实铜只检查中心线与已归网铜的交集，非完整线宽间距 DRC。裸孔、焊盘圆孔和过孔按位置及直径 0.005 mm 对账。无 readback 时路径和器件声明不能证明实得，联合制造包或 devices 缺原生回读报未验证。原生线组逐组、逐边隔离错误，坏记录与已定位的跨网同时报告。
- baseline 圆孔可附 limits [xmin,ymin,xmax,ymax]，movable 仍只认基线。设备类别、孔位、外廓的确认必须有独立依据。


### 输入换批与支持的适配器

从独立模块计算和引脚表另存 upstream，decision.intent 按当前位号列完整物理脚多重集，不含历史别名。改位号时冻结表使用已批准的当前位号，保存映射来源。若 pins.intent 仍用旧位号，提供 pins.rename 旧到新的单射映射，工具仅对这份原意图转换一次。其余申报和回读使用当前位号。映射是否已获批准另核。无独立表时保留设计符合性缺口。相同目标换批核实适用性后调用 checks.bind.bind(previous, target, archive)，单独保存返回值和本批 scope，保留原决定与原包摘要。改变对象、约束或来源须重新审查，不从最终铜反推限值。结构化来源可标 format 为 decision-v1，按示例核原始字段与决定是否一致。文件哈希只核内容，须在外部保存可信原始摘要。

capture.normalize 只处理单页 rs/rp。capture.full_digest、reconcile、native_pads 处理成对 value 导出，缺项不跨格式猜测。见[完整合成样本](example.py)的 observe 和 output。模拟回读故意相同以展示无法证明独立重开，模拟布尔项也不能证明真实事件。工况、连接、规则、制造包以及回读应分别取证，原始报告与后续补证分开。
