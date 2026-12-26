# 建项与复核

核对批准的仓库、版本和完整 SHA。正式建项另核发布记录和标签。使用干净的对应提交运行下列示例，替换尖括号参数。将快照单独保存在项目外，清单摘要从可信生成端单独保管。离线首次加载先用可信工具核验 manifest.json 的 SHA256，再按清单逐文件核对摘要和路径集合，之后才使用包内代码。目录不可混入缓存、外部指令或其他版本。Python 使用 -I 时需自行配置脚本导入路径，常规使用干净环境和 -B。

~~~text
python -B scripts/snapshot.py <新目录> <完整SHA> <版本>
python -B <快照>/scripts/project.py <新项目> <清单摘要> <项目名> create <硬件版次> <EDA方式> <需求原文路径>
python -B <快照>/scripts/validate_project_repository.py <项目> <清单摘要> <项目名> --first
python -B <快照>/scripts/project.py <项目> <清单摘要> <项目名> move initial 2 --ready
~~~

首次门禁用 initial，已有项目用 advance 逐阶段恢复。先按[初始化方法](../.agents/skills/hardware-project-initialization/SKILL.md)判断需求与批准事实。仅确已就绪传 --ready，默认只读。授权推进才加 --authorized 和 --next 加下一步文本。脚本只记录判断，无法鉴别授权真伪。完成后省略 --first 核最终状态。脚本拒绝结构缺件并恢复转换前状态。

已授权的 move 在最终结构验证成功后自动把转换前后阶段、就绪输入、绑定和基线摘要记入项目 .tools/hpf/。记录失败会提示缺证，不撤销已验证的转换。只读查询、未就绪的推进及被拒的转换不留成功记录。它只能证明脚本观察到的状态，无法代替授权或工程审查。

### 试布留证

没有可追溯的候选历史时，AI 在每次试布得到结果后、覆盖工作文件前运行 trial。位置相对项目根，限 hardware/ 和 .tools/ 内获准保留的普通工程文件。提供能复现当时焊盘、障碍及路径的完整候选和同次测量，可追加必要输入，失败方案也保留。无需用户填写表格。

~~~text
python -B <快照>/scripts/project.py <项目> <清单摘要> <项目名> trial .tools/layout.json .tools/measurement.json
python -B <快照>/scripts/project.py <项目> <清单摘要> <项目名> select <选定的试布ID>
~~~

trial 在 .tools/hpf/ 下生成独立目录及 ID。event.json 记录 UTC、路径与摘要，文件按清单顺序从 0 编号保存。Stage 3 只记探索。Stage 5 比较后锁位前用 select 引用实际采用的候选，校验存档、版本、需求及规则摘要。选择记录不改图，另核实际锁定位姿与所选候选相符。工具不能证明试布先后真实性、输入完整性或工程合格。几何取舍和返工结果写入现有 PCB 记录，原件按保密范围保存。

已有项目硬边界改变先记录影响和失效范围，获授权后 move rollback 1 --authorized --next 复核变更，保留原状态来源和历史。重新核实基线，未就绪留在 Stage 1。获准且就绪后 move advance 2，并逐项复验。普通变更只查相关环节。未知项写明影响与最迟决定时间。

快照内运行检查器时输出、缓存、私有输入均另存项目 .tools/。首次提交前用 git check-ignore 和 git status 核实隔离。

进入 Stage 4 前按[结构约定](Project_Structure_Standard.md)登记设计源和 BOM。持久文档和随附复验脚本应能脱离 .tools/ 使用。私有资料只记允许披露的版本、范围、摘要与缺证影响，不硬链接本地隔离目录。需要私有输入的步骤单独列明，缺输入时相关结论为 UNVERIFIED。交付前从仅含受控文件的干净副本运行绑定验证器并试跑承诺可复现的命令，保留普通文档链接检查。
