# WORKFLOW：按任务形态选用配方

本文件给出每个工具的输入/输出契约与失败条件。命令默认在 Skill 目录或 Harbor 安装目录 `/skills/weekly-skill` 下运行；路径替换为实际输入。

---

## 1. 清点工作单并在真实 PDF 里定位（brief）

```sh
python3 scripts/schematic_tool.py brief --input /input --out /app/work/brief.json --find "Figure 3" --find "STING"
```

输出要点：

- `case.case_id`、`case.task`；`contract.kind`（`json_schema` / `object` / `list`）、`properties`、`required`、`types` —— 抄下它，`result.json` 就按这些字段交。
- `task_md.requirements`：从 `task.md` 字面识别到的 `dpi`/`width_mm`/`formats`/`color_mode`/`min_font_pt`，用于后面的导出参数比对，不是强制推断。
- `materials[]`：每个文件的 `kind`、`sha256`、`bytes`；PDF 给 `pages` 与 `text_extraction`（`pdftotext`/`pymupdf_text`/…）；CSV 给 `header`/`rows`；SVG 给 `viewBox`/`ids`/`duplicate_ids`/`texts`/`marker_refs`；位图给 `size`/`dpi`。
- `locate["paper.pdf"].terms["Figure 3"]`：`total` 与最多 12 条 `hits`，每条含 `page`（PDF 物理页，从 1 起）、`box_pt`（词框 [x0,y0,x1,y1]，pt）与 `context`（整行前后文）。

用法：把 `page` 与 `context` 对照原 PDF 图注/表格，确认要画的实体名称、方向词（activates/inhibits/phosphorylates）、单位与条件，再写入 `scene.json` 的 `evidence`。术语定位是字面匹配（忽略大小写、要求整词边界），找不到时换原文中的措辞再查，不要改成同义词后当成原文引文。

---

## 2. 编辑给定可编辑 SVG（保留其余对象）

```sh
python3 scripts/svg_ops.py audit given.svg --out work/given.audit.json
python3 scripts/svg_ops.py edit given.svg work/edits.json revised.svg --log work/edit_log.json
```

`edits.json`：

```json
{"protected": ["panel-c", "arrow-7"],
 "edits": [
   {"id": "label-a", "field": "text", "old": "Panel A", "new": "Panel A（处理后）", "source": "Results p.4 第2段", "reason": "按原文更新条件"},
   {"id": "arrow-3", "field": "marker-end", "old": "url(#activation)", "new": "url(#inhibition)", "source": "Fig.5 与正文", "reason": "原文为抑制关系"}
 ]}
```

规则：

- `audit` 先列 `ids`、重复 id、`texts`（含每个 `<text>` 的近似外接框）、`connectors`（连接器起终点与引用 marker）、`shapes`（fill/stroke）、`markers_defined/used`、`issues`（引用未定义 marker、定义未使用）。它不修改文件。
- `edit` 的 `old` 必须与当前文件一致（文本按空白规范化比较；属性按原字符串比较），否则报 `原值与文件不符`；`protected` 的任一对象在编辑后序列化不同即报 `被保护对象被改动`；输出路径不得等于输入路径。
- `field: "text"` 指向 `<text>`/`<tspan>`；指向组时该组必须恰好含一个可见 `<text>`（`<title>`/`<desc>` 元数据不计）。其余 `field` 为元素属性名。
- 多次修改：把上一轮 `revised.svg` 作为下一轮输入并保留每轮 `--log`；不要在旧预览上继续编辑。
- 改后渲染：`export` 只吃 scene.json；把 `revised.svg` 变成真实 PNG/PDF 请调用 `schematic_tool.py export --spec` 重新生成（若同一 scene）或使用环境里的 SVG 渲染后端；`svg_ops audit revised.svg` 再清点一次 id 是否仍在。

---

## 3. 数据表 → 颜色/类别码/计数图例（data_bind）

