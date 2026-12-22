#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""brush_backends.py — 真实软件画笔后端（painting-studio 的「真笔」）。

统一接口：一份 job（画布 + 若干笔触）→ 交给真实笔刷引擎执行 → PNG。

已实测打通的两个后端：
- mypaint : 直接调 MyPaint 的笔刷引擎 libmypaint-1-6-1.dll（ctypes），
            加载 .myb 真实笔刷预设，stroke_to 带压力 → 压力/速度动态全在引擎里，
            进程内执行，极快（120 个采样点约 0.03s）。= “调工具底层代码”。
- gimp    : 无人值守启动 GIMP 3.2.6（python-fu-eval），用 Gimp.paintbrush_default
            调 GIMP 的真实笔刷（2. Hardness 050/100 等）落笔并导出 PNG。
            每次启动约十几秒，适合整层/大批量一次跑完。

Krita：kritarunner 能跑 python 脚本，但 Krita 5 的 Python API 没有“落笔”接口；
真实笔触走 GUI 自动化（pywin32 模拟鼠标/数位板），作为人工复核路线，不在自动主链上。

job 结构：
{
  "backend": "mypaint" | "gimp",
  "width": 900, "height": 600, "background": "#FFFFFF",
  "out": "path/to/out.png",
  "strokes": [
    {"pts": [[x, y], ...],              # 点列（像素坐标）
     "brush": "charcoal" | "2. Hardness 050",
     "size": 28,                         # 笔径（像素，mypaint 用半径→内部换算）
     "color": "#223344",
     "opacity": 1.0,                     # 0-1
     "pressure": [0.2, 1.0]}             # 起止压力（仅 mypaint 生效）
  ]
}

CLI:
  python brush_backends.py --list
  python brush_backends.py --paint job.json
  python brush_backends.py --selftest --out-dir <dir>
