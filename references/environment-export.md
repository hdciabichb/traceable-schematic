# 环境、字体与导出

## 1. 依赖

核心校验、SVG、差异记录和 JSON 封装仅依赖 Python 3.10+ 标准库。实际 PNG/PDF 等导出至少需要一个本地后端：

| 后端 | 支持格式 | 特点与限制 |
| --- | --- | --- |
| CairoSVG | SVG → PNG/PDF | 直接渲染同一 SVG；需 `cairosvg` **且**系统有 libcairo。 |
| Inkscape | SVG → PNG/PDF/EPS | 直接渲染同一 SVG，适合后续人工编辑；需可执行文件。 |
| librsvg (`rsvg-convert`) | SVG → PNG/PDF | 轻量本地转换；需可执行文件。 |
| Matplotlib | PNG/PDF/EPS/TIFF | 使用同一场景几何独立绘制，嵌入真实解析到的字体；SVG 与预览可能有轻微差异，必须查看预览。PNG 尺寸/色彩归一化还需 Pillow。 |
| PyMuPDF (`fitz`) | SVG → PNG/PDF | 渲染同一 SVG，CJK 有内置回退；但会把拉丁文字替换为 serif 基本字体，故只作最后兜底。也用于 PDF 文本提取与页面复核。 |
| ImageMagick (`convert`) | PNG/PDF/TIFF | 最后回退；需确认二进制确实是 ImageMagick（Windows 自带的 `convert.exe` 是文件系统工具）。 |

`preflight` 通过**真实导入/调用**判断可用性：模块存在但本地库缺失（典型是 `cairosvg` 缺 libcairo）会如实报 `false`，不会等到导出时才失败。

PDF 文本提取依次尝试 `pdftotext` → PyMuPDF → `pypdf`，三者都不可用时该证据标 `not_checked` 并要求人工复核；PDF 页面复核使用 `pdftoppm`/PyMuPDF，页面尺寸使用 `pdfinfo`，字体清单使用 `pdffonts`/PyMuPDF。缺少某个工具只影响相应检查，不能把未检查项写成通过。

不要假设开发机的软件在评测容器中同样存在。先阅读任务提供的 `environment/resources.yaml`，再运行：

```bash
python3 scripts/schematic_tool.py preflight \
  --resources environment/resources.yaml \
  --out work/environment.json
```

如确需安装 Python 包且运行规则与网络条件允许，可使用 `python3 -m pip install cairosvg pillow`；不得把联网安装作为唯一成功路径，也不得安装来源不明的字体或二进制工具。900 秒任务预算内优先使用已有后端。

## 2. 字体

推荐优先指定覆盖目标语言的无衬线字体，并给出回退序列：

```json
{"font_family": "Noto Sans CJK SC, Arial, DejaVu Sans, sans-serif"}
```

- 中文常用 Noto Sans CJK；英文和数字可使用任务指定字体。任务指定 Arial、Helvetica、Times 等时，以契约为准，不用通用预设覆盖。
- 字体栈是**有序列表**：配置族名优先，随后自动追加本机已装且能覆盖目标字形的 CJK 字体。Matplotlib 按字符逐个回退，因此“Arial 标签里出现中文”仍能找到有字形的字体。
- 实际使用的族名、字体文件、是否替换（`font_substituted`）与缺字（`glyph_gaps`）写入 `figure.manifest.json`。仍有缺字时导出保留文件但记录 `font_glyph_gap` 告警；缺字图不能作为完成件。
- `fc-match` 返回的族名可能与 Matplotlib 内部族名不同，尤其 TTC 字体；脚本按已安装族名表解析，缺失的配置族名记入 `unresolved`。
- SVG 保留字体族声明，但最终打开文件的机器可能发生字体替换。PDF 应用 `pdffonts`（或 PyMuPDF）检查实际字体及嵌入状态；PNG 应直接查看中文、希腊字母、上下标和符号。
- 若缺少目标字体，优先使用环境中已有且契约允许的替代，并记录替换。契约不允许替换时，将任务标为部分完成并说明缺失字体，不静默改用默认字体。

在具有相应包管理权限的开发环境中，Noto CJK 通常由 `fonts-noto-cjk` 提供；这是环境准备提示，不是要求评测容器执行安装命令。

## 3. 参数优先级

1. 任务 `output_contract` 和目标期刊/演示场景的明确要求。
2. 场景 `export` 字段及命令行 `--width-mm`、`--dpi` 的显式覆盖。
3. `assets/presets.json` 的通用预设。

通用预设不是任何期刊的现行合规声明。目标尺寸、分辨率、色彩模式和字体之间冲突时，应先解决冲突，不能只提高 DPI 掩盖可读性问题。

PNG 自动写入 `pHYs` DPI 信息，审计实际像素尺寸和 DPI；PNG 预览归一化为 RGB。PDF 在 `pdfinfo` 可用时审计物理页面尺寸，并在 `pdffonts` 可用时记录字体。SVG 保留矢量对象和可编辑文字。

