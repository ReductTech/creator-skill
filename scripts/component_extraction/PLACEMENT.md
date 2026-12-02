# 通用组件原位放置协议

导出组件现在同时提供 placement，并在 library.json 指向 assembly-plan.json。placement 位于 geometry.json、manifest.json、library.json 各组件以及 library-index.json 的来源实例和 assemblies 中。旧记录没有此字段时，不猜留白；先按现有 verify-record 流程核验原 PDF，然后沿用原审核重新导出到新目录。

## 坐标定义

协议为 paperfigure-placement-v1，字段单位为 pt。SVG 内部用户坐标、原图 Figure 局部坐标及 PDF 页面坐标是不同坐标系，分别由矩阵连接。矩阵按 SVG 六系数顺序 [a,b,c,d,e,f]，映射为 x'=a*x+c*y+e，y'=b*x+d*y+f。

- svg_viewBox：从实际 component.svg 解析的 [x,y,width,height]，包括非零/负原点及真实留白。
- figure_to_component_matrix：既有 geometry.json 中的准确矩阵。
- component_to_figure_matrix：其完整逆矩阵，不假设留白、旋转或缩放。
- axis_aligned_viewport：仅对正向、无旋转/斜切的映射提供 x/y/width/height。由逆矩阵映射真实 viewBox 得出，不是 figure_bbox，不是裁掉留白后的内容尺寸。镜像、旋转和斜切必须使用完整矩阵，不能用外包框代替变换。
- figure_bbox 是原成员内容范围；canvas.viewBox 是原图画布范围。canvas.page_to_figure_matrix 连接页面与原图局部坐标，保留页码和原 PDF SHA-256。
- verification 绑定实际 SVG SHA-256 与既有几何矩阵摘要，并记录仿射往返误差。实际文件或矩阵变化后必须重新核验。

在具有相同 Figure viewBox 的外层 SVG 内，轴对齐时可直接嵌套原 SVG，并使用 axis_aligned_viewport 的 x、y、width、height，保持其原 viewBox。通用情形：先用 g transform=component_to_figure_matrix，再嵌套源 SVG，设置 x=viewBox.x、y=viewBox.y、width=viewBox.width、height=viewBox.height、preserveAspectRatio=none。这使嵌套视口保持局部坐标一比一，然后执行完整仿射映射。

svg_root_overflow_policy 同时记录根 SVG 的原属性及独立文档默认值。嵌套时应保留原有显式 overflow；原文件没有显式设置时使用 visible，避免浏览器对嵌套 svg 的默认 hidden 新增局部裁剪。原 PDF 的 clipPath 和 Figure 边界裁剪保持，不扩展或移动几何。参见 [SVG 2 用户代理样式规则](https://www.w3.org/TR/SVG/styling.html#UAStyleSheet)。

所有嵌套数字均为外层 SVG 用户坐标。CSS px 只由最外层画布决定；外层若声明 pt，原生 CSS 为 96/72 px/pt。不能对每个组件再乘一次 96/72，也不能把 width="37pt" 原样用于已经设好 Figure 用户坐标的嵌套 SVG 视口。

## 素材与来源实例

source_instance_id 对应原组件实例，asset_id/variant_id 仅在 catalogue 分组后补齐。每个来源实例的 placement 指向自己的 original_svg，不能将代表定义的位置、尺寸或留白用于所有实例。即便几何只相差容差内的浮点值，精确重建仍使用实例原 SVG；去重规则及代表 SVG 保持原逻辑。

## 成员覆盖与绘制顺序

完整组件 SVG 包含自身与全部后代。source_primitive_ids 说明实际渲染的子树成员，direct_primitive_ids 说明该组件直接拥有的成员，paint_sequence 保留逐图元顺序。父组件可能直接持有外框或背景；只渲染叶子会漏掉它们。同时渲染完整父 SVG 和子 SVG 则会重复。

assembly-plan.json 提供明确 component_tree、placements、expected_primitive_ids 和 paint_layers。paint_layers 每项只选择一个原图元，并引用原拥有者的准确 placement 和实例 SVG；不重新分组。选择时保留原 SVG 的 defs、字体、图片、裁剪、祖先组和局部变换，移除其余绘制成员。内部 ID 用已有 namespaceSVG 工具隔离。最终校验实际 DOM 中每个 expected ID 恰好出现一次。

atomic_direct_member_candidates 只供理解直接成员覆盖；存在组件间交错时 atomic_component_assembly 明确标记 unsafe_interleaved_or_missing_order，不能用一个 z-index 宣称保留全局顺序。默认参考示例使用逐图元 paint_layers，保持原导出器的顺序规则。缺少 paint_order 时示例拒绝声称恢复；记录顺序本身未证明的部分及旧 PDF 透明组/混合近似限制继续保留。不得删除原路径、强行合并组件或替换代表几何来消除重线。

not_rendered_eligible_primitive_ids 显式列出原记录中未被本次审核/导出选择的图元，不能自动确认或悄悄计为已覆盖。member_coverage 只对明确的已导出成员做一次且完整核验，figure_coverage_status 另报整图覆盖范围。

nonpainting_primitive_ids 仅记录实际 SVG 中由既有字体链路导出的 nonpainting-layout-whitespace 空白元数据组，且组内只有 g/desc，没有绘制元素。这些排版间隔保留成员覆盖和原来的 null 顺序，不编造绘制操作；paint_layers 标记 paint_role=nonpainting_layout_metadata，不因它们阻止组装。任何可见图元缺少 paint_order 仍报告未核验并拒绝参考组装。该分类随实际 SVG 哈希和内容一起核验，不能只凭文字内容为空格就豁免。

## 通用调用示例

从 creator-paper 根目录执行：

```text
python scripts/paperfigure_components.py placement-example --library ../CASE/component-library/library.json --output ../CASE/placement-example
```

JSON 作业同样支持 action=placement-example，parameters 为 library 和 output，路径相对作业文件。示例只消费既有明确清单，不推断语义或开发交互编辑器。浏览器打开 assembly.html，等待 window.placementAssembly.status 为 verified，再查看 rendered_primitive_ids 和 member_coverage。文件生成成功不等于浏览器渲染已通过。

实现位于唯一维护源码 component_placement.py；examples/assemble_placement.py 是轻量协议消费者，不包含新的坐标算法、提取或分组。它复用原 clipboard namespaceSVG 隔离资源引用，不改变复制粘贴行为。
