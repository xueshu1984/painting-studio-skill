"""真笔刷分层作画、画板快照和纯矢量交付。"""
from collections import defaultdict
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import time
from uuid import uuid4
from xml.sax.saxutils import escape, quoteattr

import numpy as np
from PIL import Image

import brush_backends as backends


STAGES = (
    ("s1-read", "读画拆解", 1), ("s2-plan", "构图与色板", None),
    ("s3-sketch", "起草大形", None), ("s4-mass", "铺大关系", None),
    ("s5-color", "铺色", 2), ("s6-brush", "笔触塑造", None),
    ("s7-finish", "细节与验收", 3),
)


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        handle.write(data)
    try:
        # Windows 读状态文件时可能短暂阻止重命名，保留上一版快照直到替换成功。
        deadline = time.monotonic() + 1.0
        while True:
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.025)
    finally:
        if temp.exists():
            temp.unlink()


def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default


def write_json(path, body):
    atomic_write(path, json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8"))


def write_png(path, image):
    data = BytesIO()
    image.save(data, format="PNG")
    atomic_write(path, data.getvalue())


def vector_paths(image):
    """将 RGBA 量化为可编辑色带，合并相同色/透明度的水平连续区域。"""
    values = np.asarray(image, dtype=np.uint16)
    levels = np.array([8, 8, 8, 16], dtype=np.uint16)
    rgba = np.minimum((values + levels // 2) // levels * levels, 255).astype(np.uint32)
    rgba[values[..., 3] >= 248, 3] = 255
    rgba[rgba[..., 3] == 0] = 0
    packed = (rgba[..., 0] << 24) | (rgba[..., 1] << 16) | (rgba[..., 2] << 8) | rgba[..., 3]
    active = {}
    paths = defaultdict(list)

    def close_run(key, start_y, end_y):
        color, start_x, end_x = key
        paths[color].append(f"M{start_x} {start_y}h{end_x - start_x}v{end_y - start_y}H{start_x}Z")

    for y, row in enumerate(packed):
        boundaries = np.flatnonzero(row[1:] != row[:-1]) + 1
        ends = [0, *boundaries.tolist(), len(row)]
        current = {}
        for x0, x1 in zip(ends, ends[1:]):
            color = int(row[x0])
            if color:
                key = color, x0, x1
                current[key] = active.pop(key, y)
        for key, start_y in active.items():
            close_run(key, start_y, y)
        active = current
    for key, start_y in active.items():
        close_run(key, start_y, image.height)
    return paths


def build_svg(size, background, title, media, layers):
    width, height = size
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}" data-media={quoteattr(media)} data-source="native-paint">',
             f"<title>{escape(title)}</title>",
             f'<rect width="{width}" height="{height}" fill={quoteattr(background)}/>']
    path_count = 0
    for layer, im in layers:
        lines.append(f'<g id="{layer["id"]}" data-label={quoteattr(layer["label"])} data-layer="1" '
                     f'data-first-stroke="{layer["first"]}" data-last-stroke="{layer["last"]}">')
        for key, shapes in vector_paths(im).items():
            # 路径来自画布颜色与透明度，源笔触范围记录在图层和笔迹日志中。
            color, opacity = key >> 8, (key & 255) / 255
            lines.append(f'<path fill="#{color:06x}" fill-opacity="{opacity:.5f}" '
                         f'shape-rendering="crispEdges" d="{"".join(shapes)}"/>')
            path_count += 1
        lines.append("</g>")
    lines.append("</svg>")
    return "\n".join(lines), path_count


def paint(workdir, description, through=None, batch=25, min_layers=3, skip_studies=False):
    """真笔刷分层作画。

    min_layers: 最少图层数（默认 3，保持旧行为；creative-studio 路由下可降到 1）
    skip_studies: 跳过"必须先出三张小稿"的硬门槛（默认 False，保持旧行为）
    """
    if batch < 1:
        raise ValueError("批次笔数必须大于 0")
    if min_layers < 1:
        raise ValueError("min_layers 必须 >= 1")
    meta = read_json(workdir / "artwork.json", {})
    size = tuple(int(description.get(k, meta.get(k, fallback)))
                 for k, fallback in (("width", 900), ("height", 600)))
    if min(size) < 1:
        raise ValueError("画布尺寸必须大于 0")
    title = str(description.get("title", meta.get("title", workdir.name)))
    media = str(description.get("media", meta.get("media", "")))
    background = description.get("background", "#FFFFFF")
    canvas = Image.new("RGBA", size, background)
    layers = description["layers"]
    if len(layers) < min_layers or any(not layer.get("strokes") for layer in layers):
        raise ValueError(f"正式作品需要至少{min_layers}层，每层至少一笔")
    # 阶段号：不再强制 3..7 递增（旧硬编码）；给默认值，允许任意非降序
    stage_numbers = [int(layer.get("stage", 3 + i * 4 // max(1, len(layers) - 1)))
                     for i, layer in enumerate(layers)]
    if any(n < 1 for n in stage_numbers) or stage_numbers != sorted(stage_numbers):
        raise ValueError("落笔图层须按作画阶段递增排列")
    through = len(layers) if through is None else through
    if not 1 <= through <= len(layers):
        raise ValueError(f"图层数须在 1 至 {len(layers)} 之间")
    if not skip_studies and (not (workdir / "design-sheet.json").is_file() or not all(
            (workdir / "studies" / f"{name}.png").is_file() for name in ("value", "color", "edge"))):
        raise ValueError("正式作品先运行 run.py studies --workdir <目录> 生成明度、色彩、边缘三张小稿"
                         "（creative-studio 路由下可用 --skip-studies 跳过）")

    run_id = uuid4().hex
    frames_dir = workdir / "paint-runs" / run_id
    frames_dir.mkdir(parents=True)
    state_path = workdir / "state.json"
    stage = 1
    total = 0
    completed, frames, log = [], [0], []
    started = time.monotonic()
    timeline = 0.0

    def publish(status, live_layers, count):
        previous = read_json(state_path, {})
        key, label, gate = STAGES[stage - 1]
        write_json(state_path, dict(title=title, width=size[0], height=size[1], media=media,
            background=background, stage=key, stage_label=label, gate=gate, status=status,
            gates=previous.get("gates", {}), layers=live_layers, layer_count=len(live_layers),
            stroke_count=count, mode="native-paint", run=run_id, frames=frames,
            wall_time=time.strftime("%Y-%m-%d %H:%M:%S"),
            stages=[dict(key=k, label=l, gate=g) for k, l, g in STAGES]))

    write_png(frames_dir / "frame-0.png", canvas)
    publish("painting", [], 0)
    try:
        for index, layer in enumerate(layers[:through], 1):
            stage = stage_numbers[index - 1]
            strokes = layer["strokes"]
            name = str(layer["name"])
            backend = layer.get("backend", description.get("backend", "mypaint"))
            layer_id = f"layer-{index:02d}"
            layer_path = frames_dir / f"{layer_id}.png"
            layer_info = dict(id=layer_id, label=name, backend=backend, first=total + 1,
                              last=total + len(strokes), strokes=len(strokes))
            previous_layers = [info for info, _ in completed]

            def snapshot(frame):
                count = frame["count"]
                with Image.open(frame["out"]) as source:
                    preview = Image.alpha_composite(canvas, source.convert("RGBA"))
                number = total + count
                write_png(frames_dir / f"frame-{number}.png", preview)
                frames.append(number)
                publish("painting", previous_layers + [dict(layer_info, strokes=count)], number)
                Path(frame["out"]).unlink()

            job = dict(width=size[0], height=size[1], background=None, backend=backend,
                       out=str(layer_path), strokes=strokes)
            if backend == "mypaint":
                job["frames"] = [dict(count=n, out=str(frames_dir / f"partial-{n}.png"))
                                 for n in range(batch, len(strokes), batch)]
                receipt = backends.run_mypaint(job, on_frame=snapshot)
            else:
                receipt = backends.run_job(job)
            if not receipt.get("ok") or receipt.get("strokes_done") != len(strokes):
                raise RuntimeError(f"{backend} 未确认完成图层 {name!r}：{receipt}")
            with Image.open(layer_path) as source:
                ink = source.convert("RGBA")
            if not ink.getchannel("A").getbbox():
                raise RuntimeError(f"图层 {name!r} 没有可见笔迹")
            canvas = Image.alpha_composite(canvas, ink)
            completed.append((layer_info, ink))
            for offset, stroke in enumerate(strokes, 1):
                timeline += sum(float(point[3]) if len(point) >= 4 else 0.012
                                for point in stroke["pts"])
                log.append({**stroke, "index": total + offset, "layer": layer_id, "backend": backend,
                            "timeline_s": round(timeline, 4),
                            "batch_finished_s": round(time.monotonic() - started, 3)})
            total += len(strokes)
            write_png(frames_dir / f"frame-{total}.png", canvas)
            frames.append(total)
            publish("painting", [info for info, _ in completed], total)
            print(json.dumps(dict(layer=name, backend=backend, done=total), ensure_ascii=False), flush=True)

        write_json(frames_dir / "strokes.json", dict(width=size[0], height=size[1], strokes=log))
        if through == len(layers):
            svg, paths = build_svg(size, background, title, media, completed)
            atomic_write(workdir / "artwork.svg", svg.encode("utf-8"))
            write_png(workdir / "brush-preview.png", canvas)
            write_json(workdir / "strokes.json", dict(width=size[0], height=size[1],
                        source="native-paint", frames=run_id, strokes=log,
                        layers=[info for info, _ in completed]))
            status = "ready"
        else:
            paths, status = 0, "paused"
        publish(status, [info for info, _ in completed], total)
        return dict(ok=True, run=run_id, status=status, frames=len(frames), strokes=total, paths=paths)
    except Exception:
        publish("failed", [info for info, _ in completed], frames[-1])
        raise
