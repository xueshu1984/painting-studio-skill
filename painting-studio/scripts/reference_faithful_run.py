#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""reference_faithful_run.py — painting-studio 3.4 参考忠实路线 CLI。

用法（$S = <SKILL_DIR>\\scripts）：
  python $S\\reference_faithful_run.py context OUT --source 参考图 [--final 目录]
  python $S\\reference_faithful_run.py paint 参考图 OUT [SEED] [FIDELITY]
  python $S\\reference_faithful_run.py qa OUT [--expect 1155x1536]
  python $S\\reference_faithful_run.py selftest

路线：用户参考图作为锁定 underpainting，只叠加受控的方向性数字油画笔触与
局部模拟色高。real_brush=false —— 不是物理油画，也不是原生笔刷。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from reference_faithful import ReferenceFaithfulPainter, digest  # noqa: E402

DEFAULTS = {"seed": 340507, "fidelity": 0.86,
            "water_marks": 3600, "plant_marks": 2200, "flower_marks": 260}
LOCKED = ["参考图的所有对象位置和数量", "大色域与负空间", "花叶关系和水面反光结构"]
ANCHORS = ["顶部窄条密集睡莲与深蓝绿水面", "上方中央偏右的横向睡莲群落",
           "右中区域的浅色睡莲反光群", "中央大面积蓝灰紫开放水域",
           "下半部三朵粉橙花与不规则近景叶片",
           "水面色彩由灰紫绿过渡到钴蓝、青绿和深蓝"]
FORBIDDEN = ["programmatic redraw of missing objects", "regular lily bands",
             "blind retries", "unapproved watermark inpainting"]


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _dims(path: Path):
    with Image.open(path) as im:
        return [im.width, im.height]


def _image(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.uint8)


