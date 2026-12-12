# traceable-schematic

郑州大学第二期科研绘图赛题 **challenge-98e5a474《科研示意图生成与编辑》** 参赛作品（Skill）。

- 入口：`SKILL.md`（YAML frontmatter 含 name/description）
- 设计说明与 16 个评分点对应：`SUBMISSION.md`
- 使用说明：`USAGE.md`　｜　本机实跑记录：`VALIDATION.md`
- 场景规范：`references/scene-spec.md`　｜　环境与导出：`references/environment-export.md`
- 脚本：`scripts/schematic_tool.py`（校验/布局/SVG/导出/差异/结果封装）、`scripts/self_test.py`（回归）
- 资源：`assets/`（合成示例、材料、配色与期刊预设）

核心主张：同一份 `scene.json` 同时驱动科学关系校验、布局、图例、导出与 `result.json`，
每个实体/关系/包含组都挂来源引文与定位，未决关系显式标注不确定性，交付可编辑源文件与真实导出件。

`assets/` 内所有材料为合成示例，不是平台案例，也不代表任何真实生物机制。
