---
name: creator-paper
description: 使用可编辑的 HTML、React 和 SVG 创建、复刻及修改论文配图；矢量 PDF 使用原生图元提取、组件审核与组装，PNG/JPEG 保留视觉重建，支持网页 PPT、Guide、源码及高清 PDF 交付。
---

# 论文图网页绘制

本仓库用于论文配图及多页网页 PPT。优先保留可编辑的文字、几何形状、箭头、照片与布局；已有图只修改用户指定的内容。所有命令默认在 `creator-paper/` 根目录执行，文档和示例使用相对路径。

## 输入分流与统一 HTML 交付

先区分源文件，再选择已有流程：

| 输入 | 工作流 | 可编辑交付 |
|---|---|---|
| 矢量 PDF | 原生图元提取 → 编号定位 → Agent 明确成员及父子层级 → 审核 → SVG 导出 → assemble-scene 严格组装 → Groups 编辑；catalogue 仅共享资源 | 原始 SVG、审核与组件库，以及可保存、重新打开的 HTML 源码 |
| PNG / JPEG 或仅含位图的 PDF | 保留下面原始视觉识别、布局分析及 React / TSX / HTML / CSS / 内联 SVG 重建流程；真实照片可保留为图片 | 可编辑的页面源码及 HTML；不得称为原生矢量提取 |

PDF 路线先运行 `python scripts/paperfigure_components.py doctor`，再读[正式转换约束](references/integration/verified-pdf-pipeline.md)、[PDF 工作流](references/component-extraction/workflow.md)。本集成使用仓库内 `scripts/component_extraction/` 这一份维护源码（5.3.0）；D16 源码锁及原始 ZIP 作为历史基线保留，不编辑引擎缓存。已有 JSON 作业及 `--engine-root` 接口继续保留。自动候选不等于确认，不确定成员保留候选状态。

PDF 到术库的 scene 必须由 `assemble-scene` 消费已验证的 Placement、paint_layers、源绘制身份、覆盖和层级生成。不能按文字／位置去重实际绘制实例、排除字体失败图元后补一份文字、自行编造 paint_rank 或单位矩阵、统一文字置顶，或沿用修改 SVG 后已失效的 Placement。无法可靠转换时报告具体阶段及未转换实例，保留历史和原始矢量，不静默删减。安装及 React 导入会检查正式组装凭据。

按当前操作读取：[组件及父子关系](references/component-extraction/catalogue-v5.md)、[Placement](references/component-extraction/placement.md)、[Groups](references/component-extraction/GROUPS.md)、[跨页复制粘贴](references/component-extraction/clipboard.md)。Groups 使用同一 JavaScript 核心；Python 只是桥接。保留原始 SVG 字节、内容哈希、资源、绘制顺序及 Placement，不能用完整父组件再重复绘制子组件。

D01–D16 已冻结修复及支持边界见[集成说明](references/integration/local-integration.md)。保留所有明确拒绝和不支持状态；不能将 Pattern、Knockout、任意倍率采样等未支持组合宣称为无损恢复。

两条路线最终均保留 HTML 源码、React / TSX、CSS、素材、Guide、PPT 及 `course.pack` 源码 ZIP 能力。PDF 组件在术库预览时，使用[原生 React 融合](references/integration/shuku-react.md)：直接读取 scene 和原 SVG，复用 Groups 核心，不将完整 HTML 编辑网页嵌入 iframe，也不针对论文重绘或写专用缩放补丁。独立编辑画布 HTML 的保存与重开见[HTML 交付](references/integration/html-delivery.md)。原有评估命令保持可选；本集成不引入独立评估器、不新增强制评估依赖、不开发自动修正闭环、不使用未晋升检查点。

## 矢量 PDF 复刻的默认完成条件

用户仅要求“根据本 Skill 复刻某篇 PDF 的 Figure N”时，默认交付原版术库中的可选择、可由当前 Agent 会话编辑的页面。用户明确限定为调查、提取、静态导出或禁止启动预览时，按指定范围执行并说明相应的验收范围。

