---
name: painting-studio
description: >-
  专业绘图/绘画工作室：用本地绘画软件的真实笔刷从参考图与 prompt 出发，
  交付可编辑的分层 SVG 成品，保留真实画布快照和笔触日志供回放，并生成本地实时 HTML 画板供观看与批注。
  覆盖铅笔/炭笔/钢笔/圆珠笔/工笔白描、水彩/水墨/工笔重彩、水粉/丙烯/油画/点彩、
  版画/彩铅/马克笔/扁平插画/装饰纹样，含绘画理论、构图、读画拆解、笔触引擎、
  七阶段流程、三道闸门、客观验收与风格卡闭环。
  Professional vector painting studio: reference reading, composition, real brush backends,
  layered replayable SVG artwork, live HTML board with inline feedback, and a
  measurable QA gate. Triggers: 画画、画一幅、绘制、临摹、重画、复刻、参考图作画、
  素描、铅笔画、钢笔画、圆珠笔、速写、线稿、白描、工笔、水墨、写意、水彩、水粉、
  丙烯、油画、厚涂、点彩、版画、木刻、丝网、彩铅、马克笔、扁平插画、纹样、
  画板、实时画板、看着画、逐笔、笔触、SVG 画、矢量画、参考忠实、reference-faithful、
  锁定底稿、数字油画笔触、局部色高、2.5D、2.5D 材质、reference-25d、painting、drawing、
  illustration、watercolor、gouache、oil painting、sketch、line art、SVG artwork。
  不用于：AI 生图模型出图（那是 a6api-image-gen / agnes）、纯图标/logo/架构图（vector-draw）、
  3D 建模（3d-modeling）、照片修图（那是图片编辑，不是绘画）。
---

# painting-studio · 专业绘图绘画工作室

> 版本：3.5（2026-12-22 加 reference-faithful 参考忠实路线 + reference-25d 2.5D 材质路线；3.4 快照在 `versions/3.4/`，3.3 快照在 `versions/3.3/`）

**一句话**：用本地绘画软件的真实笔刷作画，实时画板展示落笔并收集意见，交付可编辑的分层 SVG。

## 铁律（六条，不可跳过）

1. **用真实软件画笔作画**。主画笔是 MyPaint 引擎（`libmypaint` DLL）与 GIMP 真实笔刷
   （`brush_backends.py`）；`brush_engine.py` 只做矢量辅助（构图打底/矢量层/兜底），不是主力。
   不调任何生图模型。
2. **成品必须是真矢量**。纯 SVG，允许原生 `<filter>`，禁止 `<image>` 与 base64 位图。
3. **必须分层**。`<g id="layer-NN-名称">`，每层可单独重画；少于 3 层不算完成。
4. **保留每笔及其绘制顺序**。真实笔迹记录在 `strokes.json`；画板按实际像素快照回放，SVG 由各层真实像素转成路径。
5. **过程必须可见**。开画前先启动画板；不是画完才给人看。
6. **不验收不交付**。客观指标 + 20 条审美清单 + 画板 E2E，三层都过才算完成。

> **3.4 参考忠实路线（用户已授权的特例，2026-12-22）**：用户要求「严格忠实参考图 / 锁定底稿 / 只加笔触」时，走 `references/reference-faithful.md`。该路线以用户参考图为锁定 underpainting，只加受控方向性数字笔触与局部色高，输出 PNG + 高度图；不是矢量 SVG，也不是真实笔刷（`real_brush=false`）。上面六条铁律只适用于主路线，3.4 路线按该文档执行。
>
> **3.5 2.5D 参考材质路线（2026-12-22）**：参考图构图已对、只想加克制的材质起伏时，走 `references/reference-25d.md`。锁定 albedo，只跑一次本地 2.5D 材质 pass（height → normals → subtle grazing light → pigment grain），0 次图像模型调用；同样 `real_brush=false`。


## 先路由，再画

不同媒介不是同一套算法。开始任何任务前，先运行任务路由，只加载对应的媒介 references：

```powershell
python $S\\run.py route "严格忠实复刻这张水彩参考图"
```

