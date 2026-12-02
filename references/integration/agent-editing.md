# Agent 驱动的选择与编辑

默认使用原版术库的论文图展示页面，不显示手动绘图工具栏、图元树或 JSON 管理。用户在图中点击选中组件，再在当前 Codex/Agent 会话中提出修改要求。不要要求用户复制底层 ID、编写 JSON 或另开聊天系统。

## 页面选择

单击选择组件，显示蓝色边框与名称；悬停先显示青色预览及候选提示。细线、箭头、小目标在实际绘制区域外提供 6 CSS 屏幕像素容差，容差不会随术库画布缩小。曲线按 SVG 原几何及实际屏幕矩阵检测，仍由浏览器检查裁剪、虚线、文字和资源命中；不会将整个 SVG 矩形外框变成热区。图形笔画与外观不变，反馈位于独立交互层，不进入导出数据。

默认单击直接选择命中的叶组件，不再向上提升为大组合，也不循环切换候选。Shift/Ctrl 切换多选；Alt 点击可忽略当前组合范围直接选择叶图元。双击进入组合并选中内部目标，Esc 或小型返回按钮逐层退出。悬停与选中边框维持屏幕像素尺寸，不增加固定图元列表或管理面板。

重叠难选时，右键或小操作栏“选择其他”在鼠标附近打开临时点选列表，只列该位置命中的组件及其祖先组合；显示名称、类型和父组。悬停或键盘聚焦某项可预览边框，单击该项直接选中并关闭列表，不要求依次试选。打开或浏览列表不修改权威选择或 revision；Esc 关闭列表并保留当前选择。列表关闭后不保留复杂面板。右键的 pointerdown 与 contextmenu 去重，一次右键只打开一次；Shift+右键保留浏览器菜单。操作栏仍保留复制、粘贴、层级返回，优先挂载到播放器标题行的 `data-paperfigure-actions-host`，置于图形展示区外且不随外层舞台缩小。独立预览或全屏无法使用宿主操作位时，在组件下方保留单独操作行，不浮盖图形。

“选择其他”复用最近点击计算的候选，点选列表中的对象不再次执行 SVG 几何命中。命中索引复用同一点查询，先按 document 的命中宿主集合筛掉无关 ShadowRoot，仍保留浏览器对裁剪、虚线和实际绘制区域的检查。缩放、滚动或源几何改变会使旧列表及缓存失效。

`selection.ts` 仅对可信已验证场景的 select/enter_group/exit_group 和原子选择更新轻量视图状态，保持 nodes/assets/catalogue 引用，不复制 SVG、不增加编辑历史；与冻结 Groups 的选择语义做对照测试。变换、分组、粘贴和资产编辑仍调用原核心。React 复用几何层，选择反馈独立更新。Agent 使用单独的内容 revision 判断是否发送完整场景，纯选择只发选中上下文；原有 revision 仍对每次选择递增，保留防止过期操作的检查。

非持久化诊断 `data-pf-timing` 记录命中、提交和下一帧时间；浏览器在后台时下一帧回调可能延迟或尚未完成，不能把工具往返时间当作页面处理耗时。诊断字段和 React 渲染计数不进入导出图形。

单选组件或组合后可按 Ctrl+C / Ctrl+V，也可点击小操作栏的复制、粘贴。复制必须先规范化为带 `type`、`version` 的既有 v1/v2 协议，再调用原核心的 `writeEvent`；禁止将 `selectedPayload` 的原始参数对象直接写成不完整的协议文本。纯文本剪贴板应能独立解析，不能依赖 HTML 备用路径恢复组件。名称、来源、尺寸、SVG 资源和组合成员按原协议保留。

按钮复制还在同一页面内保留一份规范化 payload；宿主拦截快捷键或系统剪贴板不可用时，仍可点击粘贴生成副本。该缓存只用于当前页面，不写 scene、原始资产或编辑历史，不承诺刷新后或跨浏览器共享。原生 Ctrl+V 优先读取其实际剪贴板事件，不能用页面缓存覆盖用户从其他程序复制的新内容。按钮粘贴优先复用页面内最近复制的图形。页面显示复制/粘贴结果，粘贴后新实例被选中，可 Ctrl+Z 撤销。

默认不因鼠标拖动改变布局。聚焦使用 preventScroll，避免放大后画布自动滚动使点击坐标跳动；滚动、布局、外层缩放与几何变更会更新命中缓存和反馈位置。

所有操作针对真正的 scene 节点，保留来源 ID、层级、仿射矩阵和绘制顺序。用户说“这个模块”时，先读取选择及其父子关系，再决定作用于所选叶组件还是其语义组合，不根据当前论文名称写规则。

## 当前 Agent 的入口

现有本地预览已内置轻量桥接，不需要另起服务、连接新模型或增加聊天框。从 Skill 根目录调用：

```sh
python scripts/paperfigure_agent.py sessions
python scripts/paperfigure_agent.py selection
python scripts/paperfigure_agent.py run inspect --output _scratchpad/selected-inspection.json
```

