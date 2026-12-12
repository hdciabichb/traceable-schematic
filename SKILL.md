---
name: traceable-schematic
description: 从论文、方法文字、表格、草图或既有 scene/SVG 生成与编辑有来源约束的科研流程图、机制图、结构图、概念图和关系示意图，并交付可编辑 JSON/SVG、真实 PNG/PDF/EPS/TIFF、证据与版本记录。用户提到科研示意图、scientific schematic、mechanism/pathway diagram、editable relationship schematic、科研图形修改、箭头方向或包含层级修正、保留来源重绘时使用。不要用于统计数据分析及柱状/折线/散点等数据图表、海报封面、艺术插画、一般图像美化、论文写作或文献综述。
---

# Traceable Schematic

## 目标

把真实科研材料转换为科学内容可追溯、关系方向可检查、源文件可继续编辑的关系示意图。科学内容、图面、导出件和结果记录必须由同一份 `scene.json` 派生；不能用视觉合理性替代证据，不能用截图替代可编辑源文件，不能只交绘图代码而不实际出图。

## 触发与边界

适用：科研流程、机制、结构、概念及其关系的新建和编辑；实体/关系抽取；激活、抑制、结合、时序、包含等表达；图例、标签、布局和导出修正；保留来源的版本修改。

不适用：统计方法选择和数值统计计算、科研数据图表、海报封面、艺术插画、论文写作或综述。若任务同时包含这些部分，只承担其中的关系示意，并使用相应工具完成其他部分。

开始生成前完整阅读：

1. `references/scene-spec.md`：场景字段、关系语义和命令。
2. `references/scientific-review.md`：科学抽取、冲突、编辑和验收。
3. `references/environment-export.md`：实际依赖、字体与导出。

需要论证增益或维护脚本时再读 `references/evaluation-related-work.md`。`assets/` 仅为合成示例与通用预设，不得当成正式案例材料。

## 输入与输出

| 项目 | 内容 |
| --- | --- |
| 必需输入 | 任务文本、实际材料、输出要求；编辑任务另需原图/原场景及修改要求。 |
| 可选输入 | 目标场景、画布、格式、尺寸、DPI、字体、色彩、期刊规范、既有来源台账。 |
| 权威源文件 | `figure.scene.json` 和分层 `figure.svg`。 |
| 必需预览 | 实际渲染的 PNG；任务要求 PDF 时还须生成并渲染检查 PDF。 |
| 可追溯记录 | 验证报告、产物清单、来源对照表、不确定性、规范与文件哈希、编辑差异、契约核对。 |
| 结构化结果 | `result.json`，按原 `output_contract` 的 `properties` 逐项填真实值，保留原 `case_id`。 |

具体文件名、格式和参数始终服从任务契约。不要为套用默认命令而更改用户指定目标。

## 工作流程

### 1. 读取契约和实际环境

Harbor 运行时读取 `/input/case.json`、实际提供的 `task.md` 和全部材料；工作文件写入 `/app/work`，最终成果写入 `/app/output`。先保存原始 `output_contract`，记录必需文件、参数和任何未知字段。读取 `environment/resources.yaml`，不要假设开发机工具已安装。

常规环境使用本 Skill 的相对脚本路径；Harbor 安装位置为 `/skills/weekly-skill`：

```bash
python3 /skills/weekly-skill/scripts/schematic_tool.py preflight \
  --resources environment/resources.yaml \
  --out /app/work/environment.json
```

若题面挂载路径不同，以实际输入为准；不要创建虚假 `case.json` 或材料。

预检报告要真的读：`backends` 为真实可用性，`pdf_text_extractors` 决定 PDF 引文能否自动核对，`fonts.cjk_capable` 决定中文标签能否正常出字形。三者不一致时先解决再出图，不要先画再看报错。

### 2. 建立来源约束的科学场景

先读材料再绘图，建立来源台账和“实体—关系—证据”矩阵：

