# Hardware Project Framework

结构 2 开发候选，供离线评估。正式项目继续使用原固定版本。

- [项目使用指南](docs/Framework_User_Guide.md) · [建项](docs/Project_Initialization_Guide.md) · [八阶段与退出条件](docs/08_Project_Workflow.md)
- [工程入口](.agents/skills/pcb-engineering/SKILL.md) · [上下文与专项路由](docs/AI_Context_Guide.md) · [工具能力](references/toolchain.md) · [检查器](checks/README.md)
- [结构](docs/Project_Structure_Standard.md) · [模板](docs/Project_Template_Guide.md) · [维护与发布](docs/Framework_Maintenance_and_Release_Guide.md) · [采用](docs/Framework_Migration_Guide.md) · [变更](CHANGELOG.md)

维护验证使用 Python 3.12+、[固定依赖](checks/requirements.txt) 和 Node 22+，在仓库根运行 python scripts/validate_framework_repository.py。
