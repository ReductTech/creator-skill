5.2.1更新：请先按[统一执行说明](execution-v5-2-1.md)检查精确版本，旧记录无生产版本时先核验；以下是各步骤和审核约束，不表示旧版本范围仍受支持。

# 给任何模型新会话的最简任务指令

下段可直接交给Gemini、DeepSeek、Codex或其他Agent，不依赖专属API、工具名称或自动加载Skill。操作员只填写路径、页码、目标和新输出目录，不填写预期成员答案。

```text
任务参数：
SKILL_ROOT = {Skill所在任意目录}
PDF_PATH = {原始PDF路径}
PAGE = {从1开始的页码}
TARGET = {要导出的对象，用所在区域、标签和外观说明}
OUTPUT_DIR = {新的可写输出目录}

先通过明确路径读取SKILL_ROOT/SKILL.md，随后读
references/component-extraction/workflow.md和decisions.md。
不需要历史对话，不依赖任何模型的Skill自动发现机制。

检查你能否读本地文件、查看原PDF和编号PNG、运行固定CPython 3.13.0命令并取得退出码。
Windows可用py，其他环境用可用的python/python3。缺少任何能力，请报告缺项及影响；
不通过另写算法、截图或重新绘图冒充组件提取。

用明确路径运行SKILL_ROOT/scripts/paperfigure_components.py doctor。
优先使用随附冻结包；若明确指定维护工程，可在各命令加--engine-root ENGINE_ROOT。
用extract --pdf PDF_PATH --page PAGE --output OUTPUT_DIR/extract保存原图元及候选。
先检查页码和原图边界；整页正文与Figure分开时，按照原图确认本次--bbox并记录依据；
已裁剪PDF不要再次按整篇论文裁剪。
用locate的区域/文字/局部范围参数生成编号图，再查看对象的路径、顺序、坐标和来源。

仅从本次原PDF提取的数据判断TARGET的成员，不读旧审核答案或生成HTML/SVG补答案。
逐项记录原primitive_id、选中/排除理由、父子关系、歧义及limitations。
看过图并能确认时用agent_visual；没有真实人工确认不能写human_explicit。
复杂父面板继续列出可独立使用的子件；位图内部无原生矢量时明确限制。
不确定就保存候选和原因，不强行确认或凑出组件。

按decisions.md写决策JSON，用review生成新审核副本，再按返回的component_id调用export。
复用既有ID时传--existing-review；confirmed成员变更必须显式replace_component_ids。
不要更改源PDF、旧候选或旧审核来让检查通过。
用replay检查原始绘制顺序；外部对象穿插时不要把整块SVG随意放到最上层。
按workflow.md检查独立加载、资源、成员、坐标及缺件；有浏览器能力时运行quality。

返回运行命令、源PDF哈希/页码/Figure范围、编号图、选中成员及依据、排除项、
审核JSON、独立SVG及资源、导出完整性、执行失败和人工介入情况。
外观质量与分组判断分开报告；没有独立标注不报识别准确率。
失败时保留产物，报告失败命令、退出码、错误摘要及尚未检查的项目。
```

所有子命令可用`--help`查看真实参数。相同输入和条件跨模型测试见[cross-model-validation.md](cross-model-validation.md)。当前状态：**跨 Agent 未验证**；Codex本地回归通过不等于Gemini、DeepSeek已验证。
