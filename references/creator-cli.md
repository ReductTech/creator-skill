# Creator CLI 创作命令

**默认使用 Standard。** 如果用户没有明确说明使用 Draft 或 Advanced，就使用 Standard。可以在适当的时候询问用户是否要降到 Draft 或升到 Advanced，用户明确选择后再切换。已有工程沿用已保存的模式。模式缺失或留空时使用 Standard。

所有模式在规划页面前必须阅读 `cs guide design`。逐页确定主视觉、空间关系、阅读顺序和核心交互（可无），完成后查看整套缩略图，检查构图重复和视觉节奏。

让能运行终端和修改文件的助手在工作目录执行 `cs context`。它不会启动模型。助手负责大纲内容、视觉设计、React 实现和效果判断。CLI 输出 JSON 任务，按需用 `cs guide` 读取文本规范。

- 新作先根据 `outlineExample` 整理大纲，用 `cs init <project> --outline plan.json` 一次建好工程。`--outline -` 接收标准输入。省略模式时默认 Standard。
- 已有工程用 `cs context --project <project>`，也可在工程内直接运行 `cs context`。遇到多个模块，按目标选择 `courses` 里的命令。按批注修改先读 `openFeedback`，使用 `edit` 进入指定页。
- 实现阶段若返回 `scaffold`，执行它即可生成当前页目录并注册，再编辑 `source` 下的源码。重复运行 `cs context --scaffold` 会保留已注册的文件。只运行 `cs context` 不会写文件。
- 执行 `capture` 后查看真实截图，实测交互。完成当前动作后才能用 `recordAfterAction`。`awaitingUser` 非空时必须先展示内容，用户明确同意后才执行 `recordAfterConfirmation`。用 `resume` 接续。`review` 阶段检查全套页面，不自动发布。

`cs capabilities` 列出命令，`cs help page add` 查看具体用法。源码开发使用 Node 24+，把示例中的 `cs` 换成 `node "<仓库绝对路径>/bin/cs.mjs"`。

## 七个常用入口

`cs init <project>` 建工程，`cs context <project>` 获取当前任务，`cs page edit 2 --project <project>` 记录修改起点。`cs preview <project>` 打开播放器，`cs feedback list --project <project>` 查看批注。

`cs verify <project>` 默认编译、渲染并截图所有页面。可加 `--page 2` 或逗号分隔的页码、UUID。加 `--actions <project>/actions.json` 时仅在指定页面执行动作，仍会渲染其余选中页。交互和视觉效果由助手结合截图判断，命令不自动记录验收。

`cs export <project>` 始终保留原稿并生成源码 ZIP 和报告。默认按可用环境执行检查，要求编译与真实渲染通过时加 `--checks prepare`。与单页导出 `cs page export` 不同。兼容 `creator` 命令和旧版子命令。

## 查找指南

实例管理、离线 Wiki、跨模块迁移、素材导入、诊断、批注导出和无损打包详见 [本地工程操作](engineering/workspace.md)，命令为 `cs guide workspace`。

`cs guide --search 公式` 在指南正文和标题中查找关键词，返回 reference、section 和 excerpt。用 `cs guide tracking --section 接入与提交` 读取完整章节。`cs guide --list` 返回指南文件、视觉样例 examples、Creator Guide 源目录 guideDir 和埋点组件 trackingExample。按输出的绝对路径读取，安装后无需另找仓库。

| 任务 | 指南名称 |
|---|---|
| 入口、命令、流程与接续 | author、cli、workflow、scratch、adaptation、common |
| 创作模式 | draft、standard、advanced |
| 用途 | teaching、research、defense、pitch |
| 大纲、讲稿、设计、习题 | outline、narration、design、quiz |
| 交互数据 | tracking（兼容 surveys）、legacySurveys（仅维护旧问卷） |
| 工程与媒体 | implementation、assets、migration、audio、video |
| 预览、截图、验收、交付 | preview、capture、evaluation、delivery |
| 计算能力 | llm、gpu |
| 工具与环境 | tools、scripts、environment、runtime |
| 仅按用户明确要求使用 | rubric、preferences |

create、edit 和 review 按当前阶段与标题、讲稿关键词推荐 guides。推荐可能遗漏隐含需求，仍需按用户目标查指南。新建调研先读[埋点指南](design/surveys.md)。

## 从讨论到大纲

仅讨论时运行 `cs outline` 获取任务和指南，无需建工程。用户授权写入后再初始化。已有工程直接进入工程目录。

```sh
cs init <project> --blank
cd <project>
cs outline
```

默认 init 会复制两页可运行的示例。--blank 只建工程、Shared、页目录和空大纲。开始实现时用 page scaffold 为目标页生成页面与入口，在有可渲染的页面前无需打开播放器。

根据用户材料编写 UTF-8 的 draft.json。下面是输入格式示例。

