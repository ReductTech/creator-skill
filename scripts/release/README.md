# 独立运行环境与 npm 发布

主包保持 creator-skill，平台包暂用 @creator-skill/runtime-<系统>-<架构>。实际发布前需要拥有对应 npm scope，修改名称时同步 bin/runtime.mjs 和 package.json。npm 包版本在主包和平台包之间保持一致，课件不引入版本字段。

## 支持范围

构建矩阵包括 Windows x64、macOS Intel/Apple Silicon、Linux glibc x64/ARM64。当前机器只能验证 Windows。其余平台须由 GitHub Actions 的实际构建与安装测试通过后发布。Linux 还需 Chromium 的系统共享库，在无桌面的精简容器中先安装 Playwright 系统依赖。暂不支持 Alpine/musl、Windows ARM64 原生 Node 及任意其他 CPU。

作者端需要 Node.js 24+ 和 npm。安装已发布主包时 npm 按 os/cpu/libc 选择 optionalDependencies 中的匹配运行包。不要使用 --omit=optional。平台包内含独立 CPython、常用创作 Python 依赖、Chromium headless shell、FFmpeg 和 ffprobe。用户机器不运行 pip、不需要编译器、不修改系统 PATH。预览界面仍在用户的默认浏览器中打开。

不内置 PowerPoint、GPU/CUDA、模型权重、OSS 凭据、本地完整 Shuku 源码或线上服务。相关命令会报告它们的实际依赖和验证范围。浏览器后台截图与可视化编辑器完整验收的证据分别报告。

## 离线单包

在目标平台构建运行包后运行 `npm run bundle`，也可用 `npm run bundle -- <运行包目录>` 指定同版本、同平台的构建。脚本按主包文件清单和锁文件打包，在临时目录加入本平台依赖和运行包。输出 `release-build/creator-cli-<版本>-<系统>-<架构>.tgz`，只用于本地安装，不执行发布。构建时需要 npm 依赖源或相应缓存。

把对应平台的文件交给用户。在已有 Node.js 24+ 的电脑上运行 `npm install -g --offline --ignore-scripts --no-update-notifier ./creator-cli-0.1.0-win32-x64.tgz`，文件名按实际平台和版本替换。用 `creator runtime verify` 验证。CI 从空 npm 缓存离线安装，执行入口、建课、生成页面、截图、媒体转换和提交检查。

## 构建

在对应原生平台运行以下命令。输出目录必须尚不存在。

```sh
npm ci --include=optional
npm run build:runtime
npm run test:runtime -- release-build/<系统>-<架构>
node scripts/release/test-install.mjs release-build/<系统>-<架构>
```

构建器需要 curl、tar、可用的编译工具链，以及 GitHub、PyPI、npm 和 Playwright CDN 网络。CPython 下载地址和 SHA256 固定在 python-sources.json。Python 直接依赖固定在 requirements.txt，安装报告记录实际获取的传递依赖和哈希。媒体使用固定的 ffmpeg-ffprobe-static 6.1.1，需支持视频准备所用的 fpsmax 参数。媒体 npm 依赖的锁文件和原始版权说明保留在运行包中。传递依赖尚未全部做成逐平台锁文件，因此不同日期的构建不保证逐字节可复现。

这些下载和编译只在发布构建机上发生。平台包提供文件校验清单，creator runtime verify 实际计算哈希。它检查文件完整性，不能替代 npm 发布者身份、软件来源和第三方合规审核。

test-install.mjs 会分别打包主包和平台包，在独立目录执行 npm 安装，再关闭用户 Python 配置并限制 PATH，验证包发现、校验、诊断、1600×900 截图和 prepare。不会上传课件，也不会改用户的安装意愿。

## 发布流程

.github/workflows/runtime.yml 在五个平台构建并上传本次工作流的 npm tarball 产物，不会自动发布。

1. 同步主包版本、optionalDependencies 与 package-lock.json。平台构建器读取主包版本。
2. 在每个平台通过构建、源码测试和安装包测试，检查 install-test.json。
3. 审阅内置 Python、Chromium、FFmpeg 和第三方包的许可证、来源、对应源码提供及再分发要求。FFmpeg 的平台构建可能启用 GPL 编码器，需逐个核实，不能仅依据 npm 外层包的 license 字段判断。当前自动收集的 notices 不能替代这项工作。
4. 确认 npm scope、包名和账号权限。先发布同版本的平台包，再发布主包。主包的 optionalDependencies 尚不存在时，不得把它当作可用的一键安装发布。
5. 在干净机器通过 npm install -g creator-skill、creator runtime verify、creator doctor 和截图验收。

尚未执行 npm 发布，也没有建立自动上传或自动更新。

## 运行时选择

正常安装时 CLI 优先选择平台包。creator runtime status 显示实际来源，creator runtime verify 校验所有清单文件。运行包缺失时，已安装主包会明确报错。Git 克隆和完整源码 ZIP 解压目录都能使用系统 Python 3.10+。仅体验 demo 不需要 Python。

开发测试可通过 CREATOR_RUNTIME_DIR 指定平台包目录，通过 CREATOR_PYTHON 显式指定调试解释器。两者仅影响当前进程和子进程。使用调试解释器时，调用者负责相应依赖兼容性。

