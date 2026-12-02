# PaperFigure PDF 组件引擎

在 creator-skill 仓库根目录运行。提取输入是原始 PDF、页码和可选裁区。输出目录用新路径。

```powershell
py -m pip install --proxy http://127.0.0.1:17997 -r scripts/component_extraction/requirements.txt
py scripts/component_extraction/run_extraction.py --pdf "figure.pdf" --page 1 --output figure-work
```

论文整页中的 Figure 可加 `--bbox x0,y0,x1,y1`，单位为未旋转 CropBox 坐标的 pt。省略时取所选页的 CropBox。

打开 `figure-work/component_inspector.html`。可叠看 PDF 渲染参考、原始图元和组件边界。搜索或点击图元可看路径、坐标、样式和来源。勾选图元后可合并，选取当前组件的部分直接图元可拆分。确认一个组件会同时确认其下级。审核结果可下载为 JSON，重新打开同一 Figure 时可从浏览器本地存储或 JSON 恢复。保存的组件 ID 与新候选分开维护。图元指纹不同的审核文件会保留并显示冲突，以便人工核对。

```powershell
py scripts/component_extraction/component_exporter.py --primitives figure-work/primitives.json --review figure-work/component-review.json --output component-library
```

`pdf_operations.json` 保存 PDF 内容流操作和 Form 调用层级。 `primitives.json` 保存 PyMuPDF 图元、绘制来源和恢复信息。 `candidates.json` 保存证据、置信度、候选层级和未分配图元。操作清单的计数覆盖所选页及其调用的 Form。图元只保留与裁区相交的记录。导出库每个组件有 `component.svg`、`geometry.json`、`manifest.json`，用 `library.json` 索引。SVG 包含矢量节点、文字和既有位图资源，可通过 `<img>` 加载或内联后调节颜色和文字。

PDF 页坐标和 Figure 局部坐标复用 Element Evaluator，单位均为 pt。Component 局部坐标由减去组件 bbox 左上角得到。导出同时保存原始几何、两级转换矩阵、复核后层级和父级关系。SVG 保留原绘制顺序，组件归属通过元素属性和元数据表示。

限制包括复杂透明组、部分遮罩和裁剪、未能恢复的图层、复杂文本排版及无法映射的 CID 字体。文字定位来自 PDF 字符原点，改成长文字后可重新布置。关联 Form 的空间证据仍可能有歧义。当原生矢量和图片的绘制类型序列与 MuPDF 完全一致时，工具补充原始操作 ID。逐样本限制见导出清单。

```powershell
py -m unittest discover -s scripts/component_extraction/tests -p "test_*.py" -v
```

## 审计现有导出件

在具有 Playwright 和 Chromium 或本机 Chrome / Edge 的环境中运行。输入是包含各样本提取目录及导出清单的上一级目录。

```powershell
py scripts/component_extraction/component_quality_validation.py --library-root existing-library --output quality-audit
```

可用 --visual-ids 指定一个包含组件 ID 数组的 JSON 文件，生成 PDF 裁区与独立 SVG 的对照图。工具产生逐件数据和修改测试结果。分组语义与上下文依赖由审核者结合对照图判定。


## Nonpainting layout whitespace and audit sample preparation (V5.2)

Inferred layout spaces require original rawdict evidence, a TEXT_INHIBIT_SPACES control, and no original trace at the same origin. They retain their IDs/text/coordinates but receive no font or glyph. Actual PDF spaces keep their real font/GID. Untraceable visible characters remain errors. Replay success is not semantic component approval.

For quality, copy the complete current extraction directory into a NEW sample directory first, including candidates.json, pdf_operations.json, original.png, pdf_fonts/ and pdf_images/. Then copy the matching final component-review.json and component-library/ into that sample. Keep resource-relative paths and selection hashes. --visual-ids is a path to a UTF-8 JSON array of component IDs, such as visual-ids.json, not an inline comma list.

locate --region accepts only upper-right, upper-left, lower-right, lower-left. Arbitrary regions use --bbox in Figure-local pt; for a 473x272 pt figure the upper half is --bbox "0,0,473,136". The extract bbox uses page coordinates instead.


## Shared execution contract (5.2.1)

The single public launcher is paperfigure_components.py; it delegates to component_cli.py. All Agents use the same CLI/JSON job protocol. No Skill auto-discovery or vendor-specific adapter is required. Help and doctor use only the Python standard library. Actual commands use the same version gate before input processing.

Only CPython 3.13.0, PyMuPDF 1.28.2, pypdf 7.1.1, fonttools 4.62.1 and Pillow 12.2.0 are declared for core operations. Browser auditing additionally requires playwright 1.65.2, numpy 2.4.4 and scipy 1.17.1. requirements.txt pins exact versions; no unverified version range is claimed. This version set has been tested locally on Windows AMD64; interface portability is not evidence that every Agent or platform has been tested.

New extraction records producer_environment with actual versions and extractor source-tree hash. Missing producer metadata remains unknown. verify-record re-extracts only primitives privately from the original SHA-256-matching PDF, checks all IDs, physical records, fingerprints, segmentation locations, coordinate frame and resource bytes, then rebinds text with original PDF evidence into a NEW copy. It does not guess the producer version or replace review/grouping decisions. Any difference returns needs_verification rather than a missing-glyph diagnosis.

JSON jobs use schema_version=1, action, parameters and optional result_file. Paths are relative to the job file. Receipts/stdout are UTF-8 JSON: exit 0 success, 2 failure, 3 needs_verification. Environment repair is manual and project-local; nothing installs or modifies global packages automatically.


## Reusable cross-page component clipboard

catalogue generation also writes a selectable SVG library, reusable canvas and web/component-clipboard.js/.css assets. Existing exported indexes can use the library-page action without interpreting old PDF records. The payload contains the complete standalone SVG and source component ID, never card UI or a raster screenshot. Every paste creates a UUID instance, remaps SVG/CSS internal references and renders native SVG inside a no-script style-isolated iframe. Clipboard failures and missing resources are reported instead of claiming success. Target pages must opt in with the shared script/createCanvas API.
