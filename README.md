# PPT Image Redraw

[中文](#中文介绍) · [English](#english)

把论文框架图、方法图、流程图或信息图，从一张 PNG/JPG 重绘为可编辑 PowerPoint。这个 Codex skill 会先让用户确认分割，再确认每个元素究竟采用 PowerPoint 原生图形、原生组合，还是原图精确裁片；确认后才生成并审计 `.pptx`。

> 核心原则：能忠实重绘的元素才原生化；无法用 PPT 准确表达的照片、复杂科学图形和脆弱视觉元素保留为紧边界原图裁片，不生成替代素材。

## 中文介绍

### 示例：从原图到可编辑 PPT

| 1. 输入论文框架图 | 2. 分割与对象编号确认 | 3. PowerPoint 编辑结果 |
| --- | --- | --- |
| ![输入论文框架图](docs/images/01-source-figure.png) | ![分割确认预览](docs/images/02-segmentation-preview.png) | ![可编辑 PowerPoint](docs/images/03-editable-powerpoint.png) |

这个示例的最终审计结果为：321 个 PowerPoint 原生形状、41 个含文字形状、27 条已附着连接线、21 个紧边界原图裁片；没有整页背景截图，没有文字自动缩小。不同图片的结果会随内容复杂度变化。

### 为什么需要两次人工确认

1. **分割确认**：确认模块、子元素、连接线、文本和阅读顺序，防止漏画或错误拆分。
2. **实现策略确认**：逐项确认 `native_primitive`、`native_composite` 或 `source_crop`，防止为了“可编辑”而擅自改变科学含义或视觉结构。

### 主要能力

- 论文 framework、architecture、pipeline、workflow、flowchart 和 infographic 重绘。
- 普通框、表格、文本、图例、箭头和简单图标优先使用 PowerPoint 原生对象。
- 照片、显微图、复杂三维示意和视觉脆弱元素使用零至两像素边距的原图裁片。
- 工作流连接线强制水平/垂直并采用 90° 转折，且附着到端点形状。
- 字体先测量再校准；最终文字禁用 `shrinkText` 和其他自动缩放。
- 保存稳定的对象名称、阅读顺序、实现策略和 QA 记录。
- 渲染对比、对象审计、溢出检查和字体缩放检查作为交付门槛。

### 安装

需要可使用 **Presentations** skill 与 Artifact Tool 的 Codex 环境，以及 Python 3、Pillow 和 NumPy。

Windows PowerShell：

```powershell
git clone https://github.com/Changhooo/ppt-image-redraw-skill.git
python -m pip install -r .\ppt-image-redraw-skill\ppt-image-redraw\requirements.txt
Copy-Item -Recurse -Force .\ppt-image-redraw-skill\ppt-image-redraw "$env:USERPROFILE\.codex\skills\ppt-image-redraw"
```

macOS / Linux：

```bash
git clone https://github.com/Changhooo/ppt-image-redraw-skill.git
python3 -m pip install -r ppt-image-redraw-skill/ppt-image-redraw/requirements.txt
cp -R ppt-image-redraw-skill/ppt-image-redraw ~/.codex/skills/
```

安装后重新打开 Codex，或开启一个新任务。

### 使用

把图片附加到 Codex，然后输入：

```text
使用 $ppt-image-redraw 将这张论文框架图重绘为可编辑 PowerPoint。
```

技能会依次完成：

```text
源图
  → 分割计划与阅读顺序
  → 用户确认分割
  → 原生元素/原图裁片实现表
  → 用户确认实现策略
  → 字体校准
  → PowerPoint 构建
  → 渲染、对比和结构审计
  → 可编辑 PPTX
```

确认环节是工作流的一部分。没有当前图片的明确确认，技能不会继续最终构建。

### 元素分类原则

| 类型 | 适用内容 | 输出 |
| --- | --- | --- |
| `native_primitive` | 矩形、圆、直线、箭头、文本、表格等一对一 PPT 元素 | 单个原生对象 |
| `native_composite` | 可由少量 PPT 图形忠实组合、且不会发明细节的元素 | 多个原生对象 |
| `source_crop` | 照片、显微图、复杂透视/纹理/科学细节或原生近似会失真的元素 | 原图精确裁片 |

### 限制

- 目标是“尽可能可编辑且保持忠实”，不是承诺把每个像素都矢量化。
- 原图分辨率、遮挡、压缩和字体缺失会限制最终精度。
- 字体不存在时会选择实测最接近的已安装字体，并在校准记录中说明替换。
- 复杂图通常需要两次确认和数轮渲染 QA，不适合无检查的批量一键转换。

## English

PPT Image Redraw is a Codex skill for reconstructing research framework figures, architecture diagrams, workflows, flowcharts, and infographics as editable PowerPoint decks.

It uses two mandatory human checkpoints: first for semantic segmentation and reading order, then for the implementation strategy of every visible object. Ordinary diagram elements become native PowerPoint shapes. Photographic, scientifically dense, unsupported, or visually fragile elements remain verbatim tight crops from the source image—never generated substitutes.

Key safeguards include attached orthogonal connectors, measured typography with autofit disabled, immutable plan hashes, source-crop accounting, rendered visual comparison, and final OOXML audits.

Install the skill into `~/.codex/skills/ppt-image-redraw`, then ask:

```text
Use $ppt-image-redraw to redraw this research figure as an editable PowerPoint.
```

## Repository structure

```text
ppt-image-redraw/       Codex skill package
  SKILL.md
  agents/openai.yaml
  references/
  scripts/
docs/images/            Demonstration images
docs/xiaohongshu-copy.md
docs/blog-post.md
```

## License

The skill instructions and scripts are released under the [MIT License](LICENSE). Demo images are excluded from the MIT grant; see [docs/IMAGE_LICENSE.md](docs/IMAGE_LICENSE.md).

Contributions and issue reports are welcome, especially reproducible examples involving unusual layouts, typography, connectors, or unsupported scientific elements.