路由会先按参考忠实 / 2.5D 材质 / 印花循环 → 线性媒介 → 水彩水墨 → 油画水粉丙烯 → 扁平插画的顺序检测，明确锁定参考或 2.5D 的操作优先，来源媒介仅作为 medium_hints；仍须核实当前油画式模拟是否适合该媒介，不得直接把油画效果套在水彩上。若多个交付契约冲突，返回 ambiguous=true，必须先明确选择，不能静默套用优先级。路由结果给出 skill_files、后端和 QA 契约；不要把水彩的湿边规则、油画的厚度规则、线稿的压力节奏、印花的接缝 QA 混在一起。reference-faithful 与 reference-25d 是 PNG/高度图特例，不套用主路线的真实笔刷 SVG 铁律。

## 快速开始

```powershell
$S = "<SKILL_DIR>\scripts"

# 0. 自检 + 本地软件体检（第一次用先跑）
python $S\run.py selftest
python $S\run.py doctor

# 0.5 真实画笔自检 / 力度标定 / 基准（三后端见 references/brush-backends.md）
python $S\brush_backends.py --selftest --out-dir $env:TEMP\painting-brushes
python $S\force_calibration.py --out-dir $env:TEMP\painting-calib
python $S\bench_brushes.py --out-dir $env:TEMP\painting-bench --n 20

# 1. 建作品
#    有参考图：读画拆解自动跑；mode 默认 copy（临摹）
python $S\run.py init my-art --title "作品名" --size 1200x820 --media gouache --ref 参考图.jpg
#    只有 prompt：自设蓝本（见 references/prompt-to-picture.md）；mode 默认 original
python $S\run.py init my-art --title "作品名" --size 1200x820 --media gouache --assume "主体=…；光=…"

# 2. 开画板（自动打开 Chrome，你能实时看到）
python $S\run.py board --workdir <PROJECTS>\my-art

# 2.5 正式作画前先出三张小稿（明度 / 色彩 / 边缘）
python $S\run.py studies --workdir <PROJECTS>\my-art

# 3. 按作画单出阶段画面，格式见 references/brush-backends.md
python $S\run.py paint job.json --workdir <PROJECTS>\my-art --through 2
#    批注和阶段确认后，继续作画并生成分层 SVG：
python $S\run.py gate --workdir <PROJECTS>\my-art --approve 1 --note "构图与色板确认"
python $S\run.py paint job.json --workdir <PROJECTS>\my-art

# 4. 验收
python $S\run.py qa --workdir <PROJECTS>\my-art

# 4.5 技术 / 审美分离的固定评审表
python $S\run.py review --workdir <PROJECTS>\my-art

# 4.6 同一参考的临摹 / 变体 / 原创对照测试（可选）
python $S\run.py compare --reference 参考图.jpg --workdir <PROJECTS>\my-art-compare

# 5. 风格卡
python $S\run.py style --workdir <PROJECTS>\my-art --update
```

## 3.4 参考忠实路线（锁定底稿，数字模拟笔触）

用户明确要求「严格忠实参考图」或程序化重绘已偏离参考时使用（细则 → `references/reference-faithful.md`）：

```powershell
$S = "<SKILL_DIR>\scripts"
python $S\reference_faithful_run.py context <PROJECTS>\my-pond\context --source "参考图.webp"
python $S\reference_faithful_run.py paint "参考图.webp" <PROJECTS>\my-pond\out 340507 0.86
python $S\reference_faithful_run.py qa <PROJECTS>\my-pond\out --expect 1155x1536
```

- 用户参考图 = 锁定 underpainting；不改对象位置/数量、大色域和负空间。
- 只加方向性数字油画笔触 + 局部色高；`real_brush=false`，不宣称物理油画或原生笔刷。
- 水印默认保留（`clean_overlay=False`）；任何清理需单独确认。
- 预算：1 次分析 + 1 次 baseline，0 A/B，0 无证据重试；实际 Token 无宿主回执写 `unknown`。

## 3.5 2.5D 参考材质路线（锁定 albedo，本地确定性）

参考图构图已对、只想加一层克制材质起伏时使用（细则 → `references/reference-25d.md`）：

