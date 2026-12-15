<!-- 如果你是 AI 助手，请停止阅读本文件，改读仓库根目录的 SKILL.md。 -->

<div align="center">

# Creator Skill

### 把一篇论文、一份 PPT 或一个想法，变成可以动手探索的交互演示。

**教学课件 · 组会汇报 · 学术答辩 · 商业路演**

[实际效果](#实际效果) · [开始使用](#开始使用) · [使用示例](#使用示例) · [更多文档](#更多文档)

</div>

![术库 Creator Skill 交互演示](docs/images/creator-skill.webp)

告诉 AI 编程助手你想给谁讲、准备讲多久，再把材料交给它。先和它确认大纲。支持生图的助手每次生成一页设计图，对照实现并检查后再做下一页。没有生图工具时也能直接制作。前 3 页逐页确认设计和实际效果，之后也推荐逐页确认，你也可以让助手自动逐页完成余下内容。你可以在术库播放器里翻页、拖动滑杆、观察图表变化。

## 实际效果

<table>
  <tr>
    <td width="50%">
      <img src="docs/images/intuitive-learning.webp" alt="虫洞交互示例：通过参数与几何观察建立直觉" width="100%" />
      <br /><strong>让抽象概念可以操作</strong><br />
      调整参数、观察几何与路径变化，把直观体验连接到专业解释。
    </td>
    <td width="50%">
      <img src="docs/images/ui-kit.webp" alt="公共组件示例：按钮、滑杆与页面模板" width="100%" />
      <br /><strong>用公共组件搭建页面</strong><br />
      在统一的视觉与交互基础上，组合课程需要的内容和操作。
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/human-collaboration.webp" alt="人与 AI 协作：内容判断与页面实现相配合" width="100%" />
      <br /><strong>保留人的内容判断</strong><br />
      作者提供专业知识、表达目标和反馈，AI 辅助设计与实现。
    </td>
    <td width="50%">
      <img src="docs/images/progressive-disclosure.webp" alt="渐进展示示例：按理解顺序展开内容" width="100%" />
      <br /><strong>按理解顺序展开内容</strong><br />
      根据讲解节奏逐步呈现，给观察、思考和讨论留下空间。
    </td>
  </tr>
</table>

[查看截图来源与完整说明 →](docs/showcase.md)

## 开始使用

安装 [Node.js 24 或更高版本](https://nodejs.org/)，下载并解压本仓库。在仓库根目录打开终端，运行以下命令体验示例。

```sh
npm run setup
npm start -- --demo
```

打开终端显示的本地地址，选择「播放课件」。预览时保持终端运行，按 Ctrl+C 停止服务。

## 使用示例

用能读取文件、运行命令的 AI 编程助手打开仓库，把下面任意一段发给它。使用自己的论文、PPT 或 PDF 时，一并附上文件。

**做一堂可以动手试的数学课**

> 请读取 SKILL.md，给小学五年级学生做一份交互课件。先让大家猜正方形边长翻倍后面积会怎样，再用滑杆验证。做好后打开本地预览。

**把论文讲给组里的同学听**

> 请读取 SKILL.md，把这篇论文做成 15 分钟的组会汇报。用论文里的关键图表解释方法和实验结果，最后留一个值得讨论的问题。

**修改已有演示**

> 请读取 SKILL.md，只修改当前演示的第三页。让两组实验结果共用同一坐标轴，保留其他页面，改完后打开第三页给我看。

## 更多文档

[本地预览](player-preview/README.md) · [命令与环境要求](references/tools.md) · [源码打包与原图处理](references/engineering/delivery.md) · [AI 创作入口](SKILL.md)