- 每个实体、关系和包含组填写稳定 ID、显示标签及 `evidence_ids`。
- 每条证据记录实际文件、页码/段落/单元格/图区及连续原文；数值、正负号和单位逐字核对。
- 区分包含、并列、上下游、因果、相关和时序。包含写入 `groups`，不能画成并列或普通箭头。
- `activates` 使用实心箭头，`inhibits` 使用末端 T 形符；方向分别为调节者到被调节者、抑制者到被抑制者。
- 不确定或冲突内容标记状态及原因，不根据领域常识补成确定事实。
- 若任务指定某编号图件（包括 `figure03`）使用原始生物学来源，必须追溯并使用实际原始论文、图件或生物材料，不以记忆、通用图库或生成图片替代。

将结果保存为 `/app/work/scene.json`。编辑任务先保留 `/app/work/base_scene.json` 和原始材料版本，再修改副本。

从零手写容易漏字段：把 `assets/example_scene.json` 复制成模板，替换实体、关系、证据与画布参数更快，也更少校验往返。

排版字段按需使用，但要与目标场景匹配：

- `canvas.height: "auto"` 让画布按内容自动定高（写回 `figure.scene.json`），避免大面积留白或内容压到图例。
- 显式 `order` 覆盖自动重心排序；不写时脚本自动减少连线交叉。
- 含子图时用 `annotations` 的 `"position": "panel"` + `group_id` 生成 a/b/c 面板编号，不要手算坐标。
- `legend.kind_legend` 与 `legend.entries` 让类别/阈值图例与实际配色一致；颜色必须真的被使用。

### 3. 校验并尽早生成首版

```bash
python3 /skills/weekly-skill/scripts/schematic_tool.py export \
  --spec /app/work/scene.json \
  --out-dir /app/output \
  --basename figure \
  --formats svg,png,pdf
```

根据契约调整 `--basename`、`--formats`、`--width-mm` 和 `--dpi`；契约给出期刊口径时可用 `--preset`（`assets/presets.json` 的 `journal_presets`，显式参数优先）。即使契约只要求矢量文件，也保留 PNG 预览。首轮尽快生成真实 `scene.json`、SVG、PNG、所需 PDF、验证报告和清单，再做有具体错误依据的修改。

导出后立刻看 `figure.validation.json` 的 `warnings`：`print_density_low` 表示按目标宽度缩印后字号过小（需减节点、增大字号或分图），`whitespace_excess` 建议改 `canvas.height: "auto"`，`legend_entry_unused` 表示图例与图面不符，`font_glyph_gap` 表示有字形缺失。`svg_symbol_check` 逐条确认有向关系都真的画出了箭头/抑制符。

校验失败时先读 `figure.validation.json`：修复端点、证据、分组、重叠或画布问题；不要通过删除对象来隐藏错误。时间预算内最多进行两轮由明确失败项驱动的图面修改。

### 4. 进行科学与视觉双重验收

科学验收逐项对照材料：

- 实体无补造，名称、数值、单位、条件和限定词保持一致。
- source/target、激活/抑制、结合/时序/关联及包含层级正确。
- 必需要素、子图编号、图例、标注和单位完整；图例仅含实际使用的类型。
- 引文为 `verified` 的只是原文存在；`not_checked` 必须查看原页面/图像。科学解释仍需人工或 Agent 领域复核。

视觉验收查看真实 PNG；PDF 用 `pdftoppm` 渲染后查看。检查缺字、上下标、希腊字母、遮挡、溢出、交叉、端点符号、分组标题及缩印可读性。检查 SVG 文本与图层可编辑，PNG 尺寸/DPI、PDF 页面和字体记录符合契约。


### 5. 保留编辑差异

新建任务可记录零改动。编辑任务在最终导出后运行：

```bash
python3 /skills/weekly-skill/scripts/schematic_tool.py diff \
  --before /app/work/base_scene.json \
  --after /app/work/scene.json \
  --out /app/output/changes.json
```

科学内容改动必须有新证据，不能只继承旧证据。版式改动不得改变关系含义。差异记录后如再次修改场景，必须重新生成差异、图稿和预览。

### 6. 封装结果

```bash
python3 /skills/weekly-skill/scripts/schematic_tool.py finalize \
  --case /input/case.json \
  --out-dir /app/output \
  --basename figure \
  --task /input/task.md
```

