---
name: traceable-schematic
description: 生成或定点编辑可溯源、可编辑的科研流程/机制/结构/概念示意图，交付可编辑 SVG+JSON 源、真实 PNG/PDF/EPS/TIFF 导出件、来源与数值核对记录、以及符合案例 output_contract 的 result.json。适用于：从论文/方法文字/表格/草图绘制机制通路图；修改给定可编辑 SVG 的指定对象并保留其余 ID 与几何；按数据表刷新实体颜色、类别标签与图例计数；按 PDF 页码核对引文并重算图上比较数值；核查箭头/抑制符实际落在哪个端口。用户提到科研示意图、mechanism/pathway diagram、schematic generation/editing、保留来源的修改、图例与数据不符、箭头方向/包含层级修正时使用。不用于统计图表/数据图（柱状折线散点）、海报封面、艺术插画、一般图像美化、论文写作或综述。
---
# 科研示意图（traceable-schematic 2.2）

把每一条连线写成一条能与材料比对的陈述：**起点、作用类型、终点、条件、出处**。先定科学实体与分支，再排版面。概念相关、层级包含、因果、时序、激活、抑制各有不同图法；没有方向依据时不画单向箭头。

## 0. 先定任务形态，再选路径

| 任务形态 | 首选路径 | 关键命令 |
| --- | --- | --- |
| 新建/重画：材料 → 示意图 | scene.json 驱动全链路 | `brief` → `export` → `finalize` |
| 编辑给定**可编辑 SVG** | 在原 SVG 树上改指定 id，保留其余对象 | `svg_ops.py audit/edit` |
| 数据表驱动图例/颜色 | 表 → 实体颜色+类别码+计数图例 | `data_bind.py` |
| 核对引文/页码/图上数值 | 逐条 claim：原文页码+复算+成品文字 | `evidence_tool.py` |
| 查箭头是否接对端口 | 量测连接器起终点与节点锚点距离 | `svg_ops.py audit --ports` |
| 按真实数据改给定柱形高度 | 线性刻度换算 y/height，带原值守卫 | `svg_ops.py scale-bar` |
| 编辑后的给定 SVG 要出真实预览 | 直接渲染该 SVG 为 PNG/PDF/EPS/TIFF（按 mm 归一页尺寸） | `schematic_tool.py svg-export` |
| 层级/包含结构无坐标 | 结构树 → 嵌套分组 scene（自动布局） | `schematic_tool.py tree` |
| 已有可编辑 SVG 要证明改动最小 | 受保护对象不变 + 逐项差异日志 | `svg_ops.py edit --log` |

所有脚本在 `/skills/weekly-skill/scripts/` 下；本地开发在 `scripts/`。**优先编辑给定 SVG，不要用重画的简图替代已给的可编辑原图。**

## 1. 读工作单与材料

```bash
python3 /skills/weekly-skill/scripts/schematic_tool.py brief --input /input --out /app/work/brief.json \
  --find "Figure 3" --find "IC50"
```

产出：`case_id`、`output_contract` 的字段/必填/类型、`task.md` 中明写的参数（dpi、mm、格式、pt）、材料清单（PDF 页数与取文方式、CSV 表头/行数、SVG 的 id/文本/marker、位图尺寸）、`workorders`（输入里任何 *workorder*/工单 文件与 `case.json` 多余字段）、以及 `--find` 术语在真实 PDF 中的**物理页、词框坐标与整行上下文**。

- 用 `locate` 的页码打开对应原 PDF 页面核对图注、单位与分组条件；扫描页须渲染或 OCR。
- 先记录 `output_contract` 的字段名与类型，`result.json` 必须逐字段给出（见 §7）。

## 2. 证据先行

- 每个实体、关系、分组都要有 `evidence_ids`；每条证据记 `source_id`、`locator`（页码/段/表行列/图区）、`quote`（**连续原文**，不改写）。
- 数值与单位逐字对照；图上出现的差值/倍数/百分比必须能从原始记录独立复算（`evidence_tool.py`）。
- 任务指定某编号图件（如 figure03）须使用原始生物学来源时：用 `brief --find` 在原始 PDF 定位图与图注，不凭记忆或通用图库替代。
- 不确定/冲突关系写 `status: uncertain/conflicted` + `uncertainty` 原因，并且不画成确定因果。

## 3A. 新建/重画：scene.json → SVG/PNG/PDF

```bash
python3 scripts/schematic_tool.py export --spec work/scene.json --out-dir output --basename figure \
  --formats svg,png,pdf --dpi 300 --width-mm 180 [--preset nature_double]
python3 scripts/schematic_tool.py finalize --case input/case.json --out-dir output --basename figure --task input/task.md
```

规格见 `references/scene-spec.md`，符号/图例/字号规范见 `references/style-guide.md`；从 `assets/templates/` 四类模板（`mechanism_lr`、`flowchart_tb`、`containment_hierarchy`、`concept_map`）或 `assets/example_scene.json` 复制起步最省校验往返。要点：

