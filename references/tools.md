# 创作工具索引

优先用 `creator --help` 查看常用命令。源码仓库将 creator 替换为 `node <Skill>/bin/creator.mjs`。demo、init、preview 使用 Node 24+，下面三个命令另需 Python 3.10+（可设 CREATOR_PYTHON）。目录按调用位置解析。

| 命令 | 覆盖范围 |
|---|---|
| `creator doctor --group preview` | 检测预览依赖，不安装 |
| `creator check [目录]` | course.inspect，默认当前目录，只查元数据、编码和本地引用，不验证渲染 |
| `creator pack <目录>` | `creator pack`，默认在副本中转换图片和引用，不上传。仅 `--in-place` 会改写原稿并删除旧图 |

运行 `creator tools list` 获取完整清单，`creator describe compress images` 查询命令，`creator tools describe assets.compress` 查询底层 ID。所有工具支持 `creator tools run <ID> --help`。安装和环境详见[本地环境与窗口](engineering/local-environment.md)。

## 工程、依赖与调用

- 工程默认当前目录，使用 `--project "<工程目录>"` 指定其他工程。支持选择课程的命令可传 `--module <课程UUID>`。例如 `creator check pages --project . --module <课程UUID>`。
- 提交前执行 `creator prepare <目录>`。仅当 `submissionReady` 为 true 时报告本地就绪，仍须报告警告、未验证项与服务器待审项。上传入口使用 `creator publish <目录>`。
- 图片压缩默认只预览，`creator compress images <课程目录> --apply` 原地转换并删除被替换的旧图。需要独立副本可执行 `creator compress all <工程目录> --apply --output <新目录>`。
- `creator dependencies policy`读取/保存本机安装意愿；unknown只问一次，pending不重复问，allowed补依赖，declined继续已有能力。安装器 `creator dependencies install`默认列计划，`--apply`只有保存同意后才能执行。

## 按任务选择

| 任务 | 工具与条件 |
|---|---|
| 创建大纲、身份 | `creator module init`、`creator module identity --check`，Python；[身份与资源](engineering/module-assets.md) |
| 元数据、页UUID与文件 | `creator check pages`、`creator check module`、`creator check`，Python |
| 检查并交付 | `creator pack <目录>`，自动调度媒体、引用、可用本地检查与归档；[交付](engineering/delivery.md) |
| 完整引用迁移 | `creator assets rewrite`，Node+TypeScript；自动打包优先复用其规划器，直接调用默认预览、--apply改原源码 |
| 编辑ID | `creator module edit-ids`，Node+Babel；打包时在副本补齐并检查，保留已有ID，原Shared只读 |
| 可视化编辑兼容 | `creator check editing --project <工程> --module <UUID> --shuku-root <Shuku> --build-output <构建输出>`；复用实际编辑器、内存替换与隔离 iframe，缺少条件标记未验证；详见[验收规则](eval/checks.md#shuku-可视化编辑兼容性验收) |
| 资源导入、样式 | `creator check asset-imports`、`creator check styles`，Node |
| 页面统计 | `creator stats`，Node+numpy+Pillow；源码近似统计，不证明当前渲染 |
| 图片、资源清单 | `creator compress images`、`creator assets inspect`；图片用Pillow；原地压缩按[迁移说明](engineering/asset-paths.md)收尾 |
| 音视频 | `creator compress videos`、`creator compress audio`，Python+FFmpeg/ffprobe；独立工具保留，打包时有媒体就处理、没有就跳过 |
| 真实截图、边界、字数 | `creator capture slides`、`creator capture inspect`，Python Playwright+浏览器；自动流程检查本次构建 |
| 正式缩略图维护 | `creator thumbnails`保留；最终正式缩略图由服务器发布版本生成 |
| 浏览器调试与页序 | `creator check bounds`（Node，已有调试浏览器）、`creator check course`（Python浏览器）；capture.slides已覆盖相同边界逻辑，不重复开启调试会话 |
| 原稿提取 | `creator extract pptx`，Windows桌面PowerPoint；[参考改编](workflow/reference-adaptation.md) |
| 清理与环境 | `creator clean`、`creator doctor`、`cs check docs`；检查不替代实际清理 |

GPU导出、训练、绿幕和素材上传保留独立入口，按任务授权执行，不因打包而自动训练、上传或启动远端服务。真实OSS上传需明确配置，不把凭据写入Skill。

## 检查结果

stdout为JSON、进度写stderr；`creator pack`输出精简报告与完整报告路径。结果区分passed、failed、unverified、not-applicable。普通工具退出0为覆盖范围内成功、1为检查失败、2为执行错误；`creator pack`另用3表示等待首次回答或补齐已授权依赖。严重错误阻止出包；已保存的安装意愿不因失败、重试、新窗口或新增依赖再次询问。

截图细节见[截图工具](tool-capture.md)。指定--actions只执行已授权操作；无操作清单不把默认截图标作交互已验证。检查截图放所属页/模块_scratchpad；自动打包将证据保存在所选目标的 `_scratchpad/package-checks/` 内。正式缩略图位于课程自己的assets/shuku-thumbnails/<页面UUID>.webp，1600×900、q20。

## 工具回归

维护者按改动运行Python与Node行为测试；课程真实构建测试需明确本地Shuku运行时。测试环境使用独立CREATOR_SKILL_LOCAL_STATE，不修改用户的安装意愿或全局目标。

## 临时目录清理

仅打包时排除临时目录，不执行清理。用户要求清理时先核对范围、保存需保留的资料，再执行下方命令。

支持直接指定任意绝对路径（无需配置 `targetRoot`）；相对路径仍以 `--project` 指定的工程为基准，与当前终端目录无关。指定路径下无嵌套深度限制，也不排除 Shared、`.git`、`node_modules` 等普通目录；只删除其中的 `_scratchpad`，不改动其他内容：

```powershell
# 任意指定路径，递归清理所有层级
creator clean "F:\course" --apply
# 默认仅预览；--dry-run 可显式指定
creator clean --project "<工程目录>" modules/<课程UUID>/pages/<语义页目录>
# 只清理指定页面
creator clean --project "<工程目录>" modules/<课程UUID>/pages/<语义页目录> --apply
# 清理指定课件所有层级的临时目录
creator clean --project "<工程目录>" modules/<课程UUID> --apply
# 明确需要清理整个已配置工程时
creator clean --project "<工程目录>" . --apply
```

仅删除目录名为 `_scratchpad` 的目录及其全部内容，不自动备份；正式文件和 `_scratchpad-backup` 等不同名称不会匹配。必须显式指定扫描路径，路径本身就是 `_scratchpad` 时也支持删除。所有层级的普通目录都扫描，删除外层 `_scratchpad` 时其内部嵌套的同名目录一并删除。递归删除前校验绝对路径，符号链接和 Windows junction/reparse point 不跟随，避免跨出指定范围，结果 `skipped` 中报告被跳过的链接。Shared 只读约束对本清理工具的例外仅限用户要求的 `_scratchpad` 临时目录清理，不得借此修改 Shared 正式文件。