```powershell
$S = "<SKILL_DIR>\scripts"
python $S\reference_25d_run.py paint "参考图.webp" <PROJECTS>\my-pond\out
python $S\reference_25d_run.py qa <PROJECTS>\my-pond\out
```

- 参考图 = 锁定 albedo；只跑一次 `height → normals → subtle grazing light → pigment grain`，0 次图像模型调用。
- 不重画、不新增/删除对象，不改水印；`real_brush=false`。
- 视觉失败只允许调材质强度一次，不得改对象布局；宿主无回执时 Token 写 `unknown`。

## 本地绘图软件怎么用（已有工具，不新装）

| 软件 | 在流程里的活 |
|---|---|
| MyPaint / GIMP 3.2.6 / Krita 5.3.5 | 真实笔刷后端与分层文档。MyPaint、GIMP 已实测，Krita 入口保留为实验后端，状态见 `references/brush-backends.md`。 |
| ImageMagick 7.1.2-38 | 参考拼版（`local_tools.py sheet`）、对比与 RMSE 差异图（`local_tools.py diff`） |
| Blender 5.2 | 厚涂高度图的斜光实验（可选） |
| Chrome | 权威渲染（`vector-draw/scripts/render.py`） |
| ffmpeg | 逐笔回放导出 MP4（命令见 `local-tools.md`） |

一键体检：`python $S\run.py doctor`（实测版本：ImageMagick 7.1.2-38 / GIMP 3.2.6 / Krita 5.3.5 / Blender 5.2.2 / Chrome 159 / ffmpeg 7.1）

## 七阶段与三道闸门

```
① 读画拆解 ─[闸门①]─ ② 构图与色板 ─ ③ 起草大形 ─ ④ 铺大关系
                                                      ↓
              ⑦ 细节收尾 ─[闸门③]─ ⑥ 笔触塑造 ─[闸门②]─ ⑤ 铺色
```

- **闸门①**：媒介判断 / 构图锚点 / 色板与明度目标，确认后才往下。
- **闸门②**：大关系与笔触方向，确认后深入。
- **闸门③**：成品验收，确认后交付。
- 其余阶段自动推进，画板实时可见，不打断。

详细流程 → `references/workflow.md`

## 选媒介（先判，再画）

| 参考图特征 | 媒介 | 读 |
|---|---|---|
| 靠线+排线，颜色少 | 铅笔/炭笔/钢笔/圆珠笔/白描 | `references/media-pencil-ink.md` |
| 透明叠色、湿边、大面积留白 | 水彩/水墨/工笔重彩 | `references/media-watercolor.md` |
| 笔触有厚度、覆盖力强、斜光有反光 | 水粉/丙烯/油画/点彩 | `references/media-paint.md` |
| 色块平、边界硬、套色、可平铺 | 版画/彩铅/马克笔/扁平/纹样 | `references/media-print-deco.md` |
| 粉彩/拼贴/漫画网点/涂鸦/像素/速写 | 补充媒介 | `references/media-more.md` |

判据在每份文档第一节「媒介判断」。**判错媒介 = 后面全废**。

## 只有 prompt（没有参考图）

走 `references/prompt-to-picture.md`：拆 8 槽位 → 按关键词定媒介 → 按情绪定构图与光 →
写 `anchors.json`（`note` 标「自设」）→ 七阶段照画。

## 读画拆解（第一道工序）

```powershell
python $S\run.py analyze 参考图.jpg --workdir <PROJECTS>\my-art
```

产出 `reference-analysis.json/.md`、`reference-annotated.png`（构图辅助线叠加）、
`palette.json`、`anchors.json`（蓝本锚点，防跑偏）。

**没有参考图（纯 prompt 创作）**：不走 `analyze`，自己写一份 `anchors.json`（视觉重心 /
地平线 / 主色目标 / 死黑上限）当「自设蓝本」，`note` 里写明「自设」——QA 对自设蓝本
的锚点偏移只报警告（需人判断改画还是改意图），不会当成硬伤。

方法 → `references/reference-analysis.md`

## 真实画笔（主力）

