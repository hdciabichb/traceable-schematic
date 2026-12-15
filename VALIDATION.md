# 本地验证记录（v2.0）

## 范围与环境

本记录是 2026-12-15 在本机的真实运行，不是平台固定案例、基础 Agent 对照、科学金标准或竞赛得分。

- 操作系统：Windows（win32）；Python 3.13.14；Matplotlib 3.11.2；PyMuPDF 1.24.14；Pillow；lxml（可选，本包脚本仍以标准库 `ElementTree` 为主）。
- 本机可用后端（`preflight` 真实探测）：`matplotlib`、`pymupdf` = true；`cairosvg`（缺 libcairo）、`inkscape`、`rsvg-convert`、`convert` = false；无 `pdftotext`，PDF 取文走 PyMuPDF；无 Playwright/CSS 渲染（端口审计因此基于几何解析，不做浏览器渲染）。
- 可用 CJK 字体：Microsoft YaHei、Noto Sans SC、SimHei 等；拉丁：Arial、DejaVu Sans。

## 1. 随包回归（合成正反例）

`python3 scripts/self_test.py --out /tmp/ts-selftest.json` → **22 项通过，0 失败**。

| # | 测试 | 结果 | 实测内容 |
| --- | --- | --- | --- |
| 01 | 真实导出与重复运行 | 通过 | SVG/PNG/PDF 独立两次；首轮另出 EPS/TIFF |
| 02 | 可编辑源确定性 | 通过 | 两次 SVG 与 scene 哈希一致 |
| 03 | 来源与计数审计 | 通过 | 4/4 合成引文匹配；实体 5/关系 3/组 1 |
| 04 | SVG 与关系符号 | 通过 | 激活为多边形箭头、抑制为 T 形线，无 `<marker>` 依赖 |
| 05 | PNG/PDF 审计 | 通过 | PNG 2126×1240 @300 dpi；PDF 头尾合法 |
| 05b | EPS/TIFF | 通过 | TIFF 2126×1240 @300 dpi LZW；EPS 非空 |
| 06 | 缺证据失败 | 通过 | 校验非零，`evidence_missing` |
| 07 | 错引文失败 | 通过 | 校验非零，`quote_mismatch` |
| 08 | 编辑差异 | 通过 | 1 项差异且 `requires_scientific_review` |
| 09 | 契约往返（键值对象） | 通过 | `case_id` 与整个契约逐值保留 |
| 10 | 部分完成路径 | 通过 | DRAFT 水印 + `partial` 状态 |
| 11 | 嵌套包含布局 | 通过 | 父组边界含子组与成员 |
| 12 | 环境预检 | 通过 | 真实可用后端 |
| 13 | brief 清点与 PDF 定位 | 通过 | 契约字段/任务参数/材料清单；术语定位到页与词框 |
| 14 | SVG 编辑守卫 | 通过 | 改指定 id，`protected` 不变；`old` 不符返回 1；原稿未改 |
| 15 | SVG 审计与端口 | 通过 | 正向边 `pass`，反向边 `review`；marker 定义/使用清点 |
| 16 | 引文与数值复算 | 通过 | relative_percent=25.0 且与成品文字一致；分母错误（20%）标 `mismatch` |
| 17 | 数据绑定计数 | 通过 | 阈值档 L/H/? → 1/1/1，含 NA → ?；实体颜色与图例计数写入 scene |
| 18 | 柱高数据换算 | 通过 | value 15 在 ticks[[0,260],[10,200],[20,140]] 下 y=170/height=90；值越界或 old 不符返回 1 |
| 19 | 列表式契约与数值边界 | 通过 | `["case_id","status","figure_svg","figure_png","uncertainties"]` 逐字段填真实产物；复算 20.0% 不会误配 "120.0%" |
| 20 | 给定 SVG 写回 + 直接导出 | 通过 | `data_bind --out-svg` 把 sw-a 改为 #197875、tx-a 改为 L（原稿未改）；`svg-export` 得 1417×约 709 PNG 与 PDF/TIFF |
| 21 | 层级树自动布局 | 通过 | 根+2 组+3 叶；readout 的 parent=instrument；导出校验 0 错误 |

## 2. 真实论文全链路（案例 A，v2 重跑）

输入：International Journal of Hyperthermia 2025;42(1):2511031 实际 PDF（11 页），契约 JSON Schema：10 实体 / 10 关系 / 2 组 / 7 证据 / 5 层。

