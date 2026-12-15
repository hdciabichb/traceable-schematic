# 关系场景规范与命令接口

## 1. 规范的作用

`scene.json` 是科学内容与版式的唯一源数据。SVG、PNG、PDF、验证报告和 `result.json` 均由它派生；修改科学内容时先修改规范，而不是在位图上覆盖文字。完整可运行示例见 `assets/example_scene.json`，其材料、实体和关系均为合成示例，不是平台正式案例。

规范采用 UTF-8 JSON，`schema_version` 固定为 `1.0`。ID 是跨版本的稳定标识，须匹配 `^[A-Za-z][A-Za-z0-9_.-]{0,63}$`；显示名称可以中文，不要拿显示名称充当 ID。

## 2. 根字段

| 字段 | 必需 | 内容与约束 |
| --- | --- | --- |
| `schema_version` | 是 | `1.0`。 |
| `title` | 建议 | 图题；不写来源未支持的结论性标题。 |
| `description` | 建议 | 图的用途、范围及必要的合成示例声明。 |
| `canvas` | 是 | `width`、`height` 为 SVG viewBox 单位，`height` 可写 `"auto"` 按内容自动定高；`background`、`font_family`、`font_size` 控制基础样式；可另设 `title_font_size`、`relation_font_size`、`legend_font_size`、`annotation_font_size`、`relation_line_width`、`node_line_width`、`group_line_width`。 |
| `layout` | 是 | `mode: layered` 或 `manual`；分层图另设 `direction: LR/TB`、`margin`、`node_gap`。 |
| `export` | 建议 | `width_mm`、`dpi`、`color_mode`。高度按画布纵横比计算；确定性导出当前支持 RGB。 |
| `sources` | 是 | 实际来源文件及其版本信息。 |
| `evidence` | 是 | 原文引文与精确定位。 |
| `entities` | 是 | 科学实体、过程或概念节点。 |
| `relations` | 可 | 有向或无向关系；无关系图可为空数组。 |
| `groups` | 可 | 包含层级，不与并列或因果关系混用。 |
| `legend` | 可 | `show`、`title`、`kind_legend`（按 `entity.kind` 自动生成类别图例）、`entries`（自定义条目）；关系类型图例始终按实际使用自动生成。 |
| `annotations` | 可 | 底注或绝对坐标注释。 |
| `uncertainties` | 可 | 尚未解决的来源、解释或导出限制组成的数组。 |

数组字段即使为空也应保留，避免编辑时混淆“未提供”与“没有”。

## 3. 来源与证据

### 3.1 `sources`

```json
{
  "id": "S1",
  "path": "materials/methods.txt",
  "kind": "provided_text",
  "citation": "材料题名或文献信息",
  "sha256": "可选；已知版本的内容哈希"
}
```

`path` 相对于场景文件所在目录解析，也可使用运行时实际材料的绝对路径。提交包内的示例只能使用相对路径。`kind` 可填 `provided_text`、`paper`、`table`、`sketch`、`user_instruction` 或 `synthetic_example`。`sha256` 一旦填写就必须与实际文件一致；未填写时脚本计算并记录实际哈希，但不把它反写成原记录。

### 3.2 `evidence`

```json
{
  "id": "E1",
  "source_id": "S1",
  "locator": "p. 3, Methods, 第2段",
  "quote": "来源中直接支持该要素的连续原文。"
}
```

- `locator` 按材料类型使用页码/段落、章节、表格编号及单元格、图区或时间戳。“原文某处”不是有效定位。
- `quote` 保留原措辞、数值、正负号和单位。脚本对空白规范化后做连续子串核对；改写成同义句不再是可以自动核验的引文。
- UTF-8 文本、Markdown、CSV/TSV、JSON、XML/HTML 可直接核对。PDF 通过 `pdftotext -layout` 核对全文；页码定位及双栏阅读顺序仍需查看原 PDF。没有提取器、图像型来源或扫描件标记 `not_checked`，须人工视觉复核。
- 引文匹配只证明这段文字存在于该版本来源中，不证明实体抽取、关系方向、科学解释或整图完整。上述判断仍按 `scientific-review.md` 检查。
- 每个实体、关系和分组均至少关联一个 `evidence_ids`。任务明确要求的标题、图号等装饰性注释不强制关联科学证据。