"""
from __future__ import annotations

import argparse
import colorsys
import ctypes
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np
from PIL import Image

MYPAINT_DLL = r"H:\Apps\MyPaint\mingw64\bin\libmypaint-1-6-1.dll"
MYPAINT_PYTHON = Path(MYPAINT_DLL).with_name("python.exe")
MYPAINT_BRUSH_DIR = r"H:\Apps\MyPaint\mingw64\share\mypaint-data\2.0\brushes"
GIMP_CONSOLE = r"H:\Apps\GIMP3\bin\gimp-console-3.2.exe"


# ======================================================================
# MyPaint —— libmypaint 真引擎（ctypes）
# ======================================================================
class _MyPaintSurface(ctypes.Structure):
    pass


_DRAW = ctypes.CFUNCTYPE(None, ctypes.POINTER(_MyPaintSurface),
                         ctypes.c_float, ctypes.c_float, ctypes.c_float,   # x,y,radius
                         ctypes.c_float, ctypes.c_float, ctypes.c_float,   # r,g,b
                         ctypes.c_float, ctypes.c_float, ctypes.c_float,   # opacity, hardness, alpha_eraser
                         ctypes.c_float, ctypes.c_float, ctypes.c_float,   # aspect, angle, lock_alpha
                         ctypes.c_float)                                   # colorize
_GETC = ctypes.CFUNCTYPE(None, ctypes.POINTER(_MyPaintSurface),
                         ctypes.c_float, ctypes.c_float, ctypes.c_float,
                         ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float),
                         ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float))
_BEGIN = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(_MyPaintSurface))
_END = ctypes.CFUNCTYPE(None, ctypes.POINTER(_MyPaintSurface))
_MyPaintSurface._fields_ = [("draw_dab", _DRAW), ("get_color", _GETC),
                            ("begin_atomic", _BEGIN), ("end_atomic", _END)]


class MyPaintPainter:
    """用 libmypaint 真引擎在浮点 RGBA 缓冲上作画（一个 dab 一个 dab 由引擎驱动）。"""

    def __init__(self, width, height, background="#FFFFFF"):
        if not os.path.exists(MYPAINT_DLL):
            raise RuntimeError(f"找不到 libmypaint: {MYPAINT_DLL}")
        self.w, self.h = int(width), int(height)
        self.lib = ctypes.CDLL(MYPAINT_DLL)
        self._bind()
        # 背景
        r, g, b = hex_to_rgb(background)
        self.buf = np.empty((self.h, self.w, 4), dtype=np.float32)
        self.buf[..., 0], self.buf[..., 1], self.buf[..., 2] = r, g, b
        self.buf[..., 3] = 1.0
        self._dabs = 0
        self._draw_cb = _DRAW(self._draw_dab)
        self._getc_cb = _GETC(self._get_color)
        self._begin_cb = _BEGIN(lambda s: 1)
        self._end_cb = _END(lambda s: None)
        self.surface = _MyPaintSurface(self._draw_cb, self._getc_cb,
                                       self._begin_cb, self._end_cb)

    def _get_color(self, surf, x, y, radius, cr, cg, cb, ca):
        """引擎取色回调（涂抹/混色类笔刷会调）。不实现会让它们读到垃圾值、画出大黑块。"""
        ix, iy = int(round(x)), int(round(y))
        if 0 <= ix < self.w and 0 <= iy < self.h:
            reg = self.buf[iy, ix]
            cr[0], cg[0], cb[0], ca[0] = float(reg[0]), float(reg[1]), float(reg[2]), float(reg[3])
        else:
            cr[0] = cg[0] = cb[0] = 0.0
            ca[0] = 0.0

    def _bind(self):
        L = self.lib
        L.mypaint_brush_new.restype = ctypes.c_void_p
        L.mypaint_brush_from_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        L.mypaint_brush_from_string.restype = ctypes.c_int
        L.mypaint_brush_new_stroke.argtypes = [ctypes.c_void_p]
        L.mypaint_brush_stroke_to.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(_MyPaintSurface),
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.c_float, ctypes.c_double]
        L.mypaint_brush_stroke_to.restype = ctypes.c_int

    # 引擎每算出一个 dab 就回调这里（dab 位置/半径/颜色/不透明度/硬度都由引擎给出）
    def _draw_dab(self, surf, x, y, radius, cr, cg, cb, opacity, hardness,
                  alpha_eraser, aspect, angle, lock_alpha, colorize):
        if radius <= 0 or opacity <= 0:
            return
        self._dabs += 1
        W, H = self.w, self.h
        x0, x1 = max(0, int(x - radius - 1)), min(W, int(x + radius + 2))
        y0, y1 = max(0, int(y - radius - 1)), min(H, int(y + radius + 2))
        if x0 >= x1 or y0 >= y1:
            return
        yy, xx = np.mgrid[y0:y1, x0:x1]
        d = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
        inner = radius * max(0.0, min(1.0, hardness))
        a = np.clip((radius - d) / max(1e-3, radius - inner), 0.0, 1.0) * min(1.0, opacity)
        a = np.clip(a, 0, 1).astype(np.float32)
        reg = self.buf[y0:y1, x0:x1]
        da = reg[..., 3]
        na = a + da * (1 - a)
        for i, c in enumerate((cr, cg, cb)):
            reg[..., i] = (c * a + reg[..., i] * da * (1 - a)) / np.maximum(na, 1e-6)
        reg[..., 3] = na

    def stroke(self, pts, brush="charcoal", size=28, color="#1a1a1a",
               opacity=1.0, pressure=(0.5, 0.9)):
        """画一笔：加载真实 .myb 预设（改颜色/半径/不透明度基数），带压力喂给引擎。"""
        myb = find_myb(brush)
        if not myb:
            raise RuntimeError(f"MyPaint 笔刷不存在: {brush}")
        with open(myb, encoding="utf-8", errors="replace") as f:
            j = json.load(f)
        st = j.setdefault("settings", {})
        h, s, v = colorsys.rgb_to_hsv(*hex_to_rgb(color))
        for k, val in (("color_h", h), ("color_s", s), ("color_v", v)):
            if k in st:
                st[k]["base_value"] = float(val)
        if "radius_logarithmic" in st:
            st["radius_logarithmic"]["base_value"] = float(math.log(max(1.0, size / 2.0)))
        if "opaque" in st:
            base = st["opaque"].get("base_value", 0.85)
            st["opaque"]["base_value"] = float(max(0.02, min(1.0, base * opacity)))
        b = self.lib.mypaint_brush_new()
        rc = self.lib.mypaint_brush_from_string(b, json.dumps(j).encode("utf-8"))
        if rc != 1:
            raise RuntimeError(f"mypaint_brush_from_string 失败 rc={rc}")
        self.lib.mypaint_brush_new_stroke(b)
        n = len(pts)
        p0, p1 = pressure
        # 预热：libmypaint 的平滑追踪笔刷第一笔会从「上一个位置」拖过来（画出钩子）。
        # 先在起点轻点 3 次把笔的位置钉在起点，再开始正式行笔。
        if n:
            sx, sy = float(pts[0][0]), float(pts[0][1])
            for _ in range(3):
                self.lib.mypaint_brush_stroke_to(
                    b, ctypes.byref(self.surface), sx, sy, 0.01, 0.0, 0.0, 0.02)
        for i, p in enumerate(pts):
            t = i / max(1, n - 1)
            if len(p) >= 3:
                x, y, pr = p[0], p[1], p[2]
            else:
                x, y = p[0], p[1]
                pr = p0 + (p1 - p0) * t
            self.lib.mypaint_brush_stroke_to(
                b, ctypes.byref(self.surface), float(x), float(y),
                float(pr), 0.0, 0.0, 0.012)
        return self

    def save_png(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        img = Image.fromarray(
            (np.clip(self.buf[..., :3], 0, 1) * 255).astype(np.uint8), "RGB")
        img.save(path)
        return path


# ======================================================================
# GIMP —— python-fu 调真实笔刷
# ======================================================================
_GIMP_RUNNER = r'''
import json, sys, time
from gi.repository import Gimp, Gegl, Gio

job = json.load(open(JOB, encoding="utf-8"))
t0 = time.time()
img = Gimp.Image.new(job["width"], job["height"], Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "paint", job["width"], job["height"],
                       Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)
bg = job.get("background")
if bg and bg.upper() != "#FFFFFF":
    Gimp.context_set_foreground(Gegl.Color.new(bg))
    layer.fill(Gimp.FillType.FOREGROUND)
done = 0
errors = []
for s in job.get("strokes", []):
    brush = Gimp.Brush.get_by_name(s.get("brush", "2. Hardness 050"))
    if brush is None:
        errors.append("找不到 GIMP 笔刷: " + str(s.get("brush")))
        break
    Gimp.context_set_brush(brush)
    Gimp.context_set_brush_size(float(s.get("size", 20)))
    Gimp.context_set_foreground(Gegl.Color.new(s.get("color", "#1a1a1a")))
    Gimp.context_set_opacity(float(s.get("opacity", 1.0)) * 100.0)
    Gimp.context_enable_dynamics(bool(s.get("dynamics", False)))
    flat = []
    for p in s["pts"]:
        flat += [float(p[0]), float(p[1])]
    if len(flat) < 4 or not Gimp.paintbrush_default(layer, flat):
        errors.append("GIMP paintbrush_default 未接受第 %d 笔" % (done + 1))
        break
    done += 1
out = job["out"]
try:
    ok = not errors and bool(Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img,
                                            Gio.File.new_for_path(out)))
    receipt = {"ok": ok, "strokes_done": done, "errors": errors,
               "paint_sec": round(time.time() - t0, 3)}
except Exception as exc:
    receipt = {"ok": False, "strokes_done": done, "errors": errors + [str(exc)],
               "paint_sec": round(time.time() - t0, 3)}
with open(job["receipt"], "w", encoding="utf-8") as f:
    json.dump(receipt, f, ensure_ascii=False)
print("GIMP_RESULT", json.dumps(receipt, ensure_ascii=False))
Gimp.quit()
'''


class GimpPainter:
    """GIMP 3 真实笔刷：整批笔触写进一个 python-fu 脚本，一次启动画完导出 PNG。"""

    def __init__(self, width, height, background="#FFFFFF"):
        self.w, self.h, self.bg = int(width), int(height), background
        self.strokes = []

    def stroke(self, pts, brush="2. Hardness 050", size=20, color="#1a1a1a",
               opacity=1.0, pressure=None):
        self.strokes.append(dict(pts=[list(map(float, p[:2])) for p in pts],
                                 brush=brush, size=float(size), color=color,
                                 opacity=float(opacity)))
        return self

    def save_png(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        job = dict(width=self.w, height=self.h, background=self.bg,
                   out=os.path.abspath(path), strokes=self.strokes)
        jf = path + ".job.json"
        with open(jf, "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False)
        receipt_path = path + ".receipt.json"
        job["receipt"] = receipt_path
        with open(jf, "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False)
        rf = path + ".run.py"
        src = _GIMP_RUNNER.replace("JOB", repr(jf))
        with open(rf, "w", encoding="utf-8") as f:
            f.write(src)
        if not os.path.exists(GIMP_CONSOLE):
            raise RuntimeError(f"找不到 GIMP: {GIMP_CONSOLE}")
        # 实测：GIMP 3 在 Windows 上 Gimp.quit() 可能挂住不退出，但 PNG 已经写好。
        # 所以不等待进程退出，改为轮询输出文件（存在且大小稳定）后结束进程。
        for stale in (path, receipt_path):
            if os.path.exists(stale):
                os.remove(stale)
        t0 = time.time()
        p = subprocess.Popen(
            [GIMP_CONSOLE, "-i", "-f", "--batch-interpreter=python-fu-eval",
             "-b", f"exec(open({rf!r}, encoding='utf-8').read())"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ok = False
        last_size = -1
        receipt = None
        while time.time() - t0 < 240:
            if os.path.exists(receipt_path):
                try:
                    with open(receipt_path, encoding="utf-8") as f:
                        receipt = json.load(f)
                    if receipt.get("ok") and receipt.get("strokes_done") == len(self.strokes):
                        ok = os.path.exists(path) and os.path.getsize(path) > 0
                    break
                except (OSError, json.JSONDecodeError):
                    pass
            if p.poll() is not None:
                break
            time.sleep(0.25)
        # 读一下 stdout（非阻塞）拿结果行，然后结束进程
        try:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()
        except Exception:
            pass
        if ok:
            try:
                with Image.open(path) as image:
                    image.load()
                    if image.format != "PNG" or image.size != (self.w, self.h):
                        ok = False
            except Exception:
                ok = False
        self.last_result = dict(ok=ok, png=path, exists=os.path.exists(path),
                                wall_sec=round(time.time() - t0, 2),
                                strokes_done=(receipt or {}).get("strokes_done", 0),
                                receipt=receipt or {"ok": False, "errors": ["没有收到 GIMP 完成回执"]})
        return self.last_result


# 使用独立实例实现，避免旧批处理路径把“输出文件存在”误当成真实落笔成功。
try:
    from gimp_backend import GimpPainter as _IsolatedGimpPainter
    GimpPainter = _IsolatedGimpPainter
except ImportError:
    pass


# ======================================================================
# 公共
# ======================================================================
def hex_to_rgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def find_myb(name):
    """按名字（可带子目录，如 classic/charcoal）在 MyPaint 笔刷库里找 .myb。"""
    if not os.path.isdir(MYPAINT_BRUSH_DIR):
        return None
    cand = os.path.join(MYPAINT_BRUSH_DIR, name if name.endswith(".myb") else name + ".myb")
    if os.path.exists(cand):
        return cand
    for root, _, files in os.walk(MYPAINT_BRUSH_DIR):
        for f in files:
            if f.lower() == (name.lower() + ".myb"):
                return os.path.join(root, f)
    return None


def list_brushes():
    out = {"mypaint": [], "gimp": ["2. Hardness 050", "2. Hardness 100", "2. Hardness 075"]}
    if os.path.isdir(MYPAINT_BRUSH_DIR):
        for root, _, files in os.walk(MYPAINT_BRUSH_DIR):
            for f in files:
                if f.lower().endswith(".myb"):
                    out["mypaint"].append(os.path.splitext(f)[0])
    return out


def run_mypaint(job, on_frame=None):
    """通过发行版的原生图块表面作画并导出，保留笔刷的真实混色和压感。"""
    if not MYPAINT_PYTHON.is_file():
        raise RuntimeError(f"找不到 MyPaint 的 Python: {MYPAINT_PYTHON}")
    out = Path(job["out"]).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    size = int(job.get("width", 900)), int(job.get("height", 600))
    background = job.get("background", "#FFFFFF")
    strokes = []
    started = time.perf_counter()
    for index, stroke in enumerate(job.get("strokes", []), 1):
        name = stroke.get("brush", "charcoal")
        preset = find_myb(name)
        if not preset:
            raise ValueError(f"第 {index} 笔：MyPaint 笔刷不存在 {name!r}")
        coords = stroke["pts"]
        if not coords:
            raise ValueError(f"第 {index} 笔没有采样点")
        p0, p1 = stroke.get("pressure", [0.5, 0.9])
        points = []
        for i, pt in enumerate(coords):
            pressure = pt[2] if len(pt) >= 3 else p0 + (p1 - p0) * i / max(1, len(coords) - 1)
            elapsed = pt[3] if len(pt) >= 4 else 0.012
            x, y, pressure, elapsed = map(float, (pt[0], pt[1], pressure, elapsed))
            if not (math.isfinite(x) and math.isfinite(y) and 0 <= pressure <= 1 and 0 < elapsed <= 1):
                raise ValueError(f"第 {index} 笔含无效坐标、压力或采样间隔")
            points.append((x, y, pressure, elapsed))
        diameter = float(stroke.get("size", 28))
        opacity = float(stroke.get("opacity", 1))
        if not (math.isfinite(diameter) and diameter > 0 and 0 <= opacity <= 1):
            raise ValueError(f"第 {index} 笔含无效笔径或不透明度")
        strokes.append(dict(points=points, preset=preset, size=diameter, opacity=opacity,
                            color=[round(c * 255) for c in hex_to_rgb(stroke.get("color", "#1a1a1a"))]))

    with tempfile.TemporaryDirectory(prefix="mypaint-", dir=out.parent) as tmp:
        payload = Path(tmp) / "job.json"
        png = Path(tmp) / "paint.png"
        payload.write_text(json.dumps(dict(width=size[0], height=size[1],
            background=[round(c * 255) for c in hex_to_rgb(background)] if background else None,
            out=str(png), strokes=strokes, frames=job.get("frames", []),
            reset_each_stroke=job.get("reset_each_stroke", False))), encoding="utf-8")
        worker = Path(__file__).with_name("mypaint_native.py")
        with subprocess.Popen([str(MYPAINT_PYTHON), str(worker), str(payload)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace") as process:
            pending = iter(job.get("frames", []))
            next_frame = next(pending, None) if on_frame else None
            deadline = time.monotonic() + 240
            try:
                while True:
                    while next_frame and Path(next_frame["out"]).is_file():
                        on_frame(next_frame)
                        next_frame = next(pending, None)
                    try:
                        stdout, stderr = process.communicate(timeout=min(max(deadline - time.monotonic(), 0.01), 0.15))
                        break
                    except subprocess.TimeoutExpired:
                        if time.monotonic() >= deadline:
                            raise RuntimeError("MyPaint 批处理超时（240 秒）")
                if process.returncode or not png.is_file():
                    raise RuntimeError(f"MyPaint 未导出画布：{(stderr or stdout)[-1800:]}")
                while next_frame:
                    on_frame(next_frame)
                    next_frame = next(pending, None)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
        receipt = json.loads(stdout.splitlines()[-1])
        with Image.open(png) as image:
            if image.format != "PNG" or image.size != size:
                raise RuntimeError("MyPaint 导出尺寸或格式错误")
            image.load()
        if receipt["strokes_done"] != len(strokes):
            raise RuntimeError("MyPaint 回执笔数与任务不符")
        os.replace(png, out)
    return dict(ok=True, backend="mypaint", out=str(out), strokes=len(strokes),
                wall_sec=round(time.perf_counter() - started, 3), **receipt)


def run_job(job):
    """统一执行入口：按 job['backend'] 选引擎。"""
    backend = job.get("backend", "mypaint")
    if backend == "mypaint":
        return run_mypaint(job)
    if backend == "gimp":
        g = GimpPainter(job.get("width", 900), job.get("height", 600),
                        job.get("background", "#FFFFFF"))
        t0 = time.time()
        for s in job.get("strokes", []):
            g.stroke(s["pts"], brush=s.get("brush", "2. Hardness 050"),
                     size=s.get("size", 20), color=s.get("color", "#1a1a1a"),
                     opacity=s.get("opacity", 1.0), pressure=s.get("pressure"))
        r = g.save_png(job["out"])
        r["wall_sec"] = round(time.time() - t0, 2)
        r["backend"] = "gimp"
        return r
    raise RuntimeError(f"未知 backend: {backend}")


def _selftest(outdir):
    os.makedirs(outdir, exist_ok=True)
    res = {}
    pts = [[60 + i * 22, 150 + (26 if i % 2 else -26)] for i in range(28)]
    job = dict(backend="mypaint", width=700, height=300, out=os.path.join(outdir, "mypaint-test.png"),
               strokes=[dict(pts=pts, brush="charcoal", size=34, color="#8a2f2a",
                             opacity=1.0, pressure=[0.1, 1.0])])
    res["mypaint"] = run_job(job)
    job2 = dict(backend="gimp", width=700, height=300, out=os.path.join(outdir, "gimp-test.png"),
                strokes=[dict(pts=pts, brush="2. Hardness 050", size=32, color="#1f4e79",
                              opacity=1.0)])
    res["gimp"] = run_job(job2)
    print(json.dumps(res, ensure_ascii=False))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--paint", default=None)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--out-dir", default=os.path.join(tempfile.gettempdir(), "painting-brushes"))
    a = ap.parse_args()
    if a.list:
        print(json.dumps(list_brushes(), ensure_ascii=False, indent=1))
    elif a.paint:
        print(json.dumps(run_job(json.load(open(a.paint, encoding="utf-8"))), ensure_ascii=False))
    elif a.selftest:
        _selftest(a.out_dir)