| 项目 | 实测 |
| --- | --- |
| brief | `--find "Figure 4"`：3 处，首条 page 7、`box_pt [48.0,516.4,78.6,526.1]`、整行上下文；`cGAS` 24 处 |
| 校验 | `valid: true`；warnings `edge_crossing`×2 |
| 画布 | `height:"auto"` → 800（内容 98–500，图例 618–800） |
| 导出 | SVG / PNG 4252×2835 @600 dpi / PDF 180.0 mm 单页，嵌入 `ArialMT`、`Arial-BoldMT`、`MicrosoftYaHei`、`MicrosoftYaHei-Bold` |
| SVG 文本 id | `node-cgas-label`、`relation-R1-label` 等可单独定位（38 个 text） |
| svg_ops audit | 38 texts / 18 connectors（10 关系 + 8 图例样例）/ 重复 id 0 / issues 0 |
| ports | `relation-R1`、`relation-R3` 起终点距锚点 0.0（箭头尖端按 12 单位折算） |
| 契约 | `verdict: conformant`；`artifact_inspection`：SVG 38 texts、PNG [4252,2835]、PDF 1 页均 valid；`unfilled_required: []` |
| 合规检查 | contract_fields / artifact_structure / parameter_match / evidence_quotes / relation_symbols = pass；layout_warnings = informational；render_review = manual |
| 例外记录 | 2 条 edge_crossing + 6 条不确定性 |

## 3. 给定 SVG 的保留来源编辑

对案例 A 生成的 `figure.svg` 做两项文本编辑（`node-cgas-label` → 加功能描述；`node-sting` 组级 id 自动定位唯一 text），`protected=[node-tx, relation-R1]`：

- 2 项 `applied`；`protected_unchanged: true`；源/产物 SHA-256 不同且原文件字节未变；
- 每项记录 `bbox_root`（如 node-cgas-label `[283.16, 173.46, 470.84, 194.54]`）；
- `old` 不匹配（如给错原文本）→ 退出码 1、报"原值与文件不符"；输出路径等于输入 → 报"不得覆盖原稿"。

## 4. 引文与数值复算（claims）

- C1：论文句在 **PDF 物理页 8** 找到并 `verified`；写错成页 7 → `mismatch`（本机实测：该句确实不在 p.7，页级核对能抓住）。
- C2：`signal.csv` observed=15 / reference=12，`relative_percent` 复算 `25.0`，`label_template` = `Signal change: 25.0%`，与目标 `<text id="stat-1">` 一致 → `verified`。
- C3（把分母写成 15 得到 20%）→ `partial`，`mismatch`：成品写 20.0% 与复算 25.0% 不符，如实标出。
- `record` 语义：表头后第 1 行起全表行号，`where` 作该行条件复核（不符 → `unverified`）；`unit`/`unit_column` 不一致报错。

## 5. 数据表绑定与计数图例

`readings.csv`（room 条件：cd8 6.2、treg 3.8、apop NA；field 条件 9.9 被 `where` 排除），`bands` 上界 5 分 L/H，`missing.tokens=["NA"]`：

- `counts_by_code = {L:1, H:1, ?:1}`，`counted_entities = 3`；field 条件记录未计入；
- scene 实体颜色更新为 `#197875/#cf641c/#adb2bc`，`legend.entries` 追加 `低（L）: 1 个实体`、`高（H）: 1 个实体`、`未报告（?）: 1 个实体`；
- 导出的 PNG 图例可见类别条目并与节点颜色一致；未知类别/单位不符/重复 key 会停机并列出记录（代码路径）。

## 6. 本次（v2.0）新增与变更

| # | 变更 | 说明 |
| --- | --- | --- |
| 1 | `brief` | 契约字段/类型、任务参数、材料清单、SVG 清点；PDF 字面定位到物理页+词框+整行上下文；行分组按 `(block,line)` 修正后 `Figure 4` 可命中 |
| 2 | `svg_ops edit` | 按 id 带 `old` 守卫与 `protected` 校验；支持 `text`（含组→唯一 text）与任意属性；记录 bbox 与哈希；拒绝覆盖原稿 |
| 3 | `svg_ops audit` | 清点全部元素（含无 id 的子图元按 owner 归属）；marker 未定义/未使用检查；`--ports` 实测起终点距离（marker 与显式符号两种，箭头尖端折算） |
| 4 | `evidence_tool` | PDF 物理页引文、CSV/JSON 操作数、5 种运算 Decimal+ROUND_HALF_UP、与 SVG/场景文字比对；区分 `verified/partial/other` |
| 5 | `data_bind` | 阈值档/类别、missing 分档、去重实体计数、scene 写入与 `--svg-plan` 生成 |
| 6 | 生成 SVG 文本 id | `node-<id>-label`、`relation-<id>-label`、`group-<id>-label`、`figure-caption` |
| 7 | `finalize` | 产物结构解析（SVG 文本+图元、PDF 页/字体、位图解码）、`content_map`、`compliance_checks`、`exceptions`、原子写 |
| 8 | `WORKFLOW.md` | 每个工具的 JSON 契约、判据与失败条件 |

