# 本地验证记录

## 范围与环境

本记录对应 2026-12-12 在**本机**的真实运行，不是平台固定案例、基础 Agent 对照、科学金标准或竞赛得分。

- 操作系统：Windows（win32）；Python 3.13.14。
- 核心脚本：`traceable-schematic` 1.1.0。
- 第三方包：Matplotlib 3.11.2、PyMuPDF 1.24.14、Pillow。
- 本机实际可用导出后端（`preflight` 真实探测）：`matplotlib`、`pymupdf` = true；`cairosvg`（缺 libcairo）、`inkscape`、`rsvg-convert`、`convert`（本机 `convert.exe` 是文件系统工具而非 ImageMagick）= false。
- PDF 文本提取：`pdftotext` 不可用，改用 PyMuPDF（`pymupdf_text`）。
- 字体：`Microsoft YaHei`、`Noto Sans SC`、`SimHei` 等 CJK 字体可用；拉丁字体 Arial、DejaVu Sans 可用。

复现命令：

```bash
python3 scripts/self_test.py --out /tmp/traceable-self-test.json
```

## 1. 随包回归（合成示例，非案例）

结果：**13 项通过，0 项失败**。

| 测试 | 结果 | 实测内容 |
| --- | --- | --- |
| 真实导出与重复运行 | 通过 | SVG/PNG/PDF 独立导出两次；首轮另导出 EPS/TIFF。 |
| 可编辑源确定性 | 通过 | 两次 SVG 与语义场景 SHA-256 一致。 |
| 来源与计数审计 | 通过 | 4/4 合成材料引文匹配；实体 5、关系 3、包含组 1、来源 1。 |
| SVG 与关系符号 | 通过 | ≥6 个可编辑图层；激活为显式多边形箭头、抑制为显式 T 形线；SVG 内不再使用 `<marker>`。 |
| PNG/PDF 文件审计 | 通过 | PNG 2126×1240 @300 dpi；PDF 头/尾合法。 |
| EPS/TIFF | 通过 | EPS 非空；TIFF 2126×1240 @300 dpi。 |
| 缺证据失败路径 | 通过 | 校验返回非零，审计含 `evidence_missing`。 |
| 错引文失败路径 | 通过 | 校验返回非零，审计含 `quote_mismatch`。 |
| 编辑差异 | 通过 | 标签修改产生 1 项差异并要求科学复核。 |
| 契约往返 | 通过 | `case_id` 与普通键值契约逐值保留。 |
| 部分完成路径 | 通过 | 来源缺口草稿带 DRAFT 标记，`result.json` 为 `partial` 且契约不变。 |
| 嵌套包含布局 | 通过 | 父组边界同时包含子组与直接成员。 |
| 环境预检 | 通过 | 报告本机真实可用后端。 |

## 2. 真实材料案例 A：论文 PDF → 机制示意图

输入：International Journal of Hyperthermia 2025;42(1):2511031（RFH + LTX-315 / cGAS–STING）实际 PDF 11 页；任务要求 600 dpi PNG、180 mm 矢量 PDF、可编辑 SVG、来源审计；契约采用 JSON Schema 形式（`properties`/`required`）。

规模：10 实体、10 关系、2 个包含组、7 条证据、5 层（含 3 条跨层长连线）。

| 项目 | 实测结果 |
| --- | --- |
| 引文核对 | 7/7 `verified`（提取方式 `pymupdf_text`；PDF 连字符断行、软连字符、不间断空格经规范化后命中） |
| 校验 | `valid: true`，0 错误；2 条 `edge_crossing` 告警（保留科学关系，未删除） |
| 画布 | `height: "auto"` → 800（内容 98–500，图例 618–800），`whitespace_excess` 已消除 |
| PNG | 4252×2835，600 dpi，RGB，368 KB |
| PDF | 单页 180.0 × 120.0 mm，可抽取文字 376 字符，嵌入 `ArialMT`、`Arial-BoldMT`、`MicrosoftYaHei`、`MicrosoftYaHei-Bold` |
| SVG | 21.9 KB；文字为 `<text>`，箭头/T 形符为显式图形，`data-evidence` 逐对象可查 |
| `svg_symbol_check` | 有向关系的箭头/抑制符全部存在 |
| 契约核对 | `verdict: conformant`；`figure_svg/png/pdf`、`audit_file`、`source_map` 均填入真实相对路径；`unfilled_required: []` |
| 参数比对 | 从 `task.md` 识别 600 dpi / 180 mm / PDF,SVG,PNG，三项 `pass` |
| `result.json` | `status: success`（内部 `complete_with_uncertainties` 记入 `status_detail`），不确定性 6 条、notes 3 条 |

视觉检查：分组框未覆盖非成员节点；跨层长连线走底部通道并从目标侧边进入，不穿节点；激活箭头与抑制 T 形符可辨认；关系标签有白色遮罩；图例三层（关系/类别/自定义条目）与图面一致。

## 3. 真实材料案例 B：保留来源的编辑 + 五格式导出

在案例 A 的场景副本上修改图题与一个实体标签，保留 `base_scene.json`。