```sh
python3 scripts/data_bind.py work/plan.json \
  --scene-in work/scene.json --scene-out work/scene_bound.json \
  --out output/data-map.json \
  [--svg given.svg --svg-plan work/svg_edits.json]
```

`plan.json`（阈值档）：

```json
{"table": "readings.csv", "where": {"condition": "room", "drug": "LTX315"},
 "key": "id", "value": "value", "unit_column": "unit", "unit": "mV",
 "basis": "Methods p.3：room 条件分界 5 mV；NA 为未报告记号",
 "bands": [{"below": 5, "code": "L", "color": "#197875", "label": "低"},
           {"code": "H", "color": "#cf641c", "label": "高"}],
 "missing": {"tokens": ["NA", ""], "code": "?", "color": "#adb2bc", "label": "未报告"},
 "targets": {"A": ["node-A"], "B": ["node-B"]}}
```

类别模式：把 `bands` 换成 `categories: [{"value":"up","code":"U","color":"#D55E00","label":"上调"}]`，加 `category_column`（默认用 `value` 列）。表里出现未知类别会报错并列出。

要点：

- `below` 是**严格上界**：`value < below` 入该档，等于分界进下一档；最后一档不设 `below` 作兜底。空档保留在 `counts_by_code` 中为 0。
- `counts_by_code` 统计**去重实体的 key 数**（`targets` 给出时只计 `targets` 里的 key）；同一实体在局部放大里不重复计数。
- `missing.tokens` 只在原表明确定义缺失记号时添加；未报告与真实零分开。
- 输出 `data-map.json`：`table_sha256`、`plan_sha256`、`where`、`assignments`（每个 key 的 raw/value/unit/code/color/targets）、`counts_by_code`、`bands_or_categories`、`basis`。
- `--scene-in/--scene-out`：写实体 `color`、`data_code`，并把每个档位追加到 `legend.entries`（如 `"低（L）: 1 个实体"`），同时把 `basis` 与表哈希写入 `uncertainties`。场景不覆盖原文件（必须另给 `--scene-out`）。
- `--svg given.svg --svg-plan edits.json`：为给定 SVG 生成 `svg_ops.py edit` 计划，`targets` 里写 `{"A": [{"swatch": "a", "text": "a-label"}]}`；`old` 从 SVG 当前值读取。

---

## 4. 引文、页码与图上数值核对（evidence_tool）

```sh
python3 scripts/evidence_tool.py work/claims.json --svg output/figure.svg --out output/evidence_report.json
```

```json
{"claims": [
  {"id": "C1", "claim": "LTX-315 激活 cGAS-STING 并提高 p-TBK1/p-IRF3",
   "source": {"file": "../../input/paper.pdf", "page": 8, "quote": "LTX-315 activated the cGAS-STING pathway, thereby increasing ..."},
   "target": {"svg_id": "node-cgas-label", "text": "cGAS"}},
  {"id": "C2", "claim": "Signal change: 25.0%",
   "calculation": {"operation": "relative_percent",
     "value": {"file": "signal.csv", "record": 2, "column": "response", "where": {"group": "observed"}, "unit": "mV", "unit_column": "unit"},
     "reference": {"file": "signal.csv", "record": 1, "column": "response", "where": {"group": "reference"}, "unit": "mV", "unit_column": "unit"},
     "places": 1, "label_template": "Signal change: {value}%"},
   "target": {"svg_id": "stat-1"}}
]}
```

规则：

