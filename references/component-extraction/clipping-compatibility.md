# D07/D08：原PDF裁剪依赖

所有Agent沿用既有export、export-all、replay及JSON作业接口；不新增模型专属逻辑。提供原PDF（可用--pdf指定搬家后的路径），SHA-256必须与原记录一致。旧记录先通过verify-record到新目录，不伪造生产环境或重新分组。

本轮保留原提取器、图元ID/指纹、审核、坐标、Placement、Groups和评分规则。只补充原先缺失的裁剪依赖：图片和普通文字接受完整路径裁剪链；原PDF的Tr=7文字轮廓裁剪约束后续绘制；Tr=4保留先绘制文字再在ET后生效的裁剪。q/Q、Form调用和多层裁剪的范围来自原PDF的原生SVG设备作用域，并严格对齐原bboxlog绘制序列及文字trace字形数量。没有从bbox猜裁剪，没有导入原生SVG的整页绘图或截图。

普通受裁剪文字仍输出可编辑text，复用原字体、字形恢复与定位。文字自身形成裁剪时使用原PDF渲染器取得的矢量字形轮廓，保存source_text、每个字形的原引用和位置矩阵，并归档原嵌入字体资源。此类裁剪依赖不伪装成可编辑文字；修改裁剪文字需在源PDF修改后重导出。没有嵌入字体的Base14使用原PDF渲染器的标准字体解析，Poppler可能使用不同替代字体，不能宣称两者字形完全一致。

manifest.json的clipping包含原PDF哈希/页面、依据、原生SVG摘要、来源W/Tr/ET操作ID、文字render mode、裁剪定义和primitive_clips映射。定义中的paths是矢量d、页面矩阵和clip_rule；导出时再映射到组件坐标，并命名到组件独立ID空间。裁剪依赖不是新的绘制成员，不改变paint order或重复渲染原语。原图元几何与component_svg_path保持原坐标约定，Placement继续由实际SVG计算。

几何clipPath按链求交，同一文字对象内的多个字形取并集；ET完成后才对后续绘制生效，q/Q恢复作用范围。质量核验会从原PDF重算裁剪，检查实际节点的祖先引用、定义几何、填充规则和矩阵，不仅相信manifest。

当前支持边界：

- 普通文字被路径裁剪、矢量字形裁剪、Tr=4填充并裁剪、Tr=7只裁剪已实测。
- 受裁剪描边文字Tr=1/2和裁剪文字Tr=5/6的准确笔画绘制属于未完成绘制能力，本轮明确拒绝CLIP_STROKED_TEXT_PAINT_UNSUPPORTED，不提前修复其他批次。
- 合并span跨越不同裁剪作用域时，拒绝CLIP_PRIMITIVE_SCOPE_AMBIGUOUS；不能只选其中一个作用域。
- 文字对象与可靠矢量字形裁剪不能对应、绘制序列不符、非矢量裁剪依赖或原PDF缺失时拒绝，不将未裁剪内容冒充成功。具体原因标识在原CLI的error.message，外层仍使用PROCESSING_FAILED及退出码2。
- D04设备网格与非保角零宽虚线限制全部保留。图片采样、Base14替代字体及透明组等既有差异仍按原RGB评分报告，不通过改坐标或调分消除。

```powershell
python scripts/paperfigure_components.py export --primitives verified/primitives.json --review review/component-review.json --component-id component-example --pdf original.pdf --output new-clipped-export
python scripts/paperfigure_components.py replay --primitives verified/primitives.json --review review/component-review.json --pdf original.pdf --output new-clipped-replay
```

若有hairline，仍按原--stroke-device-matrix声明实际设备网格，参见stroke-compatibility.md。新SVG哈希必须与新Placement配套，旧素材和保存组合不自动覆盖。

## 安装包哈希

package_component_engine.py每次构建同时更新engine.zip、engine-manifest.json和engine.zip.sha256。启动器核验三者一致才执行；所有冻结文件也逐个核验。完整ZIP的自身SHA在外置同名.sha256，内部SHA256SUMS验证内容，避免自引用。

## 规范和验证

[PyMuPDF Page.get_svg_image](https://pymupdf.readthedocs.io/en/latest/page.html)提供字形矢量轮廓；[W3C SVG裁剪语义](https://www.w3.org/TR/SVG11/masking.html)定义轮廓并集和裁剪交集。能力结论以本地原PDF、Poppler、MuPDF和Chrome inline/image实测为准。
