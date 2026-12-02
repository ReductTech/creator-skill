# PaperFigure 通用组件组合协议 v1

所有 Agent 共用本文、同一 JSON/SVG 与 `web/component-groups.js`。浏览器控制器和 Node 命令行均调用该核心；Python `group_api.py` 只负责实际 SVG viewBox 读取及子进程桥接，不实现第二套组合或矩阵算法。不依赖模型 API，不按模型厂商分支，不替换 PDF 提取或 Placement。

## 坐标与不可变来源

SVG 文件入口必须按原始 UTF-8 字节读取：Python 使用 `path.read_bytes().decode('utf-8')`，Node 使用 `fs.readFileSync(path,'utf8')`。不得用会转换换行的 read_text 或剥离 BOM 的 utf-8-sig 读取素材。CRLF、LF、CR、混合换行及 BOM 都属于原始载荷；素材 SHA 和组合定义 ID 沿用原有精确规则，不归一化来合并不同字节。旧保存素材按各自原载荷与 ID 保留，不自动迁移、删除或重写。

scene.protocol=`paperfigure-scene-v1`，unit=`pt`。每个 node.matrix=[a,b,c,d,e,f] 表示从本节点到父节点的完整仿射映射：x'=a*x+c*y+e，y'=b*x+d*y+f。根节点映射至画布；world 是沿父级链的矩阵乘积。SVG viewBox 包含原文件的非零或负数原点，不猜测留白。浏览器画布默认每个逻辑 pt 显示为 1 CSS px，这是显示缩放；原始 Placement 的 pt 和 SVG 用户坐标保持原值，不再重复乘 96/72。预览可整体缩放，不改数据。

component 节点保留 id、source_component_id、source_instance_id、original_world_matrix、original_coordinates、placement、source_paint_order、asset_ref。当前 matrix 与来源原坐标分开。assets 的键是原 SVG 字节的 SHA-256，值为原 SVG 字符串与实际 viewBox；原字体、图片、SMask、样式和路径都在原文件中。相同字节可共享资源，实例仍各有 ID、Placement 和变换；不使用代表定义替换容差内不同实例的几何。

local_bbox 是 SVG 本身的几何范围。浏览器在字体和图片加载后用实际 SVG getBBox 测量，选择框为各叶子经 world 变换后的几何边界之并集；不是固定卡片大小，也不是 Alpha 像素边界或逐笔画轮廓。CLI 没有浏览器时可传已知 local_bbox，默认使用实际 viewBox，结果明确属于数据结构检查，不能当作真实渲染核验。

## 组合、层级与顺序

组合仅增加 group 节点及 parent_id，保留子 SVG 和独立身份。选中不提升 z-index。每个叶子有唯一 paint_rank，浏览器按全局叶子顺序渲染独立 iframe，即使某组合与外部节点交错也保持原顺序；不能把整个组合当单层再置顶。source_paint_order 和 Placement.paint_sequence 同时保留，paint_rank 是当前画布实例顺序，不冒充 PDF 原始顺序。新粘贴的整个子树在当前画布后面添加，内部相对顺序保持。

父子组件用于原图重建时仍遵守 Placement 的 direct/subtree 覆盖规则；组合系统不会自动推断 PDF 成员，也不自动去除父 SVG 已含的后代。完整父 SVG 与其原子组件同时粘贴是两个独立实例，不能因此声称原图恰好覆盖一次。需要精确原图回放时继续使用原 assembly-plan / paint_layers。

整体移动或等比缩放只修改组合的 matrix。取消组合将组合矩阵乘入孩子矩阵，保留最新世界位置和大小。group_reset 恢复该组合创建时记录的全部后代矩阵；若成员、父级或层级已经改变，返回 LAYOUT_HIERARCHY_CHANGED，不静默重新分组。粘贴或加载的新组合以其新实例的初始布局作为恢复点。嵌套组合最多 32 层、画布最多 1000 节点，组合剪贴板最多 50 MiB；超限明确报错。

## 统一操作与返回

请求：`{schema_version:1,state:SCENE,action:OP,parameters:{...}}`。state 省略时建立空画布。返回 `{schema_version:1,status:"success"|"error",action,result?,state,verification?,error?:{code,message}}`。失败不修改输入状态。Python、JavaScript、JSON 文件使用同一参数；CLI 外层继续使用现有 success/failed、exit_code 和 environment 格式。

| 操作 | parameters |
|---|---|
| component_add | svg，source_component_id，name?，viewBox（Python 可从实际文件推导），matrix?，placement?，source_instance_id?，local_bbox?，paint_order? |
| select | ids，当前选择数组；空数组清空 |
| group | ids（默认当前选择），name?；至少两个同级节点 |
| ungroup | id（默认唯一选中组合） |
| group_update | id，translate:[dx,dy]?，scale:正数?，pivot:[x,y]?，name?，add_ids?，remove_ids?；成员变化保持世界坐标 |
| node_update | id，translate?，scale?，pivot?；用于进入组合后编辑子组件 |
| component_update | id，matrix?，local_bbox?；只针对独立叶子，不用于组合非等比缩放 |
| selection_transform | ids?，translate?，scale?，pivot?；不可同时变换父级与其后代 |
| enter_group / exit_group | id / {}，更改编辑范围 |
| group_reset | id，恢复创建时布局 |
| group_copy | id，返回 result.payload；数据接口不访问系统剪贴板 |
| group_paste | payload，offset:[dx,dy]?；默认 [24,24] |
| group_save | id，name?；返回可复用父级 definition，原子素材不变 |
| group_load | definition 或 definition_id，offset?；创建独立新实例 |
| catalogue_import | catalogue，将合法组合定义合入独立目录 |
| group_validate | {}，验证结构及资源 SHA；结果注明 browser_rendering=not_tested_by_data_operation |
| delete | ids?；删除实例，清理空组合，不删除原素材 |

