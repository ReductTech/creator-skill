---
name: creator-skill
description: 创作、改编和修改术库 Shuku 的 React 交互演示，适用于教学课件、论文组会、答辩和商业路演。也支持单独规划大纲、撰写讲稿、预览检查和交付源码 ZIP。
---

# 术库演示创作

先判断交付范围。纯讨论不建工程，单独写[大纲](references/design/course-outline.md)或[讲稿](references/design/spoken-narration.md)就停在该阶段。已有工程在原目录接续，保留有效确认、UUID 和无关页面。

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

**新作、改编、新增和重设计页面必须遵守[演示流程](formats/presentation/workflow.md)。**

1. **大纲必须先确认。** 展示逐页大纲，等用户明确确认后才能开始页面设计。
2. **严格按页串行制作。** 用任一可用的图像生成工具生成当前页的整页设计图，对照该图用 React 复刻，实际渲染并自检。完成本页及适用的用户验收后，才能生成下一页的设计图。禁止提前或并行生成后续页。
   **唯一例外**是当前环境没有任何图像生成工具。说明情况后可直接实现，无需另行申请省略生图。单次失败、限流或页数多均不属于例外。
3. **前 3 页强制逐页确认。** 封面算第 1 页。每页先展示设计图并等用户确认，再实现并展示真实页面，用户验收后才能开始下一页生图。无生图工具时用简短文字方案确认设计。
4. **第 4 页起强烈推荐继续逐页确认。** 第 3 页验收后，用户明确要求批量制作时，才可在指定范围内省去逐页等待。仍须逐页自动执行「生成本页设计图 → 对照复刻 → 渲染自检 → 下一页」。

要求快速制作或一次做完也不能省略必做步骤。

- 依据主题或论文[从零组织](references/workflow/from-scratch.md)。需要保留 PPT、PDF、截图或源码对应关系时读[参考改编](references/workflow/reference-adaptation.md)。续作见[共用说明](references/workflow/common.md)。
- 实现前读[工程规范](references/engineering/implementation.md)。1600×900 等比画布，一页一目录。可见文字用 Typography，公式用 MathFormulaBlock，图表用代码实现，不以整页图片代替。Shared 与示例只读。创建页面、复制工程或处理素材时读[身份与资源](references/engineering/module-assets.md)。
- 按需查[习题](references/design/quiz.md)、[问卷](references/design/surveys.md)、[模型](references/computing/llm.md)、[GPU](references/computing/gpu.md)。仅用户要求评分时读[评分指南](references/eval/rubric-evaluation.md)。

## 操作入口

安装包使用 `creator`，源码仓库使用 `node <Skill根目录>/bin/creator.mjs`。首次体验运行 `creator demo`，新工程用 `creator init <新目录>`。缺依赖先看[环境与安装意愿](references/engineering/local-environment.md)，命令详见[工具索引](references/tools.md)。

交付演示时用 `creator check <工程>` 检查源码，再用 `creator preview <工程>` 启动[术库播放器](player-preview/README.md)。只用官网同款编译器快照和隔离 iframe 验证，失败时报告错误。按[验收指南](references/eval/checks.md)实际查看渲染、翻页、加载素材和操作交互。保持服务运行，给出目标链接、已测范围和未验证项。

仅需[源码 ZIP](references/engineering/delivery.md)时运行 `creator pack <目录>`，注意媒体转换会改写原稿引用并删除已转换的旧图。保留所需原件。打包不上传，本地通过不代表线上审核通过。
