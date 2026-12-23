#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""reference_25d_run.py — painting-studio 3.5 2.5D 参考材质路线 CLI。

用法（$S = <SKILL_DIR>\\scripts）：
  python $S\\reference_25d_run.py paint 参考图.webp OUT
  python $S\\reference_25d_run.py qa OUT
  python $S\\reference_25d_run.py selftest

路线：参考图 = 锁定 albedo；只跑一次本地 2.5D 材质 pass
(height → normals → subtle grazing light → pigment grain)。
real_brush=false —— 不是物理油画，也不是原生笔刷；不调用图像模型。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
RENDER = HERE / "render_25d_oil.py"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _blur(arr: np.ndarray) -> np.ndarray:
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(8))
    return np.asarray(im).astype(np.float32)


def _measure(out: Path) -> dict:
    out = Path(out)
    receipt = json.loads((out / "render-receipt.json").read_text(encoding="utf-8"))
    src = Image.open(out / "examples" / "reference.webp").convert("RGB")
    painting = Image.open(out / "painting.png").convert("RGB")
    height = Image.open(out / "height.png")
    s = np.asarray(src).astype(np.float32)
    p = np.asarray(painting).astype(np.float32)
    d = np.abs(p - s)
    changed = float(np.mean(np.any(d > 2, axis=2)))
    h = np.asarray(height)
    return {
        "size": list(src.size),
        "changed_fraction": round(changed, 6),
        "changed_fraction_over_2_levels": round(changed, 6),
        "mean_abs_rgb": round(float(d.mean()), 4),
        "p95_abs_rgb": round(float(np.percentile(d, 95)), 4),
        "max_abs_rgb": round(float(d.max()), 4),
        "correlation": round(float(np.corrcoef(s.ravel(), p.ravel())[0, 1]), 6),
        "lowpass_correlation": round(float(np.corrcoef(_blur(s).ravel(), _blur(p).ravel())[0, 1]), 6),
        "height_stats": {"min": int(h.min()), "max": int(h.max()),
                         "mean": round(float(h.mean()), 2), "std": round(float(h.std()), 2)},
        "receipt": receipt,
    }