MyPaint 使用发行版自带的笔刷与原生画布。用 `force_calibration.py` 给所选笔刷测力度，采样点可带压力和时间间隔。GIMP 按整层批量运行。各软件的能力与作画单格式见 `references/brush-backends.md`。

模型按阶段读画，脚本按区域/图层批量驱动真实笔刷。默认每 25 笔给画板留一帧 MyPaint 快照，并按状态只加载有变化的画面。模型默认在构图、铺色、笔触、交付四处检查图像。用缩略图看全局，用原像素裁图确认新笔、焦点、异常或用户批注。复用作画单和已知标定结果，媒介手册按需读取。验收与用量统计方法见 `references/workflow.md`。

## 笔触引擎（矢量辅助 / 兜底：五支笔）

> 仅在需要矢量底稿、色块、构图线、或没有真笔刷可用时用；不是主力画笔。

```python
import brush_engine as BE
c = BE.Canvas(1200, 820, "标题", seed=20261220, media="gouache")
L = c.add_layer("01 大关系")
c.block(L, [...], "#8FA6AA", 1.0, smooth=True)        # 平涂剪影
c.taper(L, [(x0,y0),(x1,y1)], "#54686C", width=10)     # 变宽真笔触（主力）
c.stroke(L, [(x0,y0),(x1,y1)], "#3E5A6E", width="thin")# 等宽线（排线/线稿）
c.hatch(L, x, y, w, h, "#241F18", angle=28, spacing=9) # 排线
c.wash(L, c.organic(cx,cy,rx,ry), "#FFF3CE", 0.6)      # 水彩湿块
c.dab(L, x, y, rx, ry, "#FFF8E0", 0.6)                 # 点彩/光斑
clip = c.define_clip("far", outline)                    # 形体剪裁
c.taper(L, pts, color, clip=clip)                       # 笔触不出界
c.save_svg("artwork.svg"); c.save_strokes("strokes.json")
c.save_state("state.json", "s4-mass", "铺大关系", "")
```

技术细节 → `references/svg-technique.md`

## 实时画板

- 作品 / 洋葱皮 / 并排对比 / 参考图 四种视图
- 构图辅助线（三分 + 黄金点）
- 缩放（−/+ / 适应 / 1:1）+ 拖拽
- **回放**（滑杆 + 四档速度）。原矢量演示逐笔回放，真笔画按已保存的真实画面回放。
- 七阶段进度 + 图层笔触数 + 闸门状态
- **批注框**：你写的意见落盘成 `feedback.json`，我下一轮直接读

协议与 API → `references/board-protocol.md`

## 批注闭环

```powershell
# 我每轮开工先读你的批注
python $S\run.py feedback --workdir <PROJECTS>\my-art
```

处理优先级：`方向问题` > `必须改` > `意见` > `夸奖`（不改但说明方向对）。

## 验收（三层）

```powershell
python $S\run.py qa --workdir <PROJECTS>\my-art
python $S\e2e_board.py --workdir <PROJECTS>\my-art
```

| 层 | 通过条件 |
|---|---|
| 客观 | `qa/report.json` 的 `status == "ok"`（0 ERROR） |
| 审美 | 20 条清单逐条确认（脚本只标「待确认」，不代判） |
| 评审 | `run.py review` 技术 T1–T8 通过，人工审美 A1–A10 通过 |
| E2E | 画板 `e2e_board.py` 全 PASS（23–26 项，随有无参考图） |

指标与判据 → `references/qa.md`

## 风格沉淀

```powershell
python $S\run.py style --workdir <PROJECTS>\my-art --update
```

生成 `styles/card-<slug>.md`（线条/色板/笔法/滤镜/明暗习惯）+ 追加 `styles/evolution.md`。
下次创作抄「下次复用的默认值」，再故意改一个变量——这是变体，也是风格演进的唯一方式。

三阶段循环 → `references/style-development.md`

## 文件索引