## 4. 实体

```json
{
  "id": "kinase_A",
  "label": "激酶 A\n25 kDa",
  "kind": "protein",
  "layer": 2,
  "order": 0,
  "width": 180,
  "height": 84,
  "evidence_ids": ["E7"]
}
```

| 字段 | 规则 |
| --- | --- |
| `label` | 图中可编辑文字；可用换行分隔名称、数值与单位。数值和单位须与来源一致。 |
| `kind` | `stimulus`、`receptor`、`protein`、`process`、`outcome`、`default`；也可用 `uncertain` 标识未决实体。 |
| `layer`、`order` | 分层布局的可选约束。`layer` 从 0 开始；同层按 `order`、ID 稳定排序。 |
| `x`、`y` | `manual` 布局的左上角坐标，两者必须同时提供。 |
| `width`、`height` | 节点框尺寸。高度过小或疑似文字溢出会校验失败。 |
| `color`、`fill`、`font_size` | 可选的局部覆盖；不得用颜色替代关系符号和文字。 |

未显式指定分层时，脚本按有向关系进行稳定分层；反馈环不会被删除，但会产生布局警告。环路的语义正确性与连线位置必须人工检查。

## 5. 关系

关系均由 `source` 指向 `target`，无向类型除外：

```json
{
  "id": "R2",
  "source": "kinase_A",
  "target": "substrate_B",
  "type": "phosphorylates",
  "label": "磷酸化",
  "status": "supported",
  "evidence_ids": ["E8"],
  "waypoints": [[620, 210]]
}
```

| `type` | 语义与默认图形 | 方向检查 |
| --- | --- | --- |
| `activates` | 实线、实心箭头、默认“激活” | 调节者 → 被调节者。 |
| `inhibits` | 实线、末端垂直 T 形符、默认“抑制” | 抑制者 → 被抑制者；绝不使用普通箭头替代。 |
| `phosphorylates` | 实线箭头及修改标签 | 修饰者/激酶 → 被修饰底物。 |
| `transports` | 实线箭头及转运标签 | 被转运对象或过程的起点 → 终点；标签须消除歧义。 |
| `produces` | 实线箭头及生成标签 | 过程/来源 → 产物。 |
| `precedes` | 实线、开放箭头 | 先发生步骤 → 后发生步骤，不自动等同于因果。 |
| `binds` | 无向实线 | 仅表示结合；复合体层级另用 `groups`。 |
| `associated_with` | 无向虚线 | 仅有关联证据时使用，不画成激活或因果。 |
| `unknown` | 虚线、开放箭头及未决标签 | 方向或类型尚未判定；必须在不确定性中说明。 |

`status` 可取：

- `supported`：所引来源直接支持该关系及其方向。
- `uncertain`：存在未决解释；图面自动改为虚线并标注“不确定”。
- `conflicted`：来源间存在未解决冲突；图面标注“来源冲突”，不得静默选择方便的一版。

后两者必须填写 `uncertainty` 说明原因，并同步列入根级 `uncertainties`。脚本会把关系级未决项带入清单；根级数组用于来源、版式和其他限制。

`waypoints` 是可选的正交折线中间点，仅在自动连线遮挡或交叉时使用。不要为追求整齐改动科学方向。包含关系不写入 `relations`；“A 包含 B 和 C”应写为分组，不是 A 与 B、C 的三个并列节点。

## 6. 包含组与注释

```json
{
  "id": "complex_C",
  "label": "复合体 C",
  "member_ids": ["kinase_A", "substrate_B"],
  "parent_id": "optional_outer_group",
  "evidence_ids": ["E9"]
}
```

