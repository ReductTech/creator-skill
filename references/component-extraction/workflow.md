当前维护版 5.3.0：先读[正式转换约束](../integration/verified-pdf-pipeline.md)。PDF scene 必须使用 assemble-scene，不另写资产切片、字体补丁或 rank 生成脚本。以下保留成员审核流程；[5.2.1 执行说明](execution-v5-2-1.md)作为历史契约参考，旧记录先核验或重新提取到新目录。

# 从原图提取可复用组件：照着执行

本模块的目标是把原图里已有的对象取出来，保留其路径、文字或真实图片。不要重新画一个看起来像的图标。

先认清几个词：**图元**是PDF里的一条绘制记录，例如矩形、曲线路径或一段文字；**组件**是可以一起选择、独立复用的对象，可能含多个图元。**路径**是一串线段/曲线命令，一个路径可以有多个分支，不能直接等同一个组件。**bbox**是外接框，写作[左,上,右,下]，不是[左,上,宽,高]。**pt**是PDF的长度单位；不要与浏览器屏幕像素混用。**Inspector**是带编号的组件检查器。**审核文件**是记录成员、层级和确认状态的JSON。

## 0. 先选正确的输入分支

| 输入 | 已有能力 | 下一步与边界 |
| --- | --- | --- |
| 原始论文PDF/已裁剪PDF | 完整图元、候选、Inspector、审核及独立SVG导出流程 | 使用本页步骤。PDF是唯一识别来源；不读生成HTML来补“预期成员”。 |
| 原生SVG | 可用dom命令读取实际SVG对象、原ID、路径、viewBox及变换 | 原g分组只是线索，可能包含整面板。当前PDF分组/导出器不接SVG报告；没有通用的“选任意SVG节点并完整收集所有CSS/defs”的实测导出入口。保留候选，优先索取原PDF；不能伪装成PDF流程已支持。 |
| HTML内SVG或HTML图形 | 可用dom命令读取实际浏览器对象及坐标 | 指定唯一Figure容器，等待资源加载。没有通用HTML组件导出器；Canvas/网页截图不产生原生矢量。不要把HTML打印成PDF后谎称原论文提取。 |

SVG/HTML只有在用户明确以它们为源时才读源码分组线索；若用户目标是PDF组件，它们不能参与PDF成员识别。dom输出与PDF图元JSON格式不同，不能改字段名硬塞给component_grouper。

## 1. 准备工具与路径

读取：SKILL_ROOT（本Skill所在任意目录）和用户给的源文件。Skill不要求安装到.gemini、.codex或任何个人目录；脚本从自身位置查找随附资源，源PDF/输出路径来自参数。历史manifest中的来源路径只作溯源，不是新机器必须存在的依赖。

必要能力：读取本地Markdown/JSON/PDF、查看原图及带编号PNG、运行固定CPython 3.13.0命令并取得退出码、写入新的输出目录。独立浏览器质量检查还需要Playwright及可用Chromium/Chrome/Edge。没有看图能力时可以提取对象清单，但不能声称已视觉确认；缺Python/依赖/浏览器时报告失败阶段及缺项，不另写算法或重新绘图掩盖失败。

执行：在creator-paper根目录运行以下实际入口。以下为已在Windows运行的py命令；macOS/Linux将py换为可用的python。

~~~powershell
py scripts/paperfigure_components.py doctor
~~~

得到：引擎目录、引擎来源、Python和依赖状态。显式引擎优先：

~~~powershell
py scripts/paperfigure_components.py doctor --engine-root "$EngineRoot"
~~~

检查：EngineRoot应同时含scripts/component_extraction和scripts/visual_evaluation，不是某个modules图组目录。Doctor核心依赖必须可用；预览还需Pillow、Playwright及Chromium/Chrome/Edge。它不会自动安装或联网。

失败：报告缺的具体文件/依赖。优先使用用户已有工程；也可用随附assets/component-extraction/engine.zip。它是唯一维护源码的冻结分发快照，解压到当前工作目录的_scratchpad缓存后校验哈希，不是在Skill里另维护算法。不要编辑缓存；修改应回到原引擎再重新打包。

下面的变量是路径参数，请按当前任务填写，不复制历史机器路径：

~~~powershell
$Pdf = "输入论文或裁剪图.pdf"
$Run = "_scratchpad/component-job"
~~~

