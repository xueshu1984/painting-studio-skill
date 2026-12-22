#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""force_calibration.py — 力度标定：让同一支笔在不同压力下的表现可量化。

做法：用真实笔刷引擎（libmypaint）拿同一支笔，按 5 档压力各画一笔，
量出每档的「笔宽（像素）/ 墨量（覆盖率）/ 平均不透明度」，
生成一张标定纸 calibration-sheet.png + calibration.json。
之后规划笔触时就能说「这一笔要 p=0.7 的炭笔 → 约 30px 宽」而不是凭感觉。

用法:
    python force_calibration.py --out-dir <dir> [--with-gimp]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image

import brush_backends as BB

BRUSHES = ["charcoal", "pencil", "2B_pencil", "ink_blot", "marker_fat", "marker_small"]
PRESSURES = [0.15, 0.35, 0.55, 0.75, 0.95]


def measure_stroke(alpha):
    """以 alpha≥8/255 判断着墨，横笔中段笔宽给中位数，边界单独标记。"""
    ink = alpha >= 8
    if not ink.any():
        return dict(width_px=None, coverage=0.0, mean_opacity=0.0, status="blank")
    ys, xs = np.where(ink)
    height, width = ink.shape
    clipped = xs.min() == 0 or xs.max() == width - 1 or ys.min() == 0 or ys.max() == height - 1
    mid = ink[:, width * 2 // 5:width * 3 // 5]
    columns = np.flatnonzero(mid.any(axis=0))
    widths = [int(np.flatnonzero(mid[:, x])[-1] - np.flatnonzero(mid[:, x])[0] + 1)
              for x in columns]
    return dict(width_px=round(float(np.median(widths)), 1) if widths and not clipped else None,
                coverage=round(float(ink.mean()), 5), mean_opacity=round(float(alpha[ink].mean() / 255), 4),
                bounds=[int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                status="clipped" if clipped else "ok" if widths else "no_center_ink")


def run(out_dir, with_gimp=False, size=40):
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    width, height = max(420, 12 * size), max(260, 10 * size)
    meta = {"engine": "MyPaint native", "size": size, "pressures": PRESSURES,
            "brushes": {}, "sheet": os.path.join(out_dir, "calibration-sheet.png")}
    points = [[width / 4 + i * width / 80, height / 2] for i in range(41)]
    strokes, frames = [], []
    for brush in BRUSHES:
        for pressure in PRESSURES:
            strokes.append(dict(pts=points, brush=brush, size=size, color="#1B1B1F",
                                pressure=[pressure, pressure]))
            frames.append(dict(count=len(strokes), out=os.path.join(out_dir, f"{brush}-{pressure}.png")))
    BB.run_mypaint(dict(width=width, height=height, background=None, strokes=strokes,
                        frames=frames, reset_each_stroke=True, out=os.path.join(out_dir, "last.png")))
    cell = (width // 2, height // 2)
    sheet = Image.new("RGB", (cell[0] * len(PRESSURES), cell[1] * len(BRUSHES)), "#FBF8F1")
    for r, brush in enumerate(BRUSHES):
        row = []
        for c, pressure in enumerate(PRESSURES):
            path = frames[r * len(PRESSURES) + c]["out"]
            with Image.open(path) as image:
                rgba = image.convert("RGBA")
            result = measure_stroke(np.asarray(rgba.getchannel("A")))
            row.append(dict(pressure=pressure, png=path, **result))
            tile = rgba.resize(cell, Image.Resampling.LANCZOS)
            sheet.paste(tile, (c * cell[0], r * cell[1]), tile)
        meta["brushes"][brush] = row
    sheet.save(meta["sheet"])
    with open(os.path.join(out_dir, "calibration.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    # 可选：GIMP 真实笔刷三档大小对照条
    if with_gimp:
        g = BB.GimpPainter(700, 260, "#FBF8F1")
        for i, (sz, nm) in enumerate([(12, "2. Hardness 050"), (26, "2. Hardness 050"),
                                      (44, "2. Hardness 100")]):
            yy = 50 + i * 70
            g.stroke([[60 + j * 22, yy + (8 if j % 2 else -8)] for j in range(26)],
                     brush=nm, size=sz, color="#1F3A5F", opacity=1.0)
        gres = g.save_png(os.path.join(out_dir, "gimp-brushes.png"))
        meta["gimp"] = gres
        with open(os.path.join(out_dir, "calibration.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def summary(meta):
    lines = ["笔刷          " + "  ".join(f"p={p:.2f}" for p in PRESSURES)]
    for b, row in meta["brushes"].items():
        cells = []
        for it in row:
            cells.append(f"{it['width_px']:>5.1f}px" if it['status'] == 'ok' else it['status'])
        lines.append(f"{b:<13} " + "  ".join(cells))
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(os.environ.get("TEMP", "."), "ps-calibration"))
    ap.add_argument("--with-gimp", action="store_true")
    ap.add_argument("--size", type=int, default=40)
    a = ap.parse_args()
    m = run(a.out_dir, a.with_gimp, a.size)
    print(summary(m))
    print("sheet:", m["sheet"])
