#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Task router for painting-studio.

This is routing, not rendering. It chooses a medium-specific contract before
OpenCode loads the long painting instructions.
"""
from __future__ import annotations

import argparse
import json
import re
from typing import Any

ROUTES = {
    "reference-faithful": {
        "mode": "digital_reference_locked",
        "match": ("严格忠实", "参考忠实", "锁定底稿", "只加笔触", "不要改变原图", "reference-faithful"),
        "skill_files": ("references/reference-faithful.md",),
        "backend": "reference_faithful_run.py",
        "qa": "reference-faithful technical QA + user ROI review",
    },
    "reference-25d": {
        "mode": "digital_material_relief",
        "match": ("2.5d", "2.5d材质", "材质起伏", "height map", "高度图", "relief"),
        "skill_files": ("references/reference-25d.md",),
        "backend": "reference_25d_run.py",
        "qa": "reference-25d technical QA + user ROI review",
    },
    "print-pattern": {
        "mode": "production_pattern",
        "match": ("纹样", "花型", "循环", "无缝", "印花", "repeat", "seamless", "textile"),
        "skill_files": ("references/media-print-deco.md", "references/qa.md"),
        "backend": "brush_engine.py + pattern/seam QA",
        "qa": "repeat seam, print color, source fidelity, production proof",
    },
    "line-drawing": {
        "mode": "real_brush_line",
        "match": ("素描", "铅笔", "炭笔", "钢笔", "圆珠笔", "白描", "线稿", "速写", "sketch", "line art", "ink drawing", "pen and ink"),
        "skill_files": ("references/media-pencil-ink.md", "references/brush-backends.md"),
        "backend": "MyPaint/GIMP line brush",
        "qa": "stroke direction, pressure rhythm, line hierarchy, layer replay",
    },
    "watercolor-ink": {
        "mode": "real_brush_transparent",
        "match": ("水彩", "水墨", "写意", "工笔", "watercolor", "ink wash"),
        "skill_files": ("references/media-watercolor.md", "references/brush-backends.md"),
        "backend": "MyPaint/GIMP wet brush",
        "qa": "wash edges, transparency, paper grain, value structure",
    },
    "paint": {
        "mode": "real_brush_opaque",
        "match": ("油画", "厚涂", "水粉", "丙烯", "点彩", "oil", "gouache", "acrylic", "impasto", "pointillism"),
        "skill_files": ("references/media-paint.md", "references/brush-backends.md"),
        "backend": "MyPaint/GIMP paint brush",
        "qa": "material hierarchy, stroke rhythm, value/color structure, layer replay",
    },
    "flat-illustration": {
        "mode": "vector_flat",
        "match": ("扁平插画", "装饰画", "flat illustration", "vector illustration"),
        "skill_files": ("references/svg-technique.md", "references/workflow.md"),
        "backend": "brush_engine.py / SVG",
        "qa": "geometry, palette, hierarchy, SVG structure",
    },
}

DEFAULT_ROUTE = "paint"


def _has(text: str, phrase: str) -> bool:
    if phrase.isascii():
        return re.search(r"(?<![A-Za-z0-9])" + re.escape(phrase) + r"(?![A-Za-z0-9])",
                         text, re.IGNORECASE) is not None
    return phrase.casefold() in text.casefold()


def route(text: str) -> dict[str, Any]:
    source = text.strip()
    if not source:
        raise ValueError("task text cannot be empty")

    ordered = ("reference-faithful", "reference-25d", "print-pattern",
               "watercolor-ink", "line-drawing", "paint", "flat-illustration")
    matches = []
    for route_id in ordered:
        spec = ROUTES[route_id]
        hits = [p for p in spec["match"] if _has(source, p)]
        if hits:
            matches.append((route_id, spec, hits))

    if not matches:
        spec = ROUTES[DEFAULT_ROUTE]
        return {
            "route": DEFAULT_ROUTE,
            "mode": spec["mode"],
            "matched_terms": [],
            "ambiguous": False,
            "skill_files": list(spec["skill_files"]),
            "backend": spec["backend"],
            "qa_contract": spec["qa"],
            "reason": "no specific route keyword; use paint as a conservative default",
            "load_policy": "ask for medium/reference intent before loading optional routes",
        }

    # Explicit reference operations describe the requested deliverable;
    # a medium keyword may describe the source, not a second operation.
    # Pattern production and two competing reference operations stay ambiguous.
    operation_ids = {"reference-faithful", "reference-25d"}
    operations = [m for m in matches if m[0] in operation_ids]
    medium_hints = {}
    if len(operations) == 1 and not any(m[0] == "print-pattern" for m in matches):
        medium_hints = {m[0]: m[2] for m in matches if m[0] not in operation_ids}
        matches = operations

    if len(matches) > 1:
        return {
            "route": "ambiguous",
            "ambiguous": True,
            "candidates": [route_id for route_id, _, _ in matches],
            "matched_terms": {route_id: hits for route_id, _, hits in matches},
            "preferred_by_precedence": matches[0][0],
            "reason": "multiple painting contracts matched; do not silently choose one",
            "required_decision": "choose one route explicitly before loading references or rendering",
            "load_policy": "load no route-specific skill until the ambiguity is resolved",
        }

    route_id, spec, hits = matches[0]
    result = {
        "route": route_id,
        "mode": spec["mode"],
        "matched_terms": hits,
        "medium_hints": medium_hints,
        "ambiguous": False,
        "skill_files": list(spec["skill_files"]),
        "backend": spec["backend"],
        "qa_contract": spec["qa"],
        "reason": "specific task/medium keywords matched",
        "load_policy": "load only listed skill files first; expand references after analysis",
    }
    if route_id == "reference-faithful":
        result["warning"] = "PNG + height-map route; do not apply real-brush SVG iron rules. Current digital brush simulation models oil-like marks; verify medium fit before rendering."
    elif route_id == "reference-25d":
        result["warning"] = "digital oil-like relief route; real_brush=false; verify medium fit, artistic review remains human"
    elif route_id == "print-pattern":
        result["warning"] = "faithful retouch and repeat redraw are separate production decisions"
    return result


def selftest() -> int:
    cases = {
        "严格忠实复刻这张参考图": "reference-faithful",
        "严格忠实复刻这张水彩参考图": "reference-faithful",
        "给这张油画照片加 2.5D 材质，构图不变": "reference-25d",
        "给这幅蓝莲花增加2.5D材质起伏": "reference-25d",
        "做一个可循环的印花花型": "print-pattern",
        "铅笔素描，强调线条": "line-drawing",
        "透明水彩风景": "watercolor-ink",
        "ink wash landscape": "watercolor-ink",
        "厚涂油画": "paint",
        "扁平插画": "flat-illustration",
    }
    for text, expected in cases.items():
        actual = route(text)["route"]
        assert actual == expected, (text, expected, actual)
        assert route(text)["ambiguous"] is False

    assert route("严格忠实复刻这张水彩参考图")["medium_hints"] == {"watercolor-ink": ["水彩"]}
    assert route("foil illustration")["matched_terms"] == []
    conflicts = {
        "水彩线稿": {"watercolor-ink", "line-drawing"},
        "油画印花": {"print-pattern", "paint"},
        "参考忠实 2.5D": {"reference-faithful", "reference-25d"},
    }
    for text, expected in conflicts.items():
        result = route(text)
        assert result["route"] == "ambiguous" and result["ambiguous"] is True
        assert set(result["candidates"]) == expected, (text, result)
        assert result["required_decision"]

    print("TASK_ROUTER_OK medium-specific routing, precedence, and ambiguity guard valid")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Route a painting task to a medium-specific skill contract")
    ap.add_argument("text", nargs="?")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.text:
        ap.error("provide task text or --selftest")
    result = route(args.text)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result["ambiguous"]:
        print("ambiguous: " + ", ".join(result["candidates"]))
    else:
        print(f"{result['route']} · {result['backend']} · {result['qa_contract']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