def _qa(out: Path) -> dict:
    out = Path(out)
    m = _measure(out)
    receipt = m["receipt"]
    source_size = m["size"]
    checks = {
        "size_matches_source": list(receipt.get("size", [])) == source_size,
        "source_hash_valid": receipt.get("source_sha256") == _sha(out / "examples" / "reference.webp"),
        "output_hash_valid": receipt.get("output_sha256") == _sha(out / "painting.png"),
        "mean_abs_rgb_ok": m["mean_abs_rgb"] <= 3.0,
        "p95_abs_rgb_ok": m["p95_abs_rgb"] <= 8.0,
        "max_abs_rgb_ok": m["max_abs_rgb"] <= 20.0,
        "correlation_ok": m["correlation"] >= 0.995,
        "lowpass_correlation_ok": m["lowpass_correlation"] >= 0.999,
        "changed_fraction_ok": 0.05 <= m["changed_fraction"] <= 0.60,
        "height_nonconstant": m["height_stats"]["std"] > 0,
        "real_brush_false": receipt.get("real_brush") is False,
        "token_model_calls_zero": receipt.get("token_model_calls") == 0,
    }
    result = {
        "status": "TECHNICAL_PASS" if all(checks.values()) else "TECHNICAL_FAIL",
        "route": "Create Studio 3.5 2.5D reference-faithful",
        "source_sha256": receipt.get("source_sha256"),
        "output_sha256": receipt.get("output_sha256"),
        "height_sha256": _sha(out / "height.png"),
        "size": m["size"],
        "changed_fraction": m["changed_fraction"],
        "changed_fraction_over_2_levels": m["changed_fraction_over_2_levels"],
        "mean_abs_rgb": m["mean_abs_rgb"],
        "p95_abs_rgb": m["p95_abs_rgb"],
        "max_abs_rgb": m["max_abs_rgb"],
        "correlation": m["correlation"],
        "lowpass_correlation": m["lowpass_correlation"],
        "height_stats": m["height_stats"],
        "checks": checks,
        "artistic_status": "USER_REVIEW_PENDING",
        "real_brush": False,
        "token_model_calls": 0,
        "actual_token_usage": "unknown",
    }
    (out / "qa.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def cmd_paint(args) -> int:
    source = Path(args.source)
    out = Path(args.out)
    (out / "examples").mkdir(parents=True, exist_ok=True)
    dest = out / "examples" / "reference.webp"
    if source.resolve() != dest.resolve():
        shutil.copyfile(source, dest)
    render_cmd = [sys.executable, str(RENDER)]
    if args.config:
        render_cmd += ["--config", str(Path(args.config).resolve())]
    r = subprocess.run(render_cmd, cwd=str(out),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stderr or r.stdout, file=sys.stderr)
        return r.returncode
    print(r.stdout)
    result = _qa(out)
    print(json.dumps({"status": result["status"], "changed_fraction": result["changed_fraction"],
                      "mean_abs_rgb": result["mean_abs_rgb"], "artistic_status": result["artistic_status"]},
                     ensure_ascii=False))
    return 0 if result["status"] == "TECHNICAL_PASS" else 1


def cmd_qa(args) -> int:
    result = _qa(Path(args.out))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "TECHNICAL_PASS" else 1


def _synthetic(path: Path) -> None:
    w, h = 180, 240
    yy = np.linspace(0, 1, h)[:, None]
    xx = np.linspace(0, 1, w)[None, :]
    arr = np.zeros((h, w, 3), dtype=np.float32)
    arr[..., 0] = 70 + 120 * xx + 20 * yy
    arr[..., 1] = 90 + 90 * yy
    arr[..., 2] = 150 + 70 * (1 - xx)
    arr[40:110, 20:120] = (40, 150, 60)
    arr[150:210, 60:150] = (230, 120, 90)
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(path)


def cmd_selftest(args) -> int:
    tmp = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="painting-ref-25d-"))
    tmp.mkdir(parents=True, exist_ok=True)
    src = tmp / "reference.png"
    _synthetic(src)
    outs = []
    for name in ("a", "b"):
        out = tmp / name
        (out / "examples").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out / "examples" / "reference.webp")
        r = subprocess.run([sys.executable, str(RENDER)], cwd=str(out),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert r.returncode == 0, r.stderr
        outs.append(out)
    ra = json.loads((outs[0] / "render-receipt.json").read_text(encoding="utf-8"))
    rb = json.loads((outs[1] / "render-receipt.json").read_text(encoding="utf-8"))
    assert ra["output_sha256"] == rb["output_sha256"]
    assert Image.open(outs[0] / "painting.png").size == Image.open(src).size
    assert Image.open(outs[0] / "height.png").size == Image.open(src).size
    qa_a = _qa(outs[0])
    qa_b = _qa(outs[1])
    assert qa_a["status"] == "TECHNICAL_PASS", qa_a
    assert qa_b["status"] == "TECHNICAL_PASS", qa_b
    assert qa_a["size"] == [180, 240] and qa_b["size"] == [180, 240]

    # Verify optional material overrides are accepted and recorded in the receipt.
    config = tmp / "material.json"
    config.write_text(json.dumps({"blend": 0.10}), encoding="utf-8")
    configured = tmp / "configured"
    (configured / "examples").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, configured / "examples" / "reference.webp")
    rc = subprocess.run([sys.executable, str(RENDER), "--config", str(config)], cwd=str(configured),
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert rc.returncode == 0, rc.stderr
    configured_receipt = json.loads((configured / "render-receipt.json").read_text(encoding="utf-8"))
    assert configured_receipt["parameters"]["blend"] == 0.10
    assert configured_receipt["config_path"] == str(config.resolve())
    assert ra["real_brush"] is False and ra["token_model_calls"] == 0
    assert ra["changed_fraction_over_2_levels"] > 0
    print("REFERENCE_25D_SKILL_OK deterministic, albedo locked, material relief, generalized QA valid")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="painting-studio 3.5 reference-25d CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("paint", help="锁定 albedo + 本地 2.5D 材质 pass")
    p.add_argument("source"); p.add_argument("out")
    p.add_argument("--config", help="可选 JSON 材质参数覆盖；默认参数保持不变")
    p.set_defaults(fn=cmd_paint)
    p = sub.add_parser("qa", help="技术 QA")
    p.add_argument("out"); p.set_defaults(fn=cmd_qa)
    p = sub.add_parser("selftest", help="小图自测")
    p.add_argument("--workdir"); p.set_defaults(fn=cmd_selftest)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