当前确定性脚本接受 `color_mode: RGB`。CMYK、专色或特定 ICC 流程不能通过改字段声明实现；这类任务须使用实际可用的印前工具重新导出并检查，否则保留 RGB 文件、明确限制并将结果标为部分完成。

## 4. 后端选择

`--backend auto` 对 PNG/PDF 按以下顺序尝试：CairoSVG → Inkscape → librsvg → Matplotlib → PyMuPDF → ImageMagick。EPS 优先 Inkscape 后 Matplotlib；TIFF 优先 Matplotlib 后 ImageMagick。也可显式指定一个后端以复现目标输出。

顺序的理由：前三个直接渲染同一 SVG；Matplotlib 独立绘制但嵌入真实字体；PyMuPDF 虽渲染 SVG 却会把拉丁文字换成 serif 基本字体；ImageMagick 因环境策略最不可控。

每次尝试均写入 `figure.manifest.json`：不可用、失败、成功状态及错误摘要。某格式全部失败时删除半成品文件并继续保留其他格式，清单状态为 `partial`，命令返回非零。不要删除失败记录后重称成功，也不要把失败后端留下的空壳文件当成产物。

## 4.1 导出前合规检查

`finalize --task <task.md>` 会从任务文字中**只识别明写的要求**（如 `600 dpi`、`180 mm`、`PDF/SVG/TIFF`、`CMYK/RGB`、`≥5 pt`），与本次实际导出参数逐项比对，写入 `figure.contract_check.json` 的 `parameter_checks`：

- `dpi` / `width_mm` / `formats`：`pass` 或 `mismatch` / `missing`；
- `color_mode`：非 RGB 目标标 `needs_external_prepress`，不放行也不假装合规。

匹配是字面检测，不做语义推断；任务是中文时也能识别常见写法（`600 dpi`、`180 毫米`、`至少 5 pt`）。

Matplotlib 后端从同一布局绘制预览，而不是把 SVG 当作位图贴入 PDF；PDF 中保留文字对象，SVG 中保留稳定图层和文本。不同后端的抗锯齿、字体内嵌和元数据可能不同，因此只承诺 SVG/语义源在相同规范下确定一致，不承诺所有二进制哈希相同。

## 5. 真实预览与验收

```bash
# PDF 必须真实渲染后检查；输出到工作目录，不覆盖交付预览
pdftoppm -png -f 1 -singlefile -r 150 output/figure.pdf work/figure-pdf-check

# 检查 PDF 页面与字体（工具存在时）
pdfinfo output/figure.pdf
pdffonts output/figure.pdf
```

查看 PNG 和 PDF 渲染页，检查：文字是否完整，箭头/T 形符是否位于正确端点，标签遮罩是否覆盖邻近文字，包含组是否包住全部成员，图例是否与实例一致，缩印后是否可读。自动文件审计不替代这次视觉检查。

## 6. 异常处置

| 异常 | 可执行处理 | 结果记录 |
| --- | --- | --- |
| 没有导出后端 | 保留 `scene.json`、SVG 和验证报告；使用环境已有工具或安装允许的依赖后重试。 | `partial`，列出缺失后端；不声称 PNG/PDF 已生成。 |
| `cairosvg` 已装但缺 libcairo | 预检会报 `false`；改用 Matplotlib/PyMuPDF，或安装系统库后重试。 | 记录预检结论与实际使用后端。 |
| 中文/特殊符号缺字 | 换用覆盖目标字符且符合契约的字体，或改用其他后端。 | 记录配置字体、实际字体、替换与 `glyph_gaps`。 |
| PDF 安全策略拒绝 ImageMagick | 改用 CairoSVG、Inkscape、librsvg、Matplotlib 或 PyMuPDF。 | 保留策略错误，不反复调用同一失败命令。 |
| PNG 尺寸偏差 | 脚本用 Pillow 归一化到目标尺寸并复验；若 Pillow 缺失则失败。 | 记录是否归一化及最终尺寸。 |
| PDF 页面尺寸不符 | 检查 SVG 物理宽高、后端参数及页面缩放，不直接裁切到内容。 | 修复前不得标为合规导出。 |
| PDF 引文无法提取 | 用 PyMuPDF/pypdf 重试；仍失败则该证据标 `not_checked` 并人工看图。 | 在审计与 `uncertainties` 中如实记录。 |
| 输出已存在 | 仅覆盖本任务同名派生产物；原始材料和 `base_scene.json` 不覆盖。 | 新清单记录新规范及文件哈希。 |

## 7. 时间预算

先完成来源建模和首个 SVG/PNG/PDF，再处理美观微调。第一轮产物落盘后最多进行两轮有明确失败项驱动的修改；没有具体错误时不为细微风格偏好反复重绘。每次修改均重新生成清单和预览，确保记录与当前版本一致。
