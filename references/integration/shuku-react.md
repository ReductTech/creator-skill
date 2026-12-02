# PDF 组件与术库 React 融合

PDF 经过[正式转换入口](verified-pdf-pipeline.md)的原生提取、审核、组件导出及 `assemble-scene` 后，以带组装凭据的 `paperfigure-scene-v1` 作为渲染边界。React 页面直接渲染 scene 中的叶组件，不嵌套整个 HTML 编辑器，不测量或裁剪编辑器网页，不按论文名称选择实现。

## 接入现有图组

```sh
python scripts/paperfigure_shuku.py --module modules/<图组UUID> --scene <paperfigure-scene.json>
```

目标必须已有 `outlines.json`。工具只安装 `components/paperfigure/` 和 `assets/paperfigure.scene.json`，不重建页面、不改身份、不推断分组。已有安装用 `--update`，工具先将旧适配器和 scene 备份至目标模块 `_scratchpad/paperfigure-history/`。

页面使用现有 SceneDeck/Guide 入口，内部引入：

```tsx
import { PaperFigure } from '../../components/paperfigure/PaperFigure';
const src = new URL('../../assets/paperfigure.scene.json', import.meta.url).href;
export function FigurePage() {
  return <PaperFigure src={src} title="论文图" />;
}
```

也可传 `scene={state}`。宿主需给组件确定的宽高；SceneDeck 使用原版 1600×900 画布，Guide 可设 `aspect-ratio:1600/900`。`editable={false}` 关闭编辑入口；`onChange(scene)` 提供完整场景快照，`onReady(store)` 可用于宿主集成。不要在 `onChange` 中把输出无条件回传为新的输入 `scene`，以免重新导入。

## 数据与显示

- 原 scene 文件按字节复制。原 SVG、资产哈希、Placement、节点 ID、来源、绘制顺序、层级与仿射矩阵均保留。适合画布只改变相机，不改图元坐标，也不放大字体或重绘路径。
- 各叶组件按 `paint_rank` 顺序渲染一次；组合只表达层级，不额外绘制父图。完整 SVG 放入独立 Shadow DOM，避免全局 CSS、重复 ID、裁剪路径和遮罩引用冲突。SVG 仍可检查到路径、文字与图片节点。
- 字体按资产及子集命名，通过 FontFace 加载至 document.fonts。只改显示副本的引用，原 SVG 字节不变。图片和字体解码失败显示错误，不宣称资源就绪。
- 导入校验 scene、原资产 SHA-256、viewBox、静态 SVG 资源闭包、组合定义及 PDF 组装凭据。初始 scene 对照完整 Placement、paint_layers、覆盖及父子关系；用户修改后保留原始创建证据并标记 edited。坏数据拒绝导入并保留当前场景。
- 保留源 SVG 显式 overflow；无显式设置时保持独立 SVG 的 visible 默认值。原 PDF 的 clipPath 和 Figure 视口边界继续生效，不添加局部隐藏裁剪。
- HTML 布局会对分数宽高取整。外层显示 SVG 按 ResizeObserver 的实际内容尺寸建立单位映射；内部保留源 viewBox、坐标和裁剪，防止小组件被额外缩放。填满宿主的样式只作用于外层显示 SVG，不覆盖原 SVG 内嵌套 viewport 的尺寸。此处理只作用于显示副本，不改 scene、资产字节或 Placement。
- Groups 操作及剪贴板编码复用冻结引擎；随图组复制的两份 JS 是原源码的原样交付副本，工具记录其哈希，不维护另一套分组算法。

## 编辑与复用

交互以[Agent 驱动的选择与编辑](agent-editing.md)为准：默认不显示编辑器工具栏和右侧面板，用户直接点击组件，再在已有 Agent 会话中提出修改要求。以下管理功能保留为内部能力，不作为默认用户操作流程。

现有 React 管理面板保留选择、多选、框选、拖动、组合/取消组合、整体缩放、恢复创建时布局、重命名、删除、撤销/重做等功能；只有 Agent 明确调用 `management` 时临时显示。正常展示中选择始终启用，拖动不直接改变布局，编辑通过 Agent 工具完成。

组件库的 v1 单组件和 v2 组合剪贴板均可粘贴；旋转或镜像单组件复制时用单叶 v2 组合保留仿射矩阵。组合素材可保存在当前场景及本地素材库、导出/导入独立素材 JSON，再跨页复用。浏览器禁止剪贴板访问时仍显示明确失败信息，可用 JSON 导入/导出。

完整 JSON 的保存/导入能力保留给 Agent；预览工作副本自动保存在目标工程 `_scratchpad/agent-preview/` 并在刷新后恢复。要生成独立、离线可编辑 HTML，仍用 `paperfigure_html.py --scene <保存的JSON> --output <新HTML>`。旧 HTML 路线和历史测试产物保持，正式术库页面不再加载它。

此适配不修改 D16 的 PDF 支持范围，不补字、不猜分组、不修改实验数据，也不恢复原本缺失或错误的图元。任意缩放下的设备 hairline 和采样限制仍适用。仅适配现有完整 scene，不把未审核的 PDF 候选自动组装成“确认组件”。

开发验收用 `scripts/integration/test_svg_viewport.py` 检查分数及非零 viewBox、不同缩放、嵌套 SVG 尺寸和显式裁剪。跨渲染器像素比较要同时记录截图尺寸、实际矩阵和字形来源；PDF 与浏览器的抗锯齿差异不等于源实例丢失，也不能用它掩盖实际坐标偏差或放宽原评分阈值。
