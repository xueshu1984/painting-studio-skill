#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""demo_lake.py — 端到端试点作品《暮色湖山》。

这不是"跑通脚本的假数据"，而是一幅按七阶段真实作画的示范：
每一笔都走 brush_engine 的 taper/stroke/wash/dab，每阶段落盘 state.json，
画板可逐笔回放。用来验收整条链路，也给技能使用者一个可照抄的范例。

运行:
    python demo_lake.py --workdir <作品目录>
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brush_engine as BE


def draw(workdir, width=1200, height=820):
    os.makedirs(os.path.join(workdir, "qa"), exist_ok=True)
    W, H = width, height
    c = BE.Canvas(W, H, "暮色湖山", seed=20261220, media="gouache",
                  background="#EFE4CE")
    # 实时落盘：每 30 笔自动写 svg/strokes/state，画板在长阶段中途也能看到进展
    c.enable_autosave(workdir, every=30)
    horizon = int(H * 0.54)

    L_AIR = c.add_layer("01 天光")
    L_FAR = c.add_layer("02 远山")
    L_WATER = c.add_layer("03 水面")
    L_NEAR = c.add_layer("04 前景")
    L_FOCUS = c.add_layer("05 焦点")

    # ================= 阶段 1：读画拆解 =================
    c.set_stage("s1-read", "读画拆解", "①")
    open(os.path.join(workdir, "reference-analysis.md"), "w", encoding="utf-8").write(f"""# 读画拆解 · 暮色湖山（自设蓝本）

## 1. 媒介判断
水粉/丙烯：不透明覆盖、笔触可见、边缘偏硬、有纸纹。理由：色块边界清楚，
暗部无明显透明叠色，亮部靠加白提亮而非留白。

## 2. 构图
- 画布 {W}×{H}（宽高比 {W/H:.3f}），横幅风景
- 视平线（水平线）y = {horizon} = {horizon/H:.2f}H —— 略低于中线，天空占主导
- 视觉重心：左侧山脊入水处 + 水中暖倒影，落在左三分线 x≈{W/3:.0f} 与下黄金点 y≈{H*0.618:.0f} 之间
- 前/中/后景：前景岸（暗、实、笔触粗）→ 中景湖面（亮、虚、横向笔）→ 远景山（灰、弱对比）
- 引导线：山脊线由左上斜向右下，收束到右侧湖湾；水面涟漪横向铺开把视线带回左侧

## 3. 明度（三大块）
| 区块 | 目标明度 | 占比 |
|---|---|---|
| 天空上缘 | 最亮（L 220-245） | 25% |
| 湖面 | 中间调（L 140-175） | 35% |
| 山影 + 前景岸 | 暗（L 45-85） | 40% |

## 4. 色板（暖冷对置）
暖：`#F8E7BE` `#F2CE9C` `#E3AC78` `#C98A5E`
冷：`#7E949B` `#5E7379` `#43565C`
中性：`#EFE4CE`（纸/雾）
主导色目标占比 ≥ 0.30，互补关系：暖橙 ↔ 冷青灰

## 5. 笔触与肌理
- 天空：横向长笔、大笔宽（10-18px），边缘软
- 远山：斜向短笔沿山脊结构走，笔宽 6-9px，边缘中硬
- 水面：横向中长笔 + 细亮笔（2-3px）做涟漪，虚实交替
- 前景岸：粗短笔 + 排线压暗，笔宽 12-20px，边缘硬
- 纸纹：全局 feTurbulence 细颗粒，低透明度

## 6. 作画顺序
1. 天光底色（上暖下浅）
2. 远山剪影（冷灰，弱对比）
3. 湖面底色（冷青灰，比天空暗一档）
4. 山影入水倒影
5. 前景岸压暗
6. 山脊结构笔、水面涟漪笔（塑造）
7. 焦点光斑、飞鸟、岸草（细节）

## 7. 蓝本锚点（防跑偏，QA 会用）
- 视觉重心归一化：(0.36, 0.62)
- 水平线：0.54H
- 主导色占比 ≥ 0.30
- 死黑（L<15）≤ 0.05
""")
    with open(os.path.join(workdir, "anchors.json"), "w", encoding="utf-8") as f:
        json.dump(dict(visual_center=[0.36, 0.62], horizon_y_norm=0.54,
                       dominant_target=0.30, dead_black_max=0.05,
                       note="自设蓝本锚点，非外部参考图测量值"), f, ensure_ascii=False, indent=2)
    c.save_svg(os.path.join(workdir, "artwork.svg"))
    c.save_strokes(os.path.join(workdir, "strokes.json"))
    c.save_state(os.path.join(workdir, "state.json"), "s1-read", "读画拆解", "①")

    # ================= 阶段 2：构图与色板 =================
    c.set_stage("s2-plan", "构图与色板", "①")
    # 天空：渐变打底（大面积必须渐变，硬色带一定露缝）
    g_sky = c.gradient("sky", [(0.00, "#FBF0D2", 1), (0.28, "#F7DFB4", 1),
                               (0.58, "#EFC79A", 1), (0.82, "#E2AE85", 1),
                               (1.00, "#D8A583", 1)], 0, 0, 0, 1)
    c.block(L_AIR, [(-6, -6), (W + 6, -6), (W + 6, horizon + 6), (-6, horizon + 6)],
            g_sky, 1.0, note="天空渐变底")
    # 注册形体剪裁区：后续笔触不许出界
    clip_sky = c.define_clip("sky", [(-10, -10), (W + 10, -10), (W + 10, horizon + 6),
                                     (-10, horizon + 6)], smooth=False)
    c.save_svg(os.path.join(workdir, "artwork.svg"))
    c.save_strokes(os.path.join(workdir, "strokes.json"))
    c.save_state(os.path.join(workdir, "state.json"), "s2-plan", "构图与色板", "①")

    # ================= 阶段 3：起草大形 =================
    c.set_stage("s3-draft", "起草大形", "")
    # 远山：两道，后浅前深
    far_back = [(-20, horizon - 74), (90, horizon - 116), (190, horizon - 88),
                (268, horizon - 132), (352, horizon - 96), (430, horizon - 122),
                (520, horizon - 70), (640, horizon - 96), (760, horizon - 58),
                (900, horizon - 84), (1040, horizon - 46), (W + 20, horizon - 62),
                (W + 20, horizon + 8), (-20, horizon + 8)]
    c.block(L_FAR, far_back, "#93A6A8", 0.92, smooth=True, note="远山（后层，浅）")
    far_front = [(-20, horizon - 34), (140, horizon - 62), (280, horizon - 26),
                 (400, horizon - 52), (520, horizon - 18), (660, horizon - 44),
                 (800, horizon - 14), (960, horizon - 38), (W + 20, horizon - 20),
                 (W + 20, horizon + 10), (-20, horizon + 10)]
    c.block(L_FAR, far_front, "#6F8488", 0.95, smooth=True, note="远山（前层，深）")
    # 剪裁区取「后层山顶 ∪ 前层山体」，否则山顶笔触会被裁掉
    clip_far = c.define_clip("far", far_back[:-2] + far_front[-3::-1])

    # 湖面：渐变底（近处更深，远处受天光反射更亮）
    g_water = c.gradient("water", [(0.00, "#A7B9BC", 1), (0.35, "#8FA6AA", 1),
                                   (0.75, "#79909A", 1), (1.00, "#64797F", 1)],
                         0, 0, 0, 1)
    c.block(L_WATER, [(-4, horizon), (W + 4, horizon), (W + 4, H + 4), (-4, H + 4)],
            g_water, 1.0, note="湖面渐变底")
    clip_water = c.define_clip("water", [(-10, horizon), (W + 10, horizon),
                                         (W + 10, H + 10), (-10, H + 10)], smooth=False)

    # 前景岸：两段，右高左低，形成 C 形包围
    bank = [(-20, H - 96), (150, H - 132), (330, H - 104), (470, H - 146),
            (620, H - 112), (780, H - 150), (940, H - 118), (W + 20, H - 96),
            (W + 20, H + 20), (-20, H + 20)]
    c.block(L_NEAR, bank, "#4A4237", 1.0, smooth=True, note="前景岸剪影")
    clip_near = c.define_clip("near", bank)
    c.save_svg(os.path.join(workdir, "artwork.svg"))
    c.save_strokes(os.path.join(workdir, "strokes.json"))
    c.save_state(os.path.join(workdir, "state.json"), "s3-draft", "起草大形", "")

    # ================= 阶段 4：铺大关系 =================
    c.set_stage("s4-mass", "铺大关系", "")
    # 天空横向大笔（taper 真笔触，clip 限定天空）
    sky_cols = ["#F9EDCB", "#F6DFB4", "#F0C89C", "#E5B084", "#DCA98A"]
    for i in range(34):
        t = i / 33
        y = 8 + t * (horizon - 16)
        col = sky_cols[min(len(sky_cols) - 1, int(t * len(sky_cols)))]
        x0 = -40 + (i % 3) * 30
        x1 = W + 40 - (i % 4) * 40
        c.taper(L_AIR, [(x0, y), (W * 0.45, y - 7), (x1, y + 5)],
                col, width=16 - (i % 4) * 2.5, opacity=0.55, jitter=3.5,
                clip=clip_sky, note="天空横向大笔")
    # 湖面横向大笔
    for i in range(30):
        t = i / 29
        y = horizon + 10 + t * (H - horizon - 20)
        col = "#7E979D" if t < 0.45 else ("#6C848B" if t < 0.8 else "#5C7379")
        c.taper(L_WATER, [(-40, y), (W * 0.5, y + 7), (W + 40, y - 4)],
                col, width=17 - (i % 5) * 2.0, opacity=0.42, jitter=4.5,
                clip=clip_water, note="湖面横向大笔")
    c.save_svg(os.path.join(workdir, "artwork.svg"))
    c.save_strokes(os.path.join(workdir, "strokes.json"))
    c.save_state(os.path.join(workdir, "state.json"), "s4-mass", "铺大关系", "")

    # ================= 阶段 5：铺色 =================
    c.set_stage("s5-color", "铺色", "")
    # 左上暖光晕（焦点光源）——用有机轮廓，不能用四边形
    c.wash(L_AIR, c.organic(240, 105, 250, 130, 16, 0.22, 0.4),
           "#FFF3CE", 0.6, note="左上暖光")
    c.wash(L_AIR, c.organic(800, 92, 260, 120, 16, 0.2, 1.9),
           "#F3D3A6", 0.42, note="右上余晖")
    # 远山冷暖：受光面偏暖，背光面偏冷
    c.wash(L_FAR, c.organic(170, horizon - 88, 160, 62, 14, 0.24, 0.8),
           "#AAB7B4", 0.4, note="远山受光")
    c.wash(L_FAR, c.organic(770, horizon - 52, 200, 58, 14, 0.22, 2.4),
           "#4E6367", 0.45, note="远山背光冷调")
    # 水中倒影（暖，垂直拉长）
    c.wash(L_WATER, c.organic(230, horizon + 90, 170, 110, 16, 0.26, 1.2),
           "#CFA98A", 0.3, note="水中暖倒影")
    c.wash(L_WATER, c.organic(700, horizon + 120, 210, 130, 16, 0.24, 3.1),
           "#5B7278", 0.28, note="水中冷影")
    # 前景岸铺色（暗棕带绿）
    c.wash(L_NEAR, c.organic(430, H - 78, 420, 62, 16, 0.16, 0.6),
           "#3B3529", 0.5, note="岸暗部")
    c.wash(L_NEAR, c.organic(640, H - 96, 300, 52, 16, 0.18, 2.2),
           "#5A4E38", 0.38, note="岸中调")
    c.save_svg(os.path.join(workdir, "artwork.svg"))
    c.save_strokes(os.path.join(workdir, "strokes.json"))
    c.save_state(os.path.join(workdir, "state.json"), "s5-color", "铺色", "")

    # ================= 阶段 6：笔触塑造 =================
    c.set_stage("s6-model", "笔触塑造", "②")
    # 山脊结构笔：沿脊线取样，每一笔的角度/长度/色相都不同。
    # 关键：不要用同一形状重复平铺（那是机器感的最大来源）。
    ridge_pts = [(0, horizon - 40), (90, horizon - 74), (190, horizon - 116),
                 (268, horizon - 88), (352, horizon - 132), (430, horizon - 96),
                 (520, horizon - 122), (640, horizon - 70), (760, horizon - 96),
                 (900, horizon - 58), (1040, horizon - 84), (1200, horizon - 46)]

    def ridge_y(x):
        for i in range(len(ridge_pts) - 1):
            x0, y0 = ridge_pts[i]
            x1, y1 = ridge_pts[i + 1]
            if x0 <= x <= x1:
                t = (x - x0) / max(1e-6, x1 - x0)
                return y0 + (y1 - y0) * t
        return horizon - 60

    tones = ["#4F6468", "#5D7378", "#6E858A", "#7F969A", "#8FA6A8"]
    for i in range(64):
        x = 24 + i * 18.4 + c.rng.uniform(-9, 9)
        y = ridge_y(min(W - 10, max(10, x)))
        run = c.rng.uniform(16, 62)
        lean = c.rng.uniform(-0.5, 0.5)
        col = tones[min(4, int(c.rng.random() * 5))]
        # 右半幅山脊笔触降对比：不让它抢焦点
        left = x < W * 0.58
        c.taper(L_FAR, [(x - run * 0.3, y + c.rng.uniform(2, 10)),
                        (x + lean * 8, y + c.rng.uniform(6, 16)),
                        (x + run * 0.55, y + run * c.rng.uniform(0.5, 0.95))],
                col, width=c.rng.uniform(5.5, 13.0),
                opacity=c.rng.uniform(0.32, 0.62) * (1.0 if left else 0.5),
                jitter=1.5, clip=clip_far, note="山脊结构笔")
    # 山脚压暗：贴着水平线的一道横向暗带，把山与水分开
    for i in range(18):
        x = -30 + i * 72
        c.taper(L_FAR, [(x, horizon - c.rng.uniform(2, 14)),
                        (x + 60, horizon - c.rng.uniform(0, 8)),
                        (x + 120, horizon - c.rng.uniform(1, 12))],
                "#42565B", width=c.rng.uniform(9, 18), opacity=c.rng.uniform(0.28, 0.5),
                jitter=2.0, clip=clip_far, note="山脚压暗")

    # 水面涟漪：亮细笔 + 暗细笔交替，越近越大、越散。
    # 注意：右侧半幅压低对比度——山脊与涟漪的高对比会把视觉重心拽到画面正中，
    # 焦点必须留在左侧（锚点 0.36/0.62）。
    for i in range(52):
        t = i / 51
        y = horizon + 14 + t * (H - horizon - 30)
        span = 70 + t * 380
        x = 60 + ((i * 173) % max(1, int(W - 260)))
        left_side = (x + span / 2) < W * 0.55
        if i % 3 == 0:
            col = "#E8D8B8" if left_side else "#B9C4C0"
        elif i % 3 == 1:
            col = "#54696F" if left_side else "#6E8288"
        else:
            col = "#B9C8C6" if left_side else "#93A5A5"
        op = (0.26 + t * 0.2) * (1.0 if left_side else 0.62)
        c.taper(L_WATER, [(x, y), (x + span * 0.5, y - 3.5 - t * 2),
                          (x + span, y + 1 + t * 2)],
                col, width=2.6 + t * 4.4, opacity=op,
                jitter=1.4 + t * 2.4, clip=clip_water, note="水面涟漪")

    # 前景岸：粗短笔压暗 + 排线做质感（角度、长度都随机）
    for i in range(40):
        t = i / 39
        x = -30 + t * (W + 60) + c.rng.uniform(-14, 14)
        y = H - 112 + math.sin(t * 5.2) * 24 + c.rng.uniform(-12, 12)
        c.taper(L_NEAR, [(x - c.rng.uniform(16, 34), y + c.rng.uniform(8, 26)),
                         (x, y + c.rng.uniform(0, 8)),
                         (x + c.rng.uniform(20, 40), y + c.rng.uniform(10, 28))],
                "#332D24" if i % 3 else "#4B4130", width=c.rng.uniform(11, 22),
                opacity=c.rng.uniform(0.34, 0.6), jitter=2.4,
                clip=clip_near, note="岸粗短笔")
    c.hatch(L_NEAR, 30, H - 136, 460, 134, "#241F18", angle=26, spacing=11,
            width="hair", opacity=0.3, clip=clip_near, note="岸暗部排线")
    c.hatch(L_NEAR, 680, H - 136, 500, 134, "#2A2419", angle=34, spacing=13,
            width="hair", opacity=0.26, clip=clip_near, note="岸暗部排线")
    c.save_svg(os.path.join(workdir, "artwork.svg"))
    c.save_strokes(os.path.join(workdir, "strokes.json"))
    c.save_state(os.path.join(workdir, "state.json"), "s6-model", "笔触塑造", "②")

    # ================= 阶段 7：细节收尾 =================
    c.set_stage("s7-finish", "细节收尾", "③")
    # 焦点光斑：水面左下的太阳反光——全画最亮最暖，只此一处。
    # 位置对齐蓝本锚点 (0.36, 0.62)：x≈430，y≈horizon+70
    for i in range(20):
        t = i / 19
        c.dab(L_FOCUS, 330 + t * 200, horizon + 52 + t * 34,
              18 - t * 9, 3.2 - t * 1.4,
              "#FFF8E0", 0.62 - t * 0.3, rotation=0.04,
              filter="url(#f-soft)", note="水面焦点光斑")
    # 焦点外围再叠一层暖光晕，把视线钉在左下
    c.wash(L_FOCUS, c.organic(420, horizon + 96, 190, 78, 16, 0.2, 0.9),
           "#FFE9B8", 0.34, filter="url(#f-soft)", note="焦点暖光晕")
    # 飞鸟：3 只，大小递减，位置在亮部空白处
    for bx, by, s in [(392, 150, 11), (438, 128, 8), (472, 158, 6)]:
        c.stroke(L_FOCUS, [(bx - s, by + s * 0.35), (bx, by - s * 0.45), (bx + s, by + s * 0.3)],
                 "#3A3229", width="thin", opacity=0.82, note="飞鸟")
    # 岸草：前景细线，出锋
    for i in range(26):
        x = 20 + i * 45
        h = 34 + (i % 5) * 11
        c.taper(L_FOCUS, [(x, H - 18), (x + 4, H - 18 - h * 0.6), (x + 9, H - 18 - h)],
                "#2E2A1E", width=3.0, opacity=0.6, jitter=1.0, note="岸草")
    # 最后统一：天空补几笔柔光，把笔触接缝揉开
    for i in range(8):
        y = 40 + i * 46
        c.taper(L_AIR, [(60, y), (W * 0.5, y - 5), (W - 60, y + 4)],
                "#FBEFD2", width=22, opacity=0.16, jitter=6, clip=clip_sky,
                filter="url(#f-soft)", note="统一柔光")
    c.save_svg(os.path.join(workdir, "artwork.svg"))
    c.save_strokes(os.path.join(workdir, "strokes.json"))
    c.save_state(os.path.join(workdir, "state.json"), "s7-finish", "细节收尾", "③",
                 status="awaiting-review")

    print(json.dumps(dict(workdir=os.path.abspath(workdir), strokes=len(c.strokes),
                          layers=len(c.layers),
                          svg=os.path.join(workdir, "artwork.svg")), ensure_ascii=False))
    return c


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default=os.path.join(os.environ.get("TEMP", "."), "painting-demo"))
    ap.add_argument("--width", type=int, default=1200)
    ap.add_argument("--height", type=int, default=820)
    a = ap.parse_args()
    draw(a.workdir, a.width, a.height)
