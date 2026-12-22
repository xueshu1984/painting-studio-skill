#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""brush_engine.py — 矢量笔触引擎（painting-studio 的「画笔」）。

设计要点：
- 每一笔是一条独立 SVG <path>，带 data-stroke 序号与 data-t 时间戳，可按序号重建任意时刻的画面（回放）。
- 图层用 <g id="layer-NN-xxx">，可编辑、可整层换色、可单层重画。
- 只用 SVG 原生元素与 <filter>；禁止 <image> 与 base64 位图（vector-draw 的 FALSE_VECTOR 判据）。
- 确定性：所有随机来自 self.rng（固定 seed 可复现同一幅画）。

用法（库）：
    c = Canvas(900, 600, "暮色湖山", seed=20261220)
    c.add_layer("大关系"); c.block(...); c.stroke(...); c.save_svg("artwork.svg")

用法（自检）：
    python brush_engine.py --selftest --out demo.svg
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from dataclasses import dataclass, field, asdict

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 线宽档位：svg_qa.py 的 MANY_STROKE_WIDTHS 在 >6 种时报警，这里固定 5 档
WIDTH_SCALE = {"hair": 0.8, "thin": 1.4, "mid": 2.2, "broad": 3.5, "flat": 6.0}


@dataclass
class Stroke:
    id: str
    layer: str
    kind: str                      # path / dab / wash / block / hatch
    d: str
    attrs: dict = field(default_factory=dict)
    ts: int = 0                    # 笔序号，回放滑杆用它
    t: float = 0.0                 # 相对起笔秒数
    brush: str = ""
    note: str = ""


@dataclass
class Layer:
    id: str
    label: str
    opacity: float = 1.0
    visible: bool = True
    strokes: list = field(default_factory=list)


