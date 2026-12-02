# V5：图形/标签分离与独立素材库索引

本版本增加共享的component_catalogue.py，不修改PDF字形恢复、相似度评估器或自动分组器。原SVG实例库仍使用component-library/library.json；新的catalogue/library-index.json是独立展示索引，不是原图回放场景。

## 显式细化已审核连接

```powershell
py scripts/paperfigure_components.py separate --primitives EXTRACT/primitives.json --review OLD/component-review.json --candidates EXTRACT/candidates.json --component-id ORIGINAL_CONNECTION_ID --graphic-name 独立图形 --graphic-type Arrow --output NEW/review
```

component-id可重复提供。只有明确选择的已确认、尚未拆分且恰好含一个矢量图元与一个文字span的组件才接受，不重新识别。原组合ID保留，直接成员清空，增加graphic与label两个子组件。子ID由Figure、原组合、角色和成员确定。separation-plan.json显式列replace_component_ids，调用既有make_review保护机制；旧审核必须保留。移除替换许可会被拒绝。

## 原实例先完整导出，再生成展示索引

```powershell
py scripts/paperfigure_components.py export --primitives EXTRACT/primitives.json --review NEW/review/component-review.json --component-id ROOT_ID --output NEW/component-library
py scripts/paperfigure_components.py catalogue --primitives EXTRACT/primitives.json --review NEW/review/component-review.json --library NEW/component-library/library.json --root-component-id ROOT_ID --output NEW/catalogue
```

所有确认实例（含组合）先按既有导出器保存。索引默认只把叶子组件当素材，组合记录保存在assemblies；每个实例记录原ID、原始几何、位置、绘制顺序和明确的兄弟标签。仅在明确的双子组件组合中建立图形/文字关联，不靠用途词语推断。

## 两级结论

- 同类条目是展示分组，绝不等于严格重复。按样式、方向类别和归一化轮廓的1/16网格建立候选家族；这个尺度归一化仅用于找同类，不修改SVG，也不参与等价证明。
- 已验证等价定义要求仅平移归一化后的几何和尺寸相符，颜色/填充/描边/透明度/虚线/线帽/连接/继承组属性相同。固定几何容差为1/4096 pt（0.000244140625 pt），相当于4px/pt下1/1024像素，用来容纳普通PDF页面坐标浮点表示的小误差；超出即不合并。没有旋转、拉伸或拟合。

矩形与四边形命令展开成边，兼容等价线段写法、闭合起点变换、严格共线细分及单调直线三次曲线。nonzero填充保留子路径的相对绕向；不能把绕向差异当成仅仅路径语法不同。有描边/虚线时更保守地保留遍历和起点。复杂曲线不同参数写法、非平凡裁剪等未证明情况保留原始定义。

按组件ID排序并使用complete-link检查：同一定义内每一对都必须通过，防止A近似B、B近似C就误并A和C。重复运行同一输入的条目、定义和成员ID稳定。图形变化、样式变化或长度变化都不会通过严格等价；可能落在同类条目下的独立变体。

非矢量文字/位图本轮作为单一来源条目保留，不声称已验证彼此等价。所有定义的SVG均逐字节复制自一个实际导出实例，不生成平均路径。原图组合/回放使用原实例数据，绝不引用代表定义替换原几何。

B面板实测：35条组件记录、28个叶子素材实例、7个组合、20个展示条目、21份保留定义。六个水平箭头位于一个同类条目，含4+2两个等价类；四个竖向箭头为一个等价类。严格等价合并减少7份重复定义。水平箭头两类之间的nonzero相对绕向未证等价，保留两种变体。V4全图非绘制空格限制继续保留。
