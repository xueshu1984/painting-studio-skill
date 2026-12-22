#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""真实笔刷后端基准：端到端墙钟耗时、独立笔位着墨、解码像素复现率。

两种引擎用同样的透明画布、笔位、轨迹、大小、不透明度和颜色，各用自己的笔刷。
耗时覆盖统一入口从初始化到保存 PNG 的全部时间，不含基准脚本的像素检查。

用法:
    python bench_brushes.py --out-dir <dir> [--n 40]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

import numpy as np
from PIL import Image

import brush_backends as BB


BRUSHES = {
    "mypaint": ("2B_pencil", "pencil"),
    "gimp": ("2. Hardness 050", "2. Hardness 100"),
}
CELL_WIDTH = 144
CELL_HEIGHT = 104
GUTTER = 6


def make_strokes(n, width, height, backend, seed=7):
    columns = width // CELL_WIDTH
    if n < 1 or n > columns * (height // CELL_HEIGHT):
        raise ValueError(f"{width}×{height} 画布无法容纳 {n} 个独立笔位")
    rng = np.random.default_rng(seed)
    strokes = []
    slots = []
    for i in range(n):
        row, column = divmod(i, columns)
        left, top = column * CELL_WIDTH, row * CELL_HEIGHT
        length = int(rng.integers(58, 75))
        x0 = left + (CELL_WIDTH - length) // 2
        y = top + CELL_HEIGHT // 2
        pts = [[x0 + t * length / 10, y + (4 if t % 2 else -4)] for t in range(11)]
        stroke = dict(pts=pts, size=16 + (i % 3) * 3, brush=BRUSHES[backend][i % 2],
                      color="#203040" if i % 3 else "#8a3a2a", opacity=1.0)
        if backend == "mypaint":
            stroke["pressure"] = [0.65, 0.85]
        strokes.append(stroke)
        slots.append((left + GUTTER, top + GUTTER,
                      left + CELL_WIDTH - GUTTER, top + CELL_HEIGHT - GUTTER))
    return strokes, slots


def measure_pixels(pixels, slots):
    ink = pixels[..., 3] > 0
    ink_pixels = int(np.count_nonzero(ink))
    slot_pixels = [int(np.count_nonzero(ink[y0:y1, x0:x1])) for x0, y0, x1, y1 in slots]
    ys, xs = np.where(ink)
    bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if ink_pixels else None
    return dict(ink_pixels=ink_pixels, slot_pixels=slot_pixels,
                inked_slots=sum(count > 0 for count in slot_pixels),
                outside_slots=ink_pixels - sum(slot_pixels), bbox=bbox)


def bench(backend, out_dir, n=40, W=CELL_WIDTH * 8, H=None):
    if backend not in BRUSHES:
        raise ValueError(f"未知 backend: {backend}")
    if H is None:
        columns = max(1, W // CELL_WIDTH)
        H = ((n + columns - 1) // columns) * CELL_HEIGHT
    strokes, slots = make_strokes(n, W, H, backend)
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    sample_dir = Path(tempfile.mkdtemp(prefix=f"{backend}-", dir=out_dir))
    job = dict(backend=backend, width=W, height=H, background=None, strokes=strokes)
    results, times, decoded, measurements = [], [], [], []
    for repeat in (1, 2):
        out = sample_dir / f"{backend}-{repeat}.png"
        start = time.perf_counter()
        result = BB.run_job(dict(job, out=str(out)))
        times.append(time.perf_counter() - start)
        results.append(result)
        if not result.get("ok") or result.get("strokes_done") != n:
            error = result.get("error") or f"引擎确认笔数 {result.get('strokes_done')}/{n}"
            raise RuntimeError(f"第 {repeat} 次渲染失败: {error}")
        with Image.open(out) as image:
            if (image.format, image.mode, image.size) != ("PNG", "RGBA", (W, H)):
                raise RuntimeError(f"第 {repeat} 次渲染未产出 {W}×{H} 的 RGBA PNG")
            pixels = np.array(image)
        decoded.append(pixels)
        measurements.append(measure_pixels(pixels, slots))

    pixel_diff = int(np.count_nonzero(np.any(decoded[0] != decoded[1], axis=2)))
    hashes = [hashlib.sha256(pixels.tobytes()).hexdigest() for pixels in decoded]
    valid_ink = all(m["inked_slots"] == n and m["outside_slots"] == 0 for m in measurements)
    error = None if valid_ink else "发现空笔位或笔迹超出笔位范围"
    return dict(backend=backend, n_strokes=n, canvas=[W, H], brushes=list(BRUSHES[backend]),
                ok=valid_ink, error=error, wall_sec=round(times[0], 3),
                wall_sec_runs=[round(elapsed, 3) for elapsed in times],
                strokes_per_sec=round(measurements[0]["inked_slots"] / times[0], 2) if valid_ink else None,
                repeatable=pixel_diff == 0, pixel_diff=pixel_diff, hash1=hashes[0], hash2=hashes[1],
                measurements=measurements, detail1=results[0], detail2=results[1])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(tempfile.gettempdir(), "ps-bench"))
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--backends", default="mypaint,gimp")
    a = ap.parse_args()
    backends = [name.strip() for name in a.backends.split(",") if name.strip()]
    if a.n < 1 or not backends:
        ap.error("--n 必须为正整数，并至少指定一个后端")
    report = {"n": a.n, "timing": "run_job entry to return, including PNG save", "results": {}}
    Path(a.out_dir).mkdir(parents=True, exist_ok=True)
    for b in backends:
        try:
            r = bench(b, a.out_dir, a.n)
        except Exception as e:
            r = dict(backend=b, ok=False, error=str(e))
        report["results"][b] = r
        print(json.dumps({k: r.get(k) for k in ("backend", "ok", "n_strokes", "wall_sec",
                                                  "strokes_per_sec", "repeatable", "pixel_diff", "error")},
                         ensure_ascii=False))
    with open(os.path.join(a.out_dir, "bench.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("report:", os.path.join(a.out_dir, "bench.json"))
    raise SystemExit(0 if all(result["ok"] for result in report["results"].values()) else 1)
