# V5.3 SMask 与重复 Form 补修

算法仅在唯一维护源码中修改。分发包和源码快照由该源码冻结生成；不要在缓存中修算法。旧 V5.3 包保留。

## 图片导出与审计

含 mask_xref / mask_file 的图元必须核对原 PDF 的 SHA-256、Image 与 SMask 资源引用和归档遮罩。导出器在独立 PDF 中调用原 Image XObject 一次，由 MuPDF 处理 Decode、Matte、尺寸采样及 JPX 内嵌 Alpha，PNG 编码负责把预乘像素转换为浏览器使用的数据。不能用“存在 Alpha 通道”推断已经应用 SMask，也不能猜测覆盖或相乘。

普通 RGB/RGBA 无遮罩图片保留原文件。缺失、无效遮罩、未知来源、非 DeviceGray SMask，以及缺少原资源作用域的命名图像颜色空间等无法安全恢复的情况明确失败，不静默省略。质量审计独立读取原资源，比较 RGBA、尺寸和资源完整性；image_mask_errors 非空时 style_fidelity=mismatch。此字段向后兼容，原字段保留。PDF 的图形状态软遮罩、复杂混合与非 DeviceGray SMask 不在本次新增支持范围内。

代表素材、下载和剪贴板均复制实际独立 SVG，透明度无需页面 CSS 修补。检查时在透明、棋盘格、白色和深色背景下查看实际导出 SVG。

## 重复 Form

原几何规则不变：1/4096 pt、描边闭合、混合 nonzero 相对绕向及 complete-link 保护继续有效。仅对原几何通道拒绝的矢量增加严格来源证明：同一 PDF SHA-256、Form xref/generation、解码流、资源依赖、对应绘制操作、有效样式和状态一致；凸裁剪须包含完整绘制边界；原始遍历、闭合和绕向不规范化，仍按原容差比较几何。背景相关混合、透明状态等未证明情况保留原定义。

归并只改变库索引，原组件、图元 ID、成员、坐标、矩阵、绘制顺序与回放不使用代表素材替代。证明与拒绝原因保存在实例 descriptor.form_identity 中。

## 非视觉审核

没有使用图像视觉输入的决定使用 decision_method=agent_structured 并明确 visual_input_used=false。仍须填写 PDF 图元、字体、坐标、资源、绘制顺序等证据，保留语义不确定事项；这不等于人工审查通过。原历史审核保留，新副本只更正来源元数据。

## 运行

先 doctor；读取旧记录先 verify-record 到新目录，再沿用原 review 的冻结成员导出、catalogue、replay、quality。原 PDF 搬家时 export/verify-record 通过 --pdf 指定同 SHA-256 文件。依赖和数据内核版本约束继续使用 runtime-contract.json；本次补修身份由源码树及 engine.zip 哈希区分。

新增单元测试为 test_pdf_image_masks.py、test_pdf_form_reuse.py 及结构化审核测试。以实际 unittest 输出为准。修改后使用 package_component_engine.py 冻结并检查源码/ZIP/快照哈希相同，评估器必须保持原哈希。
