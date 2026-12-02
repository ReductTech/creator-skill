# V5.2：非绘制排版空格与全图回放

文字来源分两类：原PDF实际文字操作的字符（真实空格也必须绑定实际字体/GID）；提取器补出的排版空格（不分配字体、GID或文字绘制操作）。后者必须与原rawdict的空格、原点及来源索引匹配，rawdict synthetic标志不能否定推断，并在TEXT_INHIBIT_SPACES对照中消失且该原点没有原绘字trace。只缺trace、输入自行标synthetic、不可追溯可见字符均不能通过。

原文本、primitive_id、字符顺序、坐标、样式和指纹保留。font_runs记录完整文字片段；排版空格片段标painting=false、font_xref=null并附证据。字体准备只处理真实绘字片段；SVG按真实字符原坐标分别绘制，不靠空格推进后续位置。纯排版空格span输出无文字绘制的g/desc记录，保留ID与原文本；它不是丢失的可见内容。

旧提取结果通过link-fonts写到新目录。新extract及export的旧结果迁移使用同一共享链路。resolved_runs检查片段覆盖，无法追溯的可见字符继续失败。

```powershell
py scripts/paperfigure_components.py link-fonts --primitives OLD/extract/primitives.json --output NEW/extract
py scripts/paperfigure_components.py replay --primitives NEW/extract/primitives.json --review OLD/review/component-review.json --output NEW/ordered-replay
```

回放只使用原图元与原绘制流，不修改审核状态。render-only容器不是语义组件，回放成功不代表59个未审核候选自动得到确认。SVG自带图片和字体，同时保存geometry.json、font-recovery.json、assets与非绘制空格来源供核对。

本样例另遇到一个空ToUnicode字体。仅在实际操作是单字节simple TrueType、无Encoding、ToUnicode确实为空、原编码cmap与实际trace的字体/GID/原点一致时，可用原字符码建立浏览器绘制传输映射。该映射不恢复语义Unicode；原提取文本仍保留。缺这些独立证据、冲突编码或更复杂情况继续失败，没有系统字体替代。

质量审计的完整样本复制步骤（包含candidates.json）、--visual-ids JSON文件及locate合法region/bbox用法见[操作步骤](workflow.md)。规则适用于所有Agent，不依赖模型厂商。