- `canvas.height: "auto"` 让画布按内容定高（写回 scene.json）；含分组时自动留出组标题空间。
- 布局：层内重心排序减少交叉；跨 ≥2 层长连线自动走底部通道、同源错开出口，从目标侧边进入，不穿节点；分组交界自动加间距。
- 图例：关系图例（含「（不确定）/（来源冲突）」状态变体）+ 类别图例（按 `kind` 与颜色计数）+ `legend.entries`（数据映射条目）；条目颜色未被使用会告警。
- 子图编号：`annotations[].position: "panel"` + `group_id`，自动贴组框左上角并白描边。
- 箭头/抑制符是**显式几何元素**（不靠 SVG `<marker>`，避免部分渲染器丢符号）；实体/关系文字有稳定 id（`node-<id>-label`、`relation-<id>-label`）可被下游定点修改。

## 3B. 编辑给定可编辑 SVG（保留其余对象）

```bash
python3 scripts/svg_ops.py audit given.svg --out work/given.audit.json
python3 scripts/svg_ops.py edit given.svg work/edits.json revised.svg --log work/edit_log.json
```

`edits.json`：`{"protected":["未应改动的id"],"edits":[{"id":"label-a","field":"text","old":"Panel A","new":"Panel A2","source":"Methods p.4","reason":"..."}]}`

- `field` 可用 `text`（指向 text/tspan，或只含一个 text 的组）或任意属性名（`fill`、`marker-end`、`d`…）。
- `old` 必须给出且与文件一致（守卫），不一致即报错；`protected` 中对象改动即报错；输出不得覆盖原稿。
- 改完必须用 **`schematic_tool.py svg-export --svg revised.svg --out-dir output --basename figure --width-mm 180 --dpi 300 --formats svg,png,pdf`** 重新导出真实 PNG/PDF（给定 SVG 直接渲染，PDF 页尺寸按 width_mm 归一，记录后端与字体），不要沿用旧预览；`edit_log.json` 记录源/产物 SHA-256、每项 bbox 与保护结果。
- 数据驱动柱高：`svg_ops.py scale-bar given.svg plan.json revised.svg --log log.json`，每项 `{id, value, ticks:[[数值, y],...], baseline, old:{y,height}}`（线性轴插值，不外推；值越界、height≤0、old 不符即报错）。对数轴/堆叠图须另按实际坐标重算。

## 3C. 数据表 → 颜色/图例（图例与数据联动）

```bash
python3 scripts/data_bind.py work/plan.json --scene-in work/scene.json --scene-out work/scene_bound.json --out output/data-map.json \
  [--svg given.svg --svg-plan work/svg_edits.json]
```

`plan.json`：`table`、`where`、`key`、`value`/`unit_column`/`unit`、`basis`、`bands`（严格上界 `below`，末档不填）或 `categories`（表内已有类别）、`missing`（未报告记号单独一档）、`targets`（实体→scene 实体 id，或 SVG 的 swatch/text 对）。给 `--svg ... --out-svg revised.svg` 时直接把 `fill` 与类别码文字写回给定 SVG（另存、带 old 值与 `protected` 守卫、写编辑日志）；`--svg-plan` 只输出计划不落盘。

- 未知类别、缺单位、重复 key 一律报错停机，不猜阈值。
- `counts_by_code` 为当前条件下**去重实体数**；空档保留计数为 0；未报告与真实零分开。
- 输出 `legend.entries` 含 "低（L）: 1 个实体" 这类条目，颜色与实体一致；给定 SVG 用 `--svg … --out-svg …` 直接写回，随后 `svg-export` 出预览。

### 3C-2. 层级/结构树（tree）

```bash
python3 scripts/schematic_tool.py tree --spec work/structure.json --out work/scene.json
```

`structure.json`：`root` 递归 `{id,label,evidence_ids?,columns?,members:[...]}`（无 `members` 为叶节点）；可选 `sources/evidence`、`panel`、`leaf_width/leaf_height/gap_x/gap_y/columns`、`width_mm/dpi`。输出 manual 模式 scene（嵌套 `parent_id`、组标题、自动画布），再走 `export`。只表达“整体—组成部分”，先后/因果仍用 relations。

## 3D. 引文/页码/数值核对

```bash
python3 scripts/evidence_tool.py work/claims.json --svg output/figure.svg --out output/evidence_report.json
```

`claims.json`：每条 `{id, claim, source:{file,page|record,quote}, calculation?:{...}, target:{svg_id|text}}`。

- `source.page` 为 **PDF 物理页**；`quote` 规范化（连字/软连字符/断行/空白）后做连续子串核对；页码不对或引文不存在 → `mismatch`，不通过改写引文规避。
- `calculation`：`value` 与 `reference` 各自定位到真实标量（CSV `record`=表头后第 1 行起、`column`、`where` 作条件复核、`unit_column` 单位；JSON 用 `pointer`），`operation` 取 `difference/ratio/relative_percent/relative_decrease_percent/percentage_points`，`places` 四舍五入，`label_template` 生成显示文字并与 `target` 实际文字比对。分母写错、单位不一致、参照为零会如实标 `unverified`。
- 输出逐条 `verified/partial/...` 与复算过程；引文匹配只证明文字存在，不替代科学解释。

