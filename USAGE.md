# Traceable Schematic 使用说明

## 用途

从论文、方法文字、表格、草图或既有场景中生成/编辑有来源约束的科研流程、结构、机制与概念示意图。交付包括语义 JSON、分层可编辑 SVG、真实 PNG/PDF 等导出件、来源与版本记录、验证报告以及满足案例契约的 `result.json`。

适合需要回答“图中每个对象从哪里来、关系方向是否正确、修改后能否重绘”的任务。统计图表、艺术插画、海报封面、论文写作和文献综述不属于本 Skill 的核心范围。

## 资源结构

- `SKILL.md`：触发条件、任务形态路由与 Harbor 执行约定（先读它）。
- `WORKFLOW.md`：每个工具/配方的输入输出与失败条件（含 JSON 示例）。
- `scripts/schematic_tool.py`：brief（清点+PDF 定位+workorder）、preflight、validate、export、**svg-export（给定 SVG 真实导出）**、**tree（层级树→scene）**、diff、finalize。
- `scripts/svg_ops.py`：`edit`（按 id 带原值守卫的局部编辑）、`scale-bar`（按真实数据与线性刻度重算柱高）、`audit`（id/文本/连接器/marker 清点 + `--ports` 端口实测）。
- `scripts/data_bind.py`：数据表 → 实体颜色/类别码/计数图例（阈值档或类别）。
- `scripts/evidence_tool.py`：引文（PDF 页码/CSV 行）核对、比较数值复算、与成品文字比对。
- `scripts/self_test.py`：22 项合成正反例回归。
- `references/`：scene-spec、**style-guide（符号/图例/字号/色彩规范）**、scientific-review、environment-export、evaluation-related-work。
- `assets/`：合成示例场景/材料/数据表/claims、**`templates/` 四类起步模板（机制/流程/层级/概念，带合成材料并通过校验）**、配色/关系样式/期刊预设。

## 快速开始

要求 Python 3.10+。核心校验、SVG、差异与结果封装只用标准库；PNG/PDF/EPS/TIFF 需要至少一个本地后端。先检查本机实际可用的后端与字体：

```bash
python3 scripts/schematic_tool.py preflight
```

`preflight` 会真实导入/调用后端（不再只看模块是否存在），并报告：
- `backends`：`cairosvg`、`inkscape`、`rsvg-convert`、`pymupdf`、`matplotlib`、`convert` 的真实可用性；
- `pdf_text_extractors`：PDF 引文核对可用哪条链路（`pdftotext` / `pymupdf` / `pypdf`）；
- `fonts.cjk_capable`：可覆盖中日文字形的字体族。

运行明确标注的合成示例：

```bash
python3 scripts/schematic_tool.py export \
  --spec assets/example_scene.json \
  --out-dir /tmp/traceable-example \
  --basename example \
  --formats svg,png,pdf
```

查看 `example.png`，并按需用 Inkscape、Illustrator 或其他 SVG 编辑器打开 `example.svg`。文字不是路径，实体、关系、包含组、图例分别具有稳定对象 ID；`example.scene.json` 可用于修改后确定性重绘。合成示例不代表真实生物机制或平台测试。

## 实际任务的最小流程

1. 读 `/input/case.json` 与 `task.md`，抄下 `case_id` 与整个 `output_contract`；契约里的 `properties.required` 就是 `result.json` 必须给出的字段。
2. 读材料，先写证据台账（`sources` + `evidence`），每条引文必须是来源里连续可核对的原文。
3. 按 `references/scene-spec.md` 写 `scene.json`；节点、关系、包含组都挂 `evidence_ids`。
4. 出图（下面三条命令任选，`export` 已包含校验）。
5. 对照真实 PNG 做科学 + 视觉双验收，再封装 `result.json`。

```bash
python3 scripts/schematic_tool.py validate \
  --spec work/scene.json --audit work/scene.validation.json

python3 scripts/schematic_tool.py export \
  --spec work/scene.json --out-dir output --basename figure \
  --formats svg,png,pdf --preset nature_double

python3 scripts/schematic_tool.py finalize \
  --case input/case.json --out-dir output --basename figure \
  --task task.md
```

