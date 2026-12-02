# D16 图片来源矩阵的数值校验

不修改原始图元坐标、审核、Placement或RGB规则。所有Agent使用同一导出接口和数据协议。

新增source_transform_verification记录每个原PDF Do操作的校验证据：独立读取原PDF对应图片实例，记录矩阵必须与原MuPDF实例精确相同；同时从实际cm、Form Matrix、q/Q、CropBox/UserUnit和图片Y翻转链推导binary32舍入区间。逐项加载、乘、加都保留向外的binary64边界及可能的binary32舍入结果，无固定pt或像素阈值。

不能只相信区间：即使修改只相差一个binary64 ulp，独立来源实例精确核验也会拒绝。错误PDF哈希、xref、来源序号、Do、真实平移、缩放、镜像仍拒绝。JSON完整精度往返保留原binary32值；已截短或跨读取器不匹配的历史记录不自动改写，沿用verify-record流程，不猜原生产环境。

图片单位方形的四角分别记录实际点、原PDF运算点、页面pt区间，以及页面、Figure及设备px的最大位移。仿射差映射为凸四边形，范数的最大值由顶点界定，覆盖整个图元；不是只比六个数字，也不使用固定SVG留白。device指标只描述声明figure_to_device_matrix下的误差，不作为放宽RGB像素门禁的额度。

D12已有original_ImageMask_Do来源恢复记录可能没有MuPDF图片信息条目。仅在原PDF本身是ImageMask、原Do匹配且记录矩阵与原PDF运算矩阵精确相等时，保留该既有原始来源路径；其位图位、Decode、颜色、Alpha、SVG绘制和合成审计均复用原D12。普通图片不能宣称此路径。

binary32区间是来源运算证据，不宣称所有平台浮点实现通用；当前锁定的MuPDF/环境和原记录仍受既有运行时协议核验。源缺失、未知inline、缩小和混合SMask等既有支持限制继续保留。采样的物理网格与浏览器真实CTM仍须实际检查，metadata正确不能代替渲染验证。

数学与实现依据：[MuPDF 1.28.2 geometry.h](https://github.com/ArtifexSoftware/mupdf/blob/1.28.2/include/mupdf/fitz/geometry.h)的float矩阵及[geometry.c](https://github.com/ArtifexSoftware/mupdf/blob/1.28.2/source/fitz/geometry.c)的矩阵乘加；区间及仿射顶点界为本次通用实现，不是修改PDF提取引擎。