## 4. 端口审计（箭头到底接在哪）

```bash
python3 scripts/svg_ops.py audit final.svg --ports work/ports.json --out work/ports_report.json
```

`ports.json`：`[{id, from:{id,anchor:[u,v]}, to:{id,anchor:[u,v]}, tolerance, source}]`。`anchor` 是对象外接框内的比例坐标（如右边中点 `[1,0.5]`）。脚本读取连接器真实端点（支持 `marker-start/marker-end` 与显式 `relation-symbol` 几何，箭头尖端按深度折算），量测到锚点距离；超容差 → `review`。无 marker 且无显式符号的连接器会明确说明需目视，不默认通过。

## 5. 导出与目视验收

后端按真实可用性逐级尝试：CairoSVG → Inkscape → rsvg-convert → Matplotlib → PyMuPDF → ImageMagick；每次尝试（成功/失败原因）写入 `figure.manifest.json`。字体按有序栈逐字符回退并记录实际字体；失败后端留下的半成品会被删除。

看 `figure.validation.json` 的 `warnings`：`print_density_low`（缩印 <5 pt）、`whitespace_excess`、`legend_entry_unused`、`font_glyph_gap`、`edge_crossing`。`svg_symbol_check` 逐条确认有向关系都画出了箭头/抑制符。

打开真实 PNG 与 PDF 渲染页检查：缺字、上下标、箭头端点、标签遮挡、分组边界、图例与实例一致、缩印可读。自动审计不替代这次目视。

## 6. 保留来源编辑的差异

```bash
python3 scripts/schematic_tool.py diff --before work/base_scene.json --after work/scene.json --out output/changes.json
```

改科学内容必须有新证据并进 `requires_scientific_review`；改版式不得改变关系含义。

## 7. 封装 result.json（契约驱动 + 自检）

```bash
python3 /skills/weekly-skill/scripts/schematic_tool.py finalize --case /input/case.json --out-dir /app/output --basename figure --task /input/task.md
```

- `output_contract` 若是 JSON Schema（`properties`/`required`）：按属性名逐项填**真实相对路径**（如 `figure_svg→figure.svg`、`audit_file→figure.validation.json`、`source_map→figure.evidence.json`），`status` 映射到契约枚举；填不出的必填项写 `null` 并进入 `uncertainties`。
- 若是字段名列表（`["case_id","figure_svg",...]`）：逐字段按同名产物填充（`uncertainties/notes` 作数组，`status` 映射枚举）。
- 若是普通键值对象：识别键填产物，其余键逐值保留。同时保留 `case_id` 与整个 `output_contract` 深拷贝。
- `figure.contract_check.json` 给出：字段映射、未填必填项、**产物结构解析**（SVG 文本+图元、PDF 页数/字体、位图解码）、`task.md` 参数比对、`compliance_checks`、`exceptions`。`result.json` 原子写入。

## 异常与降级

| 情况 | 处理 |
| --- | --- |
| 材料缺失或方向无依据 | 记 `uncertain`/缺口；需要阶段成果用 `export --allow-incomplete`（DRAFT 水印）并 `--status partial`。 |
| 引文页码/原文不符 | `evidence_tool` 标 `mismatch` 并回到原 PDF 对应页核对；不改写引文迁就。 |
| 引文无法自动提取 | 标 `not_checked`，人工/视觉复核并在 `exceptions` 写明。 |
| 字体无字形 | 字体栈回退并记录 `font_substituted`；仍缺字有 `font_glyph_gap` 告警，换 `font_family` 重导，缺字图不能作为完成件。 |
| 某格式导出失败 | 看 manifest `attempts` 换后端；保留 SVG 与成功件，如实 `partial`。 |
| 给定 SVG 的 id 缺失/重复 | `svg_ops audit` 报重；先补具名对象再编辑，不整图重画替代。 |
| 数据表未知类别/单位不符 | `data_bind` 停机并列出记录；先核原文，不放宽阈值。 |
| 契约必填填不出 | 写 `null` 并进 `uncertainties`/`exceptions`，不自造替代字段。 |
| 时间不足 | 保留已落盘的可编辑源与真实预览，先完成 `result.json`，不做无明确错误依据的风格微调。 |

## 最小示例与自检

```bash
python3 scripts/schematic_tool.py export --spec assets/example_scene.json --out-dir /tmp/ts-example --basename example --formats svg,png,pdf
python3 scripts/self_test.py --out /tmp/ts-selftest.json
```

`assets/` 全部为合成示例（材料、场景、表、模板），不是平台案例，不代表真实生物学；模板均带合成材料引文，校验通过后可直接修改使用。`self_test.py` 现为 22 项。更细的配方见 `WORKFLOW.md`。

## 限制

自动布局面向中小规模关系图；复杂网络需拆图或手工坐标。文字宽度为近似值，必须看真实预览。`svg_ops audit --ports` 基于几何解析，不执行浏览器/CSS 渲染；变换矩阵支持 translate/scale/rotate/matrix，遇到外部样式表或沿曲线端口须人工核对。数据绑定不带统计检验。扫描 PDF/OCR 与 CMYK/ICC 印前不在本工具范围。
