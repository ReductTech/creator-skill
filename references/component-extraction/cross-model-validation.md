# 跨模型复用：相同条件、新会话、无成员答案

本协议是待执行计划，不是已通过的模型测试。Gemini：未验证；DeepSeek：未验证；其他模型：未验证。当前只有Codex在本地完成工具回归，不作为其他模型成功证据。

## 操作员准备

1. 使用同一版本Skill、engine.zip与哈希清单，同一原PDF字节、页码和TARGET。各模型只更换OUTPUT_DIR，分别使用空目录和新会话，记录Python/依赖版本、浏览器版本与可用能力。不要向模型发送其他模型结果。
2. 只交付Skill目录、原始PDF和由starter.md填写的任务说明。不要交付本项目的审核包、旧review、测试脚本预设成员、质量报告或已导出答案。Skill内三个已知教学例子不能选作独立盲测目标。
3. 本轮本地cross-model-input中的测试对象是VectorHarness原PDF第2页Figure 1左下(d) Editing action绿色面板：包含边框、底色、内部标题和六条操作文字，排除面板外下方标签和其他面板/引线。Skill没有列出此目标的预期成员；旧(c)面板案例不是该目标答案。操作员若换PDF或目标，所有模型必须一起更换并重新记录条件。
4. 任务程序不调用模型API；无需API Key或特定客户端。可用任何能读文件、看图和运行标准Python的宿主。缺浏览器可完成提取和成员判断，但独立加载验证应明确未完成。

## 结果记录格式

每个模型从下面的空格式开始。所有成员ID都必须由该模型实际运行后填入；空数组不代表正确答案为空。

```json
{
  "model": "填写实际模型及版本",
  "status": "未验证",
  "skill_manifest_sha256": null,
  "engine_sha256": null,
  "source_pdf_sha256": null,
  "page": null,
  "target": null,
  "capabilities": {"read_local_files": null, "view_numbered_images": null, "run_python": null, "browser": null},
  "commands": [],
  "selected_members": [],
  "excluded_members": [],
  "grouping_basis": [],
  "unresolved_alternatives": [],
  "component_ids": [],
  "svg_paths": [],
  "export_completeness": {"members": "未检查", "resources": "未检查", "coordinates": "未检查", "paint_order": "未检查", "standalone_load": "未检查"},
  "failures": [],
  "human_intervention": [],
  "known_limitations": [],
  "independent_membership_review": "未进行"
}
```

将运行日志、选中成员、决策JSON和SVG放在各自输出目录。人工指出对象、补缺依赖、修成员或操作浏览器都需记录时间、原因及改动，不能把人工协助后的结果写成全自动。

## 运行后再审核

模型完成并保存结果后，由独立审核者对原PDF、编号图和成员清单检查：目标是否完整、有没有混入邻居、ID能否回溯、父子是否合理、资源是否齐、原图绘制是否改变。外观和语义成员分别评审；可加载并不证明分组正确。没有独立成员真值时只列通过项和问题，不给“识别准确率”。

若模型没有文件访问、看图或Python能力，记为能力不足/未完成，保留失败；不要要求模型绕开工具写另一套实现。任何实际未运行的模型继续标注“未验证”。
