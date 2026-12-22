# 风格演化日志

> 每次作品收尾追加一条。风格 = 可复用的参数集合，不是形容词。
> 由 `python scripts/style_card.py --workdir <作品目录> --update` 自动追加，
> 「变化」一栏必须人工填写。

## 示例（格式参考，可删）

## 2026-12-20 · 暮色湖山（试点）

- 作品：`<TEMP>\ps-demo9`
- 媒介 gouache｜1200×820｜笔触 367｜图层 5
- 线宽 0.8, 1.4｜主色 `#83999E, #96A4A5, #EBC298`
- 笔法：taper · wash · hatch · dab
- 风格卡：`styles/card-ps-demo9.md`
- 变化：首幅，建立基线。天空用渐变打底+横向大笔；山脊用 taper 随机长短笔；
  焦点光斑用 dab + 柔光滤镜集中在左下。
## 2026-12-20 · 暮色湖山

- 作品：`<TEMP>\ps-final`
- 媒介 gouache｜1200×820｜笔触 367｜图层 5
- 线宽 0.8, 1.4｜主色 `#332D24, #2E2A1E, #FFF8E0`
- 笔法：taper74% · path17% · dab5% · wash2% · block1%
- 风格卡：`styles\card-ps-final.md`
- 变化：<!-- 与上一张卡相比，线条/色板/笔法/明暗各改了什么 -->

## 2026-12-21 · 午后的白墙与海

- 作品：`<TEMP>\opencode\painting-pilot`
- 阶段：variation
- 媒介 gouache｜283×400｜笔触 501｜图层 5
- 线宽 ｜主色 `#2080AA, #3880AA, #60B8D0`
- 笔法：mypaint100%
- 风格卡：`styles\card-painting-pilot.md`
- 变化：<!-- 与上一张卡相比，线条/色板/笔法/明暗各改了什么 -->

## 2026-12-21 · 午后的白墙与海

- 作品：`<TEMP>\opencode\painting-pilot`
- 阶段：variation
- 媒介 gouache｜283×400｜笔触 501｜图层 5
- 线宽 ｜主色 `#2080AA, #3880AA, #60B8D0`
- 笔法：mypaint100%
- 风格卡：`styles\card-painting-pilot.md`
- 变化：<!-- 与上一张卡相比，线条/色板/笔法/明暗各改了什么 -->

## 2026-12-21 · 对照 · copy

- 作品：`<TEMP>\opencode\painting-compare-20261221c\copy`
- 阶段：copy
- 媒介 gouache｜320×420｜笔触 107｜图层 4
- 线宽 ｜主色 `#4890C8, #5B98C2, #2090C0`
- 笔法：mypaint100%
- 风格卡：`styles\card-copy.md`
- 变化：<!-- 与上一张卡相比，线条/色板/笔法/明暗各改了什么 -->

## 2026-12-21 · 对照 · variation

- 作品：`<TEMP>\opencode\painting-compare-20261221c\variation`
- 阶段：variation
- 媒介 gouache｜320×420｜笔触 125｜图层 4
- 线宽 ｜主色 `#3898BE, #78A0A8, #68A0C0`
- 笔法：mypaint100%
- 风格卡：`styles\card-variation.md`
- 变化：<!-- 与上一张卡相比，线条/色板/笔法/明暗各改了什么 -->

## 2026-12-21 · 对照 · original

- 作品：`<TEMP>\opencode\painting-compare-20261221c\original`
- 阶段：original
- 媒介 gouache｜320×420｜笔触 144｜图层 5
- 线宽 ｜主色 `#2B98CC, #AACCED, #66A1CE`
- 笔法：mypaint100%
- 风格卡：`styles\card-original.md`
- 变化：<!-- 与上一张卡相比，线条/色板/笔法/明暗各改了什么 -->

## 2026-12-21 · 神秘紫

- 作品：`<PROJECTS>\mystic-purple`
- 阶段：copy
- 媒介 acrylic｜1080×1440｜笔触 2008｜图层 9
- 线宽 ｜主色 `#C2B8E7, #9B62BD, #C3BCE8`
- 笔法：mypaint100%
- 风格卡：`styles\card-mystic-purple.md`
- 变化：<!-- 与上一张卡相比，线条/色板/笔法/明暗各改了什么 -->

## 2026-12-22 · skill v3.4 · 参考忠实路线

- 变更：新增 `references/reference-faithful.md`、`scripts/reference_faithful.py`、`scripts/reference_faithful_run.py`；`SKILL.md` 增 3.4 路线入口/文件索引/已知限制；`scripts/run.py` REQUIRED 增 3 文件并加 `reference-faithful` 转接子命令；旧版快照 `versions/3.3/`。
- 验证：`run.py selftest` PASS；`reference_faithful_run.py selftest` PASS；Create Studio 3.4 首跑 QA `TECHNICAL_PASS`（seed 340507 / fidelity 0.86 / water 3600 / plant 2200 / flower 260）。
- 边界：`real_brush=false`，数字模拟笔触 + 数值高度，非物理油画；水印默认保留。

## 2026-12-22 · skill v3.5 · 2.5D 参考材质路线

- 变更：新增 `references/reference-25d.md`、`scripts/render_25d_oil.py`、`scripts/reference_25d_run.py`；`SKILL.md` 增 3.5 路线入口/索引/限制；`scripts/run.py` REQUIRED 增 3 文件并加 `reference-25d` 转接；旧版快照 `versions/3.4/`。
- 验证：`run.py selftest` PASS；`reference_25d_run.py selftest` PASS；3.5 首跑 QA `TECHNICAL_PASS`（1155×1536，changed_fraction 0.374653）。
- 边界：`real_brush=false`，本地 2.5D 材质（height → normals → grazing light → grain），0 模型调用，非物理油画。

