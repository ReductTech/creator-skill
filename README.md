# Creator Skill

**默认使用 Standard。** 如果用户没有明确说明使用 Draft 或 Advanced，就使用 Standard。可以在适当的时候询问用户是否要降到 Draft 或升到 Advanced，用户明确选择后再切换。已有工程沿用已保存的模式。模式缺失或留空时使用 Standard。

所有模式在规划页面前必须阅读 `cs guide design`。逐页确定主视觉、空间关系、阅读顺序和核心交互（可无），完成后查看整套缩略图，检查构图重复和视觉节奏。

Creator Skill 为 AI 智能体提供 `cs` 命令，用于把论文、PPT 或想法做成交互式演示，也能接手已有工程、按批注改页、测试交互和打包交付。

**智能体负责理解材料、设计内容、编写 React 和判断效果。** 命令行工具负责定位任务、管理工程、记录进度和执行检查。它不会自行启动模型。

**禁止重复实现平台能力。** 预览只用 Creator 播放器，交付用 `cs export` 生成的源码 ZIP。不要自建预览网站、HTML 播放器或打包脚本。预览遇到问题先用 `cs doctor --group preview` 排查。

[任务入口](#任务入口) · [新建工程](#新建工程) · [创作进度](#创作进度) · [页面操作](#页面操作) · [预览与批注](#预览与批注) · [截图与测试](#截图与测试) · [交付与发布](#交付与发布) · [工程工具](#工程工具) · [安装](#安装)

## 任务入口

| 常用命令 | 用途 |
|---|---|
| `cs init <project>` | 创建两页示例，正式创作可加 `--outline plan.json` |
| `cs init <project> --live` | 创建 Live 工程，使用 `live.json` 和 `scenes` |
| `cs context <project>` | 查看任务、相关规范、待复查页面和未处理批注 |
| `cs page edit 2 --project <project>` | 记录改页起点。也支持 add、move、duplicate、remove 和 scaffold |
| `cs preview <project> --background` | 打开或复用本地播放器，返回地址后继续运行 |
| `cs verify <project>` | 编译、渲染、截图。用 `--page 2` 选页，`--actions <project>/actions.json` 验证交互 |
| `cs feedback list --project <project>` | 查看批注，按编号读取、处理 |
| `cs export <project>` | 在副本中处理素材，生成源码 ZIP 和报告，保留原稿 |

用 `cs guide` 查看创作规范，`cs guide cli` 查看完整命令手册，`cs check docs` 检查文档链接。

在工程内可以省略工程目录。七个入口按需使用，旧命令仍然可用。如果本机的 `cs` 已被其他工具占用，可以用 `creator context <project>` 等长命令。

打开 [本地工程操作指南](references/engineering/workspace.md) 或运行 `cs guide workspace`。播放器工程列表支持打开工程文件夹和搜索离线 Wiki。用 `cs preview list` 查看实例，`cs preview status <project>` 查看活跃页面。同一内容复用窗口，并行制作其他内容时分别启动。

跨模块复用推荐 `cs page import --from "D:/工程/力学" --page 页面UUID --project <project>`。用 `cs assets add 图片.png --project <project>` 自动转 WebP。交付源码使用 `cs export <project>`，在副本上处理图片和引用。

只在 1600×900 画布内实现教学内容与交互。翻页、页码、讲稿和全屏由播放器负责。需要了解宿主行为时再查 `cs guide player`，可按文件名读取，例如 `cs guide player --section PptPlayer.tsx`。

首次有实页时运行 `cs preview <project> --background`，核对后分享实际地址。验收与交付后保持服务运行，截图只用于自检。

首次使用先运行 `cs --version`。找不到命令时见[安装](#安装)。

在用户的工作目录执行。按当前目标选一条命令，示例中的 `<project>` 是工程目录。

| 目标 | 命令 | 返回内容或行为 |
|---|---|---|
| 开始创作，不确定下一步 | `cs context` | 只读。空目录返回大纲格式和创建工程命令，工程内返回当前任务 |
| 接手已有工程 | `cs context --project <project>` | 读取当前工程的阶段、目标文件、推荐指南和下一步 |
| 只讨论大纲 | `cs outline` | 读取规划任务和指南，无需创建工程 |
| 查看全局进度 | `cs status --project <project>` | 返回模式、各页阶段、待处理批注和 `nextCommand` |
| 只看某页要做什么 | `cs create 2 --project <project>` | 读取第 2 页任务。省略 `--record` 时不会写入进度或生成页面 |
| 为当前页生成源码骨架 | `cs context --project <project> --scaffold` | 在实现阶段创建并注册当前页，保留已有实现。正文和交互仍由智能体编写 |
| 按用户反馈修改 | `cs feedback list --project <project>` | 列出批注。用批注编号读取详情，再按页面 UUID 定位源码 |

**目录与标识。** 在工程内可省略 `--project <project>`。预览、检查和打包可直接传目录。多个模块时按 `courses` 中的命令选择，或给支持选择模块的命令加 `--module <工程UUID>`。页码从 1 开始，封面算第 1 页。重排后重新查页码，跨步骤优先使用稳定的页面 UUID。

### 如何处理 context 返回的 JSON

1. 先看 `stage` 和 `awaitingUser`。若有待确认项，展示相应的大纲、设计或实际页面，等用户明确同意后才执行 `recordAfterConfirmation`。
2. 新工程先读 `designGuide`，按 `outlineExample` 整理大纲，另列逐页视觉方案，勿写入讲稿。已有工程按 `guides` 读取当前规范。按批注修改时，先看 `openFeedback`，核对截图和最新源码。
3. 实现阶段按需执行 `scaffold`，在 `source` 指向的目录编写页面。执行 `capture` 后打开截图，实际操作控件，修复问题并复测。
4. 当前动作完成后才执行 `recordAfterAction`，再用 `resume` 获取下一步。进入 `review` 后执行 `capture` 并打开整套缩略图，检查重复构图是否有助于比较或追踪变化，修正后重新核对，发布由用户另行确认。

### 查询命令和创作规范

| 命令 | 用途 |
|---|---|
| `cs --version`、`cs --help` | 检查当前版本，浏览常用命令 |
| `cs capabilities` | 获取当前版本的 JSON 索引，含命令用法、工具 ID、指南和工程选项 |
| `cs help page duplicate`、`cs describe page duplicate` | 查看指定子命令的用法和说明 |
| `cs guide --list`、`cs guide --search 公式` | 列出指南和样例路径，或按关键词查找相关章节 |
| `cs guide implementation` | 读取 React 实现、公共组件和页面布局规范 |
| `cs guide tracking --section 接入与提交` | 按标题读取指定章节 |
| `cs skill --reference design` | 兼容旧版指南入口。新任务可用 `cs guide design` |

## 新建工程

Creator Skill 支持两种制作形态。Presentation 使用 `outlines.json` 和 `pages`，Live 使用 `live.json` 和 `scenes`。工程创建后，CLI 根据清单文件自动识别形态，后续命令不需要重复声明类型。

```sh
cs init <project>                 # Presentation
cs init <project> --live          # Live
```

一个工程只保留一个清单文件。不要同时放置 `outlines.json` 和 `live.json`。

下面三种方式任选一种，使用尚不存在的目标目录。

| 命令 | 创建内容 |
|---|---|
| `cs init <project> --outline plan.json` | 导入逐页大纲并创建工程。适合正式创作，默认 Standard 模式 |
| `cs init <project> --blank` | 创建空白工程，后续导入大纲或逐页添加 |
| `cs init <project>` | 创建可编辑、可批注的两页正方形示例，适合试用和测试 |

### 从材料创建演示

将材料整理为 UTF-8 的 `plan.json`。`title` 是标题，`pages` 按播放顺序排列，`snippet` 是该页讲稿。

```json
{
  "title": "正方形放大以后",
  "pages": [
    {"title": "先猜一猜", "snippet": "边长变成两倍，面积也变成两倍吗？"},
    {"title": "动手验证", "snippet": "拖动滑杆，观察可以铺下几个原来的正方形。"}
  ]
}
```

```sh
cs init <project> --outline plan.json
cs context --project <project>
```

上例使用 Standard 模式，先展示大纲和逐页视觉方案，等待用户确认。要从标准输入读取 JSON，把文件名换成 `-`。创建后按 `cs context` 返回的任务继续。

| 已有工程的大纲命令 | 行为 |
|---|---|
| `cs outline show --project <project>` | 读取大纲，核对页面顺序和已有 ID |
| `cs outline save plan.json --project <project>` | 写入大纲。保留已有页的 `id`，新增页省略 `id`。重排或插页会同步静态注册，遗漏已有页时拒绝保存 |
| `cs outline approve --project <project>` | 记录用户对当前大纲的明确确认 |

## 创作进度

| 命令 | 用途 |
|---|---|
| `cs mode list` | 列出支持的模式 |
| `cs mode --project <project>` | 读取当前工程的创作策略 |
| `cs mode set advanced --project <project>` | 切换模式，保留已完成页面，结束原有批量授权 |
| `cs inspect 2 --project <project>` | 读取页面 UUID、标题和讲稿 |
| `cs review 2 --project <project>` | 读取该页验收要求，不代表验收通过 |
| `cs create 2 --record designed --project <project>` | 记录设计已完成 |
| `cs create 2 --record checked --project <project>` | 记录页面已实现且实际自检通过 |

**Draft** 逐页实现并自检，最后集中展示。**Standard** 默认依次确认大纲、1–3 张样板的设计和实际效果，再制作其余页面。**Advanced** 逐页确认设计和实页，前 3 页验收后，用户可指定连续制作范围，例如 `cs create 4 --batch-to 8 --project <project>`。

### Standard 样板确认

以两页工程为例。以下命令写入不同阶段的进度，不能一次连续执行。

| 时机 | 命令 |
|---|---|
| 用户确认大纲后 | `cs outline approve --project <project>` |
| 选定第 1、2 页作为样板 | `cs samples set 1,2 --project <project>` |
| 各样板完成设计并记录 `designed`，用户确认整组设计后 | `cs samples approve --project <project>` |
| 各样板完成实现和自检并记录 `checked`，用户验收整组实页后 | `cs samples accept --project <project>` |

源码变动后，可识别的页面会回到实现阶段。复查后重新记录 `checked`。从其他模式切入 Advanced，已自检的页面经用户验收后可直接记录 `accepted`。

Advanced 模式的 `--record approved` 和 `--record accepted` 分别记录用户确认设计和验收实页。按任务返回的确认命令执行。详见[模式与接续](references/creator-cli.md#选择模式与接续)。

## 页面操作

已有大纲条目用 `page scaffold`，新增条目用 `page add`。修改已有页面时先用 `edit` 保存起点。若需要重新设计，使用 `cs page edit 2 --redesign --project <project>`。

| 目的 | 命令 |
|---|---|
| 新增一页并注册 | `cs page add "实验结果" --name ResultPage --project <project>` |
| 为大纲中尚未实现的第 3 页生成骨架 | `cs page scaffold 3 --name GraphPage --project <project>` |
| 复制第 2 页并分配新 UUID | `cs page duplicate 2 --title "第二组实验" --project <project>` |
| 把第 3 页移到第 2 位 | `cs page move 3 2 --project <project>` |
| 移除第 3 页及其注册 | `cs page remove 3 --project <project>` |
| 记录第 2 页的修改起点 | `cs page edit 2 --project <project>` |
| 对照最近的页面变更或批注截图 | `cs diff 2 --project <project>` |
| 撤回最近一步受支持的页面操作 | `cs undo --project <project>` |

自动注册支持示例工程和静态 `deck.scenes` 数组。手写的动态注册需由助手处理。`undo` 只保留最近一步，遇到后续修改冲突时会停止。页内源码撤回需先用 `edit` 记录起点，完成修改和实际自检后记录 `checked`。详见[页面操作与撤回范围](references/creator-cli.md#操作页面)。

## 预览与批注

| 命令 | 用途 |
|---|---|
| `cs demo --page 2` | 临时体验内置示例，无需先建工程 |
| `cs preview <project> --background --page 2` | 在播放器中定位到第 2 页。省略 `--page` 保留当前页，`--no-open` 只返回地址，不操作浏览器 |
| `cs preview <project> --background --module UUID` | 同一工程有多个模块时，按工程分别启动，各用自己的端口和窗口 |
| `cs open <project>` | 打开工程预览，手动操作页面 |
| `cs feedback list --project <project>` | 列出本工程批注 |
| `cs feedback show 1 --project <project>` | 读取批注 1 的意见、页面 UUID、原图 `before`、标记图 `marked` 和源码版本 |
| `cs diff 2 --project <project>` | 比较第 2 页的变更或最近批注，保留批注状态 |
| `cs feedback resolve 1 --project <project>` | 修复并复测通过后保存处理后截图，标记批注 1 已处理 |

**批注编号与页码独立。** 若 `sourceChanged` 为真，先核对最新页面。默认截图显示初始状态。要复现滑杆等操作，在 `diff` 或 `feedback resolve` 后加 `--actions <project>/actions.json`，文件只包含目标页的动作。批注保存在工程的 `.creator/feedback` 中，不进入交付 ZIP。

<details>
<summary>在播放器里添加批注、查看前后对照</summary>

用 `cs preview <project> --page 2` 打开交互页。先把滑杆拖到想讨论的位置，再点右上角 **批注**，拖出矩形，在旁边输入修改意见。还可以补画箭头。Enter 保存，Shift+Enter 换行，Esc 取消。点「退出批注」继续操作内容。

![在滑杆调到 3 倍的页面框选面积读数，用箭头指向修改位置并写备注](docs/images/feedback.webp)

保存后让智能体读取批注。处理完成后，打开「批注 → 本页批注」查看前后对照。

![同一滑杆位置下，左侧是用户批注，右侧是增加面积计算过程后的页面](docs/images/feedback-comparison.webp)

</details>

## 截图与测试

源码检查、画面渲染和交互断言分别验证不同问题。检查交互页时，既要查看实际截图，也要验证操作后的结果。

| 目的 | 命令 |
|---|---|
| 检查源码和本地引用 | `cs check <project>` |
| 截取第 2 页 | `cs verify --page 2 --project <project>` |
| 生成全套截图和总览 | `cs verify --contact-sheet --project <project>` |
| 在浏览器渲染全套，在动作文件指定的页面执行断言，不打包 | `cs verify --actions <project>/actions.json --project <project>` |

<details>
<summary>用示例内容验证边长 3 倍、面积 9 倍</summary>

先运行 `cs inspect 2 --project <project>`，复制返回的 `id`。将下面的键名换成这个 UUID，把文件保存为 `<project>/actions.json`。

```json
{
  "替换为第2页的UUID": [
    {"action":"press","selector":"input[type=range]","value":"End"},
    {"action":"expectValue","selector":"input[type=range]","value":"3"},
    {"action":"expectText","selector":"body","value":"面积 9.00 倍"}
  ]
}
```

运行上表的 `cs verify --actions` 命令。预期返回 `"ok": true`，并提供操作前后的截图路径。更多动作见[交互测试示例](references/creator-cli.md#验收指定的交互)。

</details>

## 交付与发布

演播使用独立编译器和时间轴渲染器。每个 `live.json` 场景通过 `entry` 指向默认导出 React 组件的 `.tsx` 文件，组件接收 `timeMs` 和 `durationMs`。清单无需版本字段或 PPT 入口。使用 `audio.file` 指定配音，`subtitles` 指定 JSON 或 WebVTT 字幕，也可读取旧字段 `captions`。

`cs export` 可以直接导出演播源码。`cs prepare` 每次验收一份演播，使用 Playwright 和 Chromium 在副本里逐场景检查，失败会阻止出包。`cs publish` 在本地播放器中等待作者点击发布，术库工作区再次确认后才发布。

**默认保留原稿。** `pack` 和 `prepare` 在临时副本中转换图片、改写引用，仍支持 `--copy`。只有显式加 `--in-place` 才会改写原工程并删除被替换的旧图，后续失败不回滚。

| 命令 | 产生的结果 |
|---|---|
| `cs export <project>` | 生成源码 ZIP 和检查报告，始终保留原稿。严格提交检查可加 `--checks prepare` |
| `cs prepare <project>` | 执行提交前检查，要求实际编译和渲染通过。严重错误会阻止打包 |
| `cs publish <project>` | 打开播放器。用户点击「发布到术库」后重新执行提交准备，确认后才上传 |

ZIP 和报告写入工程的父目录，重名自动编号。读取 `output` 和 `reportPath` 定位产物。提交前核对 `submissionReady`、`issues` 和 `serverPending`，区分本地检查结果与线上待审项。

## 工程工具

以下示例在工程根目录执行。先用 `cs tools list` 查工具 ID，或用 `cs tools list --category media` 按类别筛选。用 `cs tools describe assets.compress` 查询参数、依赖和写入范围。`cs tools run check.outlines --project .` 与 `cs check pages --project .` 调用同一项检查。

| 命令 | 用途与注意事项 |
|---|---|
| `cs discover .`、`cs check identity` | 发现工程，检查模块身份 |
| `cs check pages`、`cs check module`、`cs check styles`、`cs check assets` | 分别检查大纲字段、模块结构、样式和资源引用 |
| `cs module init --help`、`cs module edit-ids --help` | 查询模块初始化和编辑标识处理方式 |
| `cs extract pptx --help` | 查看如何从现有 PPTX 提取材料 |
| `cs stats --module <UUID>`、`cs thumbnails --module <UUID>` | 统计工程页面、维护页面缩略图 |
| `cs capture slides --help`、`cs capture inspect --help` | 查看底层页面捕获与检查选项 |
| `cs assets inspect --module <UUID>`、`cs assets rewrite --help` | 查看素材清单，查询资源引用迁移参数 |
| `cs compress images .` | 默认列清单。加 `--apply` 会原地转换图片、迁移引用并删除旧图 |
| `cs compress videos .`、`cs compress audio .` | 默认检查媒体。加 `--apply --output <输出目录>` 输出新文件 |
| `cs compress all .` | 默认统计。加 `--apply --output ../compressed-project` 生成独立交付副本，目标目录须在工程外且尚不存在 |
| `cs clean .` | 预览清理范围。加 `--apply` 会永久删除范围内的 `_scratchpad` 目录，包括截图和临时报告 |
| `cs doctor`、`cs doctor --group capture` | 诊断环境或单独检查截图依赖 |
| `cs runtime status`、`cs runtime verify` | 查看平台运行包状态，校验运行包文件 |
| `cs dependencies policy`、`cs dependencies install --help` | 读取或保存本机依赖安装偏好，查询安装选项 |

## 安装

在智能体实际执行命令的环境中安装 Creator Skill。远程助手需要在远端安装。只使用源码时见[开发与构建](#开发与构建)。

包名是 `creator-skill`，请勿运行 `npm install -g cs`，那是另一个软件。安装前可用 PowerShell 的 `Get-Command cs -All` 或 macOS/Linux 的 `type -a cs` 排查重名。若已占用，请勿强制覆盖，可在工程内安装后使用 `node_modules/.bin/creator`。

安装 [Node.js 24+](https://nodejs.org/)（含 npm），在收到的安装包所在目录打开终端。以下以 Windows x64 为例，文件名按实际版本替换。

```sh
npm install -g --offline --ignore-scripts --no-update-notifier ./creator-cli-0.1.0-win32-x64.tgz
cs --version
```

Creator Skill 目前通过本地安装包分发，尚未发布到 npm。安装后，AI 助手通过 `cs` 命令使用 Creator Skill。包内含播放器、组件、示例、创作指南、Python、Chromium 和媒体处理工具，首次解包可能需要几分钟。无需克隆仓库或为 Creator Skill 配置模型密钥。

后台预览无需保留终端。前台预览按 Ctrl+C 停止。若助手找不到命令，重启助手后在它的终端检查 `cs --version` 和 npm 全局安装目录是否在 PATH 中。Windows 的 PowerShell 如限制脚本，可用 `cs.cmd`。

## 实际效果

<table>
  <tr>
    <td width="50%">
      <img src="docs/images/intuitive-learning.webp" alt="虫洞交互示例：通过参数与几何观察建立直觉" width="100%" />
      <br /><strong>让抽象概念可以操作</strong><br />
      调整参数、观察几何与路径变化，把直观体验连接到专业解释。
    </td>
    <td width="50%">
      <img src="docs/images/ui-kit.webp" alt="公共组件示例：按钮、滑杆与页面模板" width="100%" />
      <br /><strong>用公共组件搭建页面</strong><br />
      在统一的视觉与交互基础上，组合工程需要的内容和操作。
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/human-collaboration.webp" alt="人与 AI 协作：内容判断与页面实现相配合" width="100%" />
      <br /><strong>保留人的内容判断</strong><br />
      作者提供专业知识、表达目标和反馈，AI 辅助设计与实现。
    </td>
    <td width="50%">
      <img src="docs/images/progressive-disclosure.webp" alt="渐进展示示例：按理解顺序展开内容" width="100%" />
      <br /><strong>按理解顺序展开内容</strong><br />
      根据讲解节奏逐步呈现，给观察、思考和讨论留下空间。
    </td>
  </tr>
</table>

[查看截图来源与完整说明 →](docs/showcase.md)

## 开发与构建

<details>
<summary>从源码运行或自行构建安装包</summary>

在仓库根目录用 Node.js 24+ 运行 `npm run setup`。源码调试时将 `cs` 替换为 `node bin/cs.mjs`，如 `node bin/cs.mjs demo --page 2`。

源码版检查和打包需要 **Python 3.10+**。截图、交互测试、批注处理后截图和提交检查还需要 Playwright、Chromium 等依赖。在选定的 Python 环境里运行以下命令，只有 `python3` 时将 `python` 替换为 `python3`。多环境、音视频依赖及 `CREATOR_PYTHON` 设置见[本地环境说明](references/engineering/local-environment.md)。

```sh
python -m pip install -r scripts/requirements-capture.txt -r scripts/requirements-pack.txt
python -m playwright install chromium
node bin/cs.mjs doctor --group capture
```

构建本机离线包需先按[运行环境构建说明](scripts/release/README.md)准备平台运行包，再执行 `npm run bundle`。产物位于 `release-build/`。

</details>

## 更多文档

[完整命令手册](references/creator-cli.md) · [本地预览](player-preview/README.md) · [命令与环境要求](references/tools.md) · [源码打包与原图处理](references/engineering/delivery.md) · [创作指南](references/authoring.md)