class Canvas:
    def __init__(self, width=900, height=600, title="未命名", seed=20261220,
                 background="#F4EFE3", media="gouache"):
        self.width, self.height = int(width), int(height)
        self.title, self.media = title, media
        self.seed = seed
        self.background = background
        self.rng = random.Random(seed)
        self.t0 = time.time()
        self.layers: list[Layer] = []
        self.strokes: list[Stroke] = []
        self.stages: list[dict] = []
        self.filters: dict[str, str] = {}
        self.clips: dict[str, str] = {}
        self.grads: dict[str, str] = {}
        self.gates: dict = {}          # 闸门审批记录：{"1": {approved, note, at}}
        self._autosave = None          # enable_autosave 后每 N 笔自动落盘
        self._n = 0
        self._setup_filters()

    # ---------- 渐变：天空/水面这类大面积必须用渐变，硬色带一定会露缝 ----------
    def gradient(self, name, stops, x1=0, y1=0, x2=0, y2=1, kind="linear"):
        """注册渐变。stops = [(offset0-1, '#hex', opacity), ...]。返回 url(#g-name)。

        大面积（天空、水面、墙面）用渐变打底，再叠笔触，才不会出现
        "半透明矩形"或"色带接缝"这类一眼假的痕迹。
        """
        body = "".join(
            f'<stop offset="{o*100:.1f}%" stop-color="{c}"'
            + (f' stop-opacity="{a}"' if a is not None and a != 1 else "") + "/>"
            for o, c, a in stops)
        if kind == "radial":
            self.grads[name] = (f'<radialGradient id="g-{name}" cx="{x1}" cy="{y1}" '
                                f'r="{x2}">{body}</radialGradient>')
        else:
            self.grads[name] = (f'<linearGradient id="g-{name}" x1="{x1}" y1="{y1}" '
                                f'x2="{x2}" y2="{y2}">{body}</linearGradient>')
        return f"url(#g-{name})"

    @staticmethod
    def organic(cx, cy, rx, ry, n=14, irregularity=0.18, phase=0.0):
        """生成有机轮廓点（椭圆 + 低频扰动），供 wash/blob 用。

        手画的水彩色块不会是四边形；给足点数并加低频起伏，闭合后才是"一摊水"。
        """
        pts = []
        for i in range(n):
            a = 2 * math.pi * i / n + phase
            k = 1 + irregularity * (0.55 * math.sin(a * 2.3 + phase * 1.7)
                                    + 0.45 * math.sin(a * 3.7 + phase * 2.9))
            pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
        return pts


    def define_clip(self, name, points, smooth=True):
        """把一条轮廓注册成 clipPath，供 stroke/dab/hatch 的 clip 参数引用。

        这是"笔触跟着形体走"的硬保障：不靠手算边界，靠 SVG 自己裁。
        """
        d = self._closed_blob(points) if smooth else (
            self._smooth_path(points, 0.25) + " Z")
        self.clips[name] = f'<clipPath id="clip-{name}"><path d="{d}"/></clipPath>'
        return f"url(#clip-{name})"

    # ---------- 滤镜库（SVG 原生，不含任何位图） ----------
    def _setup_filters(self):
        self.filters = {
            "rough": (
                '<filter id="f-rough" x="-8%" y="-8%" width="116%" height="116%">'
                '<feTurbulence type="fractalNoise" baseFrequency="0.045" numOctaves="2" seed="7" result="n"/>'
                '<feDisplacementMap in="SourceGraphic" in2="n" scale="2.2" '
                'xChannelSelector="R" yChannelSelector="G"/></filter>'
            ),
            "wet": (
                '<filter id="f-wet" x="-12%" y="-12%" width="124%" height="124%">'
                '<feTurbulence type="fractalNoise" baseFrequency="0.02" numOctaves="2" seed="3" result="n"/>'
                '<feDisplacementMap in="SourceGraphic" in2="n" scale="5" result="disp"/>'
                '<feGaussianBlur in="disp" stdDeviation="1.6"/></filter>'
            ),
            "paper": (
                '<filter id="f-paper" x="0" y="0" width="100%" height="100%">'
                '<feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="3" seed="11" result="n"/>'
                '<feColorMatrix in="n" type="saturate" values="0" result="g"/>'
                '<feComponentTransfer in="g"><feFuncA type="linear" slope="0.14"/></feComponentTransfer>'
                '</filter>'
            ),
            "impasto": (
                '<filter id="f-impasto" x="-10%" y="-10%" width="120%" height="120%">'
                '<feGaussianBlur in="SourceAlpha" stdDeviation="1.4" result="blur"/>'
                '<feSpecularLighting in="blur" surfaceScale="3" specularConstant="0.55" '
                'specularExponent="18" lighting-color="#fff2d8" result="spec">'
                '<fePointLight x="-120" y="-160" z="180"/></feSpecularLighting>'
                '<feComposite in="spec" in2="SourceAlpha" operator="in" result="specClip"/>'
                '<feComposite in="SourceGraphic" in2="specClip" operator="arithmetic" '
                'k1="0" k2="1" k3="0.65" k4="0"/></filter>'
            ),
            "soft": (
                '<filter id="f-soft" x="-15%" y="-15%" width="130%" height="130%">'
                '<feGaussianBlur stdDeviation="4"/></filter>'
            ),
        }

    # ---------- 图层与阶段 ----------
    def add_layer(self, label, opacity=1.0):
        idx = len(self.layers)
        lid = f"layer-{idx:02d}"
        self.layers.append(Layer(lid, label, opacity))
        return lid

    def set_stage(self, key, label, gate=None):
        self.stages.append(dict(key=key, label=label, gate=gate,
                                stroke_count=len(self.strokes),
                                at=round(time.time() - self.t0, 3)))
        if self._autosave:
            self._flush_autosave()

    # ---------- 实时落盘：作画中途也让画板看到进度 ----------
    def enable_autosave(self, workdir, every=40, status="painting"):
        """每画 N 笔自动把 svg/strokes/state 写回作品目录。

        这样长阶段（如 200 笔的塑造）画板也能边画边刷新，而不是等阶段结束才看到一笔。
        """
        self._autosave = dict(workdir=os.path.abspath(workdir), every=max(1, int(every)),
                              status=status)
        self._flush_autosave()
        return self._autosave

    def disable_autosave(self):
        self._autosave = None

    def _flush_autosave(self):
        a = self._autosave
        if not a:
            return
        wd = a["workdir"]
        os.makedirs(wd, exist_ok=True)
        self.save_svg(os.path.join(wd, "artwork.svg"))
        self.save_strokes(os.path.join(wd, "strokes.json"))
        last = self.stages[-1] if self.stages else {}
        self.save_state(os.path.join(wd, "state.json"), last.get("key", ""),
                        last.get("label", ""), last.get("gate") or "", a["status"])

    # ---------- 基础几何 ----------
    @staticmethod
    def _smooth_path(pts, tension=0.35):
        """Catmull-Rom 转三次贝塞尔，得到有手感的顺滑笔道。"""
        if len(pts) < 2:
            return ""
        d = [f"M{pts[0][0]:.2f},{pts[0][1]:.2f}"]
        p = [pts[0]] + list(pts) + [pts[-1]]
        for i in range(1, len(p) - 2):
            x0, y0 = p[i - 1]
            x1, y1 = p[i]
            x2, y2 = p[i + 1]
            x3, y3 = p[i + 2]
            c1 = (x1 + (x2 - x0) * tension / 3, y1 + (y2 - y0) * tension / 3)
            c2 = (x2 - (x3 - x1) * tension / 3, y2 - (y3 - y1) * tension / 3)
            d.append(f"C{c1[0]:.2f},{c1[1]:.2f} {c2[0]:.2f},{c2[1]:.2f} {x2:.2f},{y2:.2f}")
        return " ".join(d)

    @staticmethod
    def _closed_blob(pts):
        """闭合有机形状：环形 Catmull-Rom 平滑（首尾相连，接缝不露角）。

        关键在"环形"——把首尾当成邻居一起算控制点，否则闭合处会留下
        一条直边，看起来就像半透明矩形（水彩 wash 最容易翻这个车）。
        """
        if len(pts) < 3:
            return ""
        # 先按段长重采样，让点分布均匀（否则长边会拉直）
        dense = []
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            seg = max(3, int(math.dist((x0, y0), (x1, y1)) / 10))
            for k in range(seg):
                t = k / seg
                dense.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
        m = len(dense)
        if m < 4:
            return ""
        d = [f"M{dense[0][0]:.2f},{dense[0][1]:.2f}"]
        for i in range(m):
            p0 = dense[(i - 1) % m]
            p1 = dense[i]
            p2 = dense[(i + 1) % m]
            p3 = dense[(i + 2) % m]
            c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
            c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
            d.append(f"C{c1[0]:.2f},{c1[1]:.2f} {c2[0]:.2f},{c2[1]:.2f} "
                     f"{p2[0]:.2f},{p2[1]:.2f}")
        return " ".join(d) + " Z"

    def _push(self, layer, kind, d, attrs, brush="", note=""):
        self._n += 1
        s = Stroke(id=f"s{self._n:05d}", layer=layer, kind=kind, d=d,
                   attrs={k: str(v) for k, v in attrs.items() if v is not None},
                   ts=self._n, t=round(time.time() - self.t0, 3),
                   brush=brush, note=note)
        self.strokes.append(s)
        lay = next((l for l in self.layers if l.id == layer), None)
        if lay:
            lay.strokes.append(s.id)
        # 自动落盘：每 N 笔刷一次，让画板在长阶段中途也能看到进展
        if self._autosave and self._n % self._autosave["every"] == 0:
            self._flush_autosave()
        return s

    # ---------- 五种笔法 ----------
    def stroke(self, layer, points, color, width="mid", opacity=0.85,
               filter=None, brush="round", jitter=0.0, note="", clip=None):
        """线性笔触（铅笔排线 / 钢笔线 / 水粉笔道 / 油画长笔）。"""
        if jitter:
            points = [(x + self.rng.uniform(-jitter, jitter),
                       y + self.rng.uniform(-jitter, jitter)) for x, y in points]
        d = self._smooth_path(points)
        if not d:
            return None
        w = WIDTH_SCALE.get(width, width)
        return self._push(layer, "path", d, dict(
            fill="none", stroke=color, **{"stroke-width": w,
            "stroke-linecap": "round", "stroke-linejoin": "round",
            "opacity": round(opacity, 3), "filter": filter,
            "clip-path": clip}), brush, note)

    def hatch(self, layer, x, y, w, h, color, angle=35, spacing=7,
              width="hair", opacity=0.5, jitter=1.2, note="", clip=None):
        """一组排线：按角度铺满一个区域，用于素描明暗与钢笔画调子。"""
        a = math.radians(angle)
        dx, dy = math.cos(a), math.sin(a)
        nx, ny = -dy, dx
        cx, cy = x + w / 2, y + h / 2
        diag = math.hypot(w, h)
        n = int(diag / max(1, spacing))
        made = 0
        for i in range(-n, n + 1):
            ox, oy = nx * i * spacing, ny * i * spacing
            p1 = (cx + ox - dx * diag / 2, cy + oy - dy * diag / 2)
            p2 = (cx + ox + dx * diag / 2, cy + oy + dy * diag / 2)
            # 裁到区域边界（简易参数裁剪）
            seg = self._clip_segment(p1, p2, x, y, x + w, y + h)
            if seg and math.dist(*seg) > 3:
                self.stroke(layer, [seg[0], seg[1]], color, width, opacity,
                            brush="hatch", jitter=jitter, note=note, clip=clip)
                made += 1
        return made

    @staticmethod
    def _clip_segment(p1, p2, x0, y0, x1, y1):
        """Liang-Barsky 线段裁剪，保证笔触不出画框。"""
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        t0, t1 = 0.0, 1.0
        for p, q in ((-dx, p1[0] - x0), (dx, x1 - p1[0]),
                     (-dy, p1[1] - y0), (dy, y1 - p1[1])):
            if p == 0:
                if q < 0:
                    return None
                continue
            r = q / p
            if p < 0:
                if r > t1:
                    return None
                t0 = max(t0, r)
            else:
                if r < t0:
                    return None
                t1 = min(t1, r)
        return ((p1[0] + t0 * dx, p1[1] + t0 * dy),
                (p1[0] + t1 * dx, p1[1] + t1 * dy))

    def taper(self, layer, points, color, width=8, opacity=0.9, taper_in=0.28,
              taper_out=0.42, filter=None, jitter=0.0, note="", clip=None,
              brush="taper"):
        """有粗细变化的实心笔道（毛笔/水粉笔/油画笔的真笔触）。

        与 stroke() 的区别：stroke 是等宽描边（像圆珠笔），taper 是沿路径
        计算左右轮廓后闭合填充——起笔细、行笔粗、收笔尖，这才是"笔"。
        """
        if len(points) < 2:
            return None
        if jitter:
            points = [(x + self.rng.uniform(-jitter, jitter),
                       y + self.rng.uniform(-jitter, jitter)) for x, y in points]
        # 重采样，保证轮廓点足够密
        dense = []
        for i in range(len(points) - 1):
            x0, y0 = points[i]
            x1, y1 = points[i + 1]
            seg = max(2, int(math.dist((x0, y0), (x1, y1)) / 6))
            for k in range(seg):
                t = k / seg
                dense.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
        dense.append(points[-1])
        n = len(dense)
        if n < 3:
            return None
        left, right = [], []
        for i, (x, y) in enumerate(dense):
            t = i / (n - 1)
            # 笔压曲线：起笔渐入、行笔饱满、收笔出锋
            if t < taper_in:
                k = t / max(1e-6, taper_in)
            elif t > 1 - taper_out:
                k = (1 - t) / max(1e-6, taper_out)
            else:
                k = 1.0
            k = max(0.06, k ** 0.62)
            # 局部切线
            if i == 0:
                dx, dy = dense[1][0] - x, dense[1][1] - y
            elif i == n - 1:
                dx, dy = x - dense[-2][0], y - dense[-2][1]
            else:
                dx, dy = dense[i + 1][0] - dense[i - 1][0], dense[i + 1][1] - dense[i - 1][1]
            L = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / L, dx / L
            hw = width * k / 2
            left.append((x + nx * hw, y + ny * hw))
            right.append((x - nx * hw, y - ny * hw))
        d = self._smooth_path(left, 0.4) + " " + \
            self._smooth_path(list(reversed(right)), 0.4).replace("M", "L", 1) + " Z"
        return self._push(layer, "taper", d, dict(
            fill=color, stroke="none", opacity=round(opacity, 3),
            filter=filter, **{"clip-path": clip}), brush, note)

    def block(self, layer, points, color, opacity=1.0, filter=None, note="",
              smooth=False):
        """平涂色块（剪影 / 大关系 / 丝网套色）。必须闭合 Z。

        smooth=False：折线直边（几何块、矩形色带）。
        smooth=True：先重采样再平滑（山脊、岸线这类有机剪影）。
        """
        if smooth:
            d = self._closed_blob(points)
        else:
            d = self._smooth_path(points, 0.25) + " Z"
        return self._push(layer, "block", d, dict(
            fill=color, stroke="none", opacity=round(opacity, 3),
            filter=filter), "flat", note)

    def wash(self, layer, points, color, opacity=0.35, filter="url(#f-wet)", note="",
             clip=None, soft=True):
        """水彩/水墨的湿边色块。

        soft=True 时用径向渐变填充（中心浓、边缘渐无），再叠湿边滤镜——
        这是水彩"一摊水"的样子；纯平涂闭合块会像贴上去的云朵斑。
        """
        d = self._closed_blob(points)
        fill = color
        if soft:
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            cx = (min(xs) + max(xs)) / 2
            cy = (min(ys) + max(ys)) / 2
            rx = max(1.0, (max(xs) - min(xs)) / 2)
            ry = max(1.0, (max(ys) - min(ys)) / 2)
            gname = f"wash{len(self.grads)}"
            body = (f'<stop offset="0%" stop-color="{color}" stop-opacity="1"/>'
                    f'<stop offset="62%" stop-color="{color}" stop-opacity="0.82"/>'
                    f'<stop offset="100%" stop-color="{color}" stop-opacity="0"/>')
            self.grads[gname] = (
                f'<radialGradient id="g-{gname}" cx="0.5" cy="0.5" r="0.5" '
                f'gradientUnits="objectBoundingBox">{body}</radialGradient>')
            fill = f"url(#g-{gname})"
        return self._push(layer, "wash", d, dict(
            fill=fill, stroke="none", opacity=round(opacity, 3),
            filter=filter, **{"clip-path": clip}), "wash", note)

    def dab(self, layer, x, y, rx, ry, color, opacity=0.9, rotation=0,
            filter=None, note="", clip=None):
        """点彩/厚涂/花瓣的单笔颜料团：椭圆闭合路径。"""
        pts = []
        for k in range(9):
            a = 2 * math.pi * k / 8
            px, py = rx * math.cos(a), ry * math.sin(a)
            cr, sr = math.cos(rotation), math.sin(rotation)
            pts.append((x + px * cr - py * sr, y + px * sr + py * cr))
        d = self._smooth_path(pts, 0.3) + " Z"
        return self._push(layer, "dab", d, dict(
            fill=color, stroke="none", opacity=round(opacity, 3),
            filter=filter, **{"clip-path": clip}), "dab", note)

    # ---------- 输出 ----------
    def svg_defs(self):
        return "<defs>" + "".join(self.filters.values()) + \
               "".join(self.grads.values()) + \
               "".join(self.clips.values()) + "</defs>"

    def build_svg(self, upto=None):
        """upto=None 出全图；upto=N 出前 N 笔（画板回放用同一函数）。"""
        n = len(self.strokes) if upto is None else max(0, min(int(upto), len(self.strokes)))
        selected = self.strokes[:n]
        by_layer = {l.id: [] for l in self.layers}
        for s in selected:
            by_layer.setdefault(s.layer, []).append(s)
        out = ['<?xml version="1.0" encoding="UTF-8"?>',
               f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
               f'width="{self.width}" height="{self.height}" '
               f'data-title="{self.title}" data-media="{self.media}">',
               self.svg_defs(),
               f'<rect id="paper-base" x="0" y="0" width="{self.width}" height="{self.height}" '
               f'fill="{self.background}"/>']
        for l in self.layers:
            if not l.visible:
                continue
            out.append(f'<g id="{l.id}" data-label="{l.label}" '
                       f'opacity="{l.opacity}" data-layer="1">')
            for s in by_layer.get(l.id, []):
                a = " ".join(f'{k}="{v}"' for k, v in s.attrs.items())
                out.append(f'<path id="{s.id}" data-stroke="{s.ts}" data-t="{s.t}" '
                           f'data-brush="{s.brush}" data-kind="{s.kind}" d="{s.d}" {a}/>')
            out.append("</g>")
        out.append(f'<rect id="paper-grain" x="0" y="0" width="{self.width}" '
                   f'height="{self.height}" fill="#8c7f6a" filter="url(#f-paper)" '
                   f'opacity="0.5" pointer-events="none"/>')
        out.append("</svg>")
        return "\n".join(out)

    def save_svg(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.build_svg())
        return path

    def snapshot(self):
        return dict(title=self.title, media=self.media, width=self.width,
                    height=self.height, seed=self.seed, background=self.background,
                    stroke_count=len(self.strokes), layer_count=len(self.layers),
                    stages=list(self.stages), layers=[dict(id=l.id, label=l.label,
                    opacity=l.opacity, strokes=len(l.strokes)) for l in self.layers],
                    updated=round(time.time() - self.t0, 3))

    def save_strokes(self, path):
        """画板回放所需的完整状态（含 defs 与全部笔触）。"""
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        data = self.snapshot()
        data["svg_defs"] = self.svg_defs()
        # 关键：渐变与剪裁定义必须随笔触一起落盘。
        # 否则 from_strokes 重建时 fill="url(#g-*)" / clip-path="url(#clip-*)" 指向不存在的 def，
        # 画板回放出来的画面就会和交付的 artwork.svg 不一样（渐变丢失、笔触溢出）。
        data["grads"] = dict(self.grads)
        data["clips"] = dict(self.clips)
        data["strokes"] = [asdict(s) for s in self.strokes]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        return path

    def save_state(self, path, stage="", label="", gate="", status="painting"):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        st = self.snapshot()
        st.update(stage=stage, stage_label=label, gate=gate, status=status,
                  wall_time=time.strftime("%Y-%m-%d %H:%M:%S"))
        # 闸门审批记录要跨多次 save_state 保留（避免重画阶段时把已确认的闸门冲掉）
        gates = dict(self.gates or {})
        if os.path.exists(path):
            try:
                old = json.load(open(path, encoding="utf-8"))
                merged = dict(old.get("gates") or {})
                merged.update(gates)
                gates = merged
            except Exception:
                pass
        if gates:
            st["gates"] = gates
            self.gates = gates
        with open(path, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)
        return path

    @classmethod
    def from_strokes(cls, path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        c = cls(data.get("width", 900), data.get("height", 600),
                data.get("title", "未命名"), data.get("seed", 1),
                data.get("background", "#F4EFE3"), data.get("media", "gouache"))
        c.layers = []
        for l in data.get("layers", []):
            c.layers.append(Layer(l["id"], l.get("label", l["id"]),
                                  l.get("opacity", 1.0), True, []))
        for s in data.get("strokes", []):
            st = Stroke(**s)
            c.strokes.append(st)
            lay = next((l for l in c.layers if l.id == st.layer), None)
            if lay:
                lay.strokes.append(st.id)
        c._n = len(c.strokes)
        c.stages = data.get("stages", [])
        # 恢复渐变与剪裁定义（旧版 strokes.json 没有这两个键时退回空 dict，不报错）
        c.grads = dict(data.get("grads") or {})
        c.clips = dict(data.get("clips") or {})
        return c


def _selftest(out):
    c = Canvas(600, 400, "引擎自检", seed=1)
    l1 = c.add_layer("01 大关系")
    l2 = c.add_layer("02 铺色")
    l3 = c.add_layer("03 笔触")
    l4 = c.add_layer("04 细节")
    c.block(l1, [(0, 0), (600, 0), (600, 240), (0, 240)], "#C9D6DE", 0.9)
    c.set_stage("s1", "大关系")
    c.wash(l2, c.organic(200, 120, 150, 80, 14, 0.2), "#E8D8B8", 0.4)
    c.set_stage("s2", "铺色")
    for i in range(60):
        y = 250 + i * 2.4
        c.taper(l3, [(20, y), (300, y - 6), (580, y + 3)], "#3E5A6E",
                width=3.5, opacity=0.5 + (i % 5) * 0.06, jitter=1.5)
    c.set_stage("s3", "笔触")
    for i in range(12):
        c.dab(l4, 80 + i * 40, 340, 7, 3, "#FFF8E0", 0.5,
              filter="url(#f-soft)")
    c.set_stage("s4", "细节")
    c.save_svg(out)
    c.save_strokes(out.replace(".svg", ".strokes.json"))
    print(json.dumps(dict(svg=out, strokes=len(c.strokes),
                          layers=len(c.layers), size=os.path.getsize(out)),
                     ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--out", default="engine-selftest.svg")
    a = ap.parse_args()
    if a.selftest:
        _selftest(a.out)
