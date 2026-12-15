---
name: creator-skill
description: 创作、改编和修改术库 Shuku 的 React 交互演示，适用于教学课件、论文组会、答辩和商业路演。也支持单独规划大纲、撰写讲稿、预览检查和交付源码 ZIP。
---

# 术库演示创作

先看用户要交付什么。纯讨论不建工程，单独写[大纲](references/design/course-outline.md)或[讲稿](references/design/spoken-narration.md)就停在该阶段。已有工程在原目录接续，保留有效确认、UUID 和无关页面。仅改错字或改交互时直接处理受影响部分并复验。

## 选择用途

每个任务围绕一个主要用途制作演示。依据受众和他们听完要做的判断选择一份指南。论文、PDF、截图是材料，同一篇论文可以用于不同目的。只有分歧会改变主线时才追问。

| 受众目标 | 按需读取 |
|---|---|
| 学懂概念、动手验证或迁移 | [教学](scenarios/teaching.md) |
| 评议论文、讨论实验或决定下一步 | [组会](scenarios/research.md) |
| 评审作者贡献与论证 | [答辩](scenarios/defense.md) |
| 判断商业价值、决定投资或合作 | [路演](scenarios/pitch.md) |

其他用途直接按受众目标组织。只为当前演示设计，保留用户指定的风格、原稿和协作方式。

## 创作与交付

- 新作或重设计按[演示流程](formats/presentation/workflow.md)推进。默认直接实现可运行的 React 页面，先验证代表页再连续制作，集中展示。按用户要求提供中间稿或逐页确认。
- 依据主题或论文[从零组织](references/workflow/from-scratch.md)。需要保留 PPT、PDF、截图或源码对应关系时读[参考改编](references/workflow/reference-adaptation.md)。续作见[共用说明](references/workflow/common.md)。
- 实现前读[工程规范](references/engineering/implementation.md)。1600×900 等比画布，一页一目录。可见文字用 Typography，公式用 MathFormulaBlock，图表用代码实现，不以整页图片代替。Shared 与示例只读。创建页面、复制工程或处理素材时读[身份与资源](references/engineering/module-assets.md)。
- 按需查[习题](references/design/quiz.md)、[问卷](references/design/surveys.md)、[模型](references/computing/llm.md)、[GPU](references/computing/gpu.md)。仅用户要求评分时读[评分指南](references/eval/rubric-evaluation.md)。

## 操作入口

安装包使用 `creator`，源码仓库使用 `node <Skill根目录>/bin/creator.mjs`。首次体验运行 `creator demo`，新工程用 `creator init <新目录>`。缺依赖先看[环境与安装意愿](references/engineering/local-environment.md)，命令详见[工具索引](references/tools.md)。

交付演示时用 `creator check <工程>` 检查源码，再用 `creator preview <工程>` 启动[术库播放器](player-preview/README.md)。只用官网同款编译器快照和隔离 iframe 验证，失败时报告错误。按[验收指南](references/eval/checks.md)实际查看渲染、翻页、加载素材和操作交互。保持服务运行，给出目标链接、已测范围和未验证项。

仅需[源码 ZIP](references/engineering/delivery.md)时运行 `creator pack <目录>`，注意媒体转换会改写原稿引用并删除已转换的旧图。保留所需原件。打包不上传，本地通过不代表线上审核通过。