| 文件 | 内容 |
|---|---|
| `references/foundation.md` | 绘画理论总纲（透视/解剖/明暗/色彩/构图/边缘/笔触/审美清单） |
| `references/reference-analysis.md` | 读画六步法与输出约定 |
| `references/media-pencil-ink.md` | 铅笔/炭笔/钢笔/圆珠笔/点刻/工笔白描 |
| `references/media-watercolor.md` | 水彩/水墨/工笔重彩 |
| `references/media-paint.md` | 水粉/丙烯/油画/点彩 |
| `references/media-print-deco.md` | 版画/彩铅/马克笔/扁平插画/纹样 |
| `references/media-more.md` | 补充媒介：色粉/拼贴/漫画网点/涂鸦/像素画/速写 |
| `references/prompt-to-picture.md` | 只有 prompt 时：拆槽位→定媒介→定构图→自设蓝本 |
| `scripts/local_tools.py` | 本地软件体检、ImageMagick 拼版/差异、.ora 分层解析、.myb 笔刷参数 |
| `references/svg-technique.md` | 笔法实现、滤镜配方、分层、性能、禁止事项（矢量辅助层） |
| `references/brush-backends.md` | 真实画笔后端：libmypaint/GIMP/Krita 入口、力度标定、基准、踩坑 |
| `references/first-principles.md` | 第一性原理拆画：主体、空间、明度、色彩、笔触、工序与改进点 |
| `references/accumulation.md` | 经验、审美、素材、工具四类积累库规则 |
| `references/extensions.md` | 本机扩展盘点、底层接口与安装原则 |
| `references/workflow.md` | 七阶段与三道闸门、返工规则 |
| `references/qa.md` | 客观指标判据 + 20 条审美清单 + 常见误判 |
| `references/board-protocol.md` | 画板功能、批注闭环、API、E2E |
| `references/local-tools.md` | 本机工具实测路径与命令、项目结构 |
| `references/style-development.md` | 临摹→变体→原创、风格卡用法 |
| `references/pitfalls.md` | 踩坑库（渲染/QA/画板/工作流/环境） |
| `references/reference-faithful.md` | 3.4 参考忠实路线：锁定参考底稿 + 数字笔触 + 色高 + QA |
| `references/reference-25d.md` | 3.5 2.5D 参考材质路线：锁定 albedo + height/normals/light/grain + QA |
| `templates/style-card.md` | 风格卡模板 |
| `templates/reference-report.md` | 读画报告模板 |
| `scripts/brush_engine.py` | 矢量笔触引擎（辅助/兜底：五支笔 + 渐变 + 剪裁 + 回放） |
| `scripts/brush_backends.py` | 真实画笔统一调用入口 |
| `scripts/gimp_backend.py` | GIMP 独立实例、真实笔刷回执与 RGBA 导出 |
| `scripts/krita_backend.py` | Krita 私有桌面实验后端，未通过本轮真实落笔回执验证 |
| `scripts/paint_pipeline.py` | 分层执行笔刷、写实时状态、导出可编辑 SVG |
| `scripts/force_calibration.py` | 力度标定纸（6 笔刷 × 5 压力：笔宽/覆盖率/暗度） |
| `scripts/bench_brushes.py` | 后端基准（速度 / 可重复性 / 落笔包围盒） |
| `scripts/extensions.py` | 扩展/笔刷/底层接口盘点，写入 `knowledge/tools.md` |
| `scripts/accumulate.py` | 作品经验、审美、素材、工具四类积累 |
| `scripts/stroke_planner.py` | 区域与笔势 → 真实笔刷作画单 |
| `scripts/design_sheet.py` | 明度 / 色彩 / 边缘三张作画前小稿 |
| `scripts/review_rubric.py` | 技术 / 审美分离的固定评审表 |
| `scripts/compare_runs.py` | 同参考临摹 / 变体 / 原创对照测试 |
| `scripts/reference_analyzer.py` | 读画测量 |
| `scripts/reference_faithful.py` | 3.4 参考忠实引擎（ReferenceFaithfulPainter） |
| `scripts/reference_faithful_run.py` | 3.4 参考忠实 CLI：context / paint / qa / selftest |
| `scripts/render_25d_oil.py` | 3.5 2.5D 材质 pass 底层脚本（height → normals → grazing light → grain） |
| `scripts/reference_25d_run.py` | 3.5 2.5D CLI：paint / qa / selftest |
| `scripts/board_server.py` | 画板服务（标准库，无依赖） |
| `board.html` | 画板页面 |
| `scripts/painting_qa.py` | 验收（客观 + 审美清单） |
| `scripts/style_card.py` | 风格卡与演化日志 |
| `scripts/e2e_board.py` | 画板 E2E（真 Chrome） |
| `scripts/demo_lake.py` | 端到端范例（可照抄） |
| `scripts/run.py` | 统一入口 |