使用冻结包时不必填写EngineRoot。若需显式引擎，可给每条命令追加--engine-root "$EngineRoot"。输出目录必须尚不存在。

## 2. 保存原始对象，建立编号图

读取：Pdf、页码，以及用户指定的Figure范围。

执行：

~~~powershell
py scripts/paperfigure_components.py extract --pdf "$Pdf" --page 1 --output "$Run"
~~~

只有整页里包含论文正文时才加--bbox "左,上,右,下"。这里的bbox是**未旋转CropBox页面坐标，单位pt**。先检查页数、页面大小和Figure边界；已裁好的PDF不要再次按论文页号裁剪。范围由用户给定或Agent看原页确认时，记录为本次人工/视觉指定，不称自动定位。

得到：

- pdf_operations.json：原绘图操作和Form调用。Form是PDF内部可重复调用的绘制容器，不等于语义组件。
- primitives.json：原对象编号、页面及Figure局部坐标、路径命令、绘制顺序、颜色、字体/图片来源与恢复限制。
- candidates.json：自动候选、依据、不确定替代方案和未分配图元。
- original.png：原PDF渲染参考，仅用于看图。
- component_inspector.html：编号检查器；字体、真实位图等资源另保存在pdf_fonts/与pdf_images/。

检查：文件真实存在，源PDF哈希、页码、Figure范围正确；记录counts。字符记录是辅助定位数据，通常不能直接作为组件成员。相同PDF同工具版本重复提取应一致；不同版本需用图元指纹检查，不保证旧数字编号永远适用。

失败：停在提取阶段，报告异常。若源图只有位图，保留真实图片及位置；位图内部没有原生路径，不能导出其中某个漏斗的原矢量，也不能用截图裁片冒充原始SVG。

## 3. 用户说“右上角漏斗”，先定位再判断

读取：original.png、component_inspector.html、候选与图元信息。

执行：先看整图，再做搜索窗口：

~~~powershell
py scripts/paperfigure_components.py locate --primitives "$Run/primitives.json" --candidates "$Run/candidates.json" --region upper-right --output "$Run/look"
~~~

得到：look/编号定位.png、原图定位参考.png和objects.json。图上P000123对应primitive-000123。objects.json保留坐标、原始绘图命令、样式和来源。

检查：upper-right只表示右半、上半的搜索窗口，绝不是组件边界。窗口内可能有别的箭头或标题；一个路径也可能横跨窗口。不要把窗口内所有ID一键合并。

需要更小范围或文字搜索：

~~~powershell
py scripts/paperfigure_components.py locate --primitives "$Run/primitives.json" --candidates "$Run/candidates.json" --bbox "$FigureLocalBBox" --output "$Run/look-detail"
py scripts/paperfigure_components.py locate --primitives "$Run/primitives.json" --candidates "$Run/candidates.json" --text "$LabelText" --output "$Run/look-text"
~~~

`locate --region`仅接受`upper-right`、`upper-left`、`lower-right`、`lower-left`四个值。上半区域、下半区域等任意范围应使用`--bbox`；例如Figure局部范围为0,0,473,272 pt时，上半区用`--bbox "0,0,473,136"`，不是`--region upper`。

这里的bbox是**Figure局部坐标pt**，与extract的页面bbox不同。窗口由Agent看图指定时，记录具体范围和理由，不推广成所有图的固定坐标。

失败：如果右上角没有漏斗，明确说没有找到，不把Output方框或其他图标当漏斗。若对象不在自动候选里，仍可从原图元列表人工确认成员。按[判断卡](decisions.md)列出候选、排除项和不确定原因。

## 4. 确认成员并保留父子层级

读取：编号图、objects.json、Inspector中的原路径/来源，以及用户目标。

执行：对照判断卡，先写decisions.json，格式见decisions.md。只有实际看过成员/边界才能写agent_visual；只有真实用户/人工确认才能写human_explicit。工具confidence不是人工确认，更不是准确率。

~~~powershell
py scripts/paperfigure_components.py review --primitives "$Run/primitives.json" --candidates "$Run/candidates.json" --decisions "$Decisions" --output "$Run/review"
~~~

得到：review/component-review.json、decisions-log.json和新的Inspector。