`parent_id` 表示当前组位于哪个外层组内。父组边界自动包含子组和自身直接成员；循环嵌套会失败。组使用虚线边界及标题，不通过箭头暗示因果。

底注：

```json
{"id": "N1", "text": "不确定性说明", "position": "bottom_left"}
```

绝对坐标注释可用于子图编号、单位或局部标记：

```json
{"id": "panel_a", "text": "a", "position": "absolute", "x": 30, "y": 105, "font_size": 22, "weight": "600"}
```

子图编号更好的写法是锚定分组，由脚本取组框左上角定位，避免手工坐标漂移：

```json
{"id": "panel_a", "text": "a", "position": "panel", "group_id": "pathway", "font_size": 22}
```

`position: "panel"` 支持 `dx`、`dy`（相对组框左上角的偏移，默认上移 12）、`anchor`、`color`、`weight`，并自动加白色描边避免压线。`group_id` 也可指向实体 ID；引用不存在的目标会校验失败，不会静默丢标签。

绝对注释支持 `anchor: start/middle/end`、`color` 和 `max_width`。坐标仍须视觉检查，自动布局不会为绝对注释重新排版。

## 7. 布局、图例与导出

分层布局保持实体间确定顺序，并自动计算正交连线、边界附着点、关系标签遮罩及所用关系图例。校验包括节点重叠、画布溢出、疑似文字溢出、无共同端点的连线交叉、反馈环和分组嵌套。文字尺寸采用字体无关的近似测量，不能替代最终渲染图检查。

布局的自动处理与对应校验：

- **层内排序**：按邻居重心迭代排序以减少连线交叉；作者显式写 `order` 时以作者为准。
- **长连线通道**：跨越 ≥2 层的连线自动走内容区下方的独立通道，同一源的连线错开出口，再从目标列的间隙进入目标侧边，不横穿节点。
- **分组间距**：分组交界处自动增加垂直间距，分组框只覆盖成员，不吞并相邻节点；分组标题区过近会告警。
- **画布自适应**：`canvas.height: "auto"` 时按内容与图例估算高度，并以定点迭代校正，最终数值写回 `figure.scene.json`。
- **留白检查**：内容高度不足画布 45% 时告警 `whitespace_excess`。
- **印刷密度**：按 `export.width_mm` 换算最小字号（$s_{pt}$ 见下），低于 5 pt 告警 `print_density_low`，应减节点、增大字号或分图。

图例由实际绘制内容派生：关系图例只列真正使用的类型，`kind_legend` 按实体类别与配色列出并统计数量，`legend.entries` 补自定义条目。条目颜色若未被任何实体/关系/分组使用，校验告警 `legend_entry_unused`——这是“图例与数据不符”的可执行检查。

`export.width_mm` 决定物理宽度；PNG 像素尺寸为：

$$
W_{px}=\operatorname{round}\left(\frac{\mathrm{width\_mm}}{25.4}\times\mathrm{DPI}\right),\qquad
H_{px}=\operatorname{round}\left(W_{px}\frac{H_{viewBox}}{W_{viewBox}}\right).
$$

字号和线宽字段使用 viewBox 单位。若目标为 $s_{pt}$ 磅，物理宽度为 $w_{mm}$，画布宽度为 $W_{viewBox}$，可按下式估计场景字号；线宽同理：

$$
s_{viewBox}=s_{pt}\frac{W_{viewBox}}{72\,w_{mm}/25.4}.
$$

SVG 根元素继承 `font_family`，Matplotlib 后端另行记录实际字体解析。最终字号、线宽和字体仍须以真实导出结果复核，而非只检查字段值。

默认输出以 `figure` 为例：

