# paperfigure-zjw 分支使用说明

该分支基于 `PaperFigure` 的 `4802983a1506c8b95135ce6c415e45b855fc3c43`，包含维护版本 `5.3.0+toolbar-dock.1`。冻结的 5.3.0 安装包和验收基线保留在原交付目录；本分支不修改其内容。

## 入口与范围

先阅读根目录 `SKILL.md`。矢量 PDF 的正式链路为：提取 → Agent 确认组件成员及层级 → 审核 → 导出 → `assemble-scene` → 术库 React 渲染。入口是 `scripts/paperfigure_components.py`；不得自行重排绘制顺序或跳过 Placement、paint_layers、绘制实例及覆盖验证。

- 正式 PDF 转换：[verified-pdf-pipeline.md](../references/integration/verified-pdf-pipeline.md)。
- 原生 React 安装：[shuku-react.md](../references/integration/shuku-react.md)。
- 当前选择和 Agent 编辑：[agent-editing.md](../references/integration/agent-editing.md)。
- HTML 保存与重开：[html-delivery.md](../references/integration/html-delivery.md)。
- 组件分组、素材库、跨页复用继续使用原 Groups/clipboard 引擎。

`modules/2efb22e9-a49b-4047-86d4-b417f0f425d3` 是现有 MOSS Figure 2 示例。场景和 SVG 字节沿用既有验证产物；分支准备不重新提取或生成图形。普通点击选择细组件，复杂编辑由现有 Agent 会话执行；分组粒度需 Agent 确认，部分箭头仍由多个底层绘制片段组成。

## 环境与预览

PDF 精确运行契约为 CPython 3.13.0；依赖按 `requirements.lock.txt` 安装。运行 `doctor` 会检查正式转换依赖版本。网页预览使用 Node.js 24+ 和 `player-preview/package-lock.json`。

源码仓库沿用原框架的 Shuku runtime 外部依赖，不将个人 `.local/` 或 `node_modules/` 放入 Git。准备已有 Shuku runtime（应含 `packages/course-runtime/react/index.ts`），在根目录执行：

```sh
python -m pip install -r requirements.lock.txt
npm --prefix player-preview ci
node scripts/preview_local.mjs --shuku-root /absolute/path/to/Shuku
```

该启动器在当前检出目录的 `_scratchpad/preview/` 生成本地目标配置，默认使用 5186 端口；必要时追加 `--port 5187`。Windows 路径使用正斜杠，例如 `--shuku-root D:/Projects/Shuku`。也可按 `player-preview/.env.example` 配置原 Vite 预览。

示例地址：`http://127.0.0.1:5186/?course=2efb22e9-a49b-4047-86d4-b417f0f425d3&view=ppt&page=5c76e8a1-32c1-44b0-80be-31481d52313a&mode=ppt`。

本机 Windows 大文件下载和上传遵循工作区代理设置；安装命令可按本机要求增加显式代理参数。

## 检查

```sh
python -B -X utf8 scripts/paperfigure_components.py doctor
python -B -X utf8 -m unittest discover -s scripts/component_extraction/tests
python -B -X utf8 -m unittest discover -s scripts/integration -p 'test_*.py'
node --test scripts/integration/test_picking.mjs scripts/integration/test_selection.mjs scripts/integration/test_shuku_agent.mjs
npm --prefix player-preview run typecheck
```

Windows 另运行 `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_skill_integrity.ps1`，核对 D16 历史、维护源码、原评估器边界和 Skill 链接。浏览器集成回归使用本机已安装 Chrome；它不会调用付费模型。

5.3.0 历史最终验收记录为 848 项通过、4 项原框架跳过，248 个历史案例导出状态一致，67 个历史组件像素一致。这些是历史验收结果，不等于在每个新环境自动通过。新检出应执行上述检查。

## 支持边界

保留原路径和绘制顺序，不等于任意倍率截图像素无损。5.3.0 的严格跨渲染器截图仍有失败项：MOSS 1.33 缩放 missing-dark 3.347459% 大于 2.5%；新增 Vector-B MAE 8.233707 大于 6。原阈值与失败状态保留。

部分复杂透明、遮罩、Pattern 等组合仍明确拒绝；轮廓文字不能冒充普通可编辑文本，嵌入字体可能缺少新字符。组件库及复用画布的历史 HTML 入口保留，未全部整合为当前术库页面按钮。主分支已有演进，本分支尚未合并 `main`，合并前需另行验证兼容性。
