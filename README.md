# traceable-schematic（v2.0）

郑州大学第二期科研绘图赛题 **challenge-98e5a474《科研示意图生成与编辑》** 参赛 Skill。

- 入口：`SKILL.md`（任务形态路由 + 工作流）
- 配方与 JSON 契约：`WORKFLOW.md`
- 设计说明 / 16 点评分对应：`SUBMISSION.md`　｜　实跑记录：`VALIDATION.md`　｜　用法：`USAGE.md`
- 脚本：`scripts/schematic_tool.py`（brief / preflight / validate / export / diff / finalize）、
  `scripts/svg_ops.py`（给定 SVG 的带原值守卫编辑 + 审计 + 端口实测）、
  `data_bind.py`（数据表→颜色/类别码/计数图例）、`evidence_tool.py`（PDF 页级引文 + 比较数值复算）、
  `scripts/self_test.py`（18 项合成正反例）
- 资源：`assets/`（合成材料/场景/表/claims、配色与期刊预设）、`references/`

两条主路径：① 新建/重画：scene.json → 可编辑 SVG/PNG/PDF/EPS/TIFF + 契约 result.json；
② 保留来源的编辑：在给定可编辑 SVG 上按 id 定点修改（old 守卫、protected 校验、不覆盖原稿），
或用同一张测量表刷新颜色、类别码与图例计数，并可用 PDF 物理页引文与独立复算核对图上数值。

`assets/` 内容均为合成示例，不是平台案例，不代表真实生物机制。