默认取最近实际点击的图形页面。多个页面同时打开时，根据浏览器当前图形的 `data-agent-session` 与 `sessions` 返回值，使用 `--session <instance>` 明确目标；不能把其他图组的选择当作当前目标。浏览器支持 WebMCP 时会注册等价入口；不支持时直接使用这个已验证的 CLI，不能把可选 WebMCP 描述为必需条件。

`selection` 返回 revision、所选节点、边界、世界矩阵、来源、祖先、直接子节点及计数。实际鼠标选择还提供 `hit_context`：屏幕点、6px 容差、实际叶 ID、原 SVG 元素 ID、候选及距离、点击/重叠切换/进入组合模式。所选 ID 仍是权威状态；外部工具修改选择后，旧命中上下文不再作为当前选择返回。悬停本身不改 scene、不增加编辑历史或 revision。

读取选择后，Agent 根据用户的自然语言生成参数文件，并执行 `run <action> --params <文件>`。JSON 是 Agent 的内部工具输入，不展示为默认用户操作流程。修改带 revision 检查，在浏览器事务队列真正执行时再次检查；收到 `STALE_SELECTION` 后重新读取，不盲目重试旧对象。

例如用户要求“把选中的模块右移 8pt”，Agent 创建临时参数：

```json
{"operation":"selection_transform","parameters":{"translate":[8,0]}}
```

随后运行：

```sh
python scripts/paperfigure_agent.py run operate --params _scratchpad/move.json --output _scratchpad/move-result.json
```

结果在当前页面完成资源渲染、提交工作副本后返回，包含新的 revision 和选择信息。`--revision <读到的值>` 可明确绑定更早的选择。`--output` 已存在时拒绝覆盖，另选新路径保留记录。

## 能力与参数

| action | 参数与用途 |
|---|---|
| `selection` | 当前选择与来源；CLI 也有单独的 selection 命令 |
| `inspect` | 可选 `ids`、`include_svg`；查看 SVG 原元素 ID、文字与颜色属性 |
| `extract` / `copy` | 可选 `ids`；返回 v2 payload，包含原 SVG、资源、完整层级与世界布局，不改原场景 |
| `split` | 可选 `id`，默认所选组合；调用原 `ungroup`，保留叶组件和世界坐标 |
| `combine` | 可选 `ids`、`name`；调用原 `group`；保留原核心对同级节点的限制 |
| `operate` | `operation`、`parameters`；现有 Groups 的选择、移动、缩放、分组、恢复、删除、素材保存/载入等接口 |
| `patch_svg` | `id` 默认所选叶图元；`selector` 与 `attributes`/`text`，或完整 `svg`；校验后生成新资产变体 |
| `paste` | `payload`、可选 `offset`；接收现有 v1/v2 组件，保留来源并生成新实例 |
| `undo` / `redo` | 撤销/重做当前页面的编辑 |
| `fit` | 仅调整显示相机 |
| `export_scene` | 返回完整 scene；CLI 可写入 Agent 指定的文件 |
| `import_scene` | `scene`；校验后恢复完整场景 |
| `management` | `visible`；仅供明确的诊断任务临时打开原管理面板，结束后设为 false |

`operate` 保留 `group_save`、`group_load`、`catalogue_import` 等原工具能力。跨场景复用时，将提取结果中的 `payload` 交给目标会话的 `paste`；素材定义也可通过原目录协议保存/载入。不要重绘已存在的组件。

PDF 的新提取、定位、审核、成员拆分及 SVG 导出继续使用 `paperfigure_components.py` 与现有执行契约。页面 `split` 拆的是已存在的组；它不会凭空把位图拆成原生路径，也不猜测语义成员。需要更细的 PDF 原始图元时，利用 selection 的来源 ID 回到已有提取/审核工具，再将确认结果导入或粘贴到当前场景。

## 原始数据与恢复

SVG 属性修改只创建内容哈希不同的资产变体，原 SVG 留在 assets 中；节点保存 `source_asset_ref` 和变体记录。校验资源闭包后才提交，失败不修改当前状态。字体子集不含新增字符时拒绝直接换字，使用原字体工具补齐或提供资源完整的 SVG；路径字形不伪装成可编辑 text。

本地预览将工作副本及编辑历史保存在目标工程 `_scratchpad/agent-preview/`，刷新后按源 scene 的身份和摘要恢复。原 `assets/paperfigure.scene.json`、PDF 和历史独立 HTML 不覆盖。预览中的“工作副本保存”不等于导出最终交付文件；需要交付时由 Agent 调用 export_scene、现有 HTML/PDF/源码工具。收到超时说明“页面未确认”时先读当前状态核实，不能认定操作没有发生后直接重复。

管理能力保留在 React 组件和工具 API 中，默认不渲染；不要再把手动工具栏作为用户编辑入口。桥接只运行在已有本地预览中，不维护第二套分组算法。