检查：每个图元只有一个直接父组件。父面板可以只含边框，其内容通过子组件引用；不要在父直接成员里再重复列子成员。父/子均保留稳定component_id。保留既有确认时传--existing-review。修改confirmed直接成员（增加、减少、移交）必须在决策顶层replace_component_ids列出被修改组件，即使用相同component_id或candidate_id也一样；不能先降状态再绕过保护。只改名称且成员未变不要求替换。下级变化会让未经重新确认的父级降为proposed；要让已确认父级在成员变化后继续confirmed，还需对父级显式替换。始终写入新审核目录，旧文件不覆盖。

不确定：status=uncertain或proposed；替代成员集合写到decisions顶层alternatives。不要让相同图元同时归属于两个已接受候选。没有确认完整性的组件不导出为正式素材。

Inspector可以点图上C001等短编号查看完整ID，显示父/子链接、直接成员数和总成员数；Shift点选或勾选图元后合并/拆出。短编号只属于当前页面，记录和导出用完整component_id。**“确认组件及下级”会一起确认后代**；若里面还有未检查的小对象，不要点此按钮。

隐藏组件边界、组件编号与图元轮廓后，留下原始PDF参考图。Inspector的“隐藏图元”只隐藏轮廓叠加，不会编辑或删除PDF底图。它不是矢量编辑器。下载审核JSON并用恢复审核重新打开，检查成员及层级仍相同；不要只依赖浏览器localStorage。

## 5. 按ID导出独立SVG

读取：原primitives.json及本次component-review.json，使用resolved_component_ids或Inspector的完整ID。

~~~powershell
py scripts/paperfigure_components.py export --primitives "$Run/primitives.json" --review "$Run/review/component-review.json" --component-id "$ComponentId" --output "$Run/component-library"
~~~

得到：library.json、components/组件ID/component.svg、manifest.json、geometry.json及必要资源、selection.json与export-check.json。可重复--component-id导出多个所选对象。底层仍调用既有component_exporter，不另写序列化代码。

检查：