```json
{
  "title": "正方形放大以后",
  "pages": [
    {"title": "边长翻倍，面积呢？", "snippet": "先猜猜放大后的正方形能装下几个原来的正方形。"},
    {"title": "用小正方形验证", "snippet": "沿横向和纵向各摆两个，数一数一共需要几个。"}
  ]
}
```

执行 `cs outline save draft.json`，用 `cs outline show` 核对。保存会为新页分配 UUID。后续修改保留所有已有页 id，新增页省略 id。重排或插页时自动同步支持的静态入口，动态注册需手动同步。为防误删，save 拒绝遗漏已有页面。用户明确同意当前大纲后才运行 `cs outline approve`。

## 选择模式与接续

`cs init <project> --blank` 建空白工程，省略 `--mode` 默认 Standard。工程命令默认使用当前目录，也支持 `--project <工程目录>`。多套工程用 `--module <工程UUID或别名>` 选择。

- `cs mode list` 可在任意目录运行。`cs mode` 查看当前策略，`cs mode set advanced` 切换模式并结束现有批量授权。`cs guide standard` 读取对应指南。
- `cs status` 返回每页阶段、样板 UUID 和下一步 `nextCommand`。`awaitingUser` 非空表示需要等待用户明确同意，不能直接执行确认命令。`cs create 1` 只读取任务，可替换为页面 UUID。页码从 1 开始，封面算第 1 页。`cs inspect 1` 查讲稿，`cs review 1` 查验收要求。
- `cs verify --page 1` 后打开真实截图，用 `cs open` 实测交互。修复并复测后才执行 `cs create 1 --record checked`。CLI 记录实际发生的动作，无法代替用户同意或判断视觉质量。

### Draft 快速草稿

保存大纲和逐页视觉方案即可取得 `implement` 任务。每页实现、自检后记录 `checked`，继续到 `nextCommand` 为空。不要自动补记大纲确认或用户验收。

### Standard 标准创作

1. 用户确认大纲后执行 `cs outline approve`。用 `cs samples set 1,4,7` 选择 1–3 张代表页，可混用页码与页面 UUID。`cs samples` 查看当前样板。未指定时默认首张待制作页。上面的两页示例可选 `1,2`。
2. 对每张样板运行 `cs create <页码>`。完成设计并自检后各记 `--record designed`。全部就绪后，集中展示给用户，用户同意后执行 `cs samples approve`。
3. 实现样板，逐张截图、实测并记录 `--record checked`。展示实页供用户操作，验收整组后执行 `cs samples accept`。之后按 `cs status` 补齐其余页，自检后记录 `checked`。

### Advanced 精细创作

确认大纲后逐页按 `designed`、`approved`、`checked`、`accepted` 记录。每页先生成整页设计并自检。仅在用户明确确认设计后记 `approved`，明确验收实页后记 `accepted`。环境完全没有生图工具时按[演示流程](../formats/presentation/workflow.md)展示文字方案。

前 3 页逐页验收后，用户明确授权连续制作第 4 至 8 页时才执行 `cs create 4 --batch-to 8`。终点也可用 UUID。范围内仍逐页设计、记录 `designed`、实现并自检，记录 `checked` 后继续。

## 修改已有页面

在 `.creator/<工程UUID>.json` 保存模式与进度，独立于大纲和提交内容。旧版已有进度延续 Advanced。改动大纲后按当前模式确认，改标题、讲稿或切换封面身份的页面重新制作。接续时可检测静态页面源码变动，变动页需重新自检。动态注册和设计图由助手核对。

- 局部修改用 `cs page edit 2`。已有内容入口但无创作记录时，也可直接修改第 2 页，无需补做前页。
- 例如先用 Draft 完成 10 页，再执行 `cs mode set advanced`。取得大纲确认并记录后，用 `cs page edit 8 --redesign` 单独重做第 8 页，完成后再对第 9、10 页分别执行。其他页保留原进度。切换模式不会把 `checked` 自动改为 `accepted`。用户验收后可在 Advanced 直接记录 `accepted`。

## 操作页面

以下命令在内容工程目录执行，也可附加 `--project <project>`。定位支持当前页码和页面 UUID。操作会实际写入工程，先核对目标工程和修改范围。