| 文件 | 用途 |
| --- | --- |
| `figure.scene.json` | 可编辑语义源文件；修改后可重绘。 |
| `figure.svg` | 分层矢量源文件；文字为 `<text>`，节点/关系具有稳定 ID 和证据属性。 |
| `figure.png` | 真实 RGB 栅格预览，写入像素尺寸与 DPI。 |
| `figure.pdf` | 按任务要求生成的矢量导出件。 |
| `figure.validation.json` | 证据、布局、字体/导出参数、图例一致性与文件审计。 |
| `figure.manifest.json` | 规范哈希、产物哈希、后端、字体解析、不确定性和失败记录。 |
| `figure.evidence.json` | 实体/关系/组与来源引文、定位、核对状态的独立对照表（可作契约字段）。 |
| `figure.contract_check.json` | 契约字段→产物映射、未填充必填项、任务参数与实际导出的比对。 |

SVG 的 `<metadata id="source-map">` 保存规范哈希及来源映射；它不是另一份可独立编辑的权威数据，权威源仍是 `scene.json`。同一规范和脚本版本应产生相同 SVG/场景哈希；不同 PDF/PNG 后端的二进制哈希不作确定性承诺。

## 8. 命令

> v2.0 新增的四个工具（`brief`、`svg_ops.py`、`data_bind.py`、`evidence_tool.py`）输入输出见 `WORKFLOW.md`；本节只列 scene 链路。


在 Skill 目录运行；路径均替换为实际任务路径。

```bash
# 环境预检；resources.yaml 存在时显式传入并另行阅读其内容
python3 scripts/schematic_tool.py preflight --resources environment/resources.yaml --out work/environment.json

# 只校验
python3 scripts/schematic_tool.py validate --spec work/scene.json --audit work/scene.validation.json

# 尽早生成首个可交付版本
python3 scripts/schematic_tool.py export --spec work/scene.json --out-dir output --basename figure --formats svg,png,pdf
# 期刊口径可用预设（显式 --width-mm/--dpi 优先）
python3 scripts/schematic_tool.py export --spec work/scene.json --out-dir output --basename figure --preset nature_double

# 编辑前后差异
python3 scripts/schematic_tool.py diff --before work/base_scene.json --after work/scene.json --out output/changes.json

# 保留案例原始契约并封装结构化结果（task.md 用于参数合规比对）
python3 scripts/schematic_tool.py finalize --case input/case.json --out-dir output --basename figure --task input/task.md --changes output/changes.json
```

`export` 退出码：0 为完整渲染；1 为结构/证据校验失败或导出失败；2 为 `--allow-incomplete` 下已生成带来源缺口标记的草稿。草稿模式只放宽证据缺失、来源缺失、引文不匹配和来源哈希不一致，不能绕过端点不存在、节点重叠或画布溢出。

部分成果封装：

```bash
python3 scripts/schematic_tool.py finalize --case input/case.json --out-dir output --basename figure --status partial
```

仅来源缺口类校验错误可进入 `partial`；结构性科学错误不能靠状态字段洗白。存在导出失败或来源缺口草稿时，即使请求 `complete` 也会记录为 `partial`。根级或关系级存在不确定性时，完成状态自动降为 `complete_with_uncertainties`。

`finalize` 对 `case_id` 与整个 `output_contract` 做深拷贝及逐值回读比较，不删除契约中的未知字段。契约若是 JSON Schema，`result.json` 按其 `properties` 逐项填真实产物（如 `figure_svg`、`audit_file`、`source_map`），`status` 映射到契约枚举；填不出的必填项写 `null` 并进入 `uncertainties`。契约若是普通键值对象，识别键填产物、其余键逐值保留。产物路径相对于输出目录；脚本不会把示例 `case_id` 写入真实任务。

## 9. 最小示例

```bash
python3 scripts/schematic_tool.py export \
  --spec assets/example_scene.json \
  --out-dir /tmp/traceable-example \
  --basename example \
  --formats svg,png,pdf
```

这是合成输入的功能示例。预期生成真实文件和审计记录，但不代表任何平台案例、论文结果或评分。