- 所选成员和所有后代需confirmed；不要为了通过导出把没检查的孩子全部确认。
- SVG中的成员、原始控点/路径、填充、描边、线宽、透明度、内部顺序与原数据对应。字体保留可用字形/来源，图片保留真实资源与原变换。
- geometry保留页面→Figure及Figure→Component矩阵。Component局部原点是组件bbox左上角，不能丢失原坐标。
- 检查内部url(#ID)引用、外部文件、字体和图片是否齐。当前PDF引擎可重建基本路径、可用字体/位图和部分裁剪；PDF原生渐变、Pattern、复杂透明/混合/遮罩并非都能无损恢复。遇到它们查看limitations，不能声称已经完整保留。
- 路径原样保留不代表字距、文本矩阵、透明组也完全恢复。没有证据不要用“无损”。

失败：指纹变化先检查是否换PDF/换版本；缺资源先补原提取目录，不能生图补画；父级含未确认孩子时先单独导出已确认的小对象，不盲目提升状态。

## 6. 独立复用与绘制顺序

先在全新HTML用img引用component.svg，实际检查加载、边界、字体/图片；需改文字/颜色时可编辑该SVG文件，或在检查引用闭包后内联修改原节点。保留defs内所有引用。字体子集不保证新增字符可用。

复用身份使用Figure ID＋component_id；自动component_id不保证跨PDF全局唯一。不同Figure保留分目录，不扁平混库。重复内联SVG可能有ID/字体别名冲突，优先用img保持文档隔离；确需内联多份时所有defs、url/href和字体引用必须一起命名空间化。当前没有通用命名空间改写器，不只改根id便宣称完成。

**当外部对象的绘制顺序夹在组件成员之间时，整块SVG放回原图可能改变遮挡。** export-check.json列出这种保守警告。仅仅顺序穿插不证明可见错误，但不能声称整块回放一定等价。

原位组装时保留单一图元绘制流，组件归属作为数据而不是强制把成员搬成一个连续DOM块：

~~~powershell
py scripts/paperfigure_components.py replay --primitives "$Run/primitives.json" --review "$Run/review/component-review.json" --output "$Run/ordered-replay"
~~~

得到scene.svg/scene.html与replay.json：所有原图元按原绘制顺序出现，含未分配对象；组件ID只作为成员属性，不重排绘制流。临时渲染容器不是新的语义组件，不进入组件库。

检查：图元ID序列、坐标与路径未变；隐藏标注前后图内容不变。独立SVG的成员相对顺序仍保留，但放回复杂场景要按primitive_id对应位置插入，或按原序分段回放；不要一律append到最上层。已有层级保存在审核及manifest中，不要求SVG DOM成员连续。

外观比较与分组判断分别记录：原PDF裁区与导出件是否看起来完整；成员语义是否确实属于同一对象。渲染器差异可能产生边缘差，不能拿像素高分证明分组正确。

## 7. 可选批量质量审计

先将**本轮完整提取目录**复制到一个新的审计样本目录，再放入最终审核JSON和本轮最终导出库。不要只复制primitives.json，否则会遗漏审计必需的candidates.json及字体、图片等资源。目录应为：

```text
审计父目录/样本名/
  primitives.json
  candidates.json          # 原始候选，不能补写已确认答案
  pdf_operations.json
  original.png
  pdf_fonts/              # 保持原相对路径
  pdf_images/
  component-review.json   # 最终审核副本
  component-library/      # 与上述提取/审核匹配的最终导出库
```

以下PowerShell示例适用于任意Agent（其他系统按同样目录关系复制）：

```powershell
$Extract = "本轮完整提取目录" # 前文直接提取示例为Run；已组织目录时可能为run/extract
$FinalReview = "本轮最终component-review.json路径"
$FinalLibrary = "本轮最终component-library目录"
$SamplesRoot = "新的审计父目录" # 放在Extract目录之外
New-Item -ItemType Directory -Path $SamplesRoot -Force | Out-Null
$Sample = Join-Path $SamplesRoot "figure-sample"
Copy-Item -LiteralPath $Extract -Destination $Sample -Recurse
Copy-Item -LiteralPath $FinalReview -Destination (Join-Path $Sample "component-review.json")
Copy-Item -LiteralPath $FinalLibrary -Destination (Join-Path $Sample "component-library") -Recurse
```

Sample必须是尚不存在的新目录；SamplesRoot父目录应先创建。保留资源相对路径、原始候选和selection.json中的提取/审核哈希。若这些文件不属于同一轮，按同一份提取和最终审核重新导出到新目录，不能改写校验值绕过审计。原PDF也应在提取记录的路径可读。

~~~powershell
py scripts/paperfigure_components.py quality --library-root "$SamplesRoot" --output "$QualityOutput"
~~~

`--visual-ids`接收的是**JSON文件路径**，文件内容是组件ID字符串数组，不是直接传入ID列表或逗号字符串。例如visual-ids.json内容为：

```json
["component-your-real-parent-id", "component-your-real-child-id"]
```

请从实际library.json选择ID。以下示例自动选前两个真实导出ID并写成无BOM的UTF-8 JSON：

```powershell
$VisualIds = Join-Path $SamplesRoot "visual-ids.json"
$Library = Get-Content -LiteralPath (Join-Path $Sample "component-library/library.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$Ids = @($Library.components | Select-Object -First 2 -ExpandProperty component_id)
[IO.File]::WriteAllText($VisualIds, (ConvertTo-Json -InputObject $Ids), [Text.UTF8Encoding]::new($false))
$QualityOutput = "新的质量审计输出目录"
py scripts/paperfigure_components.py quality --library-root "$SamplesRoot" --visual-ids "$VisualIds" --output "$QualityOutput"
```

这些ID仅决定哪些组件额外保存原PDF/SVG对照图；审计仍处理样本中已导出的组件。

得到逐件quality-data.json及加载、颜色/文字修改、缩放等测试记录。此工具检查导出件，不提供独立语义分组真值。对父子边界仍要看图。标准流程运行记录见validation.md。

审计以最终component-review.json和component-library/selection.json为准，允许新增ID、父子细分及只导出部分已确认组件。保留selection中的原审核/提取哈希与原父级；不要修改最初candidates.json补答案。没有selection的旧库按“全部confirmed均应导出”检查。未知成员、单直接父级冲突、被选父级含未确认后代、缺SVG/geometry/manifest/字体图片、成员清单与最终审核不一致仍会失败。未选择的confirmed不应误报为缺件。

Windows若遇WinError206，使用更短的新输出根目录，保留失败记录和原ID后重试；不要截短组件ID。

## 交付最小清单

给用户：源PDF哈希/页码/范围、组件ID、原图元成员及排除项、审核者类型/证据、独立SVG和资源、父子关系、坐标矩阵、已知限制、未确认对象。找不到或源只有位图时直说。跨Agent测试状态按实际填写，不把本Agent成功写成跨Agent成功。