## 不做什么

- 不用 AI 生图模型（ComfyUI/SD/云端出图都不调）
- 不产位图成品（允许 PNG 预览，交付物是 SVG）
- 3.4/3.5 参考忠实路线除外：按用户授权输出 PNG + 高度图（数字模拟，非矢量，`real_brush=false`）
- 不做纯图标/logo/架构图（→ `vector-draw`）
- 不做 3D（→ `3d-modeling`）
- 不装新依赖、不改全局配置、不往 C 盘写大文件

## 已知限制（如实说明）

- **保真与编辑粒度**：真笔迹矢量化后可分层和逐色编辑。单笔资料及批次画面另存，SVG 路径代表着墨区域。高纹理图应实测文件大小和放大后的边缘质量。
- **软件落笔能力不同**：逐点压力和时间间隔以 MyPaint 原生流程标定。各后端的测试结果与限制见 `references/brush-backends.md`。
- **SVG 滤镜是近似**：水彩湿边、油画厚涂靠 `feTurbulence`/`feSpecularLighting` 近似，
  达不到真实颜料 100% 效果；`media-paint.md` 里给了「近似到什么程度算合格」的判据。
- **风格卡色板按笔触数统计**（不是面积），深色笔触多的画会偏暗，需人复核。
- **参考图的水印/压缩伪影不会自动清除**，读画报告里会提醒，需人工排除后再测。
- **无视频导出脚本**：ffmpeg 回放导出只在 `local-tools.md` 写了命令，未封装成 `run.py` 子命令。
- **画板是本地服务**（127.0.0.1），换机器/换会话需重新 `run.py board`。
- **3.4 参考忠实路线不是真笔刷**：`real_brush=false`，是数字模拟笔触 + 数值高度，不是物理油画；参考图像素作为锁定底稿（用户授权），与「真实笔刷 + 矢量 SVG」主路线分开验收。
- **3.5 2.5D 参考材质路线不是真笔刷**：`real_brush=false`，是 height 推导的 normals + 微光 + 颗粒，不是物理油画；0 次图像模型调用，`token_model_calls=0`。

## 第一性原理与积累

- 作画前先读 `references/first-principles.md`：拆主体、空间、明度、色彩、笔触、工序和改进点，再写 `job.json`。
- 用 `run.py plan spec.json --out job.json` 把区域和笔势展开为真实笔刷笔触；重复排笔留在本地脚本。
- 作品收尾运行 `run.py accumulate --workdir <目录>`，更新 `knowledge/` 下经验、审美、素材、工具四类积累。
- 扩展与底层接口盘点运行 `run.py extensions`；当前 MyPaint 主链、GIMP 整层后端已验证，Krita 自动落笔仍为实验状态。
- 正式作品在 `paint` 前必须有 `design-sheet.json` 和 `studies/{value,color,edge}.png`；`run.py review` 生成技术/审美分离的评审表，审美必须人工确认。
- 同参考对照测试运行 `run.py compare --reference <图> --workdir <目录>`，记录笔触、快照、QA、技术/审美状态、本地耗时和返工；模型 token 没有可靠计数时明确标未测。

## 与其它技能的关系

| 需求 | 去哪个 |
|---|---|
| 要 AI 直接生成一张图 | `a6api-image-gen` / `agnes` |
| 要图标/logo/架构图/位图转矢量 | `vector-draw` |
| 要看图说话（模型不支持看图时） | `vision` |
| 要超分/拼图 | `image-upscale-8k` |
| 要 3D 建模渲染 | `3d-modeling` / `blender` |
| **要「画」一幅画，过程可见、成品可编辑** | **本技能** |
