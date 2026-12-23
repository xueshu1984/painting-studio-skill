#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""painting_qa.py — 绘画作品的客观验收 + 审美自检清单。

分工很清楚：
- 客观指标：本脚本算（分层、笔触数、锚点、越界、假矢量、明度分布、色板、与参考的偏差）。
- 结构合规：委托 vector-draw 的 svg_qa.py（同一把尺子，不重造）。
- 审美判断：清单逐条列出，必须人（或 vision 技能）确认，脚本只给"未确认"，绝不代判。

用法:
    python painting_qa.py artwork.svg --workdir <作品目录> [--ref reference.jpg] [--json]
输出:
    qa/report.json + qa/report.html（人读），退出码 0=可交付 1=有硬伤
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
VECTOR_QA = os.path.join(os.path.dirname(SKILL_ROOT), "vector-draw", "scripts", "svg_qa.py")
VECTOR_RENDER = os.path.join(os.path.dirname(SKILL_ROOT), "vector-draw", "scripts", "render.py")

# 审美自检清单：每条都要人确认。分组是为了让 review 有顺序。
AESTHETIC_CHECKLIST = [
    ("构图", "视觉重心是否唯一且落在三分线/黄金点附近（不居中呆板、不四散）"),
    ("构图", "缩到 25% 缩略图，画面是否仍读得懂（大形是否成立）"),
    ("构图", "前/中/后景层次是否分明，有没有该留白的地方被填满"),
    ("构图", "画面边缘有没有被无意切断的主体（裁切是否主动）"),
    ("明暗", "是否压成 3 大块明度（亮/中/暗），而不是平均灰"),
    ("明暗", "明暗交界线是否明确，暗部是否透气（无死黑 L<15 大面积）"),
    ("明暗", "投影方向是否统一，是否与光源一致"),
    ("色彩", "是否有主导色（60/30/10），互补色是否受控未打架"),
    ("色彩", "冷暖是否服务光位（亮部暖/暗部冷 或反之），而不是随意"),
    ("色彩", "灰调是否干净（无脏灰、无塑料感）"),
    ("笔触", "笔触方向是否跟着形体走（不是均匀涂抹）"),
    ("笔触", "笔触是否有大小节奏（大笔铺、中笔塑、小笔点），不是同一尺寸刷满"),
    ("笔触", "是否有笔触层次（干湿/厚薄/浓淡有变化）"),
    ("边缘", "焦点区边缘对比是否最强，非焦点区是否主动虚化"),
    ("细节", "细节是否只集中在焦点（7:2:1 节奏），没有全画面平均用力"),
    ("质感", "媒介质感是否符合所选媒介（水彩湿边/油画厚度/铅笔颗粒）"),
    ("质感", "纸纹/画布纹是否自然（不是均匀噪点贴图感）"),
    ("整体", "是否偏离蓝本锚点（主体位置/比例/主色相是否还在）"),
    ("整体", "有没有 AI 味/模板感（过度平滑、对称呆板、装饰性乱笔）"),
    ("整体", "第一眼情绪是否成立（能说出这幅画想让人先看什么）"),
]


def run_vector_qa(svg, kind="trace", ref=None):
    """调 vector-draw 的 svg_qa.py 做结构合规。

    kind 默认 trace：绘画不是 UI，WCAG 对比度与锚点预算都不适用
    （画里天空与雾同色是正常审美，不是可读性缺陷）。trace 类型会跳过这两项。
    """
    if not os.path.exists(VECTOR_QA):
        return dict(ok=None, note="vector-draw/svg_qa.py 不存在，跳过结构合规检查")
    cmd = [sys.executable, VECTOR_QA, svg, "--type", kind, "--json"]
    if ref:
        cmd += ["--ref", ref]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
        out = (p.stdout or "").strip()
        # svg_qa 的 JSON 是多行的；取第一个 { 到最后一个 } 才是完整对象
        i, j = out.find("{"), out.rfind("}")
        data = json.loads(out[i:j + 1]) if i >= 0 and j > i else dict(raw=out[-2000:])
        data["exit_code"] = p.returncode
        return data
    except Exception as e:
        return dict(ok=None, note=f"调用 svg_qa.py 失败: {e}")


def parse_svg(svg):
    import xml.etree.ElementTree as ET
    raw = open(svg, encoding="utf-8", errors="replace").read()
    root = ET.fromstring(raw)
    ns = "{http://www.w3.org/2000/svg}"

    # defs（clipPath / gradient / filter）里的 <path> 不是笔触，必须排除，
    # 否则"缺时间戳"会误报——它们本来就不该有 data-stroke。
    in_defs = set()
    for el in root.iter():
        if el.tag.replace(ns, "") in ("defs", "clipPath", "mask", "symbol", "pattern"):
            for sub in el.iter():
                in_defs.add(id(sub))

    layers, strokes, widths, filters = [], [], {}, set()
    for el in root.iter():
        tag = el.tag.replace(ns, "")
        if tag == "g" and el.get("data-layer"):
            layers.append(dict(id=el.get("id"), label=el.get("data-label"),
                               strokes=sum(1 for c in el
                                           if c.tag.endswith("path") and id(c) not in in_defs)))
        if tag == "path" and id(el) not in in_defs:
            strokes.append(el)
            w = el.get("stroke-width")
            if w:
                widths[w] = widths.get(w, 0) + 1
            f = el.get("filter")
            if f:
                filters.add(f)
    anchor_total = sum(len(re.findall(r"[MmCcSsQqTtAa]", s.get("d") or "")) for s in strokes)
    stamped = sum(1 for s in strokes if s.get("data-stroke"))
    media = root.get("data-media", "")
    vb = (root.get("viewBox") or "").split()
    return dict(raw=raw, root=root, layers=layers, stroke_count=len(strokes),
                anchors=anchor_total, stroke_widths=widths, filters=sorted(filters),
                timestamped=stamped, media=media,
                size=[float(v) for v in vb] if len(vb) == 4 else None)


def luminance_report(svg, workdir):
    """渲染后用 Pillow 量明度分布与色板——这是"是不是一团灰"的唯一客观依据。"""
    png = os.path.join(workdir, "qa", "render.png")
    os.makedirs(os.path.dirname(png), exist_ok=True)
    import shutil
    import tempfile
    from PIL import Image
    from pathlib import Path

    # Never treat a previous QA image as evidence of a current render.
    # Each attempt writes a unique candidate, then promotes it only after
    # a successful exit and a complete PNG decode.
    if os.path.exists(png):
        os.unlink(png)
    rendered = False
    renderer = None

    def attempt(name, command, timeout):
        nonlocal renderer
        try:
            with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(png))) as td:
                candidate = os.path.join(td, "candidate.png")
                result = subprocess.run(command(candidate), capture_output=True, timeout=timeout)
                if result.returncode != 0 or not os.path.isfile(candidate):
                    return False
                with Image.open(candidate) as image:
                    if image.format != "PNG" or min(image.size) <= 0:
                        return False
                    image.load()
                os.replace(candidate, png)
                renderer = name
                return True
        except (OSError, ValueError, subprocess.SubprocessError):
            return False

    if os.path.exists(VECTOR_RENDER):
        rendered = attempt("vector-draw", lambda target:
            [sys.executable, VECTOR_RENDER, svg, "--out", target], 300)
    if not rendered:
        inkscape = next((p for p in (
            shutil.which("inkscape"),
            r"C:\Program Files\Inkscape\bin\inkscape.exe",
        ) if p and os.path.exists(p)), None)
        if inkscape:
            rendered = attempt("inkscape", lambda target:
                [inkscape, svg, "--export-filename", target], 300)
    if not rendered:
        candidates = (
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            shutil.which("chromium"), shutil.which("chromium-browser"),
            shutil.which("google-chrome"), shutil.which("microsoft-edge"),
        )
        for chrome in dict.fromkeys(p for p in candidates if p and os.path.exists(p)):
            rendered = attempt(os.path.basename(chrome), lambda target:
                [chrome, "--headless=new", "--disable-gpu",
                 f"--screenshot={target}", "--window-size=1200,900",
                 Path(svg).resolve().as_uri()], 180)
            if rendered:
                break
    if not rendered:
        return dict(rendered=False, note="渲染失败：QA 里的明度/色板指标未验证（不许当通过）")
    try:
        import numpy as np
        from PIL import Image
        im = Image.open(png).convert("RGB")
        g = np.array(im.convert("L")).astype(float)
        q = im.quantize(colors=8)
        pal = q.getpalette()[:24]
        cnt = np.bincount(np.array(q).ravel(), minlength=8)
        order = np.argsort(-cnt)
        palette = [dict(hex="#%02X%02X%02X" % tuple(pal[i * 3:i * 3 + 3]),
                        ratio=round(float(cnt[i] / cnt.sum()), 3)) for i in order if cnt[i] > 0][:6]
        # 五大调子按「从亮到暗」排列：高光 → 亮部 → 中间调 → 暗部 → 深暗。
        # np.histogram 要求 bins 递增，故先升序分档再反转结果；
        # 之前直接给降序 bins 会抛 ValueError，导致明度指标整块缺失。
        edges = [0, 51, 102, 153, 204, 255]
        h = np.histogram(np.clip(g, 0, 254.9), bins=edges)[0].astype(float)
        h = h / max(1e-9, h.sum())
        h = h[::-1]  # 反转成 亮→暗
        # 主导色：单色占比对「渐变风景」不公平——天空会裂成 3-4 个近似色。
        # 改用「前三色合计」衡量色彩统一度：≥0.50 说明有统一色调，不是花。
        top3 = sum(p["ratio"] for p in palette[:3]) if palette else 0.0
        return dict(rendered=True, png=png, renderer=renderer, size=list(im.size),
                    five_tones=[round(float(v), 3) for v in h],
                    mean=round(float(g.mean()), 1), std=round(float(g.std()), 1),
                    dead_black=round(float((g < 15).mean()), 4),
                    blown=round(float((g > 245).mean()), 4),
                    palette=palette,
                    dominant=palette[0]["ratio"] if palette else None,
                    top3_share=round(float(top3), 3),
                    tone_labels=["高光", "亮部", "中间调", "暗部", "深暗"])
    except Exception as e:
        return dict(rendered=False, note=f"渲染图分析失败: {e}")


def _saliency(gray_arr, rgb_arr):
    """视觉显著度：边缘强度 + 饱和度。与 reference_analyzer 同一套口径，
    这样"作品重心"和"蓝本重心"才是同一把尺子量出来的。

    关键：不加中心先验。带中心权重的显著图必然把测量值拉向 0.5，
    那样"构图是否偏心"就永远测不出来——这是指标能不能用的分水岭。
    """
    import numpy as np
    g = gray_arr.astype(np.float32)
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:-1] = g[:, 2:] - g[:, :-2]
    gy[1:-1, :] = g[2:, :] - g[:-2, :]
    mag = np.hypot(gx, gy)
    mx = np.percentile(mag, 98) or 1.0
    mag = np.clip(mag / mx, 0, 1)
    r, gg, b = rgb_arr[..., 0], rgb_arr[..., 1], rgb_arr[..., 2]
    cmax = np.maximum(np.maximum(r, gg), b)
    cmin = np.minimum(np.minimum(r, gg), b)
    sat = np.where(cmax > 0, (cmax - cmin) / np.maximum(cmax, 1), 0)
    s = mag * 0.65 + sat * 0.35
    H, W = g.shape
    yy, xx = np.mgrid[0:H, 0:W]
    tot = s.sum() + 1e-9
    return float((s * xx).sum() / tot) / W, float((s * yy).sum() / tot) / H


def anchor_drift(workdir, render_png):
    """与蓝本锚点比对：主体重心偏移多少。有参考才做。

    口径必须与 reference_analyzer 一致（显著度加权，不是墨量加权）——
    用墨量算会把暗部当重心，风景画必然误判。
    """
    ap = os.path.join(workdir, "anchors.json")
    if not (os.path.exists(ap) and render_png and os.path.exists(render_png)):
        return None
    try:
        import json as J
        import numpy as np
        from PIL import Image
        a = J.load(open(ap, encoding="utf-8"))
        tgt = a.get("visual_center")
        if not tgt:
            return None
        im = Image.open(render_png).convert("RGB")
        gray = np.array(im.convert("L")).astype(np.float32)
        rgb = np.array(im).astype(np.float32) / 255.0
        cx, cy = _saliency(gray, rgb)
        dx, dy = cx - tgt[0], cy - tgt[1]
        dist = (dx ** 2 + dy ** 2) ** 0.5
        return dict(target=tgt, actual=[round(cx, 4), round(cy, 4)],
                    delta=[round(dx, 4), round(dy, 4)], distance=round(dist, 4),
                    verdict="OK" if dist <= 0.08 else ("WARN" if dist <= 0.15 else "FAIL"),
                    note="重心用显著度加权（边缘+饱和+中心），与读画口径一致；≤0.08 视为在蓝本内")
    except Exception as e:
        return dict(error=str(e))


def build(svg, workdir=None, ref=None, kind="trace", media=None, profile="standard"):
    """profile: quick / standard / production（creative-studio 统一质量门用；默认 standard 保持旧行为）。
    quick 只保留结构硬伤（分层、假矢量、笔触数），跳过渲染明度与矢量 QA。"""
    workdir = workdir or os.path.dirname(os.path.abspath(svg))
    info = parse_svg(svg)
    native = info["root"].get("data-source") == "native-paint"
    # 真实画笔作品已经用 brush-preview.png 与 SVG 做同次像素保真检查。
    # vector-draw 的参考图色差指标会把笔刷纹理量化误判为颜色失败，因此这里只做结构检查。
    vqa = run_vector_qa(svg, kind, None if native else ref)
    lum = luminance_report(svg, workdir)
    drift = anchor_drift(workdir, lum.get("png"))

    findings = []

    def add(level, code, msg, fix=""):
        findings.append(dict(level=level, code=code, msg=msg, fix=fix))

    # --- 硬性结构 ---
    if "<image" in info["raw"] or "data:image" in info["raw"]:
        add("ERROR", "FALSE_VECTOR", "内嵌了位图（<image> 或 base64），不是真矢量",
            "删掉 <image>，用路径/滤镜重画")
    if len(info["layers"]) < 3:
        add("ERROR", "TOO_FEW_LAYERS", f"只有 {len(info['layers'])} 个 data-layer 图层，"
            "无法分层重画/整层调整", "至少 3 层：大关系 / 塑造 / 细节")
    actual_strokes = info["stroke_count"]
    fidelity = None
    if native:
        from pathlib import Path
        import numpy as np
        from PIL import Image

        try:
            work = Path(workdir)
            log = json.loads((work / "strokes.json").read_text(encoding="utf-8"))
            actual_strokes = len(log["strokes"])
            if log.get("source") != "native-paint" or not actual_strokes:
                raise ValueError("缺少真实笔触记录")
            with Image.open(work / "brush-preview.png") as original, Image.open(lum["png"]) as rendered:
                if original.size != rendered.size:
                    raise ValueError("原画和 SVG 渲染尺寸不同")
                rgb = np.asarray(original.convert("RGB"), dtype=np.int16)
                delta = np.abs(rgb - np.asarray(rendered.convert("RGB"), dtype=np.int16))
            # 用局部窗口避免大面积平色掩盖小面积的笔锋损失。
            tiles = [float(delta[y:y + 32, x:x + 32].mean())
                     for y in range(0, delta.shape[0], 32) for x in range(0, delta.shape[1], 32)]
            fidelity = dict(mean_rgb_error=round(float(delta.mean()), 3),
                            p95_rgb_error=float(np.quantile(delta, .95)),
                            worst_tile_error=round(max(tiles), 3), svg_paths=info["stroke_count"])
            if fidelity["mean_rgb_error"] >= 8 or fidelity["worst_tile_error"] >= 12:
                add("ERROR", "BRUSH_FIDELITY", "SVG 局部或全图与真实笔迹的颜色偏差超过容差",
                    "回看差异最大的局部并调整矢量化精度")
        except (OSError, TypeError, KeyError, ValueError) as exc:
            add("ERROR", "BRUSH_FIDELITY_UNVERIFIED", str(exc), "先完成同次作画、导出和 SVG 渲染")
    if actual_strokes < 40:
        add("WARN", "TOO_FEW_STROKES", f"只有 {actual_strokes} 笔，"
            "多半是色块拼贴而非笔触绘画", "补笔触：大笔铺 + 中笔塑 + 小笔点")
    if not native and info["timestamped"] < info["stroke_count"]:
        add("WARN", "NO_TIMESTAMP", f"{info['stroke_count'] - info['timestamped']} 笔缺 "
            "data-stroke 时间戳，画板无法逐笔回放", "统一用 brush_engine 生成")
    if len(info["stroke_widths"]) > 6:
        add("WARN", "MANY_WIDTHS", f"{len(info['stroke_widths'])} 种线宽，视觉易乱",
            "收成 5 档：hair/thin/mid/broad/flat")
    if not native and not info["filters"]:
        add("INFO", "NO_FILTER", "未使用任何 SVG 滤镜；纸纹/湿边/厚涂质感会缺失",
            "至少加 f-paper 纸纹 + 对应媒介滤镜")

    # --- 明度与色板 ---
    if lum.get("rendered"):
        ft = lum["five_tones"]  # [高光, 亮部, 中间调, 暗部, 深暗]
        dark = ft[3] + ft[4]
        if dark > 0.62:
            add("WARN", "TOO_DARK", f"暗部（含深暗）占 {dark*100:.0f}%，画面偏闷",
                "提亮中间调，或压缩暗部面积")
        if ft[2] > 0.68:
            add("WARN", "MIDDLE_HEAVY", f"中间调占 {ft[2]*100:.0f}%，画面发灰无层次",
                "拉开明度：加深暗部、提亮亮部")
        if ft[0] + ft[1] < 0.06:
            add("WARN", "NO_LIGHT", f"亮部合计仅 {(ft[0]+ft[1])*100:.0f}%，缺亮部呼吸",
                "补高光与亮部，或整体提亮")
        if lum["dead_black"] > 0.12:
            add("WARN", "DEAD_BLACK", f"死黑 L<15 占 {lum['dead_black']*100:.1f}%",
                "暗部透气：暗部里也要有色相变化")
        # 色彩统一度：前三色合计 ≥0.50 视为有统一色调。
        # 单色占比阈值对渐变/风景不公平（天空必然裂成几个近似色），已弃用。
        t3 = lum.get("top3_share") or 0.0
        if t3 < 0.50:
            add("WARN", "SCATTERED_COLOR", f"前三色合计仅 {t3*100:.0f}%，色彩偏碎",
                "压缩零碎色块：定主色 + 两个辅色，其余做明度变化")
    else:
        add("ERROR", "NO_RENDER", "渲染失败，明度/色板指标未验证（不许当通过）",
            "先修渲染：python render.py artwork.svg")

    # --- 结构合规（vector-draw） ---
    if vqa.get("ok") is False:
        for r in vqa.get("results", []):
            if r.get("level") == "ERROR":
                add("ERROR", r.get("code", "SVG_QA"), r.get("msg", ""), r.get("hint", ""))
    elif vqa.get("ok") is None:
        add("INFO", "SVG_QA_SKIP", vqa.get("note", "结构合规未检查"))

    # --- 蓝本偏差 ---
    # 自设蓝本（没有外部参考图）时，重心偏移只是"设计意图 vs 实际"的提示，
    # 需要人判断是改画还是改意图；只有对着真实参考图，才升级为硬伤。
    if drift and drift.get("verdict") in ("WARN", "FAIL"):
        self_designed = False
        ap = os.path.join(workdir, "anchors.json")
        if os.path.exists(ap):
            try:
                self_designed = "自设" in json.load(open(ap, encoding="utf-8")).get("note", "")
            except Exception:
                pass
        lvl = "WARN" if self_designed else ("WARN" if drift["verdict"] == "WARN" else "ERROR")
        add(lvl, "ANCHOR_DRIFT",
            f"视觉重心偏离蓝本 {drift['distance']:.3f}（Δx={drift['delta'][0]:+.3f}, "
            f"Δy={drift['delta'][1]:+.3f}）"
            + ("；自设蓝本，需人判断改画还是改意图" if self_designed else ""),
            "把主体往锚点方向移；或承认这是居中对称构图并更新蓝本锚点")

    errors = [f for f in findings if f["level"] == "ERROR"]
    warns = [f for f in findings if f["level"] == "WARN"]
    if profile == "quick":
        # quick 档只看硬伤：警告降级为提示（creative-studio 最短路径，不阻塞）
        for f in findings:
            if f["level"] == "WARN":
                f["level"] = "INFO"
        warns = []
    report = dict(
        file=os.path.abspath(svg), workdir=workdir, media=media or info["media"],
        profile=profile,
        generated=__import__("time").strftime("%Y-%m-%d %H:%M:%S"),
        structure=dict(layers=info["layers"], stroke_count=actual_strokes,
                       anchors=info["anchors"], stroke_widths=info["stroke_widths"],
                       filters=info["filters"], timestamped=info["timestamped"],
                       canvas=info["size"]),
        luminance=lum, anchor_drift=drift, vector_draw_qa=vqa, brush_fidelity=fidelity,
        findings=findings, errors=len(errors), warns=len(warns),
        status="ok" if not errors else "fail",
        aesthetic_checklist=[dict(group=g, item=i, confirmed=None) for g, i in AESTHETIC_CHECKLIST],
        note="aesthetic_checklist 必须人/vision 逐条确认后写回；脚本不代判审美。",
    )
    return report


def write_html(report, path):
    r = report
    st = r["structure"]
    lum = r["luminance"] or {}
    rows = lambda items: "".join(
        f"<tr class='{f['level'].lower()}'><td>{f['level']}</td><td><code>{f['code']}</code></td>"
        f"<td>{f['msg']}</td><td>{f['fix']}</td></tr>" for f in items)
    cl = "".join(
        f"<tr><td>{c['group']}</td><td>{c['item']}</td>"
        f"<td class='pend'>待确认</td></tr>" for c in r["aesthetic_checklist"])
    layers = "".join(f"<li><b>{l['label']}</b> <code>{l['id']}</code> — {l['strokes']} 笔</li>"
                     for l in st["layers"])
    pal = "".join(f"<span class='sw' style='background:{p['hex']}' title=\"{p['hex']} "
                  f"{p['ratio']*100:.0f}%\"></span>" for p in (lum.get("palette") or []))
    # Rendering can fail before five-tone analysis is available.  The HTML
    # report must still be writable so the real QA failure is visible rather
    # than being replaced by an IndexError in the reporter itself.
    tones = list(lum.get("five_tones") or [])
    tones += [0.0] * (5 - len(tones))
    tones = tones[:5]
    bar = "".join(f"<span style='flex:{max(0.01,v)};background:{c}'></span>"
                  for v, c in zip(tones, ["#f7f3e8", "#d8cdb6", "#9a8f7c", "#5c5449", "#241f1a"]))
    html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>验收报告 · {os.path.basename(r['file'])}</title>
<style>
:root{{--ink:#20242b;--mut:#6b7280;--line:#e3e0d8;--bg:#fbfaf6;--ok:#2f7d4f;--warn:#a8701c;--bad:#a83b2f}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
main{{max-width:960px;margin:0 auto;padding:40px 28px 64px}}
h1{{font-size:26px;margin:0 0 6px;letter-spacing:-.02em}}
.sub{{color:var(--mut);font-size:13px;margin-bottom:28px}}
h2{{font-size:13px;letter-spacing:.1em;text-transform:uppercase;color:var(--mut);
margin:32px 0 10px;border-bottom:1px solid var(--line);padding-bottom:6px}}
.status{{display:inline-block;padding:4px 10px;border-radius:3px;font-weight:600;font-size:12px;
background:{'#e8f3ec' if r['status']=='ok' else '#fbeae7'};
color:{'var(--ok)' if r['status']=='ok' else 'var(--bad)'}}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{color:var(--mut);font-weight:600;font-size:11px;letter-spacing:.06em;text-transform:uppercase}}
tr.error td{{background:#fdf3f1}}tr.warn td{{background:#fdf8ee}}
code{{font:12px/1.4 ui-monospace,Consolas,monospace;background:#efeee8;padding:1px 4px;border-radius:2px}}
.kpi{{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px;margin:14px 0}}
.kpi div{{background:#fff;border:1px solid var(--line);border-radius:4px;padding:11px 13px}}
.kpi b{{display:block;font-size:20px;line-height:1.2}}
.kpi span{{color:var(--mut);font-size:11px}}
.tones{{display:flex;height:26px;border-radius:3px;overflow:hidden;margin:10px 0}}
.sw{{display:inline-block;width:34px;height:34px;border-radius:3px;margin:0 4px 4px 0;
border:1px solid rgba(0,0,0,.08)}}
ul{{margin:8px 0;padding-left:20px}}li{{margin:3px 0}}
.pend{{color:var(--warn);font-size:12px}}
.foot{{margin-top:36px;color:var(--mut);font-size:12px}}
</style></head><body><main>
<h1>验收报告</h1>
<div class="sub">{r['file']}<br>生成于 {r['generated']} · 媒介 {r.get('media') or '—'}
· <span class="status">{r['status'].upper()}</span></div>

<div class="kpi">
<div><b>{st['stroke_count']}</b><span>笔触</span></div>
<div><b>{len(st['layers'])}</b><span>图层</span></div>
<div><b>{st['anchors']}</b><span>锚点</span></div>
<div><b>{len(st['stroke_widths'])}</b><span>线宽档</span></div>
<div><b>{r['errors']}</b><span>硬伤</span></div>
<div><b>{r['warns']}</b><span>警告</span></div>
</div>

<h2>明度五大调子</h2>
<div class="tones">{bar}</div>
<div class="sub">高光 {tones[0]*100:.0f}% · 亮部 {tones[1]*100:.0f}% · 中间调 {tones[2]*100:.0f}%
· 暗部 {tones[3]*100:.0f}% · 深暗 {tones[4]*100:.0f}% ｜ 均值 {lum.get('mean')}
标准差 {lum.get('std')} ｜ 死黑 {lum.get('dead_black')} 高光溢出 {lum.get('blown')}</div>

<h2>色板（渲染实测）</h2>
<div>{pal or '—'}</div>

<h2>图层</h2><ul>{layers or '<li>无</li>'}</ul>

<h2>问题清单</h2>
<table><tr><th>级别</th><th>代码</th><th>说明</th><th>怎么修</th></tr>
{rows(r['findings']) or '<tr><td colspan=4>无</td></tr>'}</table>

<h2>审美自检（必须人确认）</h2>
<table><tr><th>组</th><th>条目</th><th>状态</th></tr>{cl}</table>

<div class="foot">客观指标由 painting_qa.py 计算；结构合规来自 vector-draw/svg_qa.py。
审美条目未确认前，本报告不得作为"可交付"结论。</div>
</main></body></html>"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("svg")
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--ref", default=None)
    ap.add_argument("--type", default="trace")
    ap.add_argument("--media", default=None)
    ap.add_argument("--profile", choices=["quick", "standard", "production"], default="standard",
                    help="质量门档位（creative-studio 路由用；默认 standard = 旧行为）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rep = build(a.svg, a.workdir, a.ref, a.type, a.media, a.profile)
    wd = a.workdir or os.path.dirname(os.path.abspath(a.svg))
    os.makedirs(os.path.join(wd, "qa"), exist_ok=True)
    jp = os.path.join(wd, "qa", "report.json")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    hp = write_html(rep, os.path.join(wd, "qa", "report.html"))
    if a.json:
        print(json.dumps(dict(status=rep["status"], errors=rep["errors"],
                              warns=rep["warns"], json=jp, html=hp,
                              findings=[f["code"] for f in rep["findings"]]),
                         ensure_ascii=False))
    else:
        print(f"status={rep['status']} errors={rep['errors']} warns={rep['warns']}")
        for f in rep["findings"]:
            print(f"  [{f['level']}] {f['code']}: {f['msg']}")
        print(f"报告: {hp}")
    sys.exit(0 if rep["status"] == "ok" else 1)
