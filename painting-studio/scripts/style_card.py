#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""style_card.py — 风格卡与风格演化日志。

风格不是形容词，是可复用的参数集合：线条语言、色板、笔触、明暗习惯、构图偏好。
本脚本从一件已完成作品里抽取这些参数，写成可被下次创作直接引用的卡片。

用法:
    python style_card.py --workdir <作品目录>              # 生成该作品的风格卡
    python style_card.py --workdir <作品目录> --update      # 追加到演化日志
    python style_card.py --list                            # 列出所有风格卡
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
EVOLUTION = os.path.join(SKILL_ROOT, "styles", "evolution.md")


def extract(workdir):
    svg_p = os.path.join(workdir, "artwork.svg")
    if not os.path.exists(svg_p):
        return None
    raw = open(svg_p, encoding="utf-8", errors="replace").read()
    meta = {}
    mp = os.path.join(workdir, "artwork.json")
    if os.path.exists(mp):
        try:
            meta = json.load(open(mp, encoding="utf-8"))
        except Exception:
            meta = {}

    # 线条语言
    widths = Counter(re.findall(r'stroke-width="([\d.]+)"', raw))
    caps = Counter(re.findall(r'stroke-linecap="(\w+)"', raw))
    # 色板：只统计 fill（实心色块/笔触）。描边色（stroke）多是排线墨色，
    # 数量最多但不是画面主色，混进来会把色板读成一片黑。
    fills = Counter(re.findall(r'\bfill="(#[0-9A-Fa-f]{6})"', raw))
    strokes_col = Counter(re.findall(r'\bstroke="(#[0-9A-Fa-f]{6})"', raw))
    # 画布尺寸：优先 artwork.json，没有就从 viewBox 读
    vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', raw)
    canvas = [meta.get("width"), meta.get("height")]
    if not (canvas[0] and canvas[1]) and vb:
        canvas = [int(float(vb.group(1))), int(float(vb.group(2)))]
    # 笔触与图层
    strokes = len(re.findall(r"data-stroke=", raw))
    layers = re.findall(r'<g id="(layer-\d+)" data-label="([^"]*)"', raw)
    # 滤镜习惯
    filters = Counter(re.findall(r'filter="url\(#([\w-]+)\)"', raw))
    # 明暗：从 qa 报告读（如果有）
    lum = None
    qp = os.path.join(workdir, "qa", "report.json")
    if os.path.exists(qp):
        try:
            lum = json.load(open(qp, encoding="utf-8")).get("luminance")
        except Exception:
            lum = None
    # 笔法分布
    kinds = Counter(re.findall(r'data-kind="(\w+)"', raw))
    brushes = Counter(re.findall(r'data-brush="(\w+)"', raw))
    palette = [dict(hex=h, uses=n, ratio=round(n / max(1, sum(fills.values())), 3))
               for h, n in fills.most_common(8)]
    palette_units = "次"
    if 'data-source="native-paint"' in raw:
        with open(os.path.join(workdir, "strokes.json"), encoding="utf-8") as file:
            real_strokes = json.load(file)["strokes"]
        strokes = len(real_strokes)
        kinds = Counter(s["backend"] for s in real_strokes)
        brushes = Counter(s.get("brush", "默认") for s in real_strokes)
        if lum and lum.get("palette"):
            n_pixels = canvas[0] * canvas[1]
            palette = [dict(hex=p["hex"], uses=round(p["ratio"] * n_pixels), ratio=p["ratio"])
                       for p in lum["palette"]]
            palette_units = "像素，约"
    total = max(1, strokes)

    return dict(
        workdir=os.path.abspath(workdir),
        title=meta.get("title") or re.search(r'data-title="([^"]*)"', raw),
        mode=meta.get("mode") or "",
        media=(meta.get("media") or (re.search(r'data-media="([^"]*)"', raw) or [None, ""])[1]),
        canvas=canvas,
        strokes=strokes, layers=layers,
        line_language=dict(
            widths=[w for w, _ in widths.most_common(5)],
            width_variety=len(widths),
            cap_style=caps.most_common(1)[0][0] if caps else "round",
        ),
        palette=palette, palette_units=palette_units,
        ink_colors=[dict(hex=h, uses=n) for h, n in strokes_col.most_common(4)],
        filter_habit=[dict(name=k, uses=v) for k, v in filters.most_common(5)],
        brush_mix=[dict(kind=k, ratio=round(v / total, 3)) for k, v in kinds.most_common()],
        stroke_rhythm=dict(
            avg_strokes_per_layer=round(strokes / max(1, len(layers)), 1),
            dominant_brush=(brushes.most_common(1)[0][0] if brushes else "round"),
        ),
        value_habit=(dict(five_tones=lum.get("five_tones"),
                          dead_black=lum.get("dead_black"),
                          dominant_color_ratio=lum.get("dominant")) if lum else None),
    )