- 文件路径相对 `claims.json` 所在目录（或 `--root`）。PDF 用 PyMuPDF 逐页取文；`page` 为物理页。文本规范化包括 NFKC、去零宽字符、软连字符接续、断行连字符保留、空白折叠；`quote` 必须连续匹配该页全文。
- CSV 的 `record` 是表头后第 1 行起的**全表行号**；`where` 是对该行的条件复核（不符即 `unverified`）；不给 `record` 时 `where` 必须恰好匹配 1 行。`unit_column` 读取行内单位，与 `unit` 不符则报错。
- JSON 源用 `pointer`（如 `/results/0/value`）与可选 `unit_pointer`。
- 运算：`difference`（a−b）、`ratio`（a/b）、`relative_percent`（(a−b)/b×100）、`relative_decrease_percent`（(b−a)/b×100）、`percentage_points`（百分数相减）；用 Decimal 计算后按 `places` 做 ROUND_HALF_UP；两侧 `unit` 必须一致。
- `target`：`svg_id` 指向最终 SVG 的 `<text>` id（我的导出为 `node-<id>-label`/`relation-<id>-label`），或 `--scene` 时用 `scene_id`；期望文字优先 `target.text`，否则用复算后的 `display`。
- 结果 `summary`：`verified` / `partial`（有失败项）/ `other`（缺来源等）。只要 `other>0` 退出码为 1。`mismatch` 意味着页码写错或图上文字与复算不符——回原件与源文件核对，不要改引文迁就。

---

## 5. 端口审计（箭头真的接在哪）

```sh
python3 scripts/svg_ops.py audit final.svg --ports work/ports.json --out work/ports_report.json
```

```json
[{"id": "relation-R1", "from": {"id": "node-tx", "anchor": [1, 0.5]}, "to": {"id": "node-cgas", "anchor": [0, 0.5]},
  "tolerance": 12, "source": "scene.json R1 与 p.8 原文"}]
```

- 找到连接器（`line`/`polyline`/`path`，或含这些后代的 `<g>`）；方向由 `marker-start`/`marker-end` 决定，若无 marker 则看组内 `class="relation-symbol"` 的显式符号（`arrow`/`open` 尖端按 12/11 单位折算，`bar` 不折算）。
- `anchor` 是对象外接框比例：`[0,0]` 左上、`[1,0.5]` 右边中点。外接框对 `rect/circle/ellipse/line/polyline/polygon/path/text` 及组取后代并集，已应用祖先 `transform`（translate/scale/rotate/matrix）。
- 输出每项 `status`：`pass`（起终点均在容差内）、`review`（含 `detail`：起点/端点超容差、无方向标记无法从几何判断）、`missing_connector`、`not_a_connector`。
- `tolerance` 按线宽和标注留白定（根 viewBox 单位），不要为了通过而放大到掩盖接错。无 marker 且无显式符号的路径箭头会要求目视，不会默认通过。

---

## 6. 新建/重画完整链路

```sh
python3 scripts/schematic_tool.py preflight --resources environment/resources.yaml --out work/environment.json
python3 scripts/schematic_tool.py validate --spec work/scene.json --audit work/scene.audit.json
python3 scripts/schematic_tool.py export --spec work/scene.json --out-dir output --basename figure \
  --formats svg,png,pdf --dpi 300 --width-mm 180 [--preset nature_double]
python3 scripts/schematic_tool.py diff --before work/base_scene.json --after work/scene.json --out output/changes.json   # 编辑任务才需要
python3 scripts/schematic_tool.py finalize --case input/case.json --out-dir output --basename figure --task input/task.md [--changes output/changes.json]
```

`export` 已包含校验。退出码：0 完整渲染；1 校验失败或导出失败；2 `--allow-incomplete` 下生成的 DRAFT 草稿。字段定义见 `references/scene-spec.md`。

## 7. 自检与回归

```sh
python3 scripts/self_test.py --out /tmp/ts-selftest.json
```

临时目录中跑 18 项合成正反例：真实导出/重复确定性、引文与计数审计、关系符号、缺证据/错引文失败、差异、契约往返与部分完成、嵌套分组、预检、brief 清点与 PDF 定位、SVG 编辑守卫、端口审计、复算与成品文字核对、数据绑定计数。全部为软件行为验证，不是平台案例或得分。
