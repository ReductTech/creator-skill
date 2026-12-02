# PaperFigure Element Evaluator

独立命令行工具。输入 PDF 中的 Figure 区域和实际渲染的 HTML、SVG 或 React 页面，提取并比较元素级几何数据。运行不需要 LLM。

## Windows 用法

在 `creator-skill` 仓库根目录运行。示例用 Windows Python 启动器 `py`，也可使用环境中的 `python`。

```powershell
py -m pip install --proxy http://127.0.0.1:17997 -r scripts/visual_evaluation/requirements.txt
```

浏览器会依次尝试 Playwright 的 Chromium、本机 Chrome 和本机 Edge。缺少这三者时，可使用同一个代理入口安装 Chromium。

```powershell
$env:HTTPS_PROXY = 'http://127.0.0.1:17997'
py -m playwright install chromium
```

```powershell
py scripts/visual_evaluation/run_evaluation.py --pdf paper.pdf --page 4 --bbox 50,100,550,900 --html figure.html --selector "#figure" --output evaluation
```

- `--page` 从 1 开始。多页 PDF 的评估需要填写小于页界的 `--bbox`。已裁成 Figure 的单页 PDF 可省略 `--bbox`。
- `--html` 接受本地 HTML、独立 SVG 和 HTTP(S) URL。React 输入使用浏览器可访问的开发服务 URL，或已构建的 HTML 入口。加载本地文件时可读取同一目录树中的相对资源。
- `--selector` 指定唯一的 Figure 容器，截图以该元素的轴对齐包围盒裁切。省略时，普通页面使用整个文档，独立 SVG 使用根 SVG。异步应用可用 `--wait-for` 等待代表渲染完成的可见元素。
- `--viewport` 默认 `1600x900`，`--device-scale-factor` 默认 1，`--timeout-ms` 默认 30000。Figure 尺寸由输入和浏览器布局决定。
- `--output` 指定新目录。运行成功后发布整套产物。

也可单独调用提取器。

```powershell
py scripts/visual_evaluation/pdf_extractor.py --pdf paper.pdf --page 4 --bbox 50,100,550,900 --output pdf_extraction
py scripts/visual_evaluation/html_extractor.py --html figure.html --selector "#figure" --output html_extraction
```

## 产物与坐标

| 文件 | 内容 |
| --- | --- |
| `pdf_elements.json` | 原生 PDF 绘图指令、字形与图片位置，含稳定 ID、来源和可获得的绘制顺序 |
| `html_elements.json` | Chromium 中的 DOM 和 SVG 元素，含原始属性、可见性、层级、局部和屏幕坐标 |
| `matches.json` | 匹配置信度、基数、候选以及缺失、额外和不确定项 |
| `geometry_report.json` | 逐元素或逐组指标、PDF Figure pt 差值、原始数据、区域统计和连接关系 |
| `element_inspector.html` | 离线元素检查面板。搜索元素 ID 或文字，在 PDF Figure 坐标上叠合边界框，并查看原始坐标、转换矩阵和留白 |
| `original.png` / `rendered.png` | PDF 裁区和实际浏览器截图 |
| `source.svg` | 有可转换矢量内容时导出，来源为 PyMuPDF 的 PDF 转 SVG |
| `pdf_images/` | PDF 嵌入图片及可提取的软遮罩 |

PDF 的 `--bbox` 为 PyMuPDF 未旋转 CropBox 相对坐标，单位 pt，左上为原点，向右和向下为正，格式为 `x0,y0,x1,y1`。超出页面的部分裁到 CropBox。报告保留 MediaBox、CropBox、页旋转和坐标矩阵。比较前用页旋转矩阵将 PDF 元素和裁区一起转换到显示方向。

评估坐标以**旋转后的 PDF Figure 左上角为 `(0, 0)`**，单位为 pt。浏览器原始 `bbox` 使用文档 CSS px，`screen_bbox` 使用视口 CSS px，SVG 另保留局部坐标、viewBox 坐标和屏幕矩阵。选择 HTML 容器时以该容器边界为基准。选择有 viewBox 的 SVG 时，以浏览器变换矩阵投影后的 viewBox 为基准。SVG viewport 的额外留白仍作为单独数据记录。DPR 用于截图像素换算。

目标到 PDF Figure 的转换使用 `min(PDF宽 / 目标宽, PDF高 / 目标高)` 和居中平移。原始渲染中的实际宽高比例及拉伸会保留在转换后的元素几何中。`figure_coordinates` 保存转换后的边界框、路径和可用的局部矩阵。`figure.normalization` 保存原坐标到 Figure 的矩阵、等比例系数、原始画布宽高比和差值、放置留白、SVG viewport 留白及图元边界留白差。图元留白依据可比较图元的可见包围盒估算。匹配和计分字段使用同一 PDF Figure 的宽高或对角线表示无量纲差值。区域取 `data-region`，否则取 PDF Figure 九宫格区域。

可选 `--anchors anchors.json` 接受元素 ID 对列表，例如 `[{"source_element_id":"pdf-000001","target_element_id":"html-000002"}]`。报告在转换后计算锚点中心残差，矩阵和匹配均独立于锚点。

## 匹配与计分

一对一匹配使用 SciPy 的线性指派算法，结合位置、尺寸、类型、绘制属性、文字、区域和层级。拆分与合并检查空间接触、联合范围与轮廓覆盖，也识别几何重合的互补填充与描边。候选接近或置信度不足时记录 `uncertain`。

位置误差为四条包围盒边界偏移的均方根，中心距离和尺寸误差为欧氏距离。形状相似度使用等比缩放、居中后的双向 Chamfer 距离。路径相似度与边缘相似度使用原位采样轮廓的距离和容差覆盖率。颜色使用白底合成后的 Lab ΔE76，并单独报告前景 ΔE76 与 alpha 差异。文字指标基于原文、归一化字号及包围盒。连接关系通过有方向证据的箭头和可唯一定位的模块判断。

区域与全图评分均为有分值的匹配行的平均值。每行平均该行可计算的评分分量。分组匹配使用组合包围盒和轮廓。缺失、额外和不确定项有独立统计，`not_evaluated` 指标按缺省处理。分数与匹配置信度为启发式指标。

## 已知限制

- PDF 的矢量裁剪使用 PyMuPDF 原始裁剪记录和 scissor 范围。复杂裁剪、透明组、图像裁剪和像素遮挡只能部分还原。PDF 图片流在提取接口可用时保存，内联图像可能由 PyMuPDF 重新编码。
- 浏览器层可报告 `<use>`、Canvas、视频和 iframe 的外部元素。实例化内部图元、Canvas 绘制指令、iframe 或 Shadow DOM 里的节点以及 CSS 伪元素目前不参与逐图元比较。渐变、滤镜、遮罩和非固色描边的部分指标会被标为不可评估。
- SVG 路径使用浏览器采样，曲线与强变换后的轴对齐边界存在近似误差。浏览器的子像素取整、字形测量和响应式重排可能带来与视口有关的差异。
- 拆分与合并面向紧邻的两到三个部件。连接推断支持 SVG marker 和可识别的端点箭头。复杂曲线箭头、遮挡或重复模块附近的连接可能无法建立可靠对应。

## 自动化测试

```powershell
py -m unittest discover -s scripts/visual_evaluation/tests -p 'test_*.py' -v
py scripts/tools.py check.skill
```

自动选点与配准的独立入口和可靠性规则见 [自动配准说明](AUTOMATIC_REGISTRATION.md)。
