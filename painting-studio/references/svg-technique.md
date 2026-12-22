# SVG 笔触技术：把「画」变成可回放的矢量

这份文档回答一个问题：**在纯 SVG 里，怎么让每一笔都是真的「一笔」，而不是一块色。**

## 一、三层结构：为什么必须分层

```
<svg>
  <defs>          ← 滤镜、渐变、剪裁、图案（不是笔触）
  <g id="layer-01-底">   ← 每个 <g> = 一个作画阶段
    <path data-stroke="1" data-t="0.12" d="…"/>
    <path data-stroke="2" data-t="0.31" d="…"/>
  </g>
  <g id="layer-02-塑造"> … </g>
</svg>
```

| 属性 | 作用 | 谁在用 |
|---|---|---|
| `id="layer-NN-名称"` | 整层可关、可换色、可重画 | 画板图层列表、QA 分层检查 |
| `data-stroke="N"` | 笔触序号，全局唯一递增 | 画板回放（`?upto=N`） |
| `data-t="秒"` | 相对起笔时间 | 回放速度、时序分析 |
| `data-brush="taper\|round\|hatch\|dab\|wash"` | 笔法类型 | 风格卡统计笔法构成 |
| `data-kind="path\|block\|wash\|dab\|taper"` | 元素类别 | QA 判定是否真笔触 |
| `data-label="中文名"` | 图层中文名 | 画板显示 |

**为什么不用一层画完**：分层是「可返工」的前提。焦点不对只需改 `layer-05`，
不用重画全图；画板也能单独关掉某层看大关系。

## 二、五种笔法及其适用

| 笔法 | 实现 | 视觉特征 | 用在 |
|---|---|---|---|
| `stroke()` | 等宽 `path stroke` | 均匀、像圆珠笔/针管笔 | 排线、线稿、涟漪细笔 |
| `taper()` | 沿路径算左右轮廓后闭合填充 | 起笔细、行笔粗、收笔尖 | 毛笔、水粉笔、油画笔、炭笔 |
| `hatch()` | 一组被裁剪的短 `stroke` | 平行排线、可交叉 | 素描明暗、暗部压深 |
| `dab()` | 椭圆闭合路径 | 点状颜料团 | 点彩、花瓣、光斑、厚涂点 |
| `wash()` | 有机轮廓 + 径向渐变 + 湿边滤镜 | 中心浓、边缘散 | 水彩、水墨、光晕 |
| `block()` | 闭合多边形（可平滑） | 平涂色块 | 剪影、大关系、丝网套色 |

**选错笔法的典型症状**：
- 用 `stroke()` 画油画 → 每笔等宽，像描边，没有颜料感
- 用 `block()` 画水彩 → 硬边色块，像贴纸
- 用 `taper()` 画排线 → 每条线都变粗变细，乱
- 用 `dab()` 画天空 → 满屏点点，像噪点

## 三、`taper()` 的实现要点（最关键的笔法）

真笔触 = 沿路径的**变宽闭合轮廓**，不是等宽描边。

```
1. 路径重采样（每 6px 一个点），保证轮廓够密
2. 每点算切线 → 法线
3. 笔压曲线：t < taper_in 渐入；t > 1-taper_out 出锋；中间满宽
   k = clamp(t/taper_in, 0, 1)^0.62      ← 0.62 让渐入更自然
4. 左右轮廓点 = 中心 ± 法线 × (width×k/2)
5. 左轮廓正向 + 右轮廓反向 → 闭合 Z
```

参数经验值：
- 毛笔/水粉笔：`taper_in 0.2–0.3`, `taper_out 0.35–0.45`
- 油画厚涂：`taper_in 0.08`, `taper_out 0.12`（两端都钝）
- 铅笔：`taper_in 0.15`, `taper_out 0.25`

## 四、`clipPath`：让笔触不出形体

这是「笔触跟着形体走」的硬保障，不靠手算边界。

