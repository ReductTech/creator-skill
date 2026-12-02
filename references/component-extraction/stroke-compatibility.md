# D04–D06：PDF 描边与实际设备网格

当前引擎由原 PDF 的既有作用域操作清单恢复 w/J/j/M/d 与 ExtGState 的 LW/LC/LJ/ML/D。q/Q 与每次 Form 调用独立继承。普通描边使用描边时的完整仿射矩阵：归一化路径逆映射到该笔画用户空间，在 SVG path 的 transform 中恢复原映射；线宽、虚线和 miterlimit 保留原生值。PDF 未指定 M 时用 10，不沿用 SVG 默认 4。闭合仍按每条子路径的 h/s/b 证据，不按端点推断。

## Hairline 的适用范围

PDF w=0 表示设备分辨率下最细的线。SVG stroke-width=0 不绘制，SVG 没有可直接替代 PDF 设备 hairline 的静态通用值。本实现将中心线变换到调用者声明的物理设备像素空间，在那里生成 1 device pixel 的矢量笔画，再完整逆变换；geometry.json 的 stroke_rendering 保留 source_state.width=0、原 CTM、path_matrix、transform 和 figure_to_device_matrix。

这不是将所有文件固定为 0.75pt 或 1 CSS px。缺省只声明 96 CSS px/in、DPR=1 的目标；其他分辨率必须显式传入六系数矩阵。SVG inline 与 SVG image 都在声明网格上验证；image 内不能自动得知宿主后续缩放或 DPR 改变。任意改变显示尺度后复用旧 SVG，超出该网格核验范围，应重新导出并由现有 Placement v1 记录新文件哈希/真实 viewBox。不要手改 SVG 线宽或旧 Placement。

像素抗锯齿和 stroke adjustment 会让 Poppler、MuPDF、Chrome 的 hairline 像素覆盖不同。1 device pixel 是几何宽度，不承诺每个渲染器只覆盖一排像素或 RGB 完全相同。

普通非均匀虚线描边已验证。Hairline 虚线目前只支持笔画空间到设备空间为保角映射的情况；非保角的零宽虚线明确返回 HAIRLINE_DASH_NONCONFORMAL，不能用一个比例错误近似。该组合保留为当前未支持项目，不宣称已支持。

## 同一 CLI / JSON / Python 接口

在 Skill 根目录，以新输出目录运行原有 export、export-all 或 replay：

```powershell
python scripts/paperfigure_components.py export --primitives extract/primitives.json --review review/component-review.json --component-id component-example --pdf input.pdf --stroke-device-matrix 4 0 0 4 0 0 --output output-288dpi
```

4 physical device px/pt 对应 288dpi。普通笔画不受该参数改变；它仅决定零宽笔画的设备网格。当前原始记录若来自旧引擎，先运行现有 verify-record 到新目录，保留生产信息及原审核 ID；不得伪造版本指纹。

```json
{"schema_version":1,"action":"export","parameters":{"primitives":"extract/primitives.json","review":"review/component-review.json","component_id":["component-example"],"pdf":"input.pdf","stroke_device_matrix":[4,0,0,4,0,0],"output":"output-288dpi"}}
```

执行 `python scripts/paperfigure_components.py run --job job.json`。原 JSON 作业协议不变，只增加可选参数。

```python
from pathlib import Path
import json
from scripts.component_extraction.component_exporter import export_components
read = lambda p: json.loads(Path(p).read_bytes().decode('utf-8'))
# 生产使用原 new_output 保护/CLI；此处 output 必须是新建空目录。
output = Path('new-output'); output.mkdir()
result = export_components(read('extract/primitives.json'), read('review/component-review.json'),
                           Path('extract'), output, Path('input.pdf'),
                           stroke_device_matrix=[4,0,0,4,0,0])
```

浏览器在最终外层 Figure SVG 上获得真实矩阵，不从 SVG 留白猜比例：

```javascript
function figureToDevice(figureSvg) {
  const m = figureSvg.getScreenCTM();
  if (!m) throw new Error('Figure is not in a rendered document');
  const r = window.devicePixelRatio;
  return [m.a,m.b,m.c,m.d,m.e,m.f].map(v => v*r);
}
const parameters = {stroke_device_matrix: figureToDevice(document.querySelector('svg[data-figure]'))};
// 将 parameters 合入统一 export/replay JSON 作业，由本地执行器调用同一 Python CLI。
```

若画布在滚动/缩放后改变，或组件/组合实例经过缩放、旋转、斜切，先重新取得每个实例从原Figure到最终设备的完整矩阵；不同实例不能共用代表实例的网格。此处外层Figure示例仅用于原位组装且所有成员共享该映射的情况。SVG image 的宿主也必须提供同一外层画布映射。这里不加入模型专属 API，不改剪贴板或组合逻辑。

## 核验及失败

沿用原 CLI status/exit_code/error 返回。矩阵需六个有限系数且可逆；否则拒绝。ExtGState 仅有旧归档操作、无法访问原 PDF 时返回 STROKE_SOURCE_PDF_REQUIRED，不猜默认参数。没有可靠来源操作关联的旧原语继续原有 fallback，不能据此声称 CTM 已核验。

节点 d 为笔画局部坐标时，必须同时应用节点 transform；geometry 的 stroke_rendering 给出完整链，其 svg_path 是实际节点 d。旧 component_svg_path 始终保留组件坐标语义，不能把它与笔画局部路径混淆。组件外层 Placement 继续是原协议，不叠加第二次单位换算。完整来源、成员、字体、图片、SMask、审核与素材 ID 保留；新 SVG 使用实际内容计算哈希，不覆盖旧保存定义。

## 依据

- [PDF Reference：图形状态与设备线宽](https://printtechnologies.org/standards/files/pdf-reference-1.6-1.pdf)，§4.3.2。
- [W3C SVG：笔画与 vector effects](https://www.w3.org/TR/SVG/painting)。
