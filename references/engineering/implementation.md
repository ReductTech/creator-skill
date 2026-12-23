# 工程实现

需要核对播放器行为时查 `creator guide player`。跨页导航、全屏和讲稿由宿主负责，页内步骤只改变本页状态。

使用 `LessonFooter`、`PageRating` 或 `CourseEndingPage` 时，传入当前页面的稳定 UUID 作为 `pageKey`，确保评分按页面保存。

实现前只读目标页面与所选风格中需要的组件。视觉组件用 `@shuku/course-style/react`；资源、状态、通信与页面编排用 `@shuku/course-runtime/react/...`，不从 Shared 导入内核。复用现有按钮、输入、滑杆、提示、题目、公式、渐进展示、课程流程和图表容器；不复制一套近似 Shared 组件。课程特有的知识图形与交互留在模块内，不修改 Shared 公共行为。

收集投票、问卷、练习或实验数据时，先读[埋点接入与可复制示例](../design/surveys.md)。交互用固定 UUID，调用 `savePresentationData` 暂存，最终由参与者触发 `submitPresentationData`。维护旧问卷时才使用[旧问卷接口](../design/legacy-surveys.md)。

## 页面与视觉组件

- 所有课件的页面画布都不添加页码、总页数或页序角标，设计示意图也遵守；不照搬参考原稿中的页码。
- 第一页不使用 `ContentBlock`，单独实现封面。其余页面默认使用 Shared `ContentBlock` 的 `title`、`subtitle` 和标准标题区，不用模块 CSS 覆盖标题区；只有用户明确要求其他版式时，才在指定范围内更换。视觉样例默认只指导标题区以下内容，不复制其中的页码、分隔线和特殊标题样式。
- Typography 的使用遵循根入口约束；不在模块 CSS 中覆盖其 `font-size`、`font-weight`、`line-height`。
- 数学表达、尺寸关系、参数量与卷积等公式使用 `MathFormulaBlock`；不以普通文本拼接上下标、矩阵或近似公式，也不把普通说明塞入公式框。
- 颜色、字体、圆角、边框、阴影与状态优先使用现有语义化 CSS Token；模块 CSS 负责布局和课程专属视觉，不另建基础视觉体系。

## 实现与复用

按[演示流程](../../formats/presentation/workflow.md)完成当前模式要求的设计和确认，在 1600×900 逻辑画布中实现。文字、公式和图表按组件规范分层，图片仅用于插画、照片或纹理。禁止用整页图、裁片、遮罩、透明文字或隐藏正文替代实际可见的组件。

结合设计图、样板或页面目标核对位置、尺寸、换行、配色和状态。用户指定复刻时同时核对原稿。局部调整只修改指定范围。

新工程的 `components/InteractiveFigure.tsx` 展示如何将主图、操作区和动态结果组合。页面管理状态，用 children 传图，controls 放操作控件，result 放随操作变化的读数。组件放在课程内、pages 外，打包时跟随课程。旧工程按需要复用相同模式，无需迁移。

## 播放器沙箱内的输入与提交

正式播放器的课件 iframe 不开放 `allow-forms`。需要提交输入、调用模型或 GPU 的交互，不得依赖 `<form onSubmit>`、`type="submit"`、`requestSubmit()` 或原生表单导航；浏览器可能在触发 `submit` 事件前就拦截，`preventDefault()` 也不能解决，表现为点击后没有请求、结果或页面错误提示。

- 用普通容器组织输入区域，按钮显式设置 `type="button"`，由 `onClick` 调用统一的处理函数；计算请求仍使用 `requestCourse`。
- 需要回车触发时，在单行输入框的 `onKeyDown` 中调用同一函数并阻止默认行为；中文等输入法组词期间（`nativeEvent.isComposing` 或兼容性判断 `keyCode === 229`）不触发。多行输入保留正常换行语义。
- 处理函数统一校验空输入、就绪和加载状态，防止重复调用，并显示等待、成功与失败反馈。不通过放宽播放器沙箱权限修复课程交互。
- 在与正式播放器一致的沙箱环境检查点击与回车；本地顶层预览可用不能证明线上可用。若控制台出现 `Blocked form submission` / `allow-forms`，先检查提交方式，不直接归因于 GPU 或网络。