```python
clip_far = c.define_clip("far", ridge_outline)   # 注册远山轮廓
c.taper(layer, pts, color, clip=clip_far)        # 这笔只落在远山内
```

要点：
- 剪裁区要**比形体略大 1–2px**，否则边缘会露白缝
- 复杂形体（如「后层山顶 ∪ 前层山体」）要把两段轮廓拼成一个多边形
- `clipPath` 里的 `<path>` 不带 `data-stroke`，QA 必须排除（否则误报缺时间戳）

## 五、渐变打底 + 笔触覆盖

大面积（天空、水面、墙面）**必须先用渐变打底**，再叠笔触：

```
渐变底（1 个 path，fill=url(#g-sky)）
  ↓
横向大笔（30–50 笔，半透明，制造笔势）
  ↓
塑造笔（沿结构，中宽）
  ↓
细节（细笔、点）
```

只用硬色带 → 一定露接缝（半透明叠色会在边界出深线）；
只用笔触 → 笔触间会露底色，且体积大。两者叠加才自然。

## 六、滤镜配方（质感来源）

| 质感 | 滤镜链 | 关键参数 | 注意 |
|---|---|---|---|
| 纸纹 | `feTurbulence` → `feColorMatrix(saturate 0)` → `feComponentTransfer(slope .14)` | `baseFrequency .9`, `numOctaves 3` | 全局 `opacity .3–.5`，太强像砂纸 |
| 毛边/手抖 | `feTurbulence` → `feDisplacementMap` | `baseFrequency .045`, `scale 2.2` | scale >4 细线会断 |
| 湿边 | 同毛边但 `scale 5` + `feGaussianBlur 1.6` | `baseFrequency .02` | 只用于 wash |
| 厚涂反光 | `feGaussianBlur`(SourceAlpha) → `feSpecularLighting` → `feComposite(in)` → `feComposite(arithmetic)` | `surfaceScale 3`, `specularExponent 18` | Chrome 与 CairoSVG 差异大，以 Chrome 为准 |
| 柔光 | `feGaussianBlur 4` | — | 用于统一层、焦点光晕 |
| 版画墨块 | `feMorphology` | `radius 1–3` | 膨胀会吃细线 |

**铁律**：滤镜是「让笔触更真」，不是「用滤镜冒充笔触」。一张只有滤镜没有笔触的图，
在 QA 里会被判 `TOO_FEW_STROKES`。

## 七、确定性与可复现

```python
c = Canvas(1200, 820, "标题", seed=20261220)   # 固定种子
```

所有随机（抖动、位置偏移、笔宽、颜色选择）都走 `self.rng`。
同 seed + 同代码 = 同一幅画，逐像素一致。这是「可返工」的基础：
调一个参数，只需重跑，不用手工对齐。

## 八、性能与体积

| 规模 | 笔触数 | SVG 体积 | 渲染时间（Chrome） |
|---|---|---|---|
| 小稿 900×600 | 100–300 | 300 KB–1 MB | <1s |
| 中稿 1200×820 | 300–800 | 1–3 MB | 1–2s |
| 大稿 2400×1600 | 800–2000 | 3–10 MB | 3–6s |

超 2000 笔时的处理：
1. 合并同层同色笔触（会损失可回放粒度，慎用）
2. 减少 `feDisplacementMap` 使用范围（滤镜最贵）
3. 分块 `<use>` 复用重复笔触（纹样类）

## 九、禁止事项

| 禁止 | 原因 | QA 判据 |
|---|---|---|
| `<image>` 内嵌位图 | 不是矢量，放大糊 | `EMBEDDED_IMAGE` 警告 |
| `data:image/...;base64` | 假矢量 | `FALSE_VECTOR` 直接失败 |
| 用白色 `fill` 冒充留白 | 叠层会脏，且无法透出纸色 | 人工检查 |
| 单条路径塞入全部笔触 | 无法分层、无法回放 | `PATH_TOO_COMPLEX` |
| 笔触不带 `data-stroke` | 画板无法回放 | `NO_TIMESTAMP` 警告 |
