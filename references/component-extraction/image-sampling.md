# PDF Image Interpolate：D16采样协议与支持范围

所有Agent继续使用相同PDF组件、Placement、Groups、SVG和导出接口。原提取、裁剪、坐标和RGB评分不变。

geometry.primitives[].image_sampling及manifest.image_sampling记录原始PDF SHA、Image XObject xref、Do操作ID、源Interpolate（显式boolean或PDF默认false）、源像素尺寸、原页面图片矩阵、目标figure-to-device矩阵、每源样本最小设备像素倍率及实际策略。source_size单位为原图像像素，page_image_matrix把图片单位方形映到原PDF页面pt；figure_to_device_matrix把figure pt映到物理设备px，不把CSS px与pt重复换算。

原PDF及Do/CTM/源对象核验后，false且在声明设备网格中所有主方向均放大时，对普通SVG image写标准image-rendering=crisp-edges；实际字体、路径和图片字节不变。真实true保持现有auto策略，其插值算法由PDF/浏览器实现决定，不承诺与另一渲染器完全相同。

缩小、颜色与SMask采样不一致、mask尺寸不同、未知inline来源及无源文件等情况明确标为limited并保留既有auto，不能声称精确无插值还原。Stencil复用D12现有Decode/画刷/采样实现，不另造一套。没有把false一律改成固定像素宽度，也没有预缩放PNG或改原SVG资源迎合评分。

采样倍率使用完整仿射矩阵的最小奇异值，支持非均匀缩放、旋转、剪切和镜像。目标设备矩阵复用原导出参数stroke_device_matrix（CLI --stroke-device-matrix；它是figure pt到设备px的矩阵）。默认沿用原96dpi设备定义；已知坐标评估按实际网格显式传入，例如4px/pt为[4,0,0,4,0,0]。这不是固定DPI分支。

SVG后续整体缩放、改变DPR或画布CSS映射时，原采样验证上下文失效，应核验新实际矩阵并重新导出/评估。不能仅凭metadata正确就认定任意HTML采样正确。浏览器需实际支持crisp-edges，其他浏览器未实测时标待验证。图片外缘抗锯齿、PDF扫描转换和SVG-as-image封装仍可有像素差异。

规范：[Adobe PDF Reference 1.5](https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/pdfreference1.5_v6.pdf) 的Image Interpolation；[W3C CSS Images 3](https://www.w3.org/TR/css-images-3/#the-image-rendering)。不规定RGB目标分数，不改计分并集、分母或越界规则。

source_pdf_to_image_page_matrix是仅用于图片来源核验的原PDF坐标→未旋转有效CropBox页面pt矩阵，由真实CropBox/MediaBox/UserUnit计算。它不替代或改写现有Placement、page_to_figure_matrix或提取记录；PDF页面旋转由既有原图坐标映射处理。


D16来源矩阵验证及历史精度处理见[数值校验规则](image-precision.md)。
