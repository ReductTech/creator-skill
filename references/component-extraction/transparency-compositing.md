# PDF 透明合成：D09–D12

沿用统一 extract / verify-record / export / replay 入口，无模型专属接口。SVG 源码、资源和原始图元身份继续保留。渲染正确性须使用实际浏览器输出检查，不能仅检查元数据。

## 已知坐标、组作用域与资源

Placement v1 的坐标、单位及完整仿射矩阵不变。组件的 `compositing` 元数据补充来源 PDF 哈希、原始操作、透明组调用链、每个对象的状态、Form SMask 以及资源角色。原有审核和组件 ID 不替换。

Form SMask 使用原生 SVG mask 和原始矢量/位图资源：Alpha 使用透明度，Luminosity 使用已核验的灰度颜色。遮罩的设定时 CTM、Form Matrix、BBox、重用实例和作用域分别保留。多对象共享同一 PDF 遮罩时，每个绘制操作仍独立应用遮罩，不能把所有对象包成一个共用 SVG mask 组。

遮罩内部原始图元保留 ID，但放在 defs 中，标记 `soft-mask-dependency`；它们不应作为页面前景再次绘制。只选中遮罩依赖的组件可导出依赖定义，`dependency_only=true`，预览为空不代表丢失图元。

图片自身的 SMask/显式 Mask 按 PDF 规则覆盖当前 ExtGState 软遮罩；不将两份 Alpha 再乘一次。原 Image SMask 的恢复与审计入口继续复用。

透明 Form 的对象 Alpha 和调用者整体 Alpha 是不同层级：先完成组内部合成，再应用组 Alpha。保持 `transparency_groups`、原始顺序、Form BBox 裁剪和组隔离设置。Normal 模式的非孤立组与已验证的孤立组分别记录；不能用逐对象 Alpha 代替整体 Alpha。

## 混合模式与组装边界

标准 PDF BM 对应原生 CSS `mix-blend-mode`：Normal/Compatible、Multiply、Screen、Overlay、Darken、Lighten、ColorDodge、ColorBurn、HardLight、SoftLight、Difference、Exclusion、Hue、Saturation、Color、Luminosity。实际验证范围以本批测试和兼容性矩阵为准，不通过改色提高分数。

`backdrop_dependent_blends=true` 表示外观依赖同一 SVG 合成场景里的背景。独立 `<img>` 或 SVG image 的内部不能与外部 HTML 背景建立任意 PDF 混合关系。精确还原应使用完整父组件 SVG 或原序 replay 场景，保持原合成树和背景。

`assembly_requires_shared_group_boundaries=true` 时，不能将每个 primitive 单独提升到独立 SVG image 后宣称原图恢复。`partial_transparency_group_projection` 列出未包含的同组成员；独立子组件只是局部投影，不能据此宣称已恢复完整组。原 Placement/Groups 算法不自动重建这些 PDF 透明组。成员覆盖检查应区分 defs 依赖和可见绘制，同时保留父组件直接拥有的对象及交错 paint 顺序。

## Stencil ImageMask

直接读取原 ImageMask 的一位源数据和 Decode，生成位图 Alpha mask，使用当前绘图状态的原画笔颜色绘制可编辑 SVG rect。保留每个实例的 CTM、Alpha、颜色和原始资源。生成 Alpha 来自源位数据，不是 PDF 页面截图，不是黑白图翻色冒充透明语义。

MuPDF 图片清单漏报部分带 Alpha 的 Stencil 时，仅按原始 ImageMask Do/CTM 与设备绘制记录交叉核验后补齐缺失实例。已有图元 ID 和记录保持；证据不能唯一对应时明确拒绝，不通过 bbox 猜位置。

## 明确限制和失败

- Knockout Group 保留 `COMPOSITING_KNOCKOUT_UNSUPPORTED` 安全拒绝。group-knockout 已确认旧版错误地普通 Alpha 导出；新拒绝不是正确支持能力退化。该历史样本的例外记录仅适用于其确定 PDF 哈希和该错误，不豁免其他回归。
- 非孤立组内非 Normal BM、未经核验的组色彩空间组合明确拒绝；不能用 SVG 隔离组假装表达所有 PDF 非孤立语义。
- Form SMask 当前只支持 Identity TR；Luminosity 仅支持已核验的 DeviceGray 或 RGB 灰度内容和灰度 BC。彩色亮度、复杂色彩空间、嵌套软遮罩、文字/Type3、Shading/Pattern、遮罩内 Stencil 等未经可靠验证的组合明确拒绝。
- 不能唯一关联原始操作、实例矩阵或绘制事件时明确拒绝。CLI 沿用现有统一错误结构，处理失败消息保留 `COMPOSITING_*`、`SMASK_*` 或 `STENCIL_*` 原因。
- D04 的设备 hairline 网格声明及非保形虚线限制、D08 的描边文字裁剪及歧义字形作用域限制继续保留。本批不修改文字 cmap、文字仿射、文字描边或普通图片采样，也不修改评估器。

## 通用调用

先读取本 Skill 的 execution 文档，运行 doctor；使用已有 JSON 作业或以下统一命令。旧记录必须先 verify-record 到新目录，保留原审核决定。

```text
python scripts/paperfigure_components.py export --primitives EXTRACT/primitives.json --review REVIEW/component-review.json --component-id COMPONENT_ID --output NEW_LIBRARY --pdf ORIGINAL.pdf
python scripts/paperfigure_components.py replay --primitives EXTRACT/primitives.json --review REVIEW/component-review.json --output NEW_REPLAY --pdf ORIGINAL.pdf
```

具体参数以当前 CLI `--help` 为准。原有 Alpha 审计、组件库去重、复制粘贴与字体资源入口不变。