`--preset` 读取 `assets/presets.json` 的 `journal_presets`（如 `nature_single` 89 mm / 600 dpi、`elsevier_half` 90 mm / 500 dpi、`print_300` 180 mm / 300 dpi）。显式给出的 `--width-mm` / `--dpi` 优先于预设；实际生效值会写回 `figure.scene.json` 的 `export` 字段，保证重绘参数一致。

## 另一类任务：编辑给定可编辑 SVG、数据驱动图例、页码级核对

```bash
# 1) 清点工作单与材料；在真实 PDF 中定位术语/图号（物理页+词框+整行上下文）
python3 scripts/schematic_tool.py brief --input /input --out work/brief.json --find "Figure 3"

# 2) 清点给定 SVG，再按 id 做带原值守卫的局部编辑（保留其余对象，不覆盖原稿）
python3 scripts/svg_ops.py audit given.svg --out work/given.audit.json
python3 scripts/svg_ops.py edit given.svg work/edits.json revised.svg --log work/edit_log.json

# 3) 数据表 → 实体颜色/类别码/计数图例
python3 scripts/data_bind.py work/plan.json --scene-in work/scene.json --scene-out work/scene_bound.json --out output/data-map.json

# 4) 引文（PDF 物理页/CSV 行）核对 + 相对变化复算 + 与成品文字比对
python3 scripts/evidence_tool.py work/claims.json --svg output/figure.svg --out output/evidence_report.json

# 5) 箭头/抑制符端口实测（与节点锚点距离）
python3 scripts/svg_ops.py audit output/figure.svg --ports work/ports.json --out output/ports_report.json

# 6) 给定 SVG 编辑/写回后，直接出真实预览（PDF 页尺寸按 width_mm 归一）
python3 scripts/schematic_tool.py svg-export --svg revised.svg --out-dir output --basename figure --width-mm 180 --dpi 300 --formats svg,png,pdf

# 7) 结构/层级树 → 自动嵌套分组 scene
python3 scripts/schematic_tool.py tree --spec work/structure.json --out work/scene.json
```

JSON 结构与判据见 `WORKFLOW.md`。要点：编辑 `old` 必须与文件一致、`protected` 对象不得变；`data_bind` 遇未知类别/单位不符会停机；`evidence_tool` 的 `page` 是 PDF 物理页，分母写错或图字不符会标 `mismatch`；`--ports` 的 `tolerance` 不应放大到掩盖接错。

## 让图面自己适配（推荐）

- `"canvas": {"height": "auto"}`：按实际内容高度自动定高，避免大面积留白，也避免内容压到图例。自动值会写回 `figure.scene.json`，不是隐藏的魔法数字。
- 分层布局会自动做**重心排序**减少连线交叉；作者显式写 `order` 时以作者为准。
- 跨 ≥2 层的长连线自动走**底部通道**（bus routing），不再横穿中间节点；同一源的多数连线会错开出口。
- 包含组按成员计算边界，并在分组交界处自动留出额外间距，避免组框压住非成员节点。
- 用 `annotations` 的 `"position": "panel"` + `group_id` 生成子图编号（a/b/c），无需手算坐标。

## 图例与数据映射

图例由实际绘制内容自动生成，避免“图例与图面不符”：

- 关系图例：只列图中真正用到的关系类型；
- 类别图例：按 `entity.kind`（及自定义 `color`）自动列出并统计数量；
- `legend.entries`：补充自定义条目（类别、阈值、分组说明等），颜色必须真的被使用，否则校验告警。

```json
"legend": {
  "show": true,
  "title": "图例",
  "kind_legend": true,
  "entries": [
    {"label": "联合处理（RFH 42 °C 30 min + LTX-315）", "color": "#E69F00", "style": "swatch"}
  ]
}
```

## 编辑既有图稿

如果原任务提供 `scene.json`，先复制为 `base_scene.json`。如果只有 SVG/PDF/位图，先读取实际内容和附带材料，不能从像素臆造完整来源；必要时重建语义规范并明确哪些内容未能恢复。