def cmd_context(args) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    src = Path(args.source)
    w, h = _dims(src)
    receipt = None
    if args.final and (Path(args.final) / "render-receipt.json").is_file():
        receipt = json.loads((Path(args.final) / "render-receipt.json").read_text(encoding="utf-8"))
    compact = {
        "route": "reference-faithful-paint",
        "source": {"name": src.name, "sha256": _sha(src), "canvas": [w, h],
                   "materialized": str(src.resolve())},
        "locked": LOCKED,
        "anchors": ANCHORS,
        "allowed_changes": ["directional digital oil marks", "local height map"],
        "forbidden": FORBIDDEN,
        "engine": {"id": "reference.faithful",
                   "api": ["ReferenceFaithfulPainter(source_path,seed=340507,clean_overlay=False,fidelity=.86)",
                           "paint(water_marks,plant_marks,flower_marks)", "save(out)"],
                   "limitations": "digital stroke and height simulation, source overlay preserved by default, not physical oil or native brush"},
        "budget": {"model_call_ceiling": 2, "actual_token_usage": "unknown"},
        "gates": ["source dimensions and hash", "source pixels used as underpainting",
                  "restrained delta", "height and receipt hashes", "four ROI visual checks"],
    }
    if receipt:
        keys = ("output_sha256", "changed_fraction", "mean_abs_rgb_change",
                "p95_abs_rgb_change", "reference_pixels_used_as_underpainting", "real_brush")
        compact["render"] = {k: receipt[k] for k in keys if k in receipt}
    packet = ("# Create Studio 3.4 · reference-faithful execution\n"
              + json.dumps(compact, ensure_ascii=False, separators=(",", ":")) + "\n")
    (out / "execution-context.md").write_text(packet, encoding="utf-8")
    report = {"route": compact["route"],
              "compact_utf8_bytes": len(packet.encode("utf-8")),
              "compact_characters": len(packet),
              "actual_token_reduction": None,
              "measurement_scope": "stored instruction packet only. Host/system prompts, image tokens, tool outputs and generated tokens are excluded.",
              "skill_sha256": _sha(Path(__file__).resolve().parent.parent / "SKILL.md"),
              "engine_sha256": _sha(HERE / "reference_faithful.py")}
    (out / "context-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_paint(args) -> int:
    t0 = time.perf_counter()
    out = Path(args.out)
    p = ReferenceFaithfulPainter(args.source, args.seed,
                                 clean_overlay=args.clean_overlay, fidelity=args.fidelity)
    p.paint(water_marks=args.water, plant_marks=args.plant, flower_marks=args.flower)
    rec = p.save(out)
    rec.update({"engine_sha256": _sha(HERE / "reference_faithful.py"),
                "elapsed_seconds": round(time.perf_counter() - t0, 4)})
    (out / "render-receipt.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rec, ensure_ascii=False))
    return 0


def cmd_qa(args) -> int:
    root = Path(args.out)
    receipt = json.loads((root / "render-receipt.json").read_text(encoding="utf-8"))
    src = _image(root / "source-reference.png")
    base = _image(root / "reference-underpainting.png")
    painting = _image(root / "painting.png")
    height = Image.open(root / "height.png")
    h, w = src.shape[:2]
    if args.expect:
        ew, eh = map(int, args.expect.lower().split("x"))
        assert (w, h) == (ew, eh), (w, h, args.expect)
    assert list(receipt.get("source_dimensions", [w, h])) == [w, h]
    assert base.shape == src.shape == painting.shape
    assert base.dtype == np.uint8 and painting.dtype == np.uint8
    assert np.array_equal(src, base), "faithful underpainting changed source pixels"
    assert digest(root / "painting.png") == receipt["output_sha256"]
    assert digest(root / "height.png") == receipt["height_sha256"]
    assert height.size == (w, h) and height.mode == "I;16"
    delta = np.abs(painting.astype(np.int16) - base.astype(np.int16)).astype(np.float32)
    changed = np.any(delta > 1, axis=2)
    assert float(changed.mean()) < 0.12
    assert float(delta.mean()) < 8.0
    regions = {
        "top": (0, 0, w, round(h * 230 / 1536)),
        "right_middle": (round(w * 500 / 1155), round(h * 300 / 1536), w, round(h * 850 / 1536)),
        "open_water": (round(w * 100 / 1155), round(h * 430 / 1536), round(w * 820 / 1155), round(h * 1030 / 1536)),
        "foreground": (0, round(h * 1000 / 1536), w, h),
    }
    region_stats = {}
    for name, (x0, y0, x1, y1) in regions.items():
        d = delta[y0:y1, x0:x1]
        region_stats[name] = {"mean_abs_rgb": round(float(d.mean()), 4),
                              "changed_fraction": round(float(np.any(d > 1, axis=2).mean()), 6)}
        assert float(d.mean()) < 10.0, (name, float(d.mean()))
    result = {
        "status": "TECHNICAL_PASS",
        "source_pixels_locked": True,
        "reference_underpainting_exact": True,
        "receipt_output_hash_valid": True,
        "height_hash_valid": True,
        "global_changed_fraction": round(float(changed.mean()), 6),
        "global_mean_abs_rgb": round(float(delta.mean()), 4),
        "regions": region_stats,
        "artistic_status": "USER_REVIEW_PENDING",
    }
    (root / "qa.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _synthetic_reference(path: Path) -> None:
    """小图自测：渐变 + 绿/粉色块，覆盖 water/green/flower 三类采样。"""
    w, h = 180, 240
    yy = np.linspace(0, 1, h)[:, None]
    xx = np.linspace(0, 1, w)[None, :]
    arr = np.zeros((h, w, 3), dtype=np.float32)
    arr[..., 0] = 70 + 120 * xx + 20 * yy
    arr[..., 1] = 90 + 90 * yy
    arr[..., 2] = 150 + 70 * (1 - xx)
    arr[40:110, 20:120] = (40, 150, 60)      # green mass
    arr[150:210, 60:150] = (230, 120, 90)     # warm flower mass
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(path)


def cmd_selftest(args) -> int:
    tmp = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="painting-ref-faithful-"))
    tmp.mkdir(parents=True, exist_ok=True)
    ref = tmp / "reference.png"
    _synthetic_reference(ref)
    a = ReferenceFaithfulPainter(ref, 340507, False, .86).paint(120, 80, 20).save(tmp / "a")
    b = ReferenceFaithfulPainter(ref, 340507, False, .86).paint(120, 80, 20).save(tmp / "b")
    assert a["output_sha256"] == b["output_sha256"]
    im = np.asarray(Image.open(tmp / "a" / "painting.png"))
    src = np.asarray(Image.open(ref).convert("RGB"))
    assert im.shape == src.shape and im.dtype == np.uint8
    assert a["changed_fraction"] < .80 and a["mean_abs_rgb_change"] < 18
    assert a["removed_overlay_pixels"] == 0 and not a["clean_social_overlay"]
    assert a["reference_pixels_used_as_underpainting"]
    assert digest(tmp / "a" / "height.png") == a["height_sha256"]

    # The release gate must exercise the same QA thresholds as the public
    # qa command, rather than accepting only the looser smoke-test limits.
    qa_a = cmd_qa(argparse.Namespace(out=str(tmp / "a"), expect="180x240"))
    qa_b = cmd_qa(argparse.Namespace(out=str(tmp / "b"), expect="180x240"))
    assert qa_a == 0 and qa_b == 0
    print("REFERENCE_FAITHFUL_SKILL_OK deterministic, source composition locked, "
          "release QA thresholds passed, source overlay preserved, material height")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="painting-studio 3.4 reference-faithful CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("context", help="生成精简执行包")
    p.add_argument("out")
    p.add_argument("--source", required=True)
    p.add_argument("--final")
    p.set_defaults(fn=cmd_context)

    p = sub.add_parser("paint", help="锁定参考底稿 + 数字笔触")
    p.add_argument("source")
    p.add_argument("out")
    p.add_argument("seed", nargs="?", type=int, default=DEFAULTS["seed"])
    p.add_argument("fidelity", nargs="?", type=float, default=DEFAULTS["fidelity"])
    p.add_argument("--water", type=int, default=DEFAULTS["water_marks"])
    p.add_argument("--plant", type=int, default=DEFAULTS["plant_marks"])
    p.add_argument("--flower", type=int, default=DEFAULTS["flower_marks"])
    p.add_argument("--clean-overlay", action="store_true")
    p.set_defaults(fn=cmd_paint)

    p = sub.add_parser("qa", help="技术 QA")
    p.add_argument("out")
    p.add_argument("--expect", help="期望尺寸，如 1155x1536")
    p.set_defaults(fn=cmd_qa)

    p = sub.add_parser("selftest", help="小图自测")
    p.add_argument("--workdir")
    p.set_defaults(fn=cmd_selftest)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
