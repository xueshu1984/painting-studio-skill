"""同一参考的临摹 / 变体 / 原创对照测试，记录本地成本、返工与质量证据。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

import design_sheet
import review_rubric
import stroke_planner

HERE = Path(__file__).resolve().parent
RUN = HERE / "run.py"
E2E = HERE / "e2e_board.py"


def _rgb(im, box):
    x0, y0, x1, y1 = box
    region = np.asarray(im.crop((x0, y0, x1, y1)).convert("RGB"), dtype=np.float32)
    return tuple(region.reshape(-1, 3).mean(axis=0))


def _hex(rgb):
    if isinstance(rgb, str):
        return rgb.lower()
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, v))) for v in rgb)


def _rgb_tuple(color):
    if isinstance(color, str):
        value = color.lstrip("#")
        if len(value) == 3:
            value = "".join(ch * 2 for ch in value)
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(color)


def _shift(color, dr=0, dg=0, db=0):
    r, g, b = _rgb_tuple(color)
    return _hex((r + dr, g + dg, b + db))


def _spec(mode, im, width, height):
    w, h = width, height
    sky = _rgb(im, (0, 0, im.width, max(1, int(im.height * .30))))
    sea = _rgb(im, (int(im.width * .25), int(im.height * .32), im.width, int(im.height * .60)))
    ground = _rgb(im, (0, int(im.height * .62), im.width, im.height))
    dark = _rgb(im, (int(im.width * .10), int(im.height * .34), int(im.width * .42), int(im.height * .46)))
    if mode == "copy":
        layers = [
            dict(name="天光与远岸", stage=3, strokes=[
                dict(fill=True, points=[(0, 0), (w, 0), (w, .34 * h), (0, .39 * h)], color=_hex(sky), size=18, step=5),
                dict(fill=True, points=[(.12 * w, .31 * h), (.44 * w, .29 * h), (.58 * w, .36 * h), (.12 * w, .37 * h)], color=_hex(dark), size=9, step=4),
            ]),
            dict(name="海面", stage=5, strokes=[
                dict(fill=True, points=[(0, .38 * h), (w, .36 * h), (w, .64 * h), (0, .68 * h)], color=_hex(sea), size=17, step=5),
                dict(points=[(.10 * w, .48 * h), (.60 * w, .47 * h)], color=_hex(_shift(sea, 25, 20, 12)), size=5, pressure=(.5, .35)),
            ]),
            dict(name="岸与墙", stage=6, strokes=[
                dict(fill=True, points=[(0, .66 * h), (.55 * w, .60 * h), (w, .64 * h), (w, h), (0, h)], color=_hex(ground), size=18, step=5),
                dict(points=[(.12 * w, .74 * h), (.38 * w, .76 * h)], color=_hex(_shift(ground, -24, -12, 8)), size=9),
            ]),
            dict(name="焦点高光", stage=7, strokes=[
                dict(points=[(.32 * w, .56 * h), (.48 * w, .55 * h)], color=_hex(_shift(sky, 30, 25, 20)), size=6, pressure=(.75, .25)),
                dict(points=[(.62 * w, .70 * h), (.78 * w, .71 * h)], color=_hex(_shift(ground, 28, 20, 10)), size=7),
            ]),
        ]
        return dict(title="对照 · 临摹", media="gouache", background=_hex(_shift(ground, 20, 18, 12)), layers=layers)
    if mode == "variation":
        warm_sky = _shift(sky, 28, 12, -12)
        warm_sea = _shift(sea, 20, 8, -18)
        warm_ground = _shift(ground, 22, 6, -10)
        layers = [
            dict(name="暖天与远岸", stage=3, strokes=[
                dict(fill=True, points=[(0, 0), (w, 0), (w, .43 * h), (0, .47 * h)], color=_hex(warm_sky), size=18, step=5),
                dict(fill=True, points=[(.08 * w, .39 * h), (.36 * w, .35 * h), (.62 * w, .45 * h), (.08 * w, .46 * h)], color=_hex(_shift(dark, 18, 8, -8)), size=9, step=4),
            ]),
            dict(name="夕照海面", stage=5, strokes=[
                dict(fill=True, points=[(0, .46 * h), (w, .44 * h), (w, .70 * h), (0, .73 * h)], color=_hex(warm_sea), size=17, step=5),
                dict(fill=True, points=[(.68 * w, .24 * h), (.75 * w, .30 * h), (.68 * w, .35 * h), (.61 * w, .30 * h)], color="#f2c17d", size=9, step=3),
            ]),
            dict(name="暖墙", stage=6, strokes=[
                dict(fill=True, points=[(0, .72 * h), (.48 * w, .66 * h), (w, .69 * h), (w, h), (0, h)], color=_hex(warm_ground), size=18, step=5),
                dict(points=[(.08 * w, .82 * h), (.40 * w, .80 * h)], color=_hex(_shift(warm_ground, -22, -10, 8)), size=10),
            ]),
            dict(name="焦点与反光", stage=7, strokes=[
                dict(points=[(.22 * w, .52 * h), (.58 * w, .50 * h)], color=_hex(_shift(warm_sky, 34, 24, 18)), size=6, pressure=(.75, .25)),
                dict(points=[(.62 * w, .78 * h), (.82 * w, .76 * h)], color="#f1d7a3", size=6, pressure=(.65, .3)),
            ]),
        ]
        return dict(title="对照 · 变体", media="gouache", background=_hex(_shift(warm_ground, 20, 18, 10)), layers=layers)
    # original: 同一参考的色板与光线语言，重新组织成露台静物
    blue = _shift(dark, -18, -4, 38)
    layers = [
        dict(name="天光", stage=3, strokes=[
            dict(fill=True, points=[(0, 0), (w, 0), (w, .42 * h), (0, .45 * h)], color=_hex(_shift(sky, 10, 10, 8)), size=18, step=5),
        ]),
        dict(name="海平线", stage=5, strokes=[
            dict(fill=True, points=[(0, .44 * h), (w, .42 * h), (w, .68 * h), (0, .70 * h)], color=_hex(_shift(sea, -6, 4, 12)), size=17, step=5),
            dict(points=[(.08 * w, .52 * h), (.86 * w, .51 * h)], color=_hex(_shift(sea, 22, 16, 14)), size=6, pressure=(.45, .3)),
        ]),
        dict(name="露台", stage=6, strokes=[
            dict(fill=True, points=[(0, .68 * h), (w, .66 * h), (w, h), (0, h)], color=_hex(_shift(ground, 12, 10, 8)), size=18, step=5),
            dict(fill=True, points=[(.08 * w, .74 * h), (.34 * w, .73 * h), (.38 * w, .82 * h), (.10 * w, .83 * h)], color="#e4dcc8", size=8, step=4),
        ]),
        dict(name="蓝椅", stage=6, strokes=[
            dict(fill=True, points=[(.38 * w, .40 * h), (.62 * w, .39 * h), (.64 * w, .63 * h), (.40 * w, .64 * h)], color=_hex(blue), size=8, step=4),
            dict(fill=True, points=[(.35 * w, .62 * h), (.70 * w, .61 * h), (.70 * w, .69 * h), (.35 * w, .70 * h)], color=_hex(_shift(blue, 10, 8, 18)), size=8, step=4),
            dict(points=[(.39 * w, .69 * h), (.39 * w, .90 * h)], color=_hex(_shift(blue, -10, -6, 4)), size=6),
            dict(points=[(.66 * w, .69 * h), (.66 * w, .90 * h)], color=_hex(_shift(blue, -10, -6, 4)), size=6),
            dict(points=[(.50 * w, .44 * h), (.50 * w, .62 * h)], color=_hex(_shift(blue, 30, 25, 20)), size=3),
        ]),
        dict(name="焦点高光", stage=7, strokes=[
            dict(points=[(.10 * w, .78 * h), (.30 * w, .77 * h)], color="#f6e5bd", size=6, pressure=(.75, .25)),
            dict(points=[(.72 * w, .62 * h), (.88 * w, .60 * h)], color=_hex(_shift(sky, 35, 24, 14)), size=5, pressure=(.65, .25)),
        ]),
    ]
    return dict(title="对照 · 原创", media="gouache", background=_hex(_shift(ground, 24, 20, 12)), layers=layers)


def _run(command):
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "命令失败")[-1200:])
    return result.stdout.strip()


def _sheet(modes, out_path, width, height):
    labels = {"copy": "COPY · 临摹", "variation": "VARIATION · 变体", "original": "ORIGINAL · 原创"}
    sheet = Image.new("RGB", (width * 3 + 32, height + 46), "#e9e3d8")
    font = design_sheet._font(16)
    draw = ImageDraw.Draw(sheet)
    for index, mode in enumerate(("copy", "variation", "original")):
        image_path = Path(modes[mode]["workdir"]) / "brush-preview.png"
        if image_path.is_file():
            with Image.open(image_path) as image:
                sheet.paste(image.convert("RGB"), (8 + index * (width + 8), 38))
        draw.text((12 + index * (width + 8), 10), labels[mode], fill="#20242b", font=font)
    sheet.save(out_path)


def run(reference, workdir, width=320, height=420, token_file=None):
    ref = Path(reference).resolve()
    root = Path(workdir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with Image.open(ref) as image:
        source_image = image.convert("RGB")
    report = dict(created=time.strftime("%Y-%m-%d %H:%M:%S"), reference=str(ref),
                  canvas=[width, height], token_usage=dict(measured=False,
                  note="本地脚本无法读取模型会话 token；可用 --token-file 传入客户端导出的用量。"),
                  modes={})
    if token_file:
        path = Path(token_file)
        if path.is_file():
            report["token_usage"] = dict(measured=True, source=str(path), **json.loads(path.read_text(encoding="utf-8")))
    for mode in ("copy", "variation", "original"):
        wd = root / mode
        entry = dict(workdir=str(wd), ok=False, rework=0, paint_attempts=0)
        started = time.perf_counter()
        try:
            if not (wd / "artwork.json").is_file():
                _run([sys.executable, "-B", str(RUN), "init", mode, "--workdir", str(wd),
                      "--title", f"对照 · {mode}", "--size", f"{width}x{height}", "--media", "gouache",
                      "--mode", mode, "--ref", str(ref)])
            design_sheet.generate(wd, ref)
            job = stroke_planner.make_job(_spec(mode, source_image, width, height))
            (wd / "job.json").write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
            paint_start = time.perf_counter()
            entry["paint_attempts"] += 1
            _run([sys.executable, "-B", str(RUN), "paint", str(wd / "job.json"), "--workdir", str(wd), "--batch", "25"])
            entry["paint_wall_sec"] = round(time.perf_counter() - paint_start, 3)
            _run([sys.executable, "-B", str(RUN), "qa", "--workdir", str(wd)])
            _run([sys.executable, "-B", str(E2E), "--workdir", str(wd)])
            _run([sys.executable, "-B", str(RUN), "style", "--workdir", str(wd), "--update"])
            review_rubric.write_report(review_rubric.evaluate(wd), wd)
            _run([sys.executable, "-B", str(RUN), "accumulate", "--workdir", str(wd)])
            qa = json.loads((wd / "qa" / "report.json").read_text(encoding="utf-8"))
            e2e = json.loads((wd / "qa" / "e2e-report.json").read_text(encoding="utf-8"))
            review = json.loads((wd / "qa" / "review.json").read_text(encoding="utf-8"))
            state = json.loads((wd / "state.json").read_text(encoding="utf-8"))
            entry.update(ok=True, strokes=state.get("stroke_count"), layers=state.get("layer_count"),
                         frames=len(state.get("frames", [])), qa_status=qa.get("status"),
                         qa_errors=qa.get("errors"), qa_warns=qa.get("warns"),
                         brush_fidelity=qa.get("brush_fidelity"), anchor_drift=qa.get("anchor_drift"),
                         e2e=f"{e2e.get('passed')}/{e2e.get('total')}",
                         technical=review.get("technical", {}).get("status"),
                         aesthetic=review.get("aesthetic", {}).get("status"),
                         svg_bytes=(wd / "artwork.svg").stat().st_size if (wd / "artwork.svg").is_file() else 0,
                         wall_sec=round(time.perf_counter() - started, 3))
        except Exception as error:
            entry["error"] = str(error)
        report["modes"][mode] = entry
        print(json.dumps({"mode": mode, **{k: entry.get(k) for k in ("ok", "strokes", "qa_status", "technical", "aesthetic", "wall_sec", "error")}}, ensure_ascii=False), flush=True)
    _sheet(report["modes"], root / "compare-sheet.png", width, height)
    report["sheet"] = str(root / "compare-sheet.png")
    (root / "compare-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 同一参考对照测试", "", f"- 参考：`{ref}`", f"- 画布：{width}×{height}",
             "- token：" + ("已传入客户端用量" if report["token_usage"].get("measured") else "未取得，未虚报"),
             "", "| 模式 | 成功 | 笔触 | 图层 | 快照 | 客观 QA | 技术评审 | 审美评审 | 本地耗时 | 返工 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for mode in ("copy", "variation", "original"):
        e = report["modes"][mode]
        lines.append(f"| {mode} | {e.get('ok')} | {e.get('strokes', '—')} | {e.get('layers', '—')} | {e.get('frames', '—')} | {e.get('qa_status', '—')} | {e.get('technical', '—')} | {e.get('aesthetic', '—')} | {e.get('wall_sec', '—')}s | {e.get('rework', '—')} |")
    lines += ["", "审美评审为 `pending` 时表示仍需人工逐条确认，脚本不代判。", ""]
    (root / "compare-report.md").write_text("\n".join(lines), encoding="utf-8")
    return report
