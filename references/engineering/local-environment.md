# 本地环境、一次性安装意愿与多窗口目录

## 从源码运行

克隆或完整解压仓库后，用 Node.js 24+ 在仓库根目录执行 `npm run setup` 和 `node bin/creator.mjs demo`。只有工程工具才需要系统 Python 3.10+。

下面的命令用于准备截图和提交检查。在已选定的 Python 环境中执行，按需安装。系统只提供 `python3` 时，将命令中的 `python` 换成 `python3`。

```sh
python -m pip install -r scripts/requirements-capture.txt -r scripts/requirements-pack.txt -r scripts/requirements-statistics.txt
python -m playwright install chromium
node bin/creator.mjs doctor --group preview
node bin/creator.mjs doctor --group capture
```

处理音视频还需 FFmpeg 和 ffprobe。若 CLI 使用了其他解释器，可设置 `CREATOR_PYTHON` 为当前环境的 Python 可执行文件路径。

## 随包运行环境

正式 npm 安装按平台选择独立运行包，携带 CPython、核心 Python 依赖、Chromium headless shell、FFmpeg 和 ffprobe。用 `creator runtime status` 查看来源，`creator runtime verify` 校验完整性，`creator doctor` 检查实际依赖。不修改系统 PATH 或用户 Python。发布前的构建、支持平台和 Linux 系统依赖见[运行环境](../../scripts/release/README.md)。源码 checkout 允许使用系统工具，不能据此断言正式安装包已经验证。

## 官网同款编译器

课件编译使用官网 esbuild-wasm Worker（固定 shuku-react-v1 依赖、IIFE 配置与资源规则），而非 Vite。Node HTTP 服务只读取指定工程、提供源码快照和工具链静态文件；Node esbuild 只打包播放器外壳，不执行课件源码。

安装包随附 player-preview/platform/ 工具链快照。provenance.json 记录官网编译源码及产物哈希；启动时校验快照完整性。维护者更新快照时在 Skill 根目录执行：

```powershell
npm run sync:platform -- "<Shuku源码目录>"
```

同步器读取 Shuku 的实际编译器、依赖 profile、平台源码和 LocalCoursePreview，不修改 Shuku；同步后的快照随 Skill 分发，普通作者不需要安装 Shuku。不能只替换 WASM 或只沿用旧 profile；完整同步后运行正常课件、资源加载、翻页及失败样例回归。工具链升级不会修改旧的线上成品，也不宣称未经核对的服务器部署版本与当前快照相同。

本地资源在 iframe 中由逻辑路径映射到内存数据，官网交付由同样的逻辑路径映射到版本授权地址，再通过数据库清单读取 OSS。两边的实际 URL 可以不同，引用语义、编译行为和运行限制必须一致。不要给图片补固定公网地址来伪造兼容。

## 每次调用指定工程

```powershell
creator check pages --project "<工程目录>"
creator prepare --project "<工程目录>" --module <课程UUID或alias>
```

工程路径按当前终端目录解析，随后以绝对路径传给本次子进程（`CREATOR_SKILL_PROJECT_ROOT`）。工具中的相对工程路径以该工程为基准。要限定课程，在工具名前传 `--module`；支持课程筛选的工具自动选中它，路径清理与打包也会核对范围。直接打包仍可只传课程目录。联调外部 Shuku 时使用 `SHUKU_ROOT`。

打包使用隔离的临时快照和输出占位锁，检查证据保存在目标 `_scratchpad/package-checks/` 下，预览服务使用系统分配端口。同一课程续作复用原目录，并行编辑时分配不同页面文件。

## 一次性安装意愿

创作偏好 `references/preferences.md` 不保存安装授权。本机当前账号跨窗口、跨Skill检出共用独立JSON：Windows为 `%LOCALAPPDATA%/creator-skill/dependency-preferences.json`；其他系统使用XDG配置目录或`~/.config/creator-skill/`。`CREATOR_SKILL_LOCAL_STATE` 可显式指定隔离状态目录（例如测试）。凭据不写入这些文件。

安装状态只有 unknown、pending、allowed、declined：

1. 自动流程发现本任务缺依赖，原子把unknown登记为pending并返回requestId，只有抢到登记的窗口发起一次询问：是否允许为本Skill按任务需要安装本地Node、Python包、浏览器及FFmpeg。
2. 其他窗口看到pending就等待同一份回答，不另问；不因超时、重试、新依赖或窗口切换自动清空记录。
3. 获得回答后执行 `creator dependencies policy --decision allowed|declined --request-id <ID>`。尚未回答不能当作同意。后续一直沿用，用户主动改变偏好时才更新；`unknown`重置仅在用户明确要求重新询问时使用。
4. allowed时调用 `creator dependencies install --apply`，然后重新探测并重跑；安装失败查看日志、修复条件，不再询问愿不愿安装。declined时不安装，照常使用已经可用的依赖，剩余检查标为未验证。

```powershell
creator dependencies policy
creator dependencies policy --decision allowed --request-id <本次ID>
creator dependencies install [--shuku-root <目录>] [--media]
# 默认只列计划；已有保存的同意后才允许实际安装
creator dependencies install --apply [--shuku-root <目录>] [--media]
```

安装器有本机互斥锁，不会让两个窗口同时运行安装。它仅使用已知本机包管理器；缺少包管理器、运行时源码、权限或安装后PATH未更新时给出具体处理方法，不另问安装意愿。Shuku位置属于配置，不会因用户允许安装而自动猜测或下载私有工程。

## 检查调度

`creator pack`默认 `--checks auto`：Python结构/文件检查始终执行；有媒体才处理；Node及解析依赖可用时运行原有引用迁移、资源导入、样式、编辑ID与适用统计；运行时和类型依赖齐全时做类型检查；官网编译器快照和浏览器就绪后，以同款预览检查本次源码的编译、PPT 各页、Guide 首屏和图片加载。check.bounds仍可独立调用。

有Node不代表全部依赖齐全，按能力分别判断。只有大纲的模块不构建；源码编辑和类型检查缺Shuku路径时记录配置缺失，不影响随包编译快照的使用。浏览器默认检查实际页面状态；旧成品捕获器的 `--actions` 不会自动转用于隔离 iframe，报告须标记交互未验证，另在同款预览中实际执行已授权交互并核对。

交付副本默认使用官网同款编译预览检查，保存 PPT 各页和 Guide 首屏截图及工具链身份。确定的编译、运行或图片加载错误阻止出包；缺失依赖标记未验证，不切换其他编译器来取得通过。课程专属交互仍须实际操作，默认截图不能证明交互已验证。

用户明确只要基础源码检查时可用 `--checks basic`；不能为了省事自行关闭已可执行的检测。退出码0表示生成包，1表示检查不通过，2表示执行错误，3表示需要保存首次回答或补齐已授权依赖。缺依赖而被用户拒绝时可继续基础交付，但明确未验证；实际发现的严重错误阻止出包。

`.report.json`记录每项passed/failed/unverified/not-applicable、实际工具结果和日志；`_scratchpad/package-checks/` 保留构建及截图供查看。服务器仍独立检查实际上传内容、权限、安全、正式编译、发布和正式缩略图，不把本地报告当作放行凭证。
