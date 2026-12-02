# 本地集成基线

维护版已晋升为 5.3.0 绘制实例完整性修复，正式入口及约束见[转换流程](verified-pdf-pipeline.md)。以下 D16 内容是保留的历史基线；`d16-source-lock.json` 不改写，原 136 文件保存在 `assets/component-extraction/history/d16-engine.zip`，原 ZIP SHA-256 不变。当前维护源码单独记录在 `maintained-source-lock.json`，完整性检查分别核验历史快照、当前源码和评估器边界，不能把本次修改仍宣称为 D16 源码字节未变。

原始 creator-paper：ReductTech/creator-skill，PaperFigure，4802983a1506c8b95135ce6c415e45b855fc3c43。D16：Numerical Validation Fix，冻结 ZIP SHA-256 为 3e6638842274add286393b736b191ada9c5936994fba30bbc5dac74f4bc0bebb。

集成前逐文件比较：D16 源码快照 136 文件，115 个原仓库没有，21 个与原仓库字节相同，没有公共源码冲突。只加入缺失文件，原 Shared、React、预览、PPT、Guide、打包与测试保留。逐文件锁定见 d16-source-lock.json。本轮没有引用 Automatic Refinement、Refinement Gate 或独立 Visual Evaluator 目录。

原评估器作为原有可选工具保留；不要求提取、编辑或 HTML 保存先运行视觉评估，不新增自动修正循环。

## D01–D16 及边界

- D01/D02 路径绕向及 bbox：[路径与视口](../component-extraction/path-winding-bbox-fix.md)。
- D03 子路径闭合：[闭合语义](../component-extraction/d03-subpath-closure.md)。
- D04–D06 描边、CTM 和设备 hairline：[描边兼容](../component-extraction/stroke-compatibility.md)。设备像素网格改变后需重新导出。
- D07/D08 图片与文字裁剪：[裁剪兼容](../component-extraction/clipping-compatibility.md)。不从 bbox 猜裁剪。
- D09–D12 SMask、混合、透明组、Stencil：[透明合成](../component-extraction/transparency-compositing.md)。Knockout 未验证组合明确拒绝。
- D13–D15 字体、文字仿射和描边：[字体文字](../component-extraction/font-text-compatibility.md)。缺字形或资源按明确限制处理。
- D16 图片采样及数值校验：[图片采样](../component-extraction/image-sampling.md)、[数值精度](../component-extraction/image-precision.md)。不泛化到任意倍率、DPR、缩小和混合 SMask。

PDF 原生渐变、Pattern、复杂透明/混合/遮罩不保证全部无损支持；原拒绝和限制不放宽。扫描 PDF 及位图内部没有原生路径。任意原生 SVG / HTML 节点还没有通用的完整资源闭包组件导出器，不能伪装成 PDF 图元提取成功。

安装包包含完整框架和原始源码；无需覆盖任何已有仓库。解压到新的 creator-paper 目录，按 doctor 检查当前运行环境。Python 精确版本由原 D16 契约控制，Node 预览为原项目的 24+，Groups Python 桥接沿用 22+ 的声明。