常见错误：INVALID_GROUP_REQUEST / INVALID_PARAMETERS、NODE_REQUIRED、NODE_NOT_FOUND、INVALID_MATRIX、INVALID_BOUNDS、INVALID_VIEWBOX、NOT_SIBLINGS、SELECTION_TOO_SMALL、CYCLE、EMPTY_GROUP、DEPTH_EXCEEDED、LIMIT_EXCEEDED、INVALID_PAINT_ORDER、ASSET_HASH_MISMATCH、DEFINITION_HASH_MISMATCH、OVERLAPPING_SELECTION、NON_UNIFORM_GROUP_SCALE、LAYOUT_HIERARCHY_CHANGED。原剪贴板 COPY_FAILED、EXTERNAL_RESOURCE、FONT_NOT_EMBEDDED 等继续使用。浏览器拒绝写入时显示真实失败，不显示成功。

## 扩展现有剪贴板

独立组件继续使用 `type=paperfigure.component,version=1`。组合在同一 encode/decode/copy/readEvent/writeEvent 中扩展为 `type=paperfigure.component,version=2,kind=group,group_protocol=paperfigure-group-v1`，不注册冲突的另一套剪贴板。老脚本无法读取 v2，目标页应加载同包新版脚本。

组合 payload 包含 group_id、sourceComponentId、name、bundle。bundle 包含 protocol、root_id、nodes、assets、paint_order；全部来源、Placement、相对矩阵、层级和原 SVG 资源随包携带。text/plain 为完整 JSON，text/html 为携带同一数据的标记；不是截图。粘贴给组和全部子节点创建新实例 ID，重映射恢复布局引用；原来源身份保留。每个叶子的 SVG 经既有 namespaceSVG 重映射内部 ID/URL/ARIA/CSS 引用，并在独立的禁脚本 iframe 内渲染，隔离字体与 CSS；资源原始字节不变。同一组合可连续粘贴。

浏览器接入顺序：component-groups.js → component-clipboard.js → group-canvas.js；样式为 component-clipboard.css 和 group-canvas.css。`PaperFigureClipboard.createCanvas` 自动启用组合画布，`{legacy:true}` 保留旧单组件画布。新增画布的变更方法返回 Promise，Agent 应 await，再读取 getInstances/exportState。原 encode/decode/copy 与单组件载荷保持兼容。

## 临时组合与可复用素材

group 不写组件库。group_save 写独立的 catalogue.protocol=paperfigure-group-v1、definitions[definition_id]，不修改 library-index.json、原 SVG 或原子素材条目。定义 ID 由规范化层级、当前相对几何、资源和来源内容计算；单纯平移及实例 ID 差异不产生重复条目，等比改变尺寸则可得到不同定义。定义保留可读名称、来源实例、父组合 ID、子组件列表、数量和层级。

网页将该独立目录保存在当前 origin 的 localStorage，并在组件库和画布面板中显示。跨浏览器/不同 origin 请显式导出并导入组合素材 JSON；不是自动修改磁盘原库。存储失败返回 PERSISTENCE_FAILED，当前会话仍可导出。CLI 输出 group-catalogue.json；保存定义与加载实例分开。JSON 可作为文件持久化，不要求服务端或任何模型账户。

## 通用调用

Python（需 Node.js 22+；当前实测 24.15.0）：

```python
from scripts.component_extraction.group_api import operate
answer = operate(scene, 'group', {'ids': [a, b], 'name': '组合'})
assert answer['status'] == 'success', answer.get('error')
scene, group_id = answer['state'], answer['result']['group_id']
answer = operate(scene, 'group_update', {'id': group_id, 'translate': [20, 10], 'scale': 1.25})
```

JavaScript：`const answer = await PaperFigureGroups.operate(scene,'group',{ids:[a,b]});`。浏览器已有画布可用 `await reuseCanvas.execute('group',{ids:[a,b]})`，并用 `await reuseCanvas.copySelected()` 或真实 Ctrl+C/Ctrl+V 访问系统剪贴板。需要明确组合粘贴位移时可用 `await reuseCanvas.pasteFromClipboard({offset:[140,20]})`，它读取实际系统剪贴板并交给同一 group_paste，不使用模拟载荷。Node 的 group-cli.cjs 从标准输入读取相同请求、向标准输出返回 JSON。

现有统一 Skill CLI：

```text
python scripts/paperfigure_components.py group-op --request request.json --output new-operation-folder
python scripts/paperfigure_components.py run --job jobs/13-group-operation.json
```

输出 operation-result.json、scene.json、group-catalogue.json，group_copy 另写 clipboard.json。输出必须为新目录。Python/CLI 的 group_copy/group_paste 是序列化数据操作，不是系统剪贴板实测；浏览器页面的 copy/paste 才使用真实浏览器权限。可直接运行 examples/group_roundtrip.py 读取同一份 fixture 完成全部数据操作并生成核验日志。

## Agent 验收边界

任何具备文件、代码和必要浏览器能力的 Agent 都使用上述同一协议与文件。模型可调用接口不等于已完成真实浏览器验收；完整回归脚本执行不等于每个模型独立审核外观。交付报告分别记录实际驱动者、运行时、数据接口、真实浏览器/原生剪贴板、截图检查和未实测项。不得将 Codex 读取 Qwen/DeepSeek 旧素材误报为新版本在相应模型中通过。