| 命令 | 行为 |
|---|---|
| `cs page add "实验结果" --name ResultPage` | 追加大纲条目，分配 UUID、生成 React 骨架并注册。标题也可用 `--title`，讲稿用 `--snippet` |
| `cs page scaffold 4 --name GraphPage` | 为已有大纲的第 4 页生成骨架和静态注册，沿用 UUID 和有效的大纲确认，可跨页制作 |
| `cs page duplicate 2 --title "第二组实验" --name TrialPage` | 在原页之后插入独立副本，复制页面目录并分配新页面 UUID，跳过临时文件夹 |
| `cs page move 4 2` | 把原第 4 页移到最终第 2 位，保留 UUID，调整大纲和注册顺序 |
| `cs page remove 3` | 移除条目和注册，独立页目录移入本地历史。至少保留一页 |
| `cs preview --background --page 3` | 启动或复用窗口并定位到目标页，返回地址后服务继续运行。多模块工程用 `--module` 独立启动各门课 |
| `cs diff 3` | 对照最近批注的截图和当前渲染，或查看最近一次相关页面操作的变更 |
| `cs undo` | 撤回本工程最近一步受支持的页面操作，遇到后续修改冲突时停止 |

命令支持内置示例和静态 `deck.scenes` 数组。生成的页面按大纲顺序注册，只对当前页面建目录。建议用 `--name` 指定有语义的英文组件名。动态图、跨页共用组件等无法安全处理时交给 Agent。生成骨架后仍需完成实际内容、交互和检查。移动封面后核对布局，复制有数据采集的页面时另行检查交互 ID，删除后检查跨页引用。修改大纲后按 `cs status` 处理待确认项。

除上述结构操作外，使用 `cs page edit 2` 开始修改独立页时会保存该页源码起点，`cs create 2 --record checked` 在实际自检后记录终点。`diff` 可查看受影响文件和前后片段。完成记录后 `undo` 可恢复该次修改涉及的页内源码，不覆盖后续改动。历史只保留最近一步的撤回入口，不包含页面目录之外的手动修改、媒体转换或其他工具的操作。

## 读取批注与对照

在本地播放器操作到目标状态，点「批注」，拖出矩形或箭头，在弹出的输入框写意见。一个意见可附多处标记。Enter 保存，Shift+Enter 换行。已保存的批注可在「本页批注」中查看。保存不会启动模型，告诉当前助手处理哪些批注即可。

1. `cs feedback list` 返回本工程批注，`cs status` 的 `openFeedback` 列出待处理项。批注编号独立于页码。
2. `cs feedback show 1` 返回页面 UUID、当前页码、`comment`、`marks`、原图 `before`、带标记图 `marked` 和版本。坐标基于 1600×900，左上为原点，矩形记录左上与右下，箭头按起点和终点记录。`revision` 为内容文件内容摘要，`sourceChanged` 表示内容自批注后发生过变更。先核对最新页面再修改。
3. `cs diff 2` 可查看第 2 页最近一条批注与当前渲染，保持批注状态。修好并复查后执行 `cs feedback resolve 1` 保存处理后截图，随后可在播放器中打开该批注查看前后对照。若页面已删除，仍能读取原批注。
4. 默认处理后截图是初始状态。要复现交互，在 `diff` 或 `feedback resolve` 后加 `--actions actions.json`，文件仅包含该页 UUID。执行或断言失败不会标记已处理。批注截图从当时的页面生成，特殊视频、WebGL、外部资源和字体可能存在差异，仍需实测。

`.creator/feedback` 保存批注与截图，`.creator/history` 保存撤回记录与移出的页面。它们不进入内容交付 ZIP。不要把含私人意见的工程目录直接分享给第三方。

## 后台截图

正式 npm 平台运行包内置播放器依赖、Python、Playwright、Chromium headless shell 和 Pillow，通常无需单独安装。源码开发时需自行准备这些工具。检查环境用 `cs doctor --group preview`，截图依赖清单见 scripts/requirements-capture.txt。用 CREATOR_PYTHON 选择 Python 解释器。

```sh
cs verify --page 1
cs screenshot 3,1 --contact-sheet
cs verify --contact-sheet --output-dir ./evidence
```

命令启动独立临时服务和无头浏览器，用官网编译器加载当前源码，校验场景 UUID，捕获 1600×900 画布。不会切换用户播放器的页面。每次生成独立子目录，默认在模块 _scratchpad/screenshots 下。JSON 返回截图路径、工具链、失败页及可选总览路径。失败返回非零退出码，检查 errors、error 和输出目录内的日志。保留需要的证据后再清理临时目录。

`cs check <工程目录>` 检查整套源码，`cs preview <工程目录>` 打开播放器。`cs pack <目录>` 默认在副本中转换媒体。

## 验收指定的交互

先在工程目录用 `cs inspect 2` 取得实际页面 UUID。用它替换下方键名，把 JSON 保存为工程根目录的 `actions.json`。这段示例适用于默认两页内容，滑杆初始值 1，步长 0.25。

```json
{
  "替换为第2页的UUID": [
    {"action":"press","selector":"input[type=range]","value":"ArrowRight"},
    {"action":"press","selector":"input[type=range]","value":"ArrowRight"},
    {"action":"press","selector":"input[type=range]","value":"ArrowRight"},
    {"action":"press","selector":"input[type=range]","value":"ArrowRight"},
    {"action":"expectValue","selector":"input[type=range]","value":"2"},
    {"action":"expectText","selector":"body","value":"面积 4.00 倍"}
  ]
}
```