def card_md(s):
    t = s["title"]
    if isinstance(t, re.Match):
        t = t.group(1)
    pal = "\n".join(f"| `{p['hex']}` | {p['uses']} | {p['ratio']*100:.1f}% |" for p in s["palette"])
    ink = " · ".join(f"`{c['hex']}`×{c['uses']}" for c in s.get("ink_colors", [])) or "无"
    bm = " · ".join(f"{b['kind']} {b['ratio']*100:.0f}%" for b in s["brush_mix"])
    fh = " · ".join(f"{f['name']}×{f['uses']}" for f in s["filter_habit"]) or "无"
    layers = "\n".join(f"- `{i}` {l}" for i, l in s["layers"])
    vh = s["value_habit"]
    vh_txt = ("未验收（qa/report.json 缺失）" if not vh else
              f"五大调子 {vh['five_tones']}；死黑 {vh['dead_black']}；"
              f"主导色占比 {vh['dominant_color_ratio']}")
    mode_zh = {"copy": "临摹", "variation": "变体", "original": "原创"}.get(s.get("mode"), "")
    mode_line = f"｜创作阶段：{mode_zh}（{s['mode']}）" if mode_zh else ""
    return f"""# 风格卡 · {t}

- 作品目录：`{s['workdir']}`
- 媒介：{s['media']}｜画布：{s['canvas'][0]}×{s['canvas'][1]}{mode_line}
- 笔触 {s['strokes']} ｜ 图层 {len(s['layers'])} ｜ 平均每层 {s['stroke_rhythm']['avg_strokes_per_layer']} 笔
- 生成：{time.strftime('%Y-%m-%d %H:%M:%S')}

## 1. 线条语言

- 线宽档位：{', '.join(s['line_language']['widths'])}（共 {s['line_language']['width_variety']} 档）
- 线头/转角：{s['line_language']['cap_style']}
- 主用笔法：{s['stroke_rhythm']['dominant_brush']}

## 2. 色板

| Hex | 数量（{s['palette_units']}） | 占比 |
|---|---|---|
{pal}

排线/描边墨色：{ink}

## 3. 笔法构成

{bm or '—'}

## 4. 滤镜习惯（质感来源）

{fh}

## 5. 图层结构

{layers or '—'}

## 6. 明暗习惯

{vh_txt}

## 7. 下次复用的默认值（直接抄进新作品）

```
media = {s['media']}
widths = {s['line_language']['widths']}
palette = {[p['hex'] for p in s['palette'][:5]]}
brush_mix = {[b['kind'] for b in s['brush_mix']]}
filters = {[f['name'] for f in s['filter_habit']]}
layers = {len(s['layers'])} 层（大关系 / 铺色 / 塑造 / 细节）
```

## 8. 待改进（人填）

- [ ] 
- [ ] 
"""


def update_evolution(s, card_path):
    t = s["title"]
    if isinstance(t, re.Match):
        t = t.group(1)
    os.makedirs(os.path.dirname(EVOLUTION), exist_ok=True)
    header = "# 风格演化日志\n\n> 每次作品收尾追加一条。风格 = 可复用的参数集合，不是形容词。\n\n"
    if not os.path.exists(EVOLUTION):
        open(EVOLUTION, "w", encoding="utf-8").write(header)
    brush_txt = " · ".join(
        "{}{:.0f}%".format(b["kind"], b["ratio"] * 100) for b in s["brush_mix"])
    widths_txt = ", ".join(s["line_language"]["widths"])
    top_colors = ", ".join(p["hex"] for p in s["palette"][:3])
    line = (f"## {time.strftime('%Y-%m-%d')} · {t}\n\n"
            f"- 作品：`{s['workdir']}`\n"
            f"- 阶段：{s.get('mode') or '未标注'}\n"
            f"- 媒介 {s['media']}｜{s['canvas'][0]}×{s['canvas'][1]}｜"
            f"笔触 {s['strokes']}｜图层 {len(s['layers'])}\n"
            f"- 线宽 {widths_txt}｜主色 `{top_colors}`\n"
            f"- 笔法：{brush_txt}\n"
            f"- 风格卡：`{os.path.relpath(card_path, SKILL_ROOT)}`\n"
            f"- 变化：<!-- 与上一张卡相比，线条/色板/笔法/明暗各改了什么 -->\n\n")
    with open(EVOLUTION, "a", encoding="utf-8") as f:
        f.write(line)
    return EVOLUTION


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default=".")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    if a.list:
        d = os.path.join(SKILL_ROOT, "styles")
        for fn in sorted(os.listdir(d)):
            if fn.startswith("card-"):
                print(fn)
        return

    s = extract(a.workdir)
    if not s:
        print(f"{a.workdir} 里没有 artwork.svg", file=sys.stderr)
        sys.exit(2)
    slug = re.sub(r"[^a-z0-9\-]+", "-",
                  (os.path.basename(os.path.abspath(a.workdir)) or "work").lower()).strip("-")
    out = os.path.join(SKILL_ROOT, "styles", f"card-{slug}.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(card_md(s))
    # 作品目录也放一份，方便随作品走
    with open(os.path.join(a.workdir, "style-card.md"), "w", encoding="utf-8") as f:
        f.write(card_md(s))
    res = dict(card=out, copy=os.path.join(a.workdir, "style-card.md"),
               palette=[p["hex"] for p in s["palette"][:5]], strokes=s["strokes"])
    if a.update:
        res["evolution"] = update_evolution(s, out)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