完成前按[正式流程的页面验收](references/integration/verified-pdf-pipeline.md#术库页面验收)核验场景接入、真实鼠标选择及反馈、Agent 读取同一选择，以及一次可撤销编辑在页面同步。选择和编辑沿用已有 Agent 会话与工具，默认保持简洁展示。交付当前页面的访问地址、实际截图和逐项验收结果。“可编辑”以实际交互验证为准，源码可修改、构建检查和截图相似分别记录为对应检查的证据。

字体、图样、覆盖或其他转换步骤受阻时，保存原始数据和失败记录，明确报告失败阶段、涉及实例、工具错误和未完成项。继续执行正式工具支持的独立步骤。切换为视觉重建须先取得用户对该交付方式的明确同意。

## 本地网页预览

默认保持原版术库的简洁展示。用户直接点击组件并在当前 Agent 会话提出要求；Agent 按[选择与编辑](references/integration/agent-editing.md)读取当前选择，调用现有提取工具和实时场景操作，并检查页面更新。图元树、JSON 与底层管理只作为 Agent 工具保留，默认不向用户展开。不另建聊天系统。

### 环境准备

- 安装 [Node.js 24 或更高版本](https://nodejs.org/en/download)，并确认 `node` 和 `npm` 可用。
- Python 辅助工具按需使用 Python 3.10+；只做网页修改与预览时，不为无关检查增加依赖。
- 页面预览目录为 `player-preview/`，图组源码在 `modules/`。
- 项目使用现有预览配置。机器相关设置保存在 `player-preview/.env.local` 等本地配置文件中，不在公共文档中记录个人环境路径。

### 安装与启动

先检查 `http://127.0.0.1:5176/` 是否已能打开。已有服务可用时直接返回页面链接，不重复启动或停止其他项目的服务。

首次使用且用户已授权安装依赖时，在仓库根目录执行：

```sh
npm --prefix player-preview ci
```

依赖就绪后启动：

```sh
npm --prefix player-preview run dev -- --host 127.0.0.1 --port 5176 --strictPort
```

Windows、macOS 和 Linux 使用同一组相对路径命令。终端保持运行，按 `Ctrl+C` 停止该前台服务。PowerShell 若限制 `npm.ps1`，使用 `npm.cmd` 代替 `npm`。

需要后台预览时记录进程和日志；Windows 后台进程使用隐藏窗口。不要把其他电脑的预装 Node 路径、盘符、用户目录或跨项目目录联接当作通用启动方式。

### 页面链接

播放器继续使用现有 `course` 参数表示图组 ID，`page` 表示单页 UUID，无须为改名重构播放器。

```text
http://127.0.0.1:5176/?course=<图组UUID>&view=ppt&page=<页面UUID>
http://127.0.0.1:5176/?course=<图组UUID>&view=guide
```

当前 ICTone 三页图组：`c4b8b8d8-17cc-4c49-b518-66b9524d5f76`。

- [图1：案例拼图](http://127.0.0.1:5176/?course=c4b8b8d8-17cc-4c49-b518-66b9524d5f76&view=ppt&page=e47ad853-d766-47d4-81ed-f2010270a665)
- [图2：数据集构建](http://127.0.0.1:5176/?course=c4b8b8d8-17cc-4c49-b518-66b9524d5f76&view=ppt&page=d4d982cc-62a2-4b36-b80d-9e6a7d85482b)
- [图3：两阶段训练](http://127.0.0.1:5176/?course=c4b8b8d8-17cc-4c49-b518-66b9524d5f76&view=ppt&page=ecd21b35-097b-4d71-95d3-ad61e1d04750)

## 论文图创建与修改流程

### 1. 理解内容与定位原图

- 根据论文 Method、技术上下文和用户要求，确认要表达的贡献、数据流、输入输出及子图关系。
- 从 PDF 复刻时先定位指定 Figure，提取嵌入的原始图片和文字，并实际查看原图；不要把整页正文、页眉和页码一并贴入。
- 图片视觉重建路线优先提取独立照片素材；文字、模块框、箭头、图例和栅格由 HTML/SVG 重建。矢量 PDF 路线优先保留原生图元，按上面的提取与审核流程处理。避免使用整图截图冒充可编辑复刻。
- 记录素材来源与裁剪坐标，不重新生成、锐化或改写实验结果。需要生成式处理时必须获得用户明确要求，并保留原素材与处理说明。

### 2. 确定排版并直接实现

- 用户提供明确参考图或已确认版式时，按参考实现；不强制先生成 ImageGen 设计稿或逐页重复确认。
- 新图尚无明确布局时，先简短说明布局、阅读顺序和配色，再实现可审阅的版本。用户要求连续制作多页时连续完成。
- 把主要视觉空间留给文章贡献。基础骨干、编码器等模块可用统一中性色；颜色、形状和标识用于区分确有必要的语义。
- 文字默认 Times New Roman；忠实复刻时沿用参考字体。英文标识沿用用户确认的大小写和方法名。
- 引线从准确的 bbox 边缘连接到对应局部图；优先简洁直线，复杂数据流再用对齐的直角线。避免穿过文字、无意义绕线和大段空白。
- 全图、局部放大图与坐标示意的含义要明确；只在网页中设置裁剪和缩放时，保留未改动的原始素材。

### 3. 图组与源码组织

```text
modules/<图组UUID>/
  outlines.json
  <名称>Ppt.tsx
  <名称>Guide.tsx
  pages/<语义页目录>/<组件>.tsx
  assets/photos/
  assets/source-manifest.json
  figures.css
```

- 新图组和新增页面用规范生成器创建 UUID v4。已有图组、页面的 UUID 保持稳定，改标题、内容或页序不重新分配身份。
- 图组目录名、`outlines.json.id`、`moduleIdentity.id` 一致。页面列表保存稳定的 `id`、`title` 和 `snippet`；无备注时 `snippet` 留空，不编造讲述内容。
- `SceneDeck` 负责翻页，Guide 负责多页导览。保留现有框架入口和必要元数据，按论文图版式呈现，不额外添加演示封面或无关交互。
- 播放画布为 1600×900，论文图在内部保持自己的 SVG `viewBox` 和长宽比；不要为了填满屏幕拉伸图像。不添加可见页码。
- 单页组件、样式和必要数据按语义组织，坐标、标签和素材引用应便于 agent 定点修改。
- 正式素材放本图组 `assets/`。使用 `moduleAssetUrl('完整真实相对路径')`；动态选择引用时维护明确的完整路径列表。
- Shared 和已有示例只读。论文图样式放自己的模块，不通过修改 Shared 修复单图布局，也不覆盖原有图组。

### 4. 预览、自检与迭代

- 在真实浏览器打开当前图，检查素材加载、文字和连线遮挡、bbox 位置、字号、颜色、对齐、整体空白与边界。
- 查看截图核对视觉效果，不能只依据构建成功。新增或调整页序时检查前后翻页及 Guide 顺序。
- 改动局部文字、字号、间距时只检查受影响页面，不默认重跑完整打包流程。
- 有现成依赖时运行适当的源码、类型和本地打包检查；不为检查方便而自动安装额外依赖。无法执行的检查如实标为未验证。
- 用户提出修正后在同一图组持续修改，最终返回准确的页面链接和文件路径。

## PDF 与源码导出

- 按用户指定的页面导出，不把整个 PPT 或播放器控件混入单图 PDF。
- 从当前网页直接导出；文字、边框、箭头保留矢量，照片嵌入原像素，等待字体与图片加载完成，不以整页截图替代高清导出。
- PDF 页面按图的实际比例设置，裁掉播放器留白，不额外添加页眉、页码或水印。
- 用户指定约 3 MB 等目标时，在网页导出阶段调整照片编码质量，检查细节和最终大小；用户要求重新导出时不要改为压缩旧 PDF。
- 导出后检查页数、文字、图片完整性、边缘裁切与最终文件大小。覆盖指定文件属于已授权操作。
- 只有用户需要源码 ZIP 时才调用 `tools.py course.pack <图组目录>`。这是底层既有工具名，不是每次改图、预览或导出 PDF 的必经步骤。

## 依赖与整理

- 先复用本机现有 Node、Python、浏览器和解析工具。安装意愿由 `dependencies.policy` 持久化；已拒绝安装时继续可执行工作，不反复询问或擅自安装。
- 安装偏好与具体机器配置分开处理。迁移项目时检查环境与配置，示例命令使用仓库相对路径，不写入个人机器路径。
- 正式图片、导出 PDF、需要保留的来源记录放稳定目录。临时文件放 `_scratchpad/`，收尾时清理相应范围。
- `.checks`、`.report.json/.md` 是检查产物，最终不依赖时可在用户要求的范围内清理；先核对路径和引用，保留图组源码、正式素材、预装运行环境和依赖。

## 按需参考

- 本地播放器参数与兼容接口：[player-preview/README.md](player-preview/README.md)。
- UUID、资源路径和播放器入口：[references/engineering/module-assets.md](references/engineering/module-assets.md)、[references/engineering/implementation.md](references/engineering/implementation.md)。
- 独立上下文与已有依赖策略：[references/engineering/local-environment.md](references/engineering/local-environment.md)。
- 工具命令查询：[references/tools.md](references/tools.md)。

这些底层文档仅用于接口和工具查询。论文图的制作范围、流程和交付以本文件及用户当前要求为准，不继承与论文图无关的内容生产流程。
