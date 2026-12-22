"""从区域与笔势生成真实笔刷作画单，把重复排笔留在本地。"""
from __future__ import annotations

import json
import math
from pathlib import Path
import random
import sys

from PIL import Image, ImageDraw


def _distance(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _tone(color, delta):
    values = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{max(0, min(255, value + delta)):02x}" for value in values)


def _stroke(points, color, size, pressure, opacity, brush):
    return dict(pts=[[round(x, 2), round(y, 2)] for x, y in points], color=color, size=size,
                pressure=list(pressure), opacity=opacity, brush=brush)


def _pen(points, color, size, pressure, opacity, brush):
    dense = []
    for a, b in zip(points, points[1:]):
        count = max(1, round(_distance(a, b) / 5))
        dense.extend([[a[0] + (b[0] - a[0]) * i / count, a[1] + (b[1] - a[1]) * i / count] for i in range(count)])
    dense.append(list(points[-1]))
    return _stroke(dense, color, size, pressure, opacity, brush)


def fill(polygon, color, size=12, step=5, grain=4, seed=0, brush="classic/brush"):
    rng = random.Random(seed)
    width = max(x for x, _ in polygon) + 1
    height = max(y for _, y in polygon) + 1
    mask = Image.new("1", (int(width), int(height)))
    ImageDraw.Draw(mask).polygon(polygon, fill=1)
    rows = __import__("numpy").asarray(mask)
    y0, y1 = min(y for _, y in polygon), max(y for _, y in polygon)
    strokes = []
    for y in range(max(int(y0 + step // 2), 0), min(int(y1 + 1), int(height)), step):
        if not rows[y].any():
            continue
        ids = __import__("numpy").flatnonzero(rows[y])
        x0, x1 = int(ids[0]), int(ids[-1])
        inset = min(size * .30, max(0, (x1 - x0) / 3))
        strokes.append(_pen([(x0 + inset, y), (x1 - inset, y)], _tone(color, rng.randint(-grain, grain)),
                            size, (0.73, 0.85), 1.0, brush))
    return strokes


def make_job(spec):
    layers = []
    for layer_index, layer in enumerate(spec["layers"]):
        strokes = []
        for index, item in enumerate(layer.get("strokes", [])):
            points = item["points"]
            if item.get("fill"):
                strokes.extend(fill(points, item.get("color", "#808080"), item.get("size", 12),
                                    item.get("step", 5), item.get("grain", 4), layer_index * 1000 + index,
                                    item.get("brush", "classic/brush")))
            else:
                strokes.append(_pen(points, item.get("color", "#808080"), item.get("size", 12),
                                    item.get("pressure", (0.73, 0.85)), item.get("opacity", 1.0),
                                    item.get("brush", "classic/brush")))
        layers.append(dict(name=layer.get("name", f"layer-{layer_index + 1}"), stage=layer.get("stage", 3 + layer_index),
                           backend=layer.get("backend", spec.get("backend", "mypaint")), strokes=strokes))
    return dict(title=spec.get("title", "untitled"), media=spec.get("media", "gouache"),
                background=spec.get("background", "#fcf0dc"), layers=layers)


if __name__ == "__main__":
    source, target = map(Path, sys.argv[1:3])
    job = make_job(json.loads(source.read_text(encoding="utf-8")))
    target.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(dict(layers=len(job["layers"]), strokes=sum(len(layer["strokes"]) for layer in job["layers"])), ensure_ascii=False))
