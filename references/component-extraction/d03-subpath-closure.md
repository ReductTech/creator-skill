# D03：子路径闭合语义

当前版本按原PDF SHA、页面及既有作用域/绘制操作关联，读取原始h、re和s/b/b*。每个子路径独立保留闭合状态；普通l返回起点不产生Z。S/B/B*不会隐式关闭描边，s/b/b*只关闭当前子路径；填充自身的隐式闭合不能冒充显式h。

优先复用已有pdf_operations与原PDF inventory，不改提取指纹、原始审核、Placement协议、Groups、素材身份或绘制顺序。实际坐标仍用原MuPDF归一化数据；仅在识别被合并的子路径时按来源操作对应回原有点，不用新坐标替换原几何。若对应含糊则拒绝，不靠像素拟合猜测。

geometry.json的subpath_closure记录操作来源和逐路径closed状态。缺可靠操作关联的旧记录不能从全局closePath还原全部h；没有该证明不代表闭合已核验，需以原PDF及现有verify-record流程检查，不伪造原环境。

BBox仅同步使用实际子路径状态，沿用D02极值/笔画包络。D01矩形方向规则保持；D01/D02与六箭头回归继续保护。新SVG哈希与真实视口由原Placement v1自动记录；旧素材、审核和保存组合不覆盖、不迁移。

独立验收须同时比较Poppler、MuPDF及浏览器inline/image；检查端点和闭合连接的真实像素，不能只数Z。

当前唯一维护源码仍以完整包source-location.json为准，位于D:/PaperFigure-Path-Winding-BBox-Fix/source/。新包source-snapshot仅为冻结分发快照。当前目录非Git工作区，不修改C盘历史Git仓库，不提交PR、不推送。
