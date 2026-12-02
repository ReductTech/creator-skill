版本记录：下文是历史版本说明。V5.2已补齐非绘制排版空格并打通本次全图回放，当前操作以[V5.2说明](layout-whitespace-v5-2.md)为准；字符码绘制映射不等于语义Unicode恢复。

# V4：文字与原PDF字体对象关联

字体身份由文字绘制操作、有效Tf选择、当时资源字典和间接字体引用确定；字体名称仅作说明。q/Q保存和恢复字体选择，Form沿用或覆盖自己的资源作用域，重复Form调用分别记录实例。未写死任何字体名称、论文、页码或对象编号。

只读诊断副本给每次文字显示操作添加独立颜色标记，逐个克隆Form调用；保留原字体、编码、文字字节和矩阵。标记前后逐字核对原PDF渲染trace的Unicode、GID、原点与字符框，任何不一致立即拒绝关联。正式导出不采用诊断颜色。pdf_operations.json保留Tf、文字操作的原操作序号、操作数、资源引用及原对象证据。

span内部font_runs记录不同字体对象和文字区间，保留对外primitive_id、逐字原点及绘制顺序。旧提取结果可迁移，不需要重新识别或修改审核：

```powershell
py scripts/paperfigure_components.py link-fonts --primitives OLD/extract/primitives.json --output NEW/extract
py scripts/paperfigure_components.py export --primitives NEW/extract/primitives.json --review OLD/review/component-review.json --component-id COMPONENT_ID --output NEW/component-library
```

link-fonts复制原提取资源并写新文件，不覆盖输入。无法可靠关联的span写明unresolved及原因并返回非零退出码，已成功关联记录仍保存供检查；不得取首候选。export自动在内存迁移旧提取结果，但建议先运行link-fonts以保存证据。新extract也使用同一共享链路。

保留V3原字形恢复能力：原字体流另存，Unicode映射需PDF编码/ToUnicode、原编码cmap与已确定字体对象的实际Unicode/GID/origin共同核对；派生字体不改变原轮廓及度量。健康Unicode字体保留原字节。没有改用相似字体或移动文字。

当前边界：某些rawdict推断空格并非PDF实际绘字，没有可追溯字形或相邻字体证据时明确失败。B面板以外两处数学span仍受此限制，不能宣称整图回放成功。复杂剪裁、透明组、原有文本矩阵近似及其他V3限制保留。