开发中先运行 `cs verify --actions actions.json`，渲染全部页面并在动作文件列出的页面验证交互，输出操作前后截图，不转换素材、不打包。准备交付时运行 `cs prepare . --actions actions.json`。各页面以 UUID 分组，每页按顺序执行已授权的动作。选择器只作用于内容 iframe。支持 `click`、`fill`、`press`、`wait`（`ms` 为 0 到 10000 的整数）、`expectText`（可见文本包含指定内容）和 `expectValue`（控件值完全匹配）。只点击不能验证计算结果，建议在操作后加断言。

动作文件和页面 ID 在转换前校验。运行失败或动作未执行完时阻止出包。查看摘要中的 `coverage.interactions` 和完整报告中的 `requested`、`completed`，以及证据目录的默认截图和 `-after.png`。未指定动作时只检查默认状态。`pack --checks basic` 不接受动作文件。

## 查找工程工具

所有工程工具通过同一份目录注册，直接命令和工具 ID 入口共用实现。用下面的命令查功能、依赖、参数和写入范围。

```sh
cs capabilities
cs tools list
cs tools list --category media
cs describe compress images
cs tools describe assets.compress
cs tools run assets.compress --help
```

例如 `cs tools run check.outlines --project <project>` 与 `cs check pages --project <project>` 执行相同检查。高级工具的参数保留各自约定。依赖、媒体准备和检查报告的具体说明见[工具索引](tools.md)。部分工具仍需 Python、FFmpeg、本地 Shuku 或构建产物。查询命令不会自动安装这些依赖。

| 任务 | 命令 |
|---|---|
| 查看工程、检查身份 | `cs discover .`、`cs check identity` |
| 查看页面字段、模块、样式、资源引用 | `cs check pages`、`cs check module`、`cs check styles`、`cs check assets` |
| 可视化编辑能力、边界 | `cs check editing --help`、`cs check bounds --help` |
| 素材清单和引用迁移 | `cs assets inspect --module <UUID>`、`cs assets rewrite --help` |
| 统计、维护构建产物的缩略图 | `cs stats --module <UUID>`、`cs thumbnails --module <UUID>` |
| PPTX 提取 | `cs extract pptx --help` |
| 环境诊断、依赖计划 | `cs doctor --group preview`、`cs dependencies install` |
| 临时文件预览、清理 | `cs clean .`、`cs clean . --apply` |

`clean --apply` 会永久删除范围内所有 _scratchpad 目录。先核对清单，另存需要保留的设计图、截图和报告。打包不会主动执行该清理。

## 媒体处理

建议把整套工程目录作为图片转换范围，以便同时找到引用它的源码。只传 assets 子目录无法更新外部源码。以下命令从工程根目录运行。

```sh
cs compress images modules/<工程UUID>
cs compress images modules/<工程UUID> --apply
cs compress videos modules/<工程UUID>/assets --apply --output ../video-output
cs compress audio modules/<工程UUID>/assets --apply --output ../audio-output
cs compress all . --apply --output ../compressed-project
```

图片命令默认仅列清单，--apply 会原地转换、迁移引用并删除被替换的旧图。音视频命令默认仅检查，--apply 输出新媒体文件。all 默认仅统计，--apply 使用交付文件清单生成独立工程源码副本并迁移引用，输出目录必须在原目录之外且尚不存在。不复制默认 Shared、工程进度或临时文件。副本用于检查和交付，不等同于完整工程备份。

## 提交准备与发布

- `cs check .` 只检查源码，不改图片、不打包。
- `cs pack .` 打包源码并报告已执行检查。`--checks basic` 仅在明确需要基础打包时使用。基础包可能符合本地归档条件，但没有官网编译与渲染证据。
- `cs prepare .` 按实际环境执行媒体处理、引用迁移和本地检查。所有工程必须通过官网编译器实际渲染，严重错误会阻止归档。可用 `cs prepare --project <project> --module <工程UUID>` 仅处理指定工程。
- `cs publish .` 打开播放器，在界面中点击「发布到术库」后重新运行 prepare。预审和确认上传在术库完成。仅执行命令不会上传。

pack 与 prepare 默认保留原稿。仅 --in-place 会在输入目录内转换图片、更新引用并删除被替换的旧图，后续检查失败也不回滚。指定单目录 A 时，ZIP 和报告写在 A 的父目录，重名自动编号。检查返回的 output、reportPath、submissionReady、localCheckCounts、issues 和 serverPending。submissionReady 为 true 表示本地 ZIP 已核验、没有严重错误、编译和实际渲染通过。仍须向用户说明未验证项、警告和线上待审项。退出码 3 表示依赖设置待处理，按返回的下一步操作继续。
