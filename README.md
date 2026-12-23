<p align="center">
  <img src="assets/banner.png" alt="painting-studio-skill banner" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache--2.0-1f5e6a"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-1f5e6a">
  <img alt="OpenCode skill" src="https://img.shields.io/badge/OpenCode-skill-d7b36a">
  <img alt="version 3.5" src="https://img.shields.io/badge/version-3.5-9ccfa5">
</p>

# painting-studio-skill

OpenCode / agent skills for painting.

Two skills in one repository:

| Skill | What it is |
|---|---|
| [`painting-studio/`](painting-studio/SKILL.md) | 专业绘图绘画工作室：真实画笔后端（MyPaint / GIMP / Krita）+ 分层 SVG + 实时画板 + 七阶段流程 + QA；另含 3.4 **reference-faithful** 与 3.5 **reference-25d** 两条参考忠实路线。 |
| [`canvas-design/`](canvas-design/SKILL.md) | Anthropic 的 canvas-design skill：用设计哲学产出 .png / .pdf 视觉作品（Apache-2.0，随附 30 个 OFL 开源字体）。 |

## 案例 / Showcase

同一张参考图（1155×1536），三种看法：**参考 → 3.4 reference-faithful → 3.5 reference-25d**。

[![Same reference, three ways](assets/showcase/pond-comparison.jpg)](examples/pond/README.md)

- 左：用户提供的参考图 · 中：3.4 锁定 underpainting + 方向性数字油画笔触 · 右：3.5 锁定 albedo + 2.5D 材质。
- 完整原图与生成图、回执、参数见 [`examples/pond/`](examples/pond/README.md)。
- `real_brush=false`：两条参考忠实路线都是数字模拟，不是物理油画或原生笔刷。

<p align="center">
  <img src="assets/showcase/pond-detail-100pct.jpg" alt="100% detail comparison" width="92%">
</p>

<p align="center"><sub>100% 细节：参考（左） vs 3.5 reference-25d（右） · height map：<a href="assets/showcase/pond-height-3.5.jpg">pond-height-3.5.jpg</a></sub></p>

## painting-studio 三条路线

1. **主路线：真实笔刷 + 矢量 SVG**
   - MyPaint（libmypaint）为主，GIMP 整层后端可用，Krita 为实验后端。
   - 七阶段流程、三道闸门、20 条审美清单、实时 HTML 画板、分层 SVG 回放。
   - 入口：`python painting-studio/scripts/run.py selftest`
2. **3.4 reference-faithful（参考忠实）**
   - 把用户参考图当锁定 underpainting，只在已有结构上叠加受控方向性数字油画笔触与局部色高。
   - 不改对象位置/数量、大色域、负空间；水印默认保留。
   - 诚实声明：`real_brush=false`，是数字模拟笔触，不是物理油画或原生笔刷。
   - 入口：`python painting-studio/scripts/reference_faithful_run.py selftest`
3. **3.5 reference-25d（2.5D 参考材质）**
   - 参考图 = 锁定 albedo；一次本地确定性 pass：height → normals → subtle grazing light → pigment grain。
   - 0 次图像模型调用；`real_brush=false`。
   - 入口：`python painting-studio/scripts/reference_25d_run.py selftest`

## 安装（OpenCode）

把两个目录复制到你的 OpenCode skills 目录，例如：

```powershell
# 用户级（Windows 示例）
Copy-Item -Recurse painting-studio  "$env:USERPROFILE\.config\opencode\skills\painting-studio"
Copy-Item -Recurse canvas-design   "$env:USERPROFILE\.config\opencode\skills\canvas-design"
```

也可以放进项目的 `.opencode/skills/`。之后在对话里说「画画」「临摹」「参考忠实」等即可触发 `painting-studio`；说「海报」「设计」「canvas」触发 `canvas-design`。

## 环境

- Python 3.10+，`Pillow`、`NumPy`、`SciPy`
- 可选：MyPaint / GIMP / Krita（主路线真实笔刷后端）、ImageMagick、Chrome、ffmpeg
- `python painting-studio/scripts/run.py doctor` 可做本地软件体检

## 目录

```
assets/                     logo、banner、social preview、案例展示图
examples/pond/              原图 + 3.4 / 3.5 生成图 + 回执
painting-studio/
  SKILL.md                 入口与规则
  references/              技法、媒介、QA、reference-faithful / reference-25d 路线
  scripts/                 绘画引擎、真实笔刷后端、QA、两个参考忠实 CLI
  knowledge/ styles/ templates/ versions/
canvas-design/
  SKILL.md  LICENSE.txt  canvas-fonts/
```

`painting-studio/versions/` 保留 v3.3、v3.4 的版本快照。品牌资产：`assets/logo.svg`、`assets/logo.png`、`assets/banner.png`、`assets/social-preview.png`（1280×640；GitHub 无 API，请在 Settings → General → Social preview 手动上传）。

## 许可

本仓库整体按 **Apache License 2.0** 发布（见 `LICENSE`）。
`canvas-design/` 来自 Anthropic，保留其 `LICENSE.txt`（Apache-2.0）；`canvas-design/canvas-fonts/` 内每个字体随附自己的 OFL 文本。详见 `NOTICE`。

## 诚实边界

- 不调用 AI 生图模型（`painting-studio` 主路线）。
- reference-faithful / reference-25d 路线是**数字模拟**：`real_brush=false`，不是物理油画，也不是原生笔刷。
- 参考图的水印/覆盖层默认保留，不做未经确认的修补。
- 实际模型 Token 没有宿主回执时写 `unknown`；本地渲染 `token_model_calls=0`。

## 验证命令

- `python painting-studio/scripts/run.py selftest`：核心文件、画笔引擎与通用 QA 冒烟测试。
- `python painting-studio/scripts/run.py selftest-all`：在核心冒烟测试之外，继续运行任务路由、3.4 reference-faithful 与 3.5 reference-25d 路线自测；任一路线失败都会返回非零退出码。

### 3.5 材质参数覆盖

3.5 默认仍是固定、可复现的参数。需要适配另一种材质时，可用 JSON 覆盖，并由 `render-receipt.json` 记录实际参数：

```bash
python painting-studio/scripts/reference_25d_run.py paint reference.webp out --config material.json
```

未提供配置时，结果与默认路线保持一致；未知配置键会直接报错，避免静默拼写错误。

### 按媒介自动路由

每种画法使用不同的技能契约，不再把所有绘画都当成同一种流程。先运行：

```bash
python painting-studio/scripts/run.py route "水彩风景，保留湿边和纸纹"
```

它会返回专用 references、后端和 QA 契约；严格参考忠实、2.5D 材质、印花循环、线稿、水彩水墨、油画水粉和扁平插画分别走不同路线。明确的参考操作与媒介描述分开：媒介作为 `medium_hints`，并须核实模拟引擎是否适合该媒介。如果交付契约冲突，则返回 `ambiguous=true`，要求先明确路线，不会静默选择。
