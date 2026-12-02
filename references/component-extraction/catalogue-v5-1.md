版本记录：下文是历史版本说明。V5.2已补齐非绘制排版空格并打通本次全图回放，当前操作以[V5.2说明](layout-whitespace-v5-2.md)为准；字符码绘制映射不等于语义Unicode恢复。

# V5.1：描边闭合与混合曲线绕向补修

本轮只修改共享component_catalogue.py，增加真实PDF回归和四个原始PDF测试资源。B面板已有拆分、审核和35件导出保留；字体恢复、相似度评估器、分组器和导出器不变。数值容差仍为1/4096 pt。

## 两项修复

1. 填充轮廓的隐式闭合与描边的显式闭合分别记录。stroke_closed只来自矩形/四边形的闭合结构或最后子路径的closePath证据，不能因填充闭合或端点重合补出描边。开口描边保留原遍历端点。多子路径的逐路径描边闭合信息无法完全证明时返回未证明。
2. mixed曲线没有完整反向实现，不能只反向多边形后称为整体反向。_cycle在被要求反向mixed曲线时明确拒绝；_canonical不再生成这种部分反向候选。含mixed曲线的nonzero填充多子路径目前统一返回未证明等价，保留各自原定义，不声称完成一般曲线绕向证明。evenodd正对照仍可验证。

RULES增加equivalence_revision记录补修语义；family身份版本不变。B面板20个条目及实例/变体ID、21份定义和两种水平箭头变体均保持。

## 验证入口

```powershell
py -B -m unittest discover -s scripts/component_extraction/tests -v
py audit-input/V5审计与复现/reproduce.py --engine-root source-v5-1 --output 新目录
```

第一条在共享源码根目录或source-v5-1快照根目录运行。第二条在交付根目录运行，使用原审计脚本。修复前V5两项返回equivalent=true、脚本退出1；本版两项equivalent=false，脚本退出0。原PDF像素差分别1280和19200，原反例PDF与审计包逐字节一致。

新增4项真实PDF提取链回归：两项审计反例、闭合描边平移正对照、evenodd混合轮廓正对照。原45项保留，共49项。没有仅依赖手工描述符验证，也没有修改反例来让负例通过。

完整B面板与6组合继续用原实例输出。新包重导35件并重建库索引；SVG与共享源码一致，条目、实例、变体归属不变。V4全图非绘制空格限制不在本次范围，继续保留。结果保持本地待审，未提交或推送。
