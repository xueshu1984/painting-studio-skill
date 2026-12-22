#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""reference_analyzer.py — 读画拆解：把参考图量成可复核的数字与蓝本锚点。

原则：程序测量为主（Pillow / NumPy / OpenCV），语义判断留给人或 vision 技能；
不靠"感觉"下结论。输出 reference-analysis.json / .md、reference-annotated.png、
palette.json、anchors.json。

用法:
    python reference_analyzer.py ref.jpg --out-dir <作品目录> --colors 8
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np
from PIL import Image, ImageDraw, ImageFont

try:
    import cv2
    HAS_CV2 = True
except Exception:
    HAS_CV2 = False


def hexcol(rgb):
    return "#%02X%02X%02X" % tuple(int(max(0, min(255, v))) for v in rgb)


def rgb_to_lab(arr):
    x = np.where(arr > 0.04045, ((arr + 0.055) / 1.055) ** 2.4, arr / 12.92)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722],
                  [0.0193, 0.1192, 0.9505]])
    xyz = x @ M.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


def analyze(path, colors=8, out_dir=None):
    im = Image.open(path).convert("RGB")
    W, H = im.size
    # 大图先缩到长边 1200，保证测量尺度统一，避免分辨率差异毁掉阈值
    scale = min(1.0, 1200 / max(W, H))
    if scale < 1.0:
        im = im.resize((max(1, round(W * scale)), max(1, round(H * scale))), Image.LANCZOS)
    W, H = im.size
    rgb = np.array(im).astype(np.float32) / 255.0
    gray = np.array(im.convert("L")).astype(np.float32)
    lab = rgb_to_lab(rgb)
    hsv = np.array(im.convert("HSV")).astype(np.float32)
    hue, sat, val = hsv[..., 0] / 255 * 360, hsv[..., 1] / 255, hsv[..., 2] / 255

    # ---- 色板（量化到 N 色，按占比排） ----
    q = im.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:colors * 3]
    counts = np.bincount(np.array(q).ravel(), minlength=colors)
    order = np.argsort(-counts)
    palette = [dict(hex=hexcol(pal[i * 3:i * 3 + 3]),
                    rgb=[int(pal[i * 3]), int(pal[i * 3 + 1]), int(pal[i * 3 + 2])],
                    ratio=round(float(counts[i] / counts.sum()), 4),
                    L=round(float(np.mean(lab[..., 0][np.array(q) == i])) if (np.array(q) == i).any() else 0, 1))
               for i in order]

    # ---- 明暗五大调子 ----
    bins = [0, 51, 102, 153, 204, 256]
    hist = np.histogram(gray, bins=bins)[0].astype(float)
    hist = hist / max(1, hist.sum())
    dead_black = float((gray < 20).mean())
    blown = float((gray > 245).mean())

    # ---- 冷暖与饱和 ----
    warm = ((hue < 70) | (hue > 320)) & (sat > 0.15)
    cool = (hue > 170) & (hue < 290) & (sat > 0.15)
    warm_ratio, cool_ratio = float(warm.mean()), float(cool.mean())

    # ---- 边缘密度与方向直方图 ----
    if HAS_CV2:
        g8 = gray.astype(np.uint8)
        edges = cv2.Canny(g8, 60, 160)
        gx = cv2.Sobel(g8, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(g8, cv2.CV_32F, 0, 1, ksize=3)
        mag, ang = cv2.cartToPolar(gx, gy, angleInDegrees=True)
        strong = mag > np.percentile(mag, 88)
        dirs = np.histogram((ang[strong] % 180) / 10, bins=18, range=(0, 18))[0].astype(float)
        dirs /= max(1, dirs.sum())
        dir_entropy = float(-(dirs[dirs > 0] * np.log2(dirs[dirs > 0])).sum())
        edge_density = float((edges > 0).mean())
        # 结构张量主方向（整体笔势）
        coherence = float(np.sqrt((np.cos(2 * np.deg2rad(ang[strong])).mean()) ** 2 +
                                  (np.sin(2 * np.deg2rad(ang[strong])).mean()) ** 2))
    else:
        edges = np.zeros_like(gray, dtype=np.uint8)
        dir_entropy, edge_density, coherence = 0.0, 0.0, 0.0
        dirs = np.zeros(18)

    # ---- 构图：视觉重心、主体包围盒、三分/黄金点 ----
    saliency = (mag / (mag.max() + 1e-6)) * 0.6 + (sat / (sat.max() + 1e-6)) * 0.4 \
        if HAS_CV2 else np.ones_like(gray) * 0.5
    yy, xx = np.mgrid[0:H, 0:W]
    sw = saliency * (0.35 + 0.65 * np.exp(-((xx - W / 2) ** 2 + (yy - H / 2) ** 2) /
                                          (2 * (0.45 * max(W, H)) ** 2)))
    sw = sw / (sw.sum() + 1e-9)
    vx, vy = float((sw * xx).sum()), float((sw * yy).sum())
    # 主体包围盒：取显著图 65% 能量的最小包围窗（比阈值法稳）
    flat_idx = np.argsort(-sw.ravel())
    take = flat_idx[:max(1, int(len(flat_idx) * 0.35))]
    ys, xs = np.unravel_index(take, sw.shape)
    bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    thirds = dict(x=[round(W / 3, 1), round(2 * W / 3, 1)],
                  y=[round(H / 3, 1), round(2 * H / 3, 1)])
    golden = [[round(W * a, 1), round(H * b, 1)]
              for a in (0.382, 0.618) for b in (0.382, 0.618)]
    horizon_y = round(H * 0.55, 1)  # 初始猜测，报告中标注为「待人工确认」

    anchors = dict(
        visual_center=[round(vx / W, 4), round(vy / H, 4)],
        subject_bbox_norm=[round(bbox[0] / W, 4), round(bbox[1] / H, 4),
                           round(bbox[2] / W, 4), round(bbox[3] / H, 4)],
        thirds_norm=dict(x=[round(v / W, 4) for v in thirds["x"]],
                         y=[round(v / H, 4) for v in thirds["y"]]),
        golden_norm=[[round(a / W, 4), round(b / H, 4)] for a, b in golden],
        horizon_y_norm=round(horizon_y / H, 4),
        note="horizon_y 为程序初猜，必须人工确认后写回；其余锚点为测量值")

    # ---- 媒介判断（基于测量，不用模型的猜测） ----
    media_guess, why = [], []
    if dead_black > 0.10 and float(sat.mean()) < 0.18:
        media_guess.append("钢笔画/水墨/版画")
        why.append(f"暗部 L<20 占比 {dead_black:.3f} 且平均饱和 {sat.mean():.2f}")
    if float(sat.mean()) > 0.42 and len(palette) >= 6:
        media_guess.append("水粉/丙烯/扁平插画")
        why.append(f"平均饱和 {sat.mean():.2f}、量化色数 {len(palette)}")
    if 0.004 < edge_density < 0.03 and dir_entropy > 3.2:
        media_guess.append("铅笔/彩铅/线描")
        why.append(f"边缘密度 {edge_density:.4f}、方向熵 {dir_entropy:.2f}")
    if blown > 0.06 and float(sat.mean()) < 0.35:
        media_guess.append("水彩（留白多）")
        why.append(f"高光 L>245 占比 {blown:.3f}")
    if not media_guess:
        media_guess.append("待人工判定")
        why.append("测量值不落在任一经验区间")

    result = dict(
        source=os.path.abspath(path), measured_size=[W, H],
        aspect=round(W / H, 4), colors_quantized=colors,
        palette=palette, dominant_ratio=palette[0]["ratio"],
        luminance=dict(five_tones=[round(float(v), 4) for v in hist],
                       mean=round(float(gray.mean()), 2),
                       std=round(float(gray.std()), 2),
                       dead_black_ratio=round(dead_black, 4),
                       blown_ratio=round(blown, 4)),
        color=dict(warm_ratio=round(warm_ratio, 4), cool_ratio=round(cool_ratio, 4),
                   mean_saturation=round(float(sat.mean()), 4)),
        texture=dict(edge_density=round(edge_density, 5),
                     direction_entropy=round(dir_entropy, 3),
                     direction_coherence=round(coherence, 3),
                     direction_hist_18=[round(float(v), 4) for v in dirs],
                     stroke_scale_hint="细/中/粗三档需结合局部放大确认"),
        composition=dict(visual_center_px=[round(vx, 1), round(vy, 1)],
                         subject_bbox_px=bbox, thirds_px=thirds, golden_px=golden,
                         horizon_y_px=horizon_y),
        media_guess=media_guess, media_evidence=why,
        anchors=anchors,
        caveats=["水印/签名/边框须人工排除后再测",
                 "压缩伪影会被 Canny 当成笔触，结论需局部放大复核",
                 "长边 <600px 的参考图细线会丢，先超分再测（见 image-upscale-8k）",
                 "horizon_y 为初猜，闸门①前必须人工确认"],
        method="程序测量（Pillow/NumPy/OpenCV）+ 人工确认；不使用生图模型")

    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "reference-analysis.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        with open(os.path.join(out_dir, "palette.json"), "w", encoding="utf-8") as f:
            json.dump(palette, f, ensure_ascii=False, indent=2)
        with open(os.path.join(out_dir, "anchors.json"), "w", encoding="utf-8") as f:
            json.dump(anchors, f, ensure_ascii=False, indent=2)
        _annotated(im, result, os.path.join(out_dir, "reference-annotated.png"))
        _report(result, os.path.join(out_dir, "reference-analysis.md"))
    return result


def _annotated(im, r, out):
    """构图辅助线叠加图：三分线、黄金点、视觉重心、主体框、色板条。"""
    W, H = im.size
    a = im.copy().convert("RGB")
    d = ImageDraw.Draw(a, "RGBA")
    tx, ty = r["composition"]["thirds_px"]["x"], r["composition"]["thirds_px"]["y"]
    for x in tx:
        d.line([(x, 0), (x, H)], fill=(255, 220, 120, 150), width=2)
    for y in ty:
        d.line([(0, y), (W, y)], fill=(255, 220, 120, 150), width=2)
    for x, y in r["composition"]["golden_px"]:
        d.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(255, 120, 120, 220), width=2)
    vx, vy = r["composition"]["visual_center_px"]
    d.line([(vx - 14, vy), (vx + 14, vy)], fill=(120, 255, 180, 240), width=3)
    d.line([(vx, vy - 14), (vx, vy + 14)], fill=(120, 255, 180, 240), width=3)
    b = r["composition"]["subject_bbox_px"]
    d.rectangle(b, outline=(120, 200, 255, 230), width=3)
    hy = r["composition"]["horizon_y_px"]
    d.line([(0, hy), (W, hy)], fill=(255, 140, 200, 140), width=2)
    # 色板条
    bx, by, bw, bh = 12, H - 42, min(W - 24, 36 * len(r["palette"])), 28
    d.rectangle([bx - 4, by - 4, bx + bw + 4, by + bh + 4], fill=(20, 24, 30, 190))
    for i, c in enumerate(r["palette"]):
        d.rectangle([bx + i * 36, by, bx + i * 36 + 34, by + bh], fill=tuple(c["rgb"]))
    a.save(out)


