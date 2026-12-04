# PDF 绘制实例与正式场景转换

矢量 PDF 的正式链路为：`doctor → extract → Agent 明确成员及父子关系 → review → export-all → assemble-scene → paperfigure_shuku.py`。素材 catalogue 是并行的资源索引，不替换原绘制实例。当前维护版为 5.3.0；D16 原始源码、锁和分发 ZIP 保留为历史基线，旧记录不得冒充当前生产记录。

## 工具调用约束

- 提取必须调用 `scripts/paperfigure_components.py extract`，不能直接把可选评估器的基础元素清单当作最终组件记录。组件工具会将原始 renderer 轨迹、每次 text-show / Form / Image 调用与字符绑定，保留独立绘制身份、原始 seqno、glyph ordinal 和资源作用域。rawdict 省略的重叠文字从原始轨迹恢复；不能按内容、位置、字体名或资源 hash 合并绘制发生。
- 字体必须通过现有字体关联、补全和导出工具处理。NBSP 与空格仅在原字体和操作证据证明同一字形时关联；真正无墨迹字符保留原始记录和证据。Type3 的已支持填充矢量 CharProcs 原样转为路径，未支持的操作明确拒绝。不得删除 unresolved span、补一份“相同文字”、使用系统字体掩盖缺字、按固定度量重建字形，或将整图栅格化。
- 审核只选择实际源图元，每个图元一个直接拥有者，父子关系显式保留。更改旧确认成员仍遵守原 review 替换保护；提取版本变化后在新目录核验或重新审核，不覆盖旧指纹。
- `assemble-scene` 是 PDF 到 scene 的唯一正式入口。它重建并比对实际导出的 assembly-plan，逐一验证原始 SVG／geometry 的 Placement，消费 paint_layers、完整矩阵和 component_tree，并检查源绘制身份及覆盖。禁止自行读取 bbox、按最小 order 排序、生成 rank、把所有矩阵设为单位矩阵、压平父子关系，或给不完整数据贴相同协议名。
- 默认 `--scope figure` 必须覆盖所有源图元。`--scope selection` 仅用于明确选择的组件子集，产物会记录 selection 范围，不能声称整图完整。未导出成员不是已通过成员。
- 修改导出 SVG、geometry 或字体后，原 Placement 立即失效。必须从来源记录重新导出到新目录并重跑正式组装；不能只更新 SVG 内容 hash 而沿用旧的 verified 标记。
- PDF scene 安装和 React 导入均检查创建凭据。原始资产、源实例 Placement 和创建时层级保留；用户后续编辑明确标记为 edited，不能把编辑结果当作未经修改的原 PDF。直接手写的旧 PDF scene 没有凭据时应拒绝，保留旧文件并重新走正式链路。

## 实际命令

路径由当前任务提供，输出使用尚不存在的新目录：

```sh
python scripts/paperfigure_components.py doctor
python scripts/paperfigure_components.py extract --pdf <原始论文.pdf> --page <页码> --bbox <页面坐标pt> --output <提取目录>
python scripts/paperfigure_components.py review --primitives <提取目录>/primitives.json --candidates <提取目录>/candidates.json --decisions <明确成员决策.json> --output <审核目录>
python scripts/paperfigure_components.py export-all --primitives <提取目录>/primitives.json --review <审核目录>/component-review.json --output <导出目录>
python scripts/paperfigure_components.py assemble-scene --primitives <提取目录>/primitives.json --library <导出目录>/library.json --output <场景目录>
python scripts/paperfigure_shuku.py --module modules/<既有UUID> --scene <场景目录>/scene.json --update
```

JSON 作业同样支持 `action=assemble-scene`，参数为 primitives、library、output、scope；路径相对作业文件。已有安装先自动保存历史副本。`placement-example` 保留为协议参考和诊断工具，不能用它替代最终 React 场景验收。

## 验收与开发边界

检查退出码和结构化结果，确认整图覆盖、字形覆盖、矩阵、层级和原事件顺序，再在真实术库页面等待字体、图像就绪，检查原 PDF 局部文字、遮挡及边缘溢出，并验证选择和 Agent 编辑。字节一致、资产数量、唯一 paint_rank、构建通过和与旧 scene 相同均不能单独证明 PDF 视觉正确。

### 术库页面验收

默认的矢量 PDF 复刻按以下步骤验证。用户明确限定任务范围时，记录已执行和未涉及的步骤。

1. **正式场景与页面接入。** 检查正式转换工具的退出码、结构化结果、组装凭据、整图及字形覆盖、Placement、层级和绘制顺序。确认目标 PPT 页面及交付涉及的 Guide 页面实际挂载 `PaperFigure`，加载对应 scene 并启用选择与编辑。适配器安装后继续检查实际页面入口。
2. **原图与浏览器显示。** 等待字体和图片加载完成，对照原 PDF 检查整体及局部，重点核对公式及上下标内容、虚实线、遮挡和边缘裁剪。差异回溯到原始绘制记录，记录其来源与结论。全图平均像素差只能作为辅助证据，公式内容和线型须逐项核对。
3. **真实鼠标选择。** 在实际浏览器中点击组件，确认清晰的选中反馈。在适合画布及另一常用缩放比例下，检查普通组件和图中存在的细线、小组件或组合内部成员，记录实际点击对象及反馈。
4. **Agent 获取同一选择。** 使用现有 `paperfigure_agent.py sessions` 确认目标页面，再通过 `--session <instance> selection` 和 `run inspect` 读取选择。核对节点 ID、来源及实际点击的 `hit_context`，确保目标与鼠标选择一致。多页场景显式指定会话，调用方法见[当前 Agent 的入口](agent-editing.md#当前-agent-的入口)。
5. **编辑同步与恢复。** 在预览工作副本中通过现有 Agent 工具执行一次可撤销的移动或复制，检查工具返回、revision、场景结果与实际页面显示一致，再调用 `undo` 并核对恢复。仅为验收进行的编辑在结束时恢复，保存验证过程需要的结果及截图。已有会话承担编辑交互。

交付记录包含当前页面链接、实际页面截图、正式场景核验结果，以及鼠标选择、Agent 读取、编辑同步和恢复的结果。明确标注每项已通过、失败或未验证及其原因。浏览器、桥接或转换受阻时保留当前产物和具体错误，报告尚未完成的步骤。

### 开发边界

开发回归覆盖同位置重复文字、期间背景覆盖、rawdict 省略重叠字形、重复 Form、相同图像流的不同遮罩、非零坐标原点、Type3 原路径、旧 Placement 拒绝、不完整整图拒绝及 React 溢出策略。真实论文只提供测试输入、范围及明确的审核数据，不在共享实现中写论文名称、图元 ID、固定字号或专用坐标。

原 `scripts/visual_evaluation/` 保持历史源码及可选命令边界；本次组件修复不开发新的独立评估器、不引入自动修改图形的反馈循环，也不让用户编辑、复用先依赖完整视觉评分。像素对照仅用于开发回归和本次结果验收；已声明的 Pattern、Knockout、采样及未支持合成边界仍然适用。