## 固定画布

画布尺寸与缩放方式遵循根入口约束。禁止视口断点重排列数、控件换行或另做窄屏版式。

Grid/Flex 布局子项使用 `min-width: 0` 和 `max-width: 100%`；列轨道优先 `minmax(0, <fraction>fr)` 或百分比。列宽、间隔与内边距之和必须容纳在内容区域内，不堆固定像素最小宽度。

图片、SVG、Canvas、公式、媒体和交互组件使用 `max-width: 100%`，限制在父容器内。溢出应调整布局，不依赖裁切或 `overflow-x: auto`。样式可用模块 CSS 或已有 Tailwind 配置。

完成布局修改后，检查画布外越界与容器内部溢出，并实际查看截图。有意内部视口需明确标记用途且自身不越出画布，不用裁切掩盖本应完整展示的内容。当前 术库 容器为 `.ppt-slide-surface`；检查方法见[基础检查与验收](../eval/checks.md)。

## 活跃模块与依赖边界

- 工程使用 `modules/<UUID>/` 或根目录 `<UUID>/`，不混用。构建与运行时由 Shuku 提供，课程不维护旧 `src/`、`web_ppt/` 应用。
- `modules-legacy/` 是可随时移除的归档，不从中导入、请求、链接或加载运行时代码和资源。
- 模块 UUID、专属静态资源目录与引用方式统一见[模块身份与资源](module-assets.md)；真正共用的运行时代码和资源放在 `modules/shared/`。
- 只有实现已存在于 `modules/` 的模块才可注册到活跃应用，入口文件必须实际存在。

## 模块组织

- 模块根目录放入口、大纲及课程共用的数据、状态和组件。`pages/` 下每页对应一个有语义名称的目录，例如 `pages/OpeningPage/OpeningPage.tsx` 与 `pages/OpeningPage/OpeningPage.css`，不将逐页 TSX、CSS 平铺在 `pages/` 下。
- 开始设计或实现当前页时，才创建该页的语义目录；有临时产物时再创建页内 `_scratchpad/`。不按大纲批量建立未开始页面的空目录、`.gitkeep` 或占位实现。模块级 `_scratchpad/` 仅保存课程整体原稿、大纲备份和汇总记录。
- 每个场景独占一个语义页目录和入口，页面专属组件与样式留在该目录。多页共用的组件与样式放在模块内的页目录之外。模块内组件样式与组件同名。类名使用模块前缀，避免跨模块选择器和样式污染。
- Shared 只读，不允许修改，也不向其中抽取或新增组件。课程专属布局、样式和交互留在课程目录；允许原样复制完整 Shared 到缺失的目标位置，不覆盖已有包。
- 不为 CSS 调整重命名稳定的课程、状态或数据 ID。删除不再使用的类名时同步清理引用。

## PPT 适配

从 `@shuku/course-style/react/presentation` 复用 `SceneDeck`，模块仅提供 deck、稳定的 `moduleId` / `progressKey`、页面与讲稿，不复制播放器。`assetId` 使用本模块的 UUID；素材本体位于 `modules/<模块目录名>/assets/`，使用 `moduleAssetUrl` 读取相对于 assets 的真实路径；平台注入本课程身份和资源交付地址。课程目录必须为 UUID；页面目录仍使用语义名称。Guide 入口导出与 TSX 文件名同名的组件，PPT 入口导出 `deck`；跳页参数使用 `page=<UUID>`，不使用 `slide`。

简答题复用 Shared `Question` 的 Guide 提交与 PPT 揭示行为，不在页面读取 URL、DOM 类名或手写 `isPpt` 分支。具体接入示例位于主入口直接列出的“大模型调用”说明。