def _report(r, out):
    p = r["palette"]
    lines = [
        "# 读画拆解报告", "",
        f"- 来源：`{r['source']}`", f"- 测量尺寸：{r['measured_size'][0]}×{r['measured_size'][1]}（长边统一到 1200 内）",
        f"- 方法：{r['method']}", "",
        "## 1. 媒介判断", "",
        f"**{' / '.join(r['media_guess'])}**", "",
    ]
    lines += [f"- {w}" for w in r["media_evidence"]]
    lines += ["", "## 2. 色板（量化占比）", "",
              "| 色 | Hex | 占比 | 明度 L |", "|---|---|---|---|"]
    lines += [f"| {i+1} | `{c['hex']}` | {c['ratio']*100:.1f}% | {c['L']:.1f} |"
              for i, c in enumerate(p)]
    lines += ["", f"主色占比 {r['dominant_ratio']*100:.1f}%；暖/冷 = "
              f"{r['color']['warm_ratio']:.3f} / {r['color']['cool_ratio']:.3f}；"
              f"平均饱和 {r['color']['mean_saturation']:.3f}", "",
              "## 3. 明暗五大调子", "",
              "| 高光/亮部 | 中间调 | 暗部 | 深暗 | 死黑区 |", "|---|---|---|---|---|"]
    lines += ["| " + " | ".join(f"{v*100:.1f}%" for v in r["luminance"]["five_tones"]) + " |", "",
              f"均值 {r['luminance']['mean']:.1f}，标准差 {r['luminance']['std']:.1f}，"
              f"L<20 占比 {r['luminance']['dead_black_ratio']:.4f}，"
              f"L>245 占比 {r['luminance']['blown_ratio']:.4f}", "",
              "## 4. 笔触与肌理", "",
              f"- 边缘密度 {r['texture']['edge_density']:.5f}",
              f"- 方向直方图熵 {r['texture']['direction_entropy']:.3f}（越高越不单一）",
              f"- 主方向一致性 {r['texture']['direction_coherence']:.3f}",
              "- 方向直方图（18 档，每档 10°）：`" + ",".join(
                  f"{v:.2f}" for v in r["texture"]["direction_hist_18"]) + "`", "",
              "## 5. 构图与蓝本锚点", "",
              f"- 视觉重心：{r['composition']['visual_center_px']}（归一化 "
              f"{r['anchors']['visual_center']}）",
              f"- 主体包围盒：{r['composition']['subject_bbox_px']}",
              f"- 三分线 x={r['composition']['thirds_px']['x']}, y={r['composition']['thirds_px']['y']}",
              f"- 黄金点：{r['composition']['golden_px']}",
              f"- 地平线初猜 y={r['composition']['horizon_y_px']}（**须人工确认**）", "",
              "## 6. 作画顺序反推（待人工核对）", "",
              "1. 定光与情绪 / 视平线位置", "2. 大形剪影与几何骨架",
              "3. 铺大关系（明度三大块）", "4. 铺色与色彩关系",
              "5. 沿结构下笔塑造", "6. 细节与焦点收尾", "7. 统一调整（边缘、留白、纹理）", "",
              "## 7. 复核提醒", ""]
    lines += [f"- {c}" for c in r["caveats"]]
    lines += ["", "标注图：`reference-annotated.png`｜机器可读：`reference-analysis.json` / "
              "`palette.json` / `anchors.json`", ""]
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--colors", type=int, default=8)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = analyze(a.image, a.colors, a.out_dir)
    if a.json or not a.out_dir:
        print(json.dumps({k: r[k] for k in ("measured_size", "palette", "luminance",
                                            "texture", "composition", "media_guess")},
                         ensure_ascii=False, indent=2))
    else:
        print(json.dumps(dict(out=a.out_dir, palette_n=len(r["palette"]),
                              media=r["media_guess"],
                              visual_center=r["composition"]["visual_center_px"]),
                         ensure_ascii=False))
