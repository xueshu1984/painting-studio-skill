"""固定作品评审表：技术通过和审美通过分开，脚本不代判审美。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

TECHNICAL = [
    ("T1", "SVG 真矢量与分层", "至少 3 层，且没有 <image>/base64 位图"),
    ("T2", "真实笔刷笔触", "strokes.json 来自 native-paint，笔触和图层非空"),
    ("T3", "真实画布与 SVG 保真", "brush_fidelity 平均 RGB < 8，最差 32×32 区域 < 12"),
    ("T4", "浏览器画板 E2E", "qa/e2e-report.json 全部通过"),
    ("T5", "作画前三张小稿", "studies/value.png、color.png、edge.png 与 design-sheet.json 存在"),
    ("T6", "参考分析与锚点", "reference-analysis.json 或自设 anchors.json 存在，锚点未失败"),
    ("T7", "风格卡", "style-card.md 已生成"),
    ("T8", "客观 QA", "qa/report.json status=ok"),
]
AESTHETIC = [
    ("A1", "焦点与主次", "第一眼先看哪里，焦点是否唯一"),
    ("A2", "明度结构", "亮/中/暗三大块是否成立，暗部是否透气"),
    ("A3", "色彩关系", "主色、辅色、点缀色和冷暖是否服务光位"),
    ("A4", "边缘控制", "焦点硬边，非焦点是否主动虚化"),
    ("A5", "笔触节奏", "大小笔、方向、起收笔是否有节奏"),
    ("A6", "形体与空间", "前中后景、透视、遮挡是否可信"),
    ("A7", "材质与媒介", "笔触和质感是否像所选媒介"),
    ("A8", "留白与构图", "是否有呼吸，画面边缘是否主动裁切"),
    ("A9", "叙事与情绪", "画面是否传达明确情绪或主题"),
    ("A10", "完成度与克制", "细节是否集中在焦点，是否不过度修饰"),
]


def _read(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default
    except Exception:
        return default


def _item(item_id, name, status, detail):
    return dict(id=item_id, name=name, status=status, detail=detail)


def evaluate(workdir):
    work = Path(workdir).resolve()
    report = _read(work / "qa" / "report.json", {}) or {}
    e2e = _read(work / "qa" / "e2e-report.json", {}) or {}
    strokes = _read(work / "strokes.json", {}) or {}
    design = _read(work / "design-sheet.json", {}) or {}
    ref = _read(work / "reference-analysis.json", {}) or {}
    anchors = _read(work / "anchors.json", {}) or {}

    technical = []
    structure = report.get("structure") or {}
    layers = len(structure.get("layers") or [])
    findings = [f.get("code") for f in report.get("findings") or []]
    technical.append(_item("T1", TECHNICAL[0][1], "pass" if layers >= 3 and "FALSE_VECTOR" not in findings else "fail",
                           f"图层 {layers}，假矢量 {'有' if 'FALSE_VECTOR' in findings else '无'}"))
    real_strokes = strokes.get("source") == "native-paint" and len(strokes.get("strokes") or []) > 0
    technical.append(_item("T2", TECHNICAL[1][1], "pass" if real_strokes else "fail",
                           f"来源 {strokes.get('source', '缺失')}，笔触 {len(strokes.get('strokes') or [])}"))
    fidelity = report.get("brush_fidelity") or {}
    if fidelity:
        good = fidelity.get("mean_rgb_error", 99) < 8 and fidelity.get("worst_tile_error", 99) < 12
        technical.append(_item("T3", TECHNICAL[2][1], "pass" if good else "fail", str(fidelity)))
    else:
        technical.append(_item("T3", TECHNICAL[2][1], "unknown", "缺少 brush_fidelity"))
    technical.append(_item("T4", TECHNICAL[3][1], "pass" if e2e.get("ok") else "fail" if e2e else "unknown",
                           f"{e2e.get('passed', 0)}/{e2e.get('total', 0)}"))
    study_files = [work / "studies" / f"{name}.png" for name in ("value", "color", "edge")]
    study_ok = design and all(path.is_file() for path in study_files)
    technical.append(_item("T5", TECHNICAL[4][1], "pass" if study_ok else "fail",
                           "三张存在" if study_ok else "缺少作画前小稿"))
    drift = (report.get("anchor_drift") or {}).get("verdict")
    anchor_ok = bool(ref or anchors) and drift != "FAIL"
    technical.append(_item("T6", TECHNICAL[5][1], "pass" if anchor_ok else "unknown" if not (ref or anchors) else "fail",
                           f"锚点 {drift or '未测'}"))
    card = work / "style-card.md"
    technical.append(_item("T7", TECHNICAL[6][1], "pass" if card.is_file() and card.stat().st_size > 0 else "fail",
                           "已生成" if card.is_file() else "缺失"))
    technical.append(_item("T8", TECHNICAL[7][1], "pass" if report.get("status") == "ok" else "fail" if report else "unknown",
                           f"status={report.get('status', '缺失')} errors={report.get('errors', '—')}"))

    previous = _read(work / "qa" / "review.json", {}) or {}
    saved = {item["id"]: item for item in previous.get("aesthetic", {}).get("items", [])}
    aesthetic = []
    for item_id, name, detail in AESTHETIC:
        old = saved.get(item_id, {})
        aesthetic.append(dict(id=item_id, name=name, detail=detail,
                              status=old.get("status", "pending"), note=old.get("note", "")))
    tech_status = "fail" if any(i["status"] == "fail" for i in technical) else \
        "incomplete" if any(i["status"] == "unknown" for i in technical) else "pass"
    states = [i["status"] for i in aesthetic]
    aes_status = "fail" if "fail" in states else "pass" if all(s == "pass" for s in states) else "pending"
    return dict(workdir=str(work), generated=time.strftime("%Y-%m-%d %H:%M:%S"),
                technical=dict(status=tech_status, items=technical),
                aesthetic=dict(status=aes_status, items=aesthetic),
                deliverable=(tech_status == "pass" and aes_status == "pass"),
                note="技术通过不等于审美通过；审美项必须由人确认。")


def write_report(review, workdir):
    work = Path(workdir)
    qa = work / "qa"
    qa.mkdir(parents=True, exist_ok=True)
    (qa / "review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 作品评审表", "", f"- 作品：`{review['workdir']}`",
             f"- 技术：**{review['technical']['status']}**",
             f"- 审美：**{review['aesthetic']['status']}**",
             f"- 可交付：**{'是' if review['deliverable'] else '否（需完成技术 + 人工审美）'}**", "",
             "## 技术检查", "", "| 编号 | 检查 | 状态 | 证据 |", "|---|---|---|---|"]
    for item in review["technical"]["items"]:
        lines.append(f"| {item['id']} | {item['name']} | {item['status']} | {item['detail']} |")
    lines += ["", "## 审美评审（人工确认）", "", "| 编号 | 条目 | 状态 | 说明 |", "|---|---|---|---|"]
    for item in review["aesthetic"]["items"]:
        lines.append(f"| {item['id']} | {item['name']} | {item['status']} | {item['note'] or item['detail']} |")
    lines += ["", "确认命令：`python scripts/run.py review --workdir <目录> --confirm A1=pass --note \"说明\"`", ""]
    (qa / "review.md").write_text("\n".join(lines), encoding="utf-8")
    return review


def confirm(workdir, values, note=""):
    work = Path(workdir).resolve()
    review = evaluate(work)
    by_id = {item["id"]: item for item in review["aesthetic"]["items"]}
    for raw in values or []:
        if "=" not in raw:
            raise ValueError(f"确认格式应为 A1=pass|fail|pending：{raw}")
        item_id, status = raw.split("=", 1)
        status = status.strip().lower()
        if item_id not in by_id or status not in ("pass", "fail", "pending"):
            raise ValueError(f"无效确认：{raw}")
        by_id[item_id]["status"] = status
        if note:
            by_id[item_id]["note"] = note
    states = [item["status"] for item in review["aesthetic"]["items"]]
    review["aesthetic"]["status"] = "fail" if "fail" in states else "pass" if all(s == "pass" for s in states) else "pending"
    review["deliverable"] = review["technical"]["status"] == "pass" and review["aesthetic"]["status"] == "pass"
    return write_report(review, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--confirm", action="append", default=[])
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    result = confirm(args.workdir, args.confirm, args.note) if args.confirm else write_report(evaluate(args.workdir), args.workdir)
    print(json.dumps({"technical": result["technical"]["status"], "aesthetic": result["aesthetic"]["status"],
                      "deliverable": result["deliverable"]}, ensure_ascii=False))
