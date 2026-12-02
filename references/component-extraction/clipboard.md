# 跨HTML页面复制粘贴组件

## 用户操作

打开生成的`组件库.html`，点击卡片或来源实例选择组件，点击“复制组件”或按Ctrl+C。切换到`复用画布.html`，点击画布并按Ctrl+V。新实例可拖动，右下角手柄按比例缩放，Delete/Backspace或×按钮删除。组件库和目标页应在同一浏览器中打开。

建议在交付根目录启动本地HTTP服务：

```text
python -m http.server 8801 --bind 127.0.0.1
```

打开`http://127.0.0.1:8801/复用展示/组件库.html`，点击页面中的新标签页目标链接。localhost/HTTPS可用现代Clipboard API；本机已验证本地file页面的Ctrl+C/Ctrl+V，但其他浏览器可能限制其剪贴板接口。失败时页面给出实际原因，不以未完成操作显示成功。

## 复制的内容

复制数据来自实际导出文件的完整SVG，包含原路径、文字、图片、样式和data URI字体；不是卡片DOM或截图。预览棋盘格、选择框、按钮和画布网格都不是组件内容。

剪贴板使用版本化JSON（text/plain）和独立SVG（text/html）传输。JSON包含type=paperfigure.component、version=1、sourceComponentId、name、svg。粘贴仅接受受支持的组件载荷。源svg文本保持；目标为每次粘贴生成新实例UUID，并重写id、url(#id)、href/xlink、CSS ID选择器和ARIA内部引用，保留来源组件ID。

每个实例使用无脚本的同源srcdoc iframe隔离SVG样式与字体，确保不同组件不会污染其他网页。iframe内仍是原生SVG DOM，不是图片截图；路径、text和image类型保持。资源必须内嵌，缺字体、外部URL、断开的内部引用或不支持的活动元素会明确拒绝；不会用系统字体替换。粘贴会等待字体和图片资源加载，失败移除未完成实例并显示原因。

## 任意网页画布接入

复制这两个文件到网页资产目录：component-clipboard.js、component-clipboard.css。使用HTML容器接入默认可操作画布：

```html
<link rel="stylesheet" href="component-clipboard.css">
<div id="my-canvas" style="height:700px"></div>
<p id="status" role="status"></p>
<script src="component-clipboard.js"></script>
<script>
const canvas = PaperFigureClipboard.createCanvas(document.querySelector('#my-canvas'), {
  onStatus(kind, message) { document.querySelector('#status').textContent = message; },
  onChange(instances) { console.log(instances.map(i => [i.instanceId, i.sourceComponentId])); }
});
</script>
```

接口：createCanvas返回add、select、move、resize、remove、getInstances、pasteFromClipboard、destroy。getInstances保留实例ID、来源ID、位置/大小、原svg与已隔离svg。已有框架也可使用encode/decode、validateSVG、namespaceSVG处理同一载荷，但应保留样式/字体隔离，不能直接把来源卡片innerHTML当作组件。

来源网页可调用`PaperFigureClipboard.copy({sourceComponentId, name, svg})`，或使用bindLibrary绑定带data-clip-source属性的选择元素、实际SVG注册表、复制按钮和onStatus回调。copy返回Promise；只有写入API完成或备用copy事件确实写入且浏览器接受后才成功。Ctrl+C/Ctrl+V遵循原生可信事件，不抢占input/textarea等编辑控件的操作。

## 工具生成入口

既有catalogue命令现在自动同时生成`组件库.html`、`复用画布.html`、共享JS/CSS、exports实际文件与clipboard-manifest.json，库索引规则不变。

只需为已有导出库增加展示时，无须重新读取PDF记录或分组，可用统一入口：

```json
{
  "schema_version": 1,
  "action": "library-page",
  "parameters": {
    "index": "../../catalogue/library-index.json",
    "output": "../../new-preview"
  },
  "result_file": "../../execution/library-page.json"
}
```

从creator-paper目录执行`python scripts/paperfigure_components.py run --job jobs/11-library-page.json`。输出目录必须新建。本包的实际页面在复用展示/；模板指向尚未生成的new-preview/以便复跑。

这是浏览器剪贴板集成协议，目标网页需要接入脚本；不声称能直接粘贴成任意未接入网页的原生对象。现有核验的环境/版本约束、旧PDF记录兼容性保护仍保留。数据读取内核版本保持5.2.1，本功能交付标为5.3；源码树哈希会反映新增模块。未修改已有组件、审核、库条目或评估器。