编辑任务在上述命令末尾追加 `--changes /app/output/changes.json`；新建任务没有该文件时不要传一个不存在的路径。

`finalize` 的行为要按契约理解：

- 原 `output_contract` 若是 JSON Schema（含 `properties`/`required`），`result.json` 会**按属性名逐项填真实产物路径**，例如 `figure_svg`→`figure.svg`、`audit_file`→`figure.validation.json`、`source_map`→`figure.evidence.json`；`status` 会映射到契约允许的枚举值。填不出的必填项写 `null` 并列入 `uncertainties`，绝不编造。
- 原契约若是普通键值对象，则识别的键填产物、其余键逐值原样保留。
- 同时保留 `case_id` 与整个 `output_contract` 的深拷贝，并产出 `figure.contract_check.json`：字段→产物映射、未填充必填项、以及从 `task.md` 识别到的格式/DPI/宽度/色彩要求与实际导出参数的逐项比对。

交付前查看 `figure.contract_check.json` 的 `verdict` 与 `parameter_checks`：`mismatch`/`missing` 说明导出参数或格式没对上任务要求，应重新导出而不是解释成“等价”。

最终回复列出可编辑源文件、导出件、验证报告及未解决限制；避免只报告“已生成”而不给实际文件。

## 异常与降级

| 情况 | 处理 |
| --- | --- |
| 材料缺失或方向无法判断 | 记录缺口。需要阶段成果时用 `export --allow-incomplete` 生成带来源缺口水印的草稿，最终 `--status partial`。 |
| 来源冲突 | 核对版本和条件；未解决则标 `conflicted`，保留双方定位，最终状态包含不确定性。 |
| 引文不匹配 | 返回原文核对，不通过改写引文规避；若为版本差异，更新来源版本和哈希。PDF 引文由 `pdftotext`/PyMuPDF/pypdf 依次提取，连字符断行、连字与不间断空格会被规范化后再比对。 |
| 字体缺失或缺字 | 导出会按已安装字体自动回退并记录 `font_substituted`；仍缺字形时 `font_glyph_gap` 告警。此时改用来源原文语言标签或更换 `font_family` 重导，缺字图不能作为完成件。 |
| 某格式导出失败 | 查看清单中的 `attempts`（每个后端的真实失败原因），换后端；保留 SVG 与成功文件，最终按 `partial` 封装。注意 `pymupdf` 会把拉丁文字换成 serif 基本字体，只作最后兜底。 |
| 布局重叠或交叉 | 优先 `canvas.height: "auto"`、显式 `order`/`layer`、`waypoints`；脚本已对跨层长连线做底部通道、对分组交界留额外间距。复杂图拆成概览与局部，不删除科学关系。 |
| 契约字段填不出 | 在 `result.json` 写 `null` 并把原因写入 `uncertainties`；不要用自造字段替代契约字段。 |
| 时间不足 | 保留首个真实可编辑版本和预览，完成 `result.json`，不再做无明确错误的风格微调。 |

部分成果封装示例：

```bash
python3 /skills/weekly-skill/scripts/schematic_tool.py finalize \
  --case /input/case.json \
  --out-dir /app/output \
  --basename figure \
  --status partial
```

结构性错误不能靠 `partial` 当作完成；只有来源缺口类错误可进入草稿/部分完成路径。

## 最小调用示例

在 Skill 目录运行：

```bash
python3 scripts/schematic_tool.py export \
  --spec assets/example_scene.json \
  --out-dir /tmp/traceable-example \
  --basename example \
  --formats svg,png,pdf
```

该示例使用合成材料，仅演示命令、证据映射和输出文件，不是平台案例或真实生物机制。完整人工说明见 `USAGE.md`；回归使用 `python3 scripts/self_test.py --out <临时报告路径>`。

## 限制

自动布局适用于中小规模关系图；复杂网络需拆图或手工坐标。文字测量是近似值，必须看真实预览。扫描 PDF、图像型来源和页码定位需要视觉复核。当前确定性导出支持 RGB，CMYK/ICC 需专门印前流程。脚本检查不替代领域判断，也不构成相对基础 Agent 的未实测增益证明。
