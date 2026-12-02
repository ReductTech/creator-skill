# 三个真实运行例子

这三个例子用于理解步骤，不是通用坐标或数量规则。源PDF和决策模板在assets/component-extraction/examples/，均来自本项目已有材料。实例成员已在本轮运行前已知，不能把这三个例子当作盲测识别准确率。

## 1. 卷积框＋标签

- 源：ResNet Figure 3裁剪PDF，1页，242×555 pt。
- 原图元：primitive-000110（同一记录内的填色及描边矩形），primitive-000924（3x3 conv, 64整段标签）。
- 依据：闭合框包含标签，文字在框之后绘制；本次查看原图后沿用候选component-797c7a24ca54ccc7。
- 成员：以上2个图元。附近进入/离开的箭头不属于这个框。
- 导出：assets/component-extraction/examples/block/component.svg；geometry.json保留原坐标及Component局部矩阵。
- 常见错误：把搜索窗口内8个图元全并进来；它们还包括附近箭头或相邻框片段。另一个错误是把每个字母当成员。
- 质量事实：路径保留，字体/原点与内容可用；导出器仍标记文字/图像裁剪与遮挡限制。不要称为无损文字恢复。

## 2. 多路径惊讶表情图标

- 源：SciFigBench Figure 1下方表情。
- 原图元：primitive-000056、000057、000058、000059、000060。
- 依据：原Form绘制来源、重叠颜色层、复杂轮廓提供候选；Agent看原PDF确认这五条共同构成完整脸部，而非旁边文字。
- 分组component-bcfc4e2e57908193在历史文件中已存在；本次读取沿用，不称本轮首次自动发现。
- 导出：assets/component-extraction/examples/icon/component.svg，含5个原始矢量绘制图元。
- 常见错误：只取脸的底色圆形，漏眼睛/嘴；或把同一大Form里其他独立对象全并入。
- 质量事实：几何路径保留，SVG可独立加载、改色和缩放；PDF透明组/混合仍有近似限制。外观像不等于语义分组有独立标注。

## 3. 线身＋箭头尖端

- 源：ResNet Figure 3普通向下箭头。
- 原图元：primitive-000234（竖线），primitive-000235（带曲线控制点的尖端）。
- 依据：线身端点与尖端接触，方向向下、颜色一致、绘制先后相邻。既有规则候选是component-55ed366eec0168ff，本次查看后确认。
- 导出：assets/component-extraction/examples/arrow/component.svg，2个原图元均保留。
- 常见错误：只导出尖端，或在密集分支处把相邻连接的尖端误接到这根线。
- 质量事实：本例几何/样式检查保留、无导出限制记录；不因此推论所有箭头均可自动分组。

## 可照跑的例子

在creator-paper根目录运行。以下为Windows已使用入口；其他系统将py换为python。路径参数均为当前任务自己的相对路径。

~~~powershell
py scripts/paperfigure_components.py doctor
py scripts/paperfigure_components.py extract --pdf "assets/component-extraction/examples/source/ResNet-Figure3.pdf" --page 1 --output "_scratchpad/components-resnet"
py scripts/paperfigure_components.py review --primitives "_scratchpad/components-resnet/primitives.json" --candidates "_scratchpad/components-resnet/candidates.json" --decisions "assets/component-extraction/examples/decisions/resnet.json" --output "_scratchpad/components-resnet-review"
py scripts/paperfigure_components.py export --primitives "_scratchpad/components-resnet/primitives.json" --review "_scratchpad/components-resnet-review/component-review.json" --component-id "component-797c7a24ca54ccc7" --component-id "component-55ed366eec0168ff" --output "_scratchpad/components-resnet-library"
~~~

图标案例换成SciFigBench-Figure1.pdf及decisions/scifigbench1.json，选component-bcfc4e2e57908193。这组固定ID只对应随附PDF和当前提取版本；在新图中不得照抄。版本变化时先核对source哈希、Figure ID、图元指纹与实际成员，不强行让旧ID通过。

## 外部对象穿插的真实经验

ResNet四层阶段的旧原位组装实验中，14个成员绘制序号为205～224，进入阶段的外部箭头尖端primitive-000129在214，确实夹在成员之间。整块SVG放在第一或最后位置会改变接触处遮挡；后来还用新增红遮挡块做了受控演示。红块是人为测试对象，不是原论文内容。

正确做法是保留逐图元绘制流，用成员表表示组件关系；必要时按primitive_id分段插回原序。replay命令沿用这一已运行的办法。不要把整图绘制流容器误当作一个语义组件。