| 项目 | 实测结果 |
| --- | --- |
| `diff` | 2 项改动，`scientific_content_changed: true`、`requires_scientific_review: true` |
| 导出 | SVG/PNG/PDF/TIFF/EPS 全部成功，无失败后端 |
| TIFF | 4252×2835，600 dpi，RGB，LZW |
| EPS | `%!PS-Adobe-3.0 EPSF-3.0` |
| 回归 | 案例 A/B 完成后重跑随包测试仍为 13/13 通过 |

## 4. 印刷密度与预设

`--preset nature_single`（89 mm / 600 dpi）作用于为 180 mm 设计的示例场景时，校验给出 `print_density_low`（最小字号约 2.5 pt < 5 pt）并提示减节点/增大字号/分图，而不是把 89 mm 当作合规导出。说明密度检查按实际生效的 `width_mm` 计算，而不是读取场景里的旧值。

## 5. 本次修复的缺陷（均有复现与回归）

| # | 缺陷 | 后果 | 修复 |
| --- | --- | --- | --- |
| 1 | `preflight` 用 `find_spec` 判断 `cairosvg`，本机缺 libcairo 仍报可用 | 导出时才崩，且误判环境 | 改为真实导入/调用探测；`convert` 需 ImageMagick 横幅确认 |
| 2 | 全部 PNG/PDF 后端失败时，matplotlib 在抛错前已写出半成品 | 磁盘上有未列入清单的坏文件 | 失败即删除该格式产物，清单只列真实成功件 |
| 3 | 字体栈只用配置里第一个可用族名，CJK 缺字即整次导出失败 | 6 类缺字（`，`、`与`、`体` 等）导致无 PNG/PDF | 有序字体栈 + 逐字符回退；记录 `font_substituted`/`glyph_gaps` |
| 4 | 箭头/抑制符用 SVG `<marker>` | MuPDF 等渲染器忽略 marker，抑制被画成普通线 | 改为显式多边形/V 形/T 形元素，并加 `svg_symbol_check` 逐条核对 |
| 5 | PDF 优先用 MuPDF 渲染 | 拉丁文字被替换为 Times 衬线，字体不合规 | 后端顺序改为 CairoSVG→Inkscape→rsvg→Matplotlib→PyMuPDF；实测 PDF 嵌入 Arial/YaHei |
| 6 | PDF 引文只能靠 `pdftotext` | 本机无该工具时 7 条引文全部 `not_checked` | 增加 PyMuPDF/pypdf 回退；规范化连字、软连字符与断行连字符 |
| 7 | 标签按路径中点放置 | 标签压在折线拐角上 | 改为最长段中点 + 远离折点方向偏移 |
| 8 | 层内按首次出现排序 | 10 实体案例出现 6 处交叉 | 重心排序（显式 `order` 优先），降到 2 处 |
| 9 | 跨层长连线直穿中间列 | 连线横穿节点与分组框 | 底部通道 bus routing + 同源错开出口 + 从目标侧边进入 |
| 10 | 分组框只按成员包围盒生成 | 组框压住非成员节点、标题被遮挡 | 分组交界自动加间距、成员连续排布 |
| 11 | 图例只有关系类型 | 颜色/类别无解释，易与图面不符 | 关系图例 + 类别图例（含计数）+ `legend.entries`，并校验条目颜色是否真的被使用 |
| 12 | 无子图编号能力 | 只能手算绝对坐标 | `annotations[].position = "panel"` + `group_id`，取组框角点并加白描边 |
| 13 | `canvas.height` 只能是数字 | 大面积留白或内容压图例 | 支持 `"auto"`：估算 + 定点校正 + 回收居中余量，数值写回场景 |
| 14 | `finalize` 只把契约整体深拷贝成 `output_contract` | 契约要求的是 `properties.case_id/figure_svg/...`，实际字段缺失，机械化检查直接判不合规 | 按契约 `properties` 逐项填真实产物、`status` 映射枚举、未填项写 `null` 并记入不确定性；新增 `figure.evidence.json` 与 `figure.contract_check.json` |
| 15 | 无导出参数合规检查 | 任务写 600 dpi/180 mm，导出参数无人核对 | `finalize --task` 只识别任务明写的格式/DPI/宽度/色彩/最小字号，逐项比对并输出 `parameter_checks` |
| 16 | 中文换行无禁则 | 出现以 `）` 开头的行 | 行首禁则 + 行尾开括号处理，并提供悬挂容差 |
| 17 | 无期刊口径预设 | 每次手填宽度/DPI | `assets/presets.json` 增加 `journal_presets` 与 `--preset` |

## 未覆盖范围

- 未运行平台 3 个固定案例，未产生质量或效率对照分，也不声称相对基础 Agent 的实测增益。
- 未在本机验证 CairoSVG、Inkscape、librsvg 的实际输出（本机不可用），相关分支只有代码级保证。
- 未覆盖扫描 PDF/OCR、超大规模网络、全部语言字体、CMYK/ICC 印前流程及具体期刊现行规范。
- 案例 A/B 的论文来自公开文献，仅用于本机功能验证，不代表平台案例或科学金标准；图中的推断关系已显式标注为 `uncertain`。
