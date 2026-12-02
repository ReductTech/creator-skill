# HTML 源码交付

术库内预览采用[原生 React 融合](shuku-react.md)，直接读取同一 scene；以下独立 HTML 用于离线编辑与交付，不嵌入术库页面。React 中保存的场景 JSON 可继续通过本工具生成独立 HTML。

PDF 路线继续使用原生提取、审核、export、catalogue、placement-example 和 library-page。组件库保留原 SVG 下载、去重索引及跨页复制。Groups 原画布的 JSON 导出/导入、组合素材保存保持。

需要一份可离线重新打开并继续编辑的 HTML 时，将画布导出的 `paperfigure-scene.json` 交给：

```sh
python scripts/paperfigure_html.py --scene paperfigure-scene.json --output editable.html
```

省略 `--scene` 可创建空白接收画布。它内联现有 Groups、clipboard、canvas 核心及 CSS，不维护第二套几何或分组实现。可从组件库跨页粘贴，然后点击「保存可编辑 HTML」。保存内容包含完整 scene、父子层级、原 SVG、Placement、资源及编辑代码；重新打开由原有 importState 校验并恢复。HTML 保存不会更新原 PDF 审核或素材库。

剪贴板仍受浏览器 secure-context、权限和手势限制，建议用 localhost 预览。仅将 JSON payload 送入 API 不能称为真实系统剪贴板测试。字体子集对新增字符、设备 hairline / 采样在倍率改变后的限制继续适用。

PNG / JPEG 路线按原 SKILL 进行视觉识别并实现 React / TSX / CSS / 内联 SVG。交付相应工程及可编辑 HTML。静态 HTML 可直接交付；React 页面须附源码及本地构建后的 HTML/JS/CSS，依赖需随源码打包说明。不能将整页截图或只保存播放器 DOM 当作可编辑源码。

`course.pack` 保持为图组源码打包入口。HTML 是额外交付能力，并不替代 PPT、Guide、React 工程或单图 PDF 导出。