## 未覆盖范围

未运行平台固定案例、未产生对照分；CairoSVG/Inkscape/librsvg 分支本机不可用（仅代码级保证）；端口审计不执行浏览器/CSS 与沿曲线端口；未覆盖扫描件 OCR、CMYK/ICC、超大规模网络。


## 7. v2.1 增补（对照 16 项公开评分点自查后）

| 增补 | 验证结果 |
| --- | --- |
| `svg_ops scale-bar`：按真实数据与线性刻度重算 rect 柱高，带 `old{y,height}` 守卫与 `protected` | chart.svg bar-obs value=15 → y=170、height=90（原 200/60）；把 old.height 改成 61 → 退出码 1「原值与文件不符」；value 30 超出刻度 → 「超出刻度范围」 |
| `brief` 读取 workorder 类文件与 `case.json` 多余字段 | `workorders` / `case_extra` 字段输出（无工单文件时为空） |
| 契约字段名列表支持 | 列表式 `output_contract` → 逐字段填实际产物、`case_id` 与契约回显一致 |
| 目标文字数值边界 | `contains_token`：20.0% 不匹配 120.0%，4 不匹配 40/−4/4.09；回归 19 覆盖 |
| TB 自动高度修复 | 竖向模板 `flowchart_tb` height 540 通过校验并真实导出 |
| 留白告警改为按「内容到图例的实际空档」判断 | 4 个模板与 short 图不再误报 `whitespace_excess` |
| 四类模板 + 图例/符号/字号/色彩规范 | `mechanism_lr` / `flowchart_tb` / `containment_hierarchy` / `concept_map` 均 `valid: true`、0 告警；`containment_hierarchy` 渲染中「整机」外包「读出组件」+控制单元，子图 a 不压线 |

范围说明：以上为本机合成/真实材料验证，不是平台固定案例得分；隐藏案例是否包含某图型未知，增补按公开“典型用途/突破方向”和补充条款（真实来源、保留来源编辑、实际数据、figure03 原始来源）补齐覆盖。


## 8. v2.2 增补（为给定 SVG 编辑场景补齐“渲染”与“写回”）

| 增补 | 验证结果 |
| --- | --- |
| `schematic_tool.py svg-export`：给定/编辑后的 SVG 直接渲染 PNG/PDF/EPS/TIFF；PDF 页尺寸按 `width_mm` 精确归一（PyMuPDF `show_pdf_page`）；TIFF 由 PNG 转 LZW；记录后端、`pdf_fonts`、失败尝试 | chart.svg（viewBox 400×300）以 120 mm/300 dpi 导出：PNG 1417×1063 @300 dpi、PDF 120.0×90.0 mm 且可抽文 8 字符、TIFF RGB；`verify_artifact` 增加 PyMuPDF 页尺寸兜底（原仅 pdfinfo） |
| `data_bind.py --out-svg`：把颜色与类别码直接写回给定 SVG（另存、old 守卫、protected、写编辑日志） | fig.svg：sw-a #999999→#197875，tx-a ?→L，sw-b→#cf641c / tx-b→H；原文件仍为 #999999 |
| `schematic_tool.py tree`：层级/结构树 → 嵌套分组 manual scene（columns、leaf 尺寸、gap），高度 auto 由引擎算组框 | structure.json → 3 实体 2 组；readout.parent_id=instrument；导出 valid:true 0 错 0 告警，渲染中整机⊃读出组件⊃探头/信号表，控制单元同级不重叠 |
| manual 模式 `height:"auto"` | resolve_canvas 对 manual 按实际内容底边定高，不再套分层估算公式 |
| 回归 | self_test 22/22 |

说明：`svg-export` 在本机只能用 PyMuPDF（无 CairoSVG/Inkscape），实测 `pdf_fonts` 为 `Times-Roman` / `Droid Sans Fallback`（字体被 MuPDF 替换）；在装有 CairoSVG/Inkscape 的容器会走优先后端。该限制已写入 SKILL/WORKFLOW 的注意项。