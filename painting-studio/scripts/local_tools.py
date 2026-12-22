#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""local_tools.py — 本地绘图软件/工具的真实调用入口。

分工：
- 检测（版本/路径）：Krita、MyPaint、GIMP、ImageMagick、Blender、Chrome、ffmpeg
- 真实批处理（稳定可脚本化）：ImageMagick 拼参考板 / 对比图 / 差异图
- 分层原稿校验：纯 Python 解 .ora（zip 内 stack.xml），Krita/GIMP 都能导出
- 笔刷参数库：读 MyPaint .myb（JSON）统计与单支参数

注意：GIMP 3 的 --batch-interpreter 在 Windows 上实测会挂起，不放进自动流程；
只做版本检测，批处理交给 ImageMagick。

用法:
    python local_tools.py doctor [--json]
    python local_tools.py sheet --out board.jpg img1 img2 ...   # 参考拼版
    python local_tools.py diff a.png b.png --out diff.png        # 差异图 + RMSE
    python local_tools.py ora path/to/file.ora                   # 分层原稿层列表
    python local_tools.py brushes                                # MyPaint 笔刷统计
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import zipfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

MAGICK = r"H:\Apps\ImageMagick\magick.exe"
GIMP = r"H:\Apps\GIMP3\bin\gimp-console-3.2.exe"
KRITA = r"H:\Apps\Krita\bin\krita.exe"
MYPAINT = r"H:\Apps\MyPaint\mypaint.exe"
BLENDER = r"H:\Apps\Blender5.2\blender.exe"
FFMPEG = r"C:\ffmpeg\bin\ffmpeg.exe"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

MYPAINT_BRUSH_DIRS = [
    r"H:\Apps\MyPaint\mingw64\share\mypaint-data\2.0\brushes",
    r"H:\Apps\MyPaint\usr\share\mypaint\brushes",
    r"H:\Apps\MyPaint\share\mypaint\brushes",
    r"H:\Apps\MyPaint\brushes",
]


def _run_version(exe, args=("--version",), timeout=15):
    if not os.path.exists(exe):
        return dict(installed=False, path=exe, version=None)
    try:
        p = subprocess.run([exe, *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        out = (p.stdout or p.stderr or "").strip().splitlines()
        ver = out[0].strip() if out else ""
        return dict(installed=True, path=exe, version=ver[:120])
    except Exception as e:
        return dict(installed=True, path=exe, version=None, note=f"版本检测失败: {e}")


def _mypaint():
    d = next((x for x in MYPAINT_BRUSH_DIRS if os.path.isdir(x)), None)
    n = 0
    if d:
        for root, _, files in os.walk(d):
            n += sum(1 for f in files if f.lower().endswith(".myb"))
    return dict(installed=os.path.exists(MYPAINT), path=MYPAINT,
                version=None, brushes=n, brush_dir=d,
                note="GUI 程序无 --version 输出，用笔刷库数量佐证")


def doctor():
    tools = {
        "imagemagick": _run_version(MAGICK, ("-version",)),
        "gimp": _run_version(GIMP),
        "krita": _run_version(KRITA),
        "mypaint": _mypaint(),
        "blender": _run_version(BLENDER),
        "chrome": _run_version(CHROME),
        "ffmpeg": _run_version(FFMPEG, ("-version",)),
    }
    py_mods = {}
    for m in ("PIL", "numpy", "scipy", "cv2", "playwright"):
        try:
            __import__(m)
            py_mods[m] = True
        except Exception:
            py_mods[m] = False
    return dict(tools=tools, python=py_mods,
                ok=all(t["installed"] for k, t in tools.items()
                       if k in ("imagemagick", "gimp", "krita", "chrome", "ffmpeg")))


def sheet(images, out, cols=4, tile=420, label=False):
    """用 ImageMagick 拼参考板（真实调本地软件）。"""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    cmd = [MAGICK, "montage", *images, "-tile", f"{cols}x", "-geometry",
           f"{tile}x{tile}+6+6", "-background", "#EDE7DA", out]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120)
    return dict(ok=p.returncode == 0 and os.path.exists(out), out=out,
                cmd=" ".join(cmd), err=(p.stderr or "")[:400])


def diff(a, b, out=None):
    """用 ImageMagick 算两图差异 + RMSE。"""
    cmd = [MAGICK, "compare", "-metric", "RMSE", a, b, "null:"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120)
    metric = ((p.stderr or "") + (p.stdout or "")).strip()
    res = dict(a=a, b=b, rmse_text=metric[:200], ok=p.returncode in (0, 1))
    if out:
        cmd2 = [MAGICK, "compare", "-metric", "RMSE", a, b, out]
        subprocess.run(cmd2, capture_output=True, timeout=120)
        res["out"] = out
        res["exists"] = os.path.exists(out)
    return res


def ora_layers(path):
    """解析 OpenRaster (.ora) 分层原稿——Krita 5.3.5 / GIMP 3 都能导出。"""
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(path) as z:
        xml = z.read("stack.xml")
        names = [n for n in z.namelist() if n.startswith("data/")]
    root = ET.fromstring(xml)
    layers = []
    for el in root.iter():
        if el.tag.endswith("layer"):
            layers.append(dict(name=el.get("name"), src=el.get("src"),
                               opacity=el.get("opacity"),
                               visibility=el.get("visibility"),
                               composite=el.get("composite-op")))
    return dict(ok=True, path=os.path.abspath(path), size=root.get("w"),
                height=root.get("h"), layers=layers, n_layers=len(layers),
                data_files=len(names))


def brushes():
    d = next((x for x in MYPAINT_BRUSH_DIRS if os.path.isdir(x)), None)
    if not d:
        return dict(ok=False, note="未找到 MyPaint 笔刷目录")
    items = []
    for root, _, files in os.walk(d):
        for f in files:
            if f.lower().endswith(".myb"):
                items.append(os.path.join(root, f))
    parsed = []
    for p in items[:8]:
        try:
            j = json.load(open(p, encoding="utf-8", errors="replace"))
            st = j.get("settings") or {}

            def val(k):
                v = st.get(k)
                return v.get("base_value") if isinstance(v, dict) else v

            parsed.append(dict(name=os.path.basename(p), radius_log=val("radius_logarithmic"),
                               opaque=val("opaque"), hardness=val("hardness"),
                               smudge=val("smudge"), dabs=val("dabs_per_actual_radius")))
        except Exception:
            pass
    return dict(ok=True, dir=d, count=len(items), sample=parsed)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("doctor"); s.add_argument("--json", action="store_true")
    s = sub.add_parser("sheet"); s.add_argument("--out", required=True); s.add_argument("images", nargs="+")
    s = sub.add_parser("diff"); s.add_argument("a"); s.add_argument("b"); s.add_argument("--out")
    s = sub.add_parser("ora"); s.add_argument("path")
    sub.add_parser("brushes")
    a = ap.parse_args()
    if a.cmd == "doctor":
        r = doctor()
        if a.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            for k, v in r["tools"].items():
                mark = "OK " if v["installed"] else "MISS"
                print(f"  {mark} {k:12s} {v.get('version') or v.get('note') or ''}")
            print("  python:", r["python"])
    elif a.cmd == "sheet":
        print(json.dumps(sheet(a.images, a.out), ensure_ascii=False))
    elif a.cmd == "diff":
        print(json.dumps(diff(a.a, a.b, a.out), ensure_ascii=False))
    elif a.cmd == "ora":
        print(json.dumps(ora_layers(a.path), ensure_ascii=False))
    elif a.cmd == "brushes":
        print(json.dumps(brushes(), ensure_ascii=False)[:1200])
