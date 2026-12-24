# 离线复现

先固定候选完整提交，核对[基线](baseline.md)。在根目录运行 python scripts/validate_framework_repository.py。CI 对所有 push 和 pull_request 触发，私有回放除外。固定依赖见[清单](../../checks/requirements.txt)。新样例的全输入构造与诊断见[手册](../../checks/README.md)。

仅在获准的原机执行 python -B experiments/offline/run.py <固定源仓根目录>。不使用优化模式，输出留本地。源仓 experiments 受版本控制的证据须与基线相符。P2/P3 由 historical.py 保留 5 项原测试，P3 原包取 .tools/P3-LiIon/gerber.zip。Buck、V2 和 V3 分别读 .tools/u05、.tools/v2、.tools/v3，按源仓 Upgrade-V1 和 U6 实施报告核对原包。缺失为 UNVERIFIED，禁止上传。其余 74 项原断言按同名方法在 tests 中执行，另有结构、批次和来源反例。执行目录提取用 scripts/snapshot.py，禁止以完整仓库替代隔离目录。
