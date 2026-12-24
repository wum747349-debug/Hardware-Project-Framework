# 布局检查器来源

[studio-edul/pcb-layout-skill 原始脚本](https://github.com/studio-edul/pcb-layout-skill/tree/62921624db3dffdb0afa097f6b270f68acde3c4d/skills/pcb-layout-design/scripts) · [MIT](LICENSE)

固定提交 62921624db3dffdb0afa097f6b270f68acde3c4d。原样引入 placement_check.py 和 baseline_diff.py。由 checks 适配器提供数据、显式设定项目约束并解释结果。另基于该版本 placement_from_easyeda.js 改编 [只读采集脚本](../read_placement.js)，同样保留 MIT 许可。增加目标检查与漏件报告，移除自动重命名和板边规则默认值。不启用上游整包 Skill、安装器或桥接服务。更新时核对许可、差异和回归结果。