```bash
python3 scripts/schematic_tool.py diff \
  --before work/base_scene.json \
  --after work/scene.json \
  --out output/changes.json
```

科学内容改变须添加新证据并重新验证；版式改变也要生成新预览。不要用旧预览配新规范。

## Harbor 评测调用

评测器将 Skill 安装到 `/skills/weekly-skill` 时，核心命令为：

```bash
python3 /skills/weekly-skill/scripts/schematic_tool.py preflight \
  --resources environment/resources.yaml \
  --out /app/work/environment.json

python3 /skills/weekly-skill/scripts/schematic_tool.py export \
  --spec /app/work/scene.json \
  --out-dir /app/output \
  --basename figure \
  --formats svg,png,pdf

python3 /skills/weekly-skill/scripts/schematic_tool.py finalize \
  --case /input/case.json \
  --out-dir /app/output \
  --basename figure \
  --task /input/task.md
```

编辑任务在 `finalize` 命令末尾追加 `--changes /app/output/changes.json`；没有该文件的新建任务不要添加此参数。

执行前读取实际 `/input/case.json`、题目提供的 `task.md`、原始材料和 `environment/resources.yaml`；以上路径不存在时，以任务实际挂载位置为准，不创建虚假输入。输出文件名、格式和参数服从原始 `output_contract`，命令中的 `figure` 和三种格式只是常见示例。

首版应尽快落盘，再针对具体错误修改。科学判断、导出失败和部分完成状态写入记录，不能用自述代替真实产物。

## 交付检查

- `figure.scene.json`：稳定 ID、来源映射、布局和实际生效的导出参数。
- `figure.svg`：可编辑文本和对象，箭头/抑制符是真实图形元素，内嵌来源映射及规范哈希。
- `figure.png`：真实 RGB 预览，像素尺寸和 DPI 经审计。
- `figure.pdf`：任务要求时提供，检查页面尺寸、字体嵌入与文字可抽取性，并实际渲染查看。
- `figure.validation.json`：引文核对、布局问题、印刷字号、图例一致性、文件和字体审计。
- `figure.manifest.json`：产物哈希、后端、字体解析、失败和不确定性。
- `figure.evidence.json`：实体/关系/组与来源引文、定位、核对状态的对照表。
- `figure.contract_check.json`：契约字段→实际产物的映射、未填充必填项、从任务文字识别到的参数与实际导出的比对。
- `changes.json`：编辑任务的前后差异；新建任务可为零改动。
- `result.json`：按 `output_contract` 的 `properties` 逐项填充真实值，保留 `case_id`，未知值写 `null` 并列入 `uncertainties`。

## 回归测试

```bash
python3 scripts/self_test.py --out /tmp/traceable-self-test.json
```

测试使用临时目录，不依赖平台案例、网络、API Key 或付费服务；至少一个本地导出后端可用时才可完成真实导出测试。测试结果只证明软件行为，不证明正式案例科学质量或竞赛增益。

## 限制

- 自动布局面向中小规模关系示意；复杂网络应拆成概览和局部子图，必要时使用手工坐标。
- 文字溢出检测使用近似宽度，必须检查真实预览。
- 没有可覆盖的 CJK 字体时，中文标签会记录 `font_glyph_gap` 告警；此时应改用来源原文语言标签或补装字体，不能把缺字图当完成件。
- PDF 引文核对依赖文本提取；扫描件、图像型来源和页码定位需人工查看。
- `pymupdf` 后端渲染 SVG 时会把拉丁文字替换为 serif 基本字体，故仅作为最后兜底；正常应使用 CairoSVG/Inkscape/rsvg 或 Matplotlib。
- RGB 之外的色彩流程需要专门印前工具；不能通过字段声明实现 CMYK 合规。
- 脚本验证引文存在与图面结构，不替代领域专家判断。
- 图像生成模型不作为核心依赖；需要高度写实的生物结构或艺术插画时，应使用任务提供的合法原始素材和相应编辑工具，并保留来源。
