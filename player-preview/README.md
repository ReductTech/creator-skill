# 术库本地预览

Creator Skill 内置 Shuku 的播放器、播放入口和课程运行时。可从课程目录查看制作中的页面、翻页、讲稿和全屏放映。安装本仓库的 Node 依赖后即可本地使用。课件使用随包提供的官网 esbuild-wasm 编译器快照，固定 shuku-react-v1 依赖和 IIFE 输出；不再运行 Vite。

## 快速开始

需要 **Node.js 24+**（含 npm）。在 Creator Skill 根目录执行：

```powershell
npm run setup
npm start -- --demo
```

打开终端显示的本地地址，在列表中播放入门课件。默认从 5174 开始寻找可用端口。要指定固定端口，可加上 `--port 5175`。终端保持运行，按 `Ctrl+C` 停止。

先看播放器本身，可打开 [交互演示](http://127.0.0.1:5174/?demo=1)，体验按钮、方向键、大纲与全屏，不需要后端服务。

问卷与调研的界面效果可打开 [问卷演示](http://127.0.0.1:5174/?demo=survey)，包含图片投票、综合问卷、表格量表与管理者统计。使用本地示例数据，刷新后恢复初始状态，不连接数据库，也不模拟真实登录或线上提交。

[标准问卷控件预览](http://127.0.0.1:5174/?demo=survey-template) 使用随仓库提供的 Shuku 标准模板。实现入口在 `preview/survey-template-demo.tsx`。这两项演示仅用于[旧问卷](../references/design/legacy-surveys.md)。新课件收集数据见[演示埋点](../references/design/surveys.md)，离线预览不能正式提交。

修改源码后检测文件变化，在浏览器 Worker 中重新编译。编译或启动失败会明确报错，不显示静态图片兜底，未通过时不提供发布入口。拉取了依赖更新后，在仓库根目录重新运行 `npm run setup`。

## 在页面上批注

在自己的工程中打开 PPT，先操作到目标状态，点击右上角「批注」。拖出矩形，输入说明，或再选箭头指出方向。按 Enter 保存，点击「退出批注」恢复页面操作。「本页批注」可以打开历史记录和已处理项的前后图。详见[批注命令](../references/creator-cli.md#读取批注与对照)。

## 查看自己的课件

在 Creator Skill 根目录运行：

```bash
npm run new -- ../my-course
npm start -- --project ../my-course
```

新工程会获得课件和页面的新 UUID 及默认 Shared。已有工程直接用 `npm start -- --project "<工程目录>"` 预览。支持 `modules/<课程UUID>/outlines.json` 和平铺 `<课程UUID>/outlines.json` 两种布局。课件源码与素材保留在目标工程，不搬进播放器目录；与官网 ZIP 导入一致，使用快照中的平台默认风格，不将本地 shared 作为替代平台源码。

预览使用内置的官网工具链快照。维护者需要更新到另一份 Shuku 源码时，从 Skill 根目录运行：

```powershell
npm run sync:platform -- "D:/Projects/Shuku"
```

工具链来源和哈希记录在 platform/provenance.json，启动前逐文件校验。--standalone 参数为兼容既有调用保留，始终使用随包快照。AI 评阅、模型、GPU 和在线问卷提交需要对应平台服务。

同步快照后重启预览，从课程列表选择“播放课件”或“课程导览”。只有大纲、没有实现入口的课程不能播放。深链接格式为：

```text
http://127.0.0.1:5174/?course=<课程UUID>&view=ppt&page=<页面UUID>
http://127.0.0.1:5174/?course=<课程UUID>&view=guide
```

`page` 可省略，不使用旧 `slide` 参数。Guide 使用与 TSX 文件名同名的命名导出，PPT 入口导出 `deck`，与当前 Shuku 保持一致。

## 发布到术库

课程预览顶部保留「全屏放映」「发布到术库」。左侧大纲和底部讲稿可继续使用。点击发布后，Creator Skill 用`creator prepare` 打包当前课程，并在浏览器打开术库创作页。支持交接的术库创作页会在登录后带入 ZIP，作者在预审页确认上传，随后按术库的构建、审核和发布流程处理。也可在预览弹窗下载 ZIP。

本地对接测试可在 `.env.local` 设置 `CREATOR_SKILL_SHUKU_ORIGIN`。默认地址是 `https://shuku.reduct.cn`。

## 检查与构建

```powershell
npm --prefix player-preview run typecheck
npm --prefix player-preview run build
```

类型检查覆盖播放器与预览入口；播放器库构建结果为 `dist/index.js`、类型声明和 `dist/style.css`。这不是课程发布包，也不是可直接部署的课程网站；课程源码 ZIP 通过 [creator pack](../references/engineering/delivery.md) 交付。

提交时保留 `src/`、`preview/`、`scripts/`、配置、`.env.example` 和 `package-lock.json`。已忽略 `node_modules/`、`dist/`、`.npm-cache/`、TypeScript 缓存、日志和本地环境文件。已有本地构建可以保留，Git 不会将它们纳入新提交。

## 常见问题

- **列表为空**：检查目标路径、课程 UUID 目录与 `outlines.json`；新增课程目录或修改配置后重启预览。
- **工具链缺失或损坏**：重新获取完整 Skill 安装包，或由维护者通过 sync:platform 从可信 Shuku 源码重新同步；不回退其他编译器。
- **素材加载失败**：素材放在课程 `assets/`，通过单参数 `moduleAssetUrl('真实相对路径')` 读取。
- **模型、评阅、训练不可用**：这些功能通过术库宿主 RPC 调用服务，要在 Shuku 学习页面验证；本地预览不模拟登录、GPU 或云端返回。
- **预览正常是否代表官网可用**：本地已使用同款编译和沙箱规则，但仍须核对工具链版本，并验证上传接收、版本资源清单和权限；本地不会模拟 OSS 或数据库。

`src/` 为播放器外壳；platform/ 是从 Shuku 实际实现同步的官网编译器、平台源码、固定依赖和隔离预览框架。外壳使用 Node esbuild 打包，由 Node HTTP 提供文件服务；课件使用浏览器 esbuild-wasm 编译。provenance.json 保留来源与产物哈希。当前随包样式中的 LessonFooter 和 PageRating 包含本地页面评分修正，记录在 localStyleUpdates。同步上游快照后运行评分隔离测试，确认上游版本已包含相同修正。
