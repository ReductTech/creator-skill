# PDF 字体与文字兼容性 D13–D15

所有 Agent 使用原有导出、Placement、Groups 与 CLI，新增能力不要求调用者重写算法。

D13：原字体缺少 cmap 时，仅在原始 ToUnicode、Identity-H/V、CIDToGIDMap（含 PDF 定义的 Identity 默认）及实际字形追踪相互印证时补建浏览器 Unicode cmap。保留原字体字节与 GID、轮廓、度量，缺少语义映射时继续拒绝。未验证的 CID/CFF 编码不能猜测。

D14：根据原始 CTM、Tm、Tf、Tz 与实际字形原点恢复完整仿射矩阵，保留旋转、镜像、剪切、非均匀缩放和原始字符定位。geometry/manifest 的 text_rendering 记录来源状态、字符和矩阵；质量审计重新对照原 PDF 与实际 SVG。组件、来源实例及原始坐标身份不变。

D15：保留 Tr=1 描边和 Tr=2 逐字形先填充后描边。描边宽度属于 PDF 用户空间；兼容变换使用原生可编辑 SVG text 描边，其余已验证 SFNT 字形使用原始 GID 轮廓的矢量描边，仍保留文字、字体和原始字符记录。data-text-stroke-char 对应字符记录；修改轮廓模式文字后须重新导出描边，不能仅改 text 字符串。hairline 沿用 D04 声明的真实设备矩阵和限制。

明确边界：半透明 Tr=2 返回 TEXT_COMBINED_FILL_STROKE_ALPHA_UNSUPPORTED；半透明且 TK=true 的重叠字形返回 TEXT_KNOCKOUT_OVERLAP_UNSUPPORTED；Type3 描边、无可靠原字体轮廓的复杂描边明确拒绝。D08 文字裁剪边界和 D09 透明合成中的描边文字限制继续保留，不宣称所有文字组合均已支持。

评估沿用原 RGB 最大通道差、可见并集及分母规则，无评分口径修改。PDF 与浏览器字体抗锯齿、hinting 等差异须与几何错误分开判断。

规范依据：[Adobe PDF Reference 1.5](https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/pdfreference1.5_v6.pdf)，文字渲染模式、文字矩阵与 Text Knockout 章节。

源PDF未嵌入Base14字体时，没有原始FontFile可恢复；保留原字体声明及既有浏览器系统替代，并单独报告实际字体，不将其标为精确原始嵌入字形恢复。嵌入字体仍要求原始资源/GID几何与实际custom font核验。
