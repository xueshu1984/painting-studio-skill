"""在已安装的 MyPaint Python 中用原生图块表面执行一批笔触。"""
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np


def paint(job):
    # 导入发行版自带的图块表面，笔尖形状、取色和湿混由软件本身处理。
    sys.path.insert(0, str(Path(sys.executable).parent.parent / "lib" / "mypaint"))
    from lib import brush, tiledsurface
    from lib.eotf import set_eotf

    set_eotf(1.0)
    surface = tiledsurface.MyPaintSurface()
    width, height = job["width"], job["height"]
    if job.get("background"):
        background = np.empty((height, width, 4), dtype=np.uint8)
        background[:] = (*job["background"], 255)
        surface.load_from_numpy(background, 0, 0)

    presets = {}
    started = time.perf_counter()
    frame_ends = {frame["count"]: frame["out"] for frame in job.get("frames", [])}

    def save(path):
        partial = path + ".partial.png"
        surface.save_as_png(partial, 0, 0, width, height, alpha=True)
        os.replace(partial, path)

    for index, stroke in enumerate(job["strokes"], 1):
        if job.get("reset_each_stroke"):
            surface.clear()
        preset = stroke["preset"]
        key = (preset, stroke["size"], tuple(stroke["color"]), stroke["opacity"])
        if key not in presets:
            info = brush.BrushInfo(string=Path(preset).read_text(encoding="utf-8"))
            info.set_base_value("radius_logarithmic", math.log(stroke["size"] / 2))
            info.set_base_value("opaque", info.get_base_value("opaque") * stroke["opacity"])
            info.set_color_rgb([channel / 255 for channel in stroke["color"]])
            presets[key] = brush.Brush(info)
        pen = presets[key]
        pen.reset()
        pen.new_stroke()
        points = stroke["points"]
        x, y, _, _ = points[0]
        surface.begin_atomic()
        try:
            pen.stroke_to(surface.backend, x, y, 0.0, 0.0, 0.0, 0.1, 1.0, 0.0, 0.0)
            for x, y, pressure, elapsed in points:
                pen.stroke_to(surface.backend, x, y, pressure, 0.0, 0.0, elapsed, 1.0, 0.0, 0.0)
            pen.stroke_to(surface.backend, x, y, 0.0, 0.0, 0.0, 0.016, 1.0, 0.0, 0.0)
        finally:
            surface.end_atomic()
        if index in frame_ends:
            save(frame_ends[index])

    elapsed = time.perf_counter() - started
    save(job["out"])
    print(json.dumps({"strokes_done": len(job["strokes"]), "paint_sec": round(elapsed, 3)}))


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as source:
        paint(json.load(source))
