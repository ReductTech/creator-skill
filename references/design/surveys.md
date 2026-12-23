# 演示埋点与交互数据提交

新建问卷、投票、量表、习题结果收集、实验测量和自定义交互时读本指南。CLI 入口为 `creator guide tracking`，兼容 `surveys`。维护已登记的 polls、SurveyForm 和历史答卷时读[旧问卷](legacy-surveys.md)。两套数据独立，避免同一操作双写。

## 先决定采集范围

- 只需本地教学反馈时用 React 状态和[习题指南](quiz.md)。网站播放器已处理翻页和前台停留时间，无需作者重复记录。默认题目组件不会自动把答案送进埋点详情。AI 评阅另有数据流。
- 用户要求收集数据时，先列出目的、参与权限、触发动作、稳定 ID、值与单位、必填条件和最终提交按钮。向参与者说明会发送什么、给谁看。按需采集，匿名模式下也不要自行附加账号、姓名、联系方式、Cookie 或设备标识。
- 一个独立交互配一个小写 UUID，首次编写时运行 `node -p "crypto.randomUUID()"`，把结果写成源码常量。不同交互分别生成，同一个交互改名、重排、移页时沿用。不要用页码、题目文案或渲染时生成的随机数。一个页面可有多个交互。交付时附 ID 与业务含义对照表。

| 交互 | 写入时机 | 单个 ID 对应的值示例 |
|---|---|---|
| 图片投票、单选 | 确认选择或最终提交前 | `{"choice":"diagram"}` |
| 多选、排序 | 确认后保存完整选项列表 | `["a","c"]` |
| 评分、矩阵、表格 | 完成此组问题时 | `{"clarity":4,"pace":3}` |
| 拖拽、实验 | 松手或结束一次试验时 | `{"x":0.45,"y":0.7,"elapsedMs":820}` |
| 练习结果 | 确认作答后，按需记录 | `{"question":"q1","correct":true,"attempts":2}` |

选项用稳定业务标识，坐标标明参照系。相同 ID 再次保存会整体覆盖旧值。要保留多轮结果，先在课件内汇总有界数组再写回。不要为每个鼠标移动生成新 ID。条件题隐藏后需处理此前暂存的值，可按约定写入 `null`，该键仍计入体积。

## 接入与提交

直接从运行时导入。下面两个函数分别接在确认答案和整份提交按钮上。若同一按钮完成两步，先等待保存成功。

```tsx
import {savePresentationData, submitPresentationData} from '@shuku/course-runtime/react';

const choiceId = '5f892e51-16f6-47cb-afe4-cce95d6f6942';
async function saveChoice(choice: string) {
  await savePresentationData(choiceId, {choice});
}
async function finish() {
  const receipt = await submitPresentationData();
  return receipt; // {submission_id, submitted_at}
}
```

[可复制的 React 示例](../../assets/examples/tracking/TrackingExample.tsx)包含选择、提交、按钮锁定、错误反馈和原请求重试。用 `creator guide --list` 返回的 `trackingExample` 定位文件，复制到课程内，替换常量和文案。使用 `type="button"`，不要在挂载、渲染、自动翻页或截图时提交。

1. **暂存**。保存成功返回 `{ok:true}`。网站宿主将值留在当前标签页，尚未发送到服务器。课件自己维护界面状态。跨页时在允许离开前等待本页保存完成，串行写入多个 ID，失败保留输入并阻止最终提交。仅最后一页调用 submit。不要依赖组件卸载时异步保存。
2. **校验**。整份数据形如 `{[interactionId]: value}`。接受 null、布尔、有限数字、字符串、数组及普通 JSON 对象。避免 undefined、函数、BigInt、循环引用、NaN 和 Infinity。所有页的键和值合计最多 **16 KiB**，按 `new TextEncoder().encode(JSON.stringify(data)).byteLength` 计算，包含 UUID 和标点。超限修改不会写入。大媒体只传素材标识。
3. **提交**。点击最终按钮时检查必填项和所有暂存结果，锁定编辑与重复点击。调用无参数的 `submitPresentationData()`，由宿主确定发布版本、身份与本次访问标识。收到回执才显示成功。无需直连数据库、拼 API、手写 postMessage 或传用户 ID。
4. **恢复**。同一次打开至多一份，连点和重试复用回执。网络中断或超时后保持原数据，重试只调用 submit，不能先重新 save。刷新可沿用本次标识和待确认的冻结数据，可在页面提供“重试上次提交”入口。仅在确知已有待确认提交时使用，不能自动空提交。刷新不会回填未提交输入，也不恢复服务器历史。正常退出再打开是新的一次，不能承诺一人一票。提交已开始或成功时禁止继续写。明确拒绝时展示宿主错误，检查权限、版本或大小，必要时修正后重新开始。

## 发布与权限

1. 运行 `creator check .`、`creator screenshot 1`（替换目标页码）、`creator preview .` 检查界面，再按[交付指南](../engineering/delivery.md)运行 `creator prepare .`。预览和离线播放没有正式提交能力。`submissionReady` 仅描述本地交付检查。
2. 需要发布时运行 `creator publish .` 并在播放器进入发布流程。普通 ZIP 上传扫描源码中从 `@shuku/course-runtime/react` 导入并实际引用的 `submitPresentationData`。只写 save、注释或类型声明不够。漏检时在网站确认框「高级设置」手动标记埋点。检测结果随发布版本保存。
3. 管理者可在发布确认时或详情页「埋点管理」设置当前版本的参与权限。默认关闭。按需求选择允许游客且所有人匿名、仅登录且匿名、仅登录且公开。匿名记录不关联账号，填写内容仍可能暴露身份。关闭会暂停新提交，已成功的请求仍可查回执。
4. 管理者在详情页「埋点详情」跨版本查看，核对来源版本，展开单条检查 ID 与内容。看不到入口先确认管理权限、当前发布版本是否标记支持、目标环境是否已上线该功能。旧问卷管理入口和统计不适用于这些记录。

## 验收清单

本地检查选项修改、必填拦截、保存失败不提交、双击锁定、超限反馈、断网重试和成功后禁改。测试替身的回执只说明交互逻辑通过。经授权在支持埋点的术库测试版本核对匿名与登录限制、关闭收集、跨页合并、同 ID 覆盖、刷新重试以及一份回执对应一条详情。交付时分开报告本地渲染、宿主回执和管理端核对结果。没有在线验证时明确标注。

协议依据为 Shuku 仓库的 `docs/business/PRESENTATION_SUBMISSIONS.md`、`packages/course-runtime/react/presentationData.ts`、`frontend/src/features/playback/runtime/presentationSubmission.ts` 和 `frontend/src/features/authoring/browser-build/tracking.ts`。安装包使用者无需下载该仓库。
