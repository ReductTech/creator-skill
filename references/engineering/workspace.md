# 本地工程操作

## 预览和选择目录

使用 `creator preview "D:/我的课件" --page 页面UUID` 打开指定页。加 `--background` 可在服务启动后返回地址并释放终端。重复调用复用窗口，未指定页码时保留当前页。同一工程并行制作多门课时，分别指定 `--module UUID` 或直接传单门课目录。课程列表中的「打开工程文件夹」调用本机系统选择器，可选择工程、modules 或单门课目录。Windows 使用系统文件夹对话框，macOS 使用 Finder，Linux 需要 Zenity。取消不会修改工程。也可以直接在终端传路径。

- `creator preview list` 列出本机实例。
- `creator preview status 目录` 查看端口、最近 20 秒内活跃的课件页及加载状态。多个标签页各自报告，后台休眠的标签页可能暂时不显示。
- `creator preview open 目录 --page UUID` 打开或复用服务。
- `creator preview restart 目录` 重启。新增或移除整门课程后重启以刷新目录。
- `creator preview stop 目录` 仅关闭指定服务。多实例用 `--module UUID` 或 `--port` 选择。
- 后台服务独立运行。不要为预览另一门课关停已有服务。自动截图使用独立服务。

## 离线知识库

在课程列表打开「创作 Wiki」。用 `creator wiki search 物理` 搜索，`creator wiki list` 列出目录，`creator wiki show player` 阅读条目，`creator wiki source player` 定位原文。完整播放器代码使用 `creator guide player`。

用 `creator wiki add gravity --from ./gravity.md --project lesson` 收录 Markdown。文档保存在工程的 wiki 目录，可直接编辑，刷新页面即可看到新内容。用 `--dir` 可单独管理其他本地文档目录。内置文档使用命令名作为标识，工程文档用文件名。在线同步尚未启用。

## 跨课引用与页内调整

下面命令在目标工程内运行。建议优先使用页面 UUID；仅在刚确认过顺序时使用页码。

```sh
creator page import --from "D:/物理/黑洞" --page 页面UUID
creator page copy 页面UUID --to "D:/物理/新课"
creator page export 页面UUID --to "D:/独立页"
creator page rename 页面UUID 新标题 --snippet "新的讲稿"
creator page split 页面UUID --at 42 --title "下一步"
creator page merge 第一页UUID 第二页UUID --title "合并后的标题"
```

从本地工程或课程目录读取，源工程有多门课时加 `--from-module UUID`，复制到多门课工程时加 `--to-module UUID`。跨课复制生成新页面 UUID，保留讲稿和可解析的静态依赖。仅支持静态场景、独立页面组件和静态素材路径。动态表达式、自定义渲染和运行时拼接路径需手工确认。导入后检查实际截图并测试交互。撤回页面后可用 `assets unused` 检查遗留素材。

拆分按讲稿字符位置复制一页，保留两份可继续修改的交互。合并相邻页面时保留两个原组件，生成可切换的页内视图并合并讲稿。检查切换后的布局与交互，按需手动调整。

## 素材与时长

- `creator assets add ./图.png` 返回引用路径和代码。SVG、WebP 保留。其余受支持位图转 WebP，通常等比缩小至 1600×900 以内，保留原文件。相同内容复用，同名不同内容自动区分。
- `creator assets replace 图.webp ./新版.png` 保持原有引用和目标格式。使用前保留旧版。
- `creator assets list`、`creator assets preview 图.webp`、`creator assets usage 图.webp`、`creator assets duplicate` 和 `creator assets unused`。文本搜索可能遗漏动态路径，未使用列表只供核对。
- `creator timing --target 5m --rate 240 --pause 5` 按每分钟 240 字、每页额外 5 秒估算。英文单词和连续数字各算一个单位。正的 overBySeconds 表示超时。

## 协作与诊断

Git 维护提交、分支和合并冲突，CLI 不自动提交。短期撤回使用 `creator undo`。协作可用 `creator lock acquire 页面UUID --owner Alice`，查看 `creator lock list`，完成后用 `creator lock release 页面UUID --owner Alice`。仅提供占用提示，直接改文件不会被拦截。

`creator check freshness` 或 `creator status --stale` 比较现有 checked 记录与页面、静态依赖、讲稿和素材。unknown 表示没有可靠基线。它不代表实际运行测试，也不改变人工验收状态。

`creator check consistency` 比较渲染后内容页标题位置、字号和字体。差异用于审阅，允许不同视觉风格。`creator check accessibility` 在初始画面检查控件名称、键盘焦点、图片替代文本和可判断的纯色对比度。复杂背景、键盘顺序与动态交互需要人工复查。

`creator diagnose 目录` 诊断入口、注册、素材和本地依赖。`creator repair 目录 --dry-run` 预览修复，`--apply` 仅修正可确定的 path 和缺失的标准 PPT 入口。另用 `creator screenshot --all` 检查实际编译和运行错误。

`creator feedback reopen 1` 重开批注并保留旧图，`creator feedback export 新目录` 导出批注和各轮对照图，避免将私有反馈放入课程源码。

## 工程交付

- `creator pack lesson --copy` 和 `creator prepare lesson --copy` 在临时目录转换素材和引用，检查报告仍保存在本地。播放器的发布准备使用副本模式。
- `creator import lesson.zip --to 新工程` 读取标准 Creator 源码 ZIP 并补充随包 Shared。
- `creator clone lesson --to 新工程` 复制课程源码并重分配课程及页面 UUID。
- `creator migrate 老工程 --to 新工程` 将带 outlines.json 的旧目录整理到 modules/UUID，补齐身份和缺失页标识。自定义入口、旧版 API 和非标准 ID 的源码引用需要自行核对。三种操作均不复制本地进度和批注，完成后运行 diagnose 和实页检查。
