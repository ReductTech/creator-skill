> 本页说明此前D01/D02版本；其“闭合未修”说明不适用于当前D03版本，见d03-subpath-closure.md。

# V5.3 Path Winding / BBox Fix

本版只修复两件事：MuPDF re 矩形与其他子路径的相对绕向，以及独立 SVG 的安全视口。

- re 的 orientation=+1 在归一化 y 向下的坐标中应为负有符号面积。填充和 clip 共用同一通用路径编码；保留原 nonzero/evenodd，不删路径，不将重叠路径强行合并。
- 视口不再只信任上游 rect。按实际输出的线段、四边形和三次曲线极值计算几何范围，加入当前 SVG 描边、端点和 miter 的保守包络，并保留原图画布裁剪。只扩展已有 viewBox，不缩小视口，不平移源几何。数值/抗锯齿 guard 与真实几何计算分开。
- 原审核、图元编号、组件 ID、来源实例 ID、成员、paint order、源 bbox 和坐标矩阵保留。原始记录不修改。Placement v1 的代码和协议不变；新导出根据实际 SVG 刷新 svg_viewBox、axis_aligned_viewport、figure_viewport_bbox、svg_sha256。将旧哈希/旧视口贴到新 SVG 会被正常核验拒绝。
- 字体、SMask、Alpha、素材去重、Groups、剪贴板及 RGB 评分规则未修改。显式 PDF miterlimit、hairline、子路径闭合、复杂透明组及完整文字变换等其他审计问题没有在本版提前修复。
- 验证须同时看独立 PDF、SVG inline 和 SVG image。inline overflow 可掩盖原生 SVG 图片视口裁切。不得只看到内联图正常就宣称独立组件完整。

统一调用入口不变：先 doctor，再按原审核 export；使用新导出的 Placement。原历史组件和保存素材不会被自动覆盖或迁移。任何 Agent 使用相同文件协议和 CLI，不依赖特定模型服务。

本地交付的 source-location.json 指向 D 盘唯一维护源码；Skill assets 中 engine.zip 是该源码的冻结快照，运行缓存仅由其哈希展开，不维护第二套实现。

本包保留原14份历史作业模板，旧数据完整保存在完整交付的 baseline/Original-Stable-Full.zip，不能假装旧数据已迁移为新结果。新增 jobs/14-path-bbox-arrow.json 使用本轮实际新提取与原审核，模板输出 NEW 路径尚未生成；修改 parameters 输入/组件ID/输出即可用于其他PDF。实际JSON作业验证记录在 results/job14-test-arrow。
