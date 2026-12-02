# 自动配准与像素对比

在 creator-skill 根目录独立运行。该入口复用 PDF、HTML 提取器、Coordinate Normalizer 和现有 Element Matcher。规则从输入中的矩形框、文字、顺序和周围标签生成候选，框中心用于估计统一的正等比尺度与横纵平移。

~~~powershell
py scripts/visual_evaluation/run_auto_registration.py --pdf figure.pdf --page 1 --bbox 0,0,242,555 --html figure.html --selector svg --output new-auto-run
~~~

多页论文需要明确提供小于整页的 Figure 裁区。已裁剪单页 PDF 可以省略 bbox。HTML 容器可以是 SVG 或 HTML 元素。默认视口 1600×900、DPR 3、PDF 4 px/pt，允许显式配置。比较不同输入时应使用同一组配置和命令参数。

## 固定流程

1. 以现有 Figure 坐标体系建立粗坐标，仅供对象发现和初始 matcher 使用。
2. 合并同边界的填充与描边框，查找唯一包含的可见文字。文本多义或复杂嵌套时保留记录。
3. 从水平对齐的框推断列或轨道。比较标签序列、上方文字、相对次序和框形状。重复标签使用列内出现顺序、前后标签和原 matcher 证据核对。
4. 在 PDF Figure 的 3×3 网格中每格至多取 2 点，最多 18 点。点数随候选分布变化。
5. 用固定种子的两点模型做一致性检查，最小二乘精化支持的点。一个全图矩阵作用于全部像素。
6. 同时检查点数、横纵覆盖、网格覆盖和竞争变换。浏览器报告加载或脚本问题时，也输出待核验状态。
7. 通过后，用同一份配准图生成叠图、热力图和 RGB 分数。未被选为点或被列为离群点的内容仍参与像素差分。

所有数值阈值在 registration_config.json。每次输出包含配置内容和原配置 SHA-256。算法中没有 ResNet 标签、列名或六个手选点。

## 输出

| 文件 | 内容 |
| --- | --- |
| pdf_elements.json / html_elements.json | 原始元素、层级和 Figure 粗映射 |
| matches.json | 现有 matcher 的初始结果 |
| registration_candidates.json | 自动发现的框、列、上下文、候选、采用状态和所有残差 |
| correspondence-points.csv | 对应点、原始 ID、坐标和使用状态 |
| registration.json | 配准状态、全局矩阵、空间分布、一致性及 RGB 明细 |
| registration_config.json | 实际执行配置 |
| registration-report.md | 单次简报 |
| overlay-points.png / heatmap.png | 同一配准图对的带点叠图和热力图 |
| overlay-unmarked.png | 同一图对的等权叠图 |
| html-aligned.png / pdf-score-canvas.png / difference.png | 实际计分图和最大 RGB 通道差 |
| candidate-pairs.png | 待核验时的候选图，此时不输出像素评分 |

原始画布外出现的图内内容也会进入扩展后的 PDF 网格。像素分数沿用非白并集口径，N 是两张计分图中任一通道小于 255 的像素并集。每像素差 D 是三个 RGB 通道绝对差的最大值，分数为 100×(1−ΣD/(255N))。热力图把 D/255 作为红色透明度叠加到 PDF 上。

## 待核验与人工确认

当 registration.json 中 status 为 registration_pending_verification 时，查看候选图与表。人工确认文件应包括匹配输入的 source_sha256、target_sha256 和所选 pair_ids 数组。两个哈希从 registration.json 的 input_source 获取，pair_id 从候选表获取。再次运行并指定该文件与新输出目录。

~~~powershell
py scripts/visual_evaluation/run_auto_registration.py --pdf figure.pdf --page 1 --bbox 0,0,242,555 --html figure.html --selector svg --confirm-pairs confirmed-pairs.json --output human-confirmed-run
~~~

手工确认的点仍须一对一且能拟合正尺度，结果标为 manually_confirmed。

## 限制

当前优先识别能分解为“轴对齐矩形框＋唯一文字”的结构。规范化后内容完全相同的标签才成为中心配对候选。框中多行、多跨度文字、复杂曲线轮廓、找不到独立标签的图标和任意重排图形，可能需要核验。缺少区分性的标题或重复次数不一致时，程序会保留不确定候选。

一致性阈值只是配准的程序判据。它不能证明语义对应完全正确。源与目标的局部布局误差会保留。RGB 分数还受字体与线条光栅化、截图、逆采样和非白分母变化影响，渲染尺寸变化后不保证严格不变。

~~~powershell
py -m unittest scripts.visual_evaluation.tests.test_automatic_registration -v
~~~
