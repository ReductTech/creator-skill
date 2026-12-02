# 通用本地执行说明（5.2.1）

任何具备本地文件读取、命令执行、图片查看能力的Agent均使用同一套入口和JSON协议。明确读取文档即可，不依赖某个平台自动加载Skill，也没有按模型厂商分支的实现。接口通用不等于所有Agent、操作系统均已实测。

## 1. 从哪里开始

解压完整包后，进入`creator-paper/`目录。以下命令全部从该目录执行。PDF、旧提取、审核和输出路径放入`jobs/*.json`，数据路径相对于**作业JSON所在目录**，不依赖终端当前目录。

先用现有Python只读检查（缺依赖或版本错误时doctor与帮助仍可运行）：

```text
python scripts/paperfigure_components.py --help
python scripts/paperfigure_components.py doctor --profile browser --result ../execution/doctor.json
```

doctor输出Python、核心/浏览器依赖的实际/要求版本、引擎版本、源码树SHA-256；使用冻结包时还显示ZIP SHA-256。core用于提取/审核/导出/回放；browser额外检查质量审计和DOM所需依赖。

## 2. 仅使用固定、已声明的版本

CPython **3.13.0**；PyMuPDF **1.28.2**；pypdf **7.1.1**；fonttools **4.62.1**；Pillow **12.2.0**。浏览器操作另需playwright **1.65.2**、numpy **2.4.4**、scipy **1.17.1**。requirements.lock.txt使用精确版本，不把未验证范围当作支持。内部评估器历史依赖文件不作为当前支持范围，不能用其范围覆盖公开锁定清单。

环境不符时看`environment.errors`或`error.details.environment`及`repair.commands_argv`。不要自动修改全局环境。先选中确切的CPython 3.13.0，再手动创建项目本地环境，例如Windows：

```text
python -m venv .venv
.venv/Scripts/python.exe -m pip install --proxy http://127.0.0.1:17997 -r requirements.lock.txt
.venv/Scripts/python.exe scripts/paperfigure_components.py doctor --profile browser
```

上面代理为**本次Windows机器已有的网络约定**；其他机器按其明确的网络配置使用`--proxy`或省略。doctor可通过`--pip-proxy`生成相应的复制命令，不会自动配置代理或安装包。Windows启动器`py -3.13`不保证补丁版本为3.13.0，必须以doctor复查为准；其他系统的本地环境解释器通常为`.venv/bin/python`，使用同一入口。质量审计还需要可用的Chromium/Chrome/Edge，doctor不自动下载浏览器。

后续命令中的`python`均表示已经通过doctor的解释器；也可直接用上述本地环境解释器路径替换。

## 3. 旧记录流程：未知版本先核验，不猜测

旧V5.2提取没有生产版本元数据时，直接link-fonts/replay会返回**待核验，退出3**，不会重新进入四个空格的分段匹配。不要自行补写“生产于1.28.2”。

```text
python scripts/paperfigure_components.py run --job jobs/01-verify-old.json
python scripts/paperfigure_components.py run --job jobs/02-link-old.json
python scripts/paperfigure_components.py run --job jobs/03-replay-old.json
```

01使用原PDF的SHA-256、全部ID/顺序/物理记录/指纹、分段定位、坐标系与字体/图片字节做严格核验，再用原PDF重新核对文字来源。成功后写**新的**`../extract/`与compatibility-report.json，`producer_environment`仍为null（未知），另记已验证的reader环境。它不是对旧生产版本的猜测。02写`../linked-extract/`；03生成`../ordered-replay/scene.svg`、scene.html、replay.json、geometry与字体/资源证据。原审核不变。

若出现分段索引或其他差异，01只写待核验报告，不生成可冒用的替代primitives，不把索引变化诊断为缺字，不重分组。已注明原版本时，恢复该版本和配套原引擎；原版本未知时应提供原环境清单，不能猜测。当前引擎不宣称运行在1.26.6受支持。也可另起目录重新提取，但不得用新ID/新候选覆盖旧审核。

## 4. 新提取流程

```text
python scripts/paperfigure_components.py run --job jobs/04-extract-new.json
python scripts/paperfigure_components.py run --job jobs/05-review-new.json
python scripts/paperfigure_components.py run --job jobs/06-replay-new.json
```

04生成`../new-flow/extract/`，包含primitives、candidates、原图、资源及实际producer_environment。05读取`../new-flow/decisions.json`；本包示例为空决定，生成全为proposed的独立新审核，不自动确认任何语义组件。06仅作原序绘制流回放，成功不代表组件已识别正确。旧B面板35件及59个待审候选不被这个独立流程替换。

示例中输入PDF副本在`../inputs/source.pdf`。replay的JSON显式传pdf路径；即使原提取中的绝对来源路径已移位，也只接受SHA-256一致的原PDF。可复用jobs/07-export-B.json、08-catalogue.json重导既有审核及索引，不能重跑覆盖现有输出目录。

## 5. 作业与结果协议

```json
{
  "schema_version": 1,
  "action": "replay",
  "parameters": {
    "primitives": "../../linked-extract/primitives.json",
    "review": "../../review/component-review.json",
    "pdf": "../../inputs/source.pdf",
    "output": "../../ordered-replay"
  },
  "result_file": "../../execution/03-replay-old.json"
}
```

标准输出和报告均为UTF-8 JSON。退出0/status=success表示该步骤完成；退出2/status=failed表示参数、环境或处理失败；退出3/status=needs_verification表示记录兼容性等尚未证明。先看exit_code、status、error.code/message/details，再查看outputs指向的文件、compatibility-report.json或processing_log。不要只因文件存在就认定成功。报告目录缺失时会创建，但处理输出必须是新目录。

受支持的执行方式是上述统一入口，兼容脚本也转发到同一调度器；底层评估器模块原样保留，不作为绕过检查的独立接口。

任务文件里的ID、成员和决策是输入数据，不能从日志成功推导审核确认。已成功的作业重复执行会因输出目录存在而失败；复跑请为parameters.output及result_file改用新位置，保留历史结果。

## 6. 质量审计和定位

先复制**完整提取目录**到新审计样本，包含candidates.json、primitives.json、pdf_operations.json、原图、pdf_fonts和pdf_images；再复制同一轮最终component-review.json与component-library，保留资源路径和selection哈希。--visual-ids接收UTF-8 JSON数组文件路径，不是逗号字符串。详见references/component-extraction/workflow.md。

locate --region合法值只有upper-right、upper-left、lower-right、lower-left。上半区等任意范围用Figure局部坐标--bbox；例如473×272 pt的上半区为0,0,473,136。extract的bbox则使用原PDF页面坐标。JSON作业中bbox直接写四元素数组。

本次完整实测为Windows AMD64和上述固定版本组合；没有据此宣称每种Agent或平台都已实测。旧版本和新版本均保持本地待审，不自动提交或推送。


## JSON对象校验补修

作业外层与parameters都必须是JSON对象。parameters没有可传参数时写`{}`；缺失、null、数组或标量均返回INVALID_JOB、退出码2。非法JSON文本也返回INVALID_JOB。结构化标准输出和显式--result报告一致，不输出异常堆栈。

旧成果和其原环境元数据原样保留。补修使源码树哈希变化，不能悄悄改写旧记录的reader哈希。若需继续处理，可执行jobs/09-verify-current-build.json，以原PDF写新核验副本，再执行jobs/10-replay-current-build.json。交付中的实际验证副本在current-build-verified/，它不替换旧成果。模板输出verified-current/尚不存在，方便显式复跑；再次复跑仍须改用新目录。
