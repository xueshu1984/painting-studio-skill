"""生成作画前的明度、色彩、边缘三张小稿，作为正式作画的硬门槛。"""
from __future__ import annotations

import json
from pathlib import Path
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    import cv2
except Exception:
    cv2 = None

STUDIES = ("value", "color", "edge")


def _font(size=14):
    for path in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\arial.ttf"):
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _hex(rgb):
    return "#%02X%02X%02X" % tuple(int(max(0, min(255, v))) for v in rgb)


def _reference(workdir, image=None):
    if image:
        path = Path(image)
        if not path.is_file():
            raise FileNotFoundError(f"找不到参考图：{path}")
        return path
    for name in ("reference.jpg", "reference.png", "reference.webp", "reference.jpeg"):
        path = workdir / name
        if path.is_file():
            return path
    raise FileNotFoundError("没有参考图。请用 --image 指定，或先运行 init --ref。")


def _edge_map(gray):
    if cv2 is not None:
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        mag = cv2.magnitude(gx, gy)
    else:
        gx = np.gradient(gray.astype(np.float32), axis=1)
        gy = np.gradient(gray.astype(np.float32), axis=0)
        mag = np.hypot(gx, gy)
    mag = mag / (mag.max() + 1e-6) * 255.0
    hard = mag >= 70
    soft = (mag >= 32) & (mag < 70)
    out = np.full((*gray.shape, 3), 18, dtype=np.uint8)
    out[soft] = (128, 128, 128)
    out[hard] = (255, 255, 255)
    return out, dict(hard_ratio=round(float(hard.mean()), 4), soft_ratio=round(float(soft.mean()), 4),
                     flat_ratio=round(float((mag < 32).mean()), 4))


def _label(image, text):
    font = _font(15)
    bar = 28
    canvas = Image.new("RGB", (image.width, image.height + bar), "#20242b")
    canvas.paste(image, (0, bar))
    ImageDraw.Draw(canvas).text((10, 6), text, fill="#f7f3e8", font=font)
    return canvas


def generate(workdir, image=None):
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    ref = _reference(workdir, image).resolve()
    out_dir = workdir / "studies"
    out_dir.mkdir(exist_ok=True)
    with Image.open(ref) as source:
        original = source.convert("RGB")
    thumb = original.copy()
    thumb.thumbnail((320, 420), Image.Resampling.LANCZOS)
    width, height = thumb.size

    gray = ImageOps.autocontrast(thumb.convert("L"))
    value = gray.quantize(5, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    color = thumb.quantize(8, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    edge_rgb, edge_stats = _edge_map(np.asarray(gray))
    edge = Image.fromarray(edge_rgb)
    paths = {"value": out_dir / "value.png", "color": out_dir / "color.png", "edge": out_dir / "edge.png"}
    value.save(paths["value"])
    color.save(paths["color"])
    edge.save(paths["edge"])

    sheet = Image.new("RGB", (width * 3 + 24, height + 28 + 16), "#e9e3d8")
    for index, (key, image_obj, label) in enumerate((
        ("value", value, "VALUE · 3-5 tones"),
        ("color", color, "COLOR · 8 blocks"),
        ("edge", edge, "EDGE · hard / soft / flat"),
    )):
        sheet.paste(_label(image_obj, label), (index * (width + 8) + 4, 4))
    sheet.save(out_dir / "design-sheet.png")

    gray_arr = np.asarray(gray).astype(np.float32)
    hist = np.histogram(gray_arr, bins=[0, 51, 102, 153, 204, 256])[0].astype(float)
    hist = hist / max(1.0, hist.sum())
    counts = np.bincount(np.asarray(color).reshape(-1), minlength=1)
    q = color.quantize(8, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal = q.getpalette()[:24]
    pcounts = np.bincount(np.asarray(q).ravel(), minlength=8)
    palette = [dict(hex=_hex(pal[i * 3:i * 3 + 3]), ratio=round(float(pcounts[i] / pcounts.sum()), 4))
               for i in np.argsort(-pcounts) if pcounts[i] > 0][:8]

    meta_path = workdir / "design-sheet.json"
    previous = {}
    if meta_path.is_file():
        try:
            previous = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            previous = {}
    goals = previous.get("goals") or {
        "focus": "待人工确认：第一眼先看哪里",
        "value_plan": "亮/中/暗三大块与焦点最亮或最强对比",
        "color_plan": "主色、辅色、点缀色与冷暖关系",
        "edge_plan": "焦点硬边，非焦点主动虚化",
        "improvement": "比参考更好的一条具体目标",
    }
    data = dict(
        reference=str(ref), created=time.strftime("%Y-%m-%d %H:%M:%S"), size=[width, height],
        files={key: str(path.relative_to(workdir)).replace("\\", "/") for key, path in paths.items()},
        contact_sheet="studies/design-sheet.png",
        value_tones=dict(zip(["高光", "亮部", "中间调", "暗部", "深暗"], [round(float(v), 4) for v in hist[::-1]])),
        palette=palette, edge_stats=edge_stats, goals=goals,
        confirmed=bool(previous.get("confirmed", False)),
        note="三张小稿是作画前检查点；goals 由人确认，脚本只给测量和缩略图。",
    )
    meta_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 作画前小稿 · 明度 / 色彩 / 边缘", "",
        f"- 参考图：`{ref}`", f"- 缩略尺寸：{width}×{height}",
        f"- 拼版：`studies/design-sheet.png`", "",
        "## 三张小稿", "",
        "- `studies/value.png`：黑白明度，先确认 3–5 个明度块与焦点。",
        "- `studies/color.png`：色彩色块，先确认主色、辅色、点缀色与冷暖。",
        "- `studies/edge.png`：边缘图，白色硬边、灰色软边、深色平涂区。", "",
        "## 测量", "",
        f"- 五大调子（亮→暗）：{data['value_tones']}",
        f"- 色板：{', '.join(p['hex'] for p in palette)}",
        f"- 边缘：硬 {edge_stats['hard_ratio']*100:.1f}% / 软 {edge_stats['soft_ratio']*100:.1f}% / 平 {edge_stats['flat_ratio']*100:.1f}%", "",
        "## 作画目标（进入 paint 前人工确认）", "",
    ]
    for key, value in goals.items():
        lines.append(f"- **{key}**：{value}")
    lines += ["", "确认后把 `design-sheet.json` 的 `confirmed` 改为 `true`，再运行 `run.py paint`。", ""]
    (workdir / "design-sheet.md").write_text("\n".join(lines), encoding="utf-8")
    return data


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--image")
    args = parser.parse_args()
    print(json.dumps(generate(args.workdir, args.image), ensure_ascii=False, indent=2))
