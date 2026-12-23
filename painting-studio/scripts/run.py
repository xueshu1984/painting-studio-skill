#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""run.py — painting-studio 统一入口。

子命令：
  selftest                       技能自检（文件齐全 + 引擎能出图 + QA 能跑）
  init <slug> [--title] [--size WxH] [--media] [--ref 图片]
                                 在 <PROJECTS>\\<slug> 建作品目录并读画拆解
  analyze <图片> [--workdir]     只做读画拆解
  board [--workdir] [--port] [--open]
                                 启动实时画板（默认打开 Chrome）
  qa [--workdir]                 验收，产出 qa/report.json + report.html
  style [--workdir] [--update]   生成/更新风格卡与演化日志
  feedback [--workdir]           读回画板批注（AI 每轮开工先看）
  status [--workdir]             一句话报进度
  demo [--workdir]               端到端试点：7 阶段画一幅并全程落盘
  reference-faithful <args>      3.4 参考忠实路线（转 reference_faithful_run.py）
  reference-25d <args>           3.5 2.5D 参考材质路线（转 reference_25d_run.py）
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

REQUIRED = [
    "SKILL.md", "board.html",
    "scripts/brush_engine.py", "scripts/reference_analyzer.py",
    "scripts/board_server.py", "scripts/painting_qa.py", "scripts/style_card.py",
    "scripts/run.py", "scripts/demo_lake.py", "scripts/e2e_board.py",
    "scripts/route_task.py",
    "scripts/local_tools.py", "scripts/brush_backends.py",
    "scripts/mypaint_native.py", "scripts/paint_pipeline.py", "scripts/gimp_backend.py",
    "scripts/krita_backend.py", "scripts/extensions.py", "scripts/accumulate.py", "scripts/stroke_planner.py",
    "scripts/design_sheet.py", "scripts/review_rubric.py", "scripts/compare_runs.py",
    "scripts/force_calibration.py", "scripts/bench_brushes.py",
    "references/foundation.md", "references/reference-analysis.md",
    "references/media-pencil-ink.md", "references/media-watercolor.md",
    "references/media-paint.md", "references/media-print-deco.md",
    "references/svg-technique.md", "references/workflow.md",
    "references/qa.md", "references/board-protocol.md",
    "references/local-tools.md", "references/style-development.md",
    "references/pitfalls.md", "references/prompt-to-picture.md",
    "references/media-more.md", "references/brush-backends.md",
    "references/first-principles.md", "references/accumulation.md", "references/extensions.md",
    "references/reference-faithful.md",
    "scripts/reference_faithful.py", "scripts/reference_faithful_run.py",
    "references/reference-25d.md",
    "scripts/render_25d_oil.py", "scripts/reference_25d_run.py",
    "templates/style-card.md", "templates/reference-report.md",
    "styles/evolution.md",
]

STAGES = [
    ("s1-read", "读画拆解", "①"),
    ("s2-plan", "构图与色板", "①"),
    ("s3-draft", "起草大形", ""),
    ("s4-mass", "铺大关系", ""),
    ("s5-color", "铺色", ""),
    ("s6-model", "笔触塑造", "②"),
    ("s7-finish", "细节收尾", "③"),
]


def _p(*a):
    return os.path.join(SKILL_ROOT, *a)


def cmd_selftest(args):
    ok = True
    print("== 文件检查 ==")
    for rel in REQUIRED:
        p = _p(rel)
        exists = os.path.exists(p)
        size = os.path.getsize(p) if exists else 0
        print(f"  {'OK ' if exists else 'MISS'} {rel} ({size}B)")
        ok = ok and exists
    print("== 引擎检查 ==")
    tmp = args.workdir or os.path.join(os.environ.get("TEMP", "."), "painting-selftest")
    os.makedirs(tmp, exist_ok=True)
    svg = os.path.join(tmp, "engine.svg")
    r = subprocess.run([sys.executable, _p("scripts", "brush_engine.py"),
                        "--selftest", "--out", svg],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("  brush_engine:", (r.stdout or r.stderr).strip()[:200])
    ok = ok and r.returncode == 0 and os.path.exists(svg)
    print("== QA 检查 ==")
    q = subprocess.run([sys.executable, _p("scripts", "painting_qa.py"), svg,
                        "--workdir", tmp, "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("  painting_qa:", (q.stdout or q.stderr).strip()[:400])
    # A report file alone is not a passing QA result.  painting_qa.py returns
    # non-zero for NO_RENDER and other hard failures; propagate that signal so
    # selftest cannot print PASS while the report says fail.
    qa_ok = q.returncode == 0 and os.path.exists(os.path.join(tmp, "qa", "report.json"))
    ok = ok and qa_ok
    print(f"\nS1 {'PASS' if ok else 'FAIL'} · 自检产物在 {tmp}")
    return 0 if ok else 1


def cmd_route(args):
    """Route a task before loading medium-specific painting instructions."""
    import route_task
    result = route_task.route(args.text)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_selftest_all(args):
    """Run the core smoke test plus every maintained reference route."""
    commands = [
        ("core", [sys.executable, _p("scripts", "run.py"), "selftest"]),
        ("reference-faithful", [sys.executable, _p("scripts", "reference_faithful_run.py"), "selftest"]),
        ("reference-25d", [sys.executable, _p("scripts", "reference_25d_run.py"), "selftest"]),
        ("task-router", [sys.executable, _p("scripts", "route_task.py"), "--selftest"]),
        ("render-evidence", [sys.executable, _p("tests", "test_render_qa.py")]),
    ]
    overall = True
    for name, command in commands:
        if name == "core" and args.workdir:
            command += ["--workdir", args.workdir]
        print(f"== {name} selftest ==")
        result = subprocess.run(command, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        output = (result.stdout or result.stderr).strip()
        if output:
            print(output)
        print(f"{name}: {'PASS' if result.returncode == 0 else 'FAIL'}")
        overall = overall and result.returncode == 0
    return 0 if overall else 1


def _project_dir(slug):
    """Return a usable default project path without requiring a placeholder.
    
    PAINTING_PROJECTS can point to a shared project root; otherwise keep projects
    inside the current working directory so the command is portable on Windows,
    macOS, and Linux.
    """
    root = os.environ.get("PAINTING_PROJECTS")
    if root:
        root = os.path.expanduser(root)
    else:
        root = os.path.join(os.getcwd(), "projects")
    return os.path.join(root, slug)


def cmd_init(args):
    slug = args.slug
    wd = args.workdir or _project_dir(slug)
    os.makedirs(wd, exist_ok=True)
    for sub in ("qa", "refs"):
        os.makedirs(os.path.join(wd, sub), exist_ok=True)
    w, h = (args.size or "900x600").lower().split("x")
    # 创作阶段：临摹(copy) / 变体(variation) / 原创(original)——写进元数据，风格卡会记录
    mode = args.mode or ("copy" if args.ref else "original")
    meta = dict(slug=slug, title=args.title or slug, width=int(w), height=int(h),
                media=args.media or "gouache", mode=mode,
                assumptions=args.assume or "",
                created=time.strftime("%Y-%m-%d %H:%M:%S"))
    with open(os.path.join(wd, "artwork.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(json.dumps(dict(workdir=wd, **meta), ensure_ascii=False))
    if args.ref:
        dst = os.path.join(wd, "reference" + os.path.splitext(args.ref)[1].lower())
        import shutil
        shutil.copyfile(args.ref, dst)
        r = subprocess.run([sys.executable, _p("scripts", "reference_analyzer.py"),
                            dst, "--out-dir", wd, "--colors", str(args.colors)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        print((r.stdout or r.stderr).strip()[:600])
    return 0


def cmd_analyze(args):
    wd = args.workdir or os.path.dirname(os.path.abspath(args.image))
    r = subprocess.run([sys.executable, _p("scripts", "reference_analyzer.py"),
                        args.image, "--out-dir", wd, "--colors", str(args.colors)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    print((r.stdout or r.stderr).strip()[:2000])
    return r.returncode


def cmd_board(args):
    wd = args.workdir or _guess_workdir()
    if not wd:
        print("找不到作品目录，请用 --workdir 指定", file=sys.stderr)
        return 2
    cmd = [sys.executable, _p("scripts", "board_server.py"), "--workdir", wd]
    if args.port:
        cmd += ["--port", str(args.port)]
    if args.open:
        cmd.append("--open")
    print(f"画板启动中… 目录 {wd}", file=sys.stderr)
    return subprocess.call(cmd)


def cmd_qa(args):
    wd = args.workdir or _guess_workdir()
    if not wd:
        print("找不到作品目录，请用 --workdir 指定", file=sys.stderr)
        return 2
    svg = os.path.join(wd, "artwork.svg")
    if not os.path.exists(svg):
        print(f"缺 {svg}", file=sys.stderr)
        return 2
    ref = None
    for c in ("reference.jpg", "reference.png", "reference.webp"):
        if os.path.exists(os.path.join(wd, c)):
            ref = os.path.join(wd, c)
            break
    cmd = [sys.executable, _p("scripts", "painting_qa.py"), svg, "--workdir", wd]
    if ref:
        cmd += ["--ref", ref]
    return subprocess.call(cmd)


def cmd_style(args):
    wd = args.workdir or _guess_workdir()
    cmd = [sys.executable, _p("scripts", "style_card.py"), "--workdir", wd or "."]
    if args.update:
        cmd.append("--update")
    return subprocess.call(cmd)


def cmd_feedback(args):
    wd = args.workdir or _guess_workdir()
    p = os.path.join(wd or ".", "feedback.json")
    if not os.path.exists(p):
        print(json.dumps(dict(feedback=[], note="还没有批注"), ensure_ascii=False))
        return 0
    items = json.load(open(p, encoding="utf-8"))
    pending = [i for i in items if not i.get("handled")]
    print(json.dumps(dict(total=len(items), pending=len(pending), items=pending),
                     ensure_ascii=False, indent=2))
    return 0


def cmd_status(args):
    wd = args.workdir or _guess_workdir()
    if not wd:
        print("没有活动作品目录")
        return 2
    sp = os.path.join(wd, "state.json")
    if not os.path.exists(sp):
        print(f"{wd}: 尚未开始作画")
        return 0
    s = json.load(open(sp, encoding="utf-8"))
    print(f"{s.get('title')} · {s.get('media')} · {s.get('width')}×{s.get('height')}")
    print(f"阶段 {s.get('stage_label') or '—'} · 笔触 {s.get('stroke_count')} · "
          f"图层 {s.get('layer_count')} · 闸门 {s.get('gate') or '—'} · {s.get('status')}")
    return 0


def cmd_doctor(args):
    """本地绘图软件/工具体检（真实检测，不写任何文件）。"""
    import local_tools as LT
    r = LT.doctor()
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("== 本地工具 ==")
        for k, v in r["tools"].items():
            mark = "OK " if v["installed"] else "MISS"
            print(f"  {mark} {k:12s} {v.get('version') or v.get('note') or ''}")
        print("== Python 模块 ==")
        print("  " + "  ".join(f"{k}:{'OK' if v else 'MISS'}" for k, v in r["python"].items()))
        print("总体:", "OK" if r["ok"] else "有缺失")
    return 0 if r["ok"] else 1


def cmd_gate(args):
    """记录/查看闸门审批（①读画 ②大关系 ③成品）。写回 state.json 的 gates。"""
    wd = args.workdir or _guess_workdir()
    if not wd:
        print("找不到作品目录，请用 --workdir 指定", file=sys.stderr)
        return 2
    sp = os.path.join(wd, "state.json")
    st = {}
    if os.path.exists(sp):
        try:
            st = json.load(open(sp, encoding="utf-8"))
        except Exception:
            st = {}
    gates = dict(st.get("gates") or {})
    if args.approve:
        g = str(args.approve)
        gates[g] = dict(approved=True, note=args.note or "",
                        at=time.strftime("%Y-%m-%d %H:%M:%S"))
        st["gates"] = gates
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)
    print(json.dumps(dict(workdir=wd, gates=gates), ensure_ascii=False, indent=2))
    return 0


def _guess_workdir():
    """按最近修改猜活动作品：优先 cwd，其次最近改过 state.json 的项目。"""
    if os.path.exists(os.path.join(os.getcwd(), "state.json")) or \
       os.path.exists(os.path.join(os.getcwd(), "artwork.svg")):
        return os.getcwd()
    base = os.environ.get("PAINTING_PROJECTS")
    if base:
        base = os.path.expanduser(base)
    else:
        base = os.path.join(os.getcwd(), "projects")
    if not os.path.isdir(base):
        return None
    best, best_t = None, 0
    for d in os.listdir(base):
        p = os.path.join(base, d, "state.json")
        if os.path.exists(p):
            t = os.path.getmtime(p)
            if t > best_t:
                best, best_t = os.path.join(base, d), t
    return best


def cmd_demo(args):
    """端到端试点：调用 demo_lake.py 按 7 阶段真实画一幅《暮色湖山》。"""
    wd = args.workdir or os.path.join(os.environ.get("TEMP", "."), "painting-demo")
    os.makedirs(wd, exist_ok=True)
    cmd = [sys.executable, _p("scripts", "demo_lake.py"), "--workdir", wd]
    if args.size:
        try:
            w, h = args.size.lower().split("x")
            cmd += ["--width", str(int(w)), "--height", str(int(h))]
        except Exception:
            pass
    return subprocess.call(cmd)


def cmd_paint(args):
    from pathlib import Path
    from paint_pipeline import paint, read_json

    try:
        workdir = Path(args.workdir).resolve()
        if not workdir.is_dir():
            raise ValueError(f"请先用 init 创建作品目录：{workdir}")
        job = read_json(Path(args.job))
        if job is None:
            raise ValueError(f"找不到作画单：{args.job}")
        result = paint(workdir, job, through=args.through, batch=args.batch,
                       min_layers=args.min_layers, skip_studies=args.skip_studies)
    except (RuntimeError, ValueError, KeyError, OSError) as error:
        print(f"作画失败：{error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="painting-studio 统一入口")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("selftest"); s.add_argument("--workdir"); s.set_defaults(fn=cmd_selftest)
    s = sub.add_parser("selftest-all", help="运行核心、3.4 和 3.5 全部自测")
    s.add_argument("--workdir"); s.set_defaults(fn=cmd_selftest_all)
    s = sub.add_parser("route", help="按媒介和任务类型选择专用绘画路线")
    s.add_argument("text"); s.set_defaults(fn=cmd_route)
    s = sub.add_parser("init")
    s.add_argument("slug"); s.add_argument("--title"); s.add_argument("--size", default="900x600")
    s.add_argument("--media", default="gouache"); s.add_argument("--ref")
    s.add_argument("--mode", choices=["copy", "variation", "original"], default=None)
    s.add_argument("--assume", default="", help="prompt 转译时补的假设，写进 artwork.json")
    s.add_argument("--colors", type=int, default=8); s.add_argument("--workdir")
    s.set_defaults(fn=cmd_init)
    s = sub.add_parser("doctor"); s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_doctor)
    s = sub.add_parser("gate"); s.add_argument("--workdir"); s.add_argument("--approve", type=int,
        choices=[1, 2, 3], default=None); s.add_argument("--note", default="")
    s.set_defaults(fn=cmd_gate)
    s = sub.add_parser("analyze"); s.add_argument("image"); s.add_argument("--workdir")
    s.add_argument("--colors", type=int, default=8); s.set_defaults(fn=cmd_analyze)
    s = sub.add_parser("board"); s.add_argument("--workdir"); s.add_argument("--port", type=int)
    s.add_argument("--open", action="store_true", default=True); s.set_defaults(fn=cmd_board)
    s = sub.add_parser("qa"); s.add_argument("--workdir"); s.set_defaults(fn=cmd_qa)
    s = sub.add_parser("style"); s.add_argument("--workdir"); s.add_argument("--update", action="store_true")
    s.set_defaults(fn=cmd_style)
    s = sub.add_parser("feedback"); s.add_argument("--workdir"); s.set_defaults(fn=cmd_feedback)
    s = sub.add_parser("status"); s.add_argument("--workdir"); s.set_defaults(fn=cmd_status)
    s = sub.add_parser("demo"); s.add_argument("--workdir")
    s.add_argument("--size"); s.set_defaults(fn=cmd_demo)
    s = sub.add_parser("paint", help="用真实软件笔刷分层作画")
    s.add_argument("job"); s.add_argument("--workdir", required=True)
    s.add_argument("--through", type=int, help="画到指定图层并暂停")
    s.add_argument("--batch", type=int, default=25, help="MyPaint 画板的快照笔数间隔")
    s.add_argument("--min-layers", type=int, default=3, help="最少图层数（默认 3；creative-studio 路由可降到 1）")
    s.add_argument("--skip-studies", action="store_true", help="跳过三张小稿硬门槛（默认不跳过）")
    s.set_defaults(fn=cmd_paint)
    s = sub.add_parser("extensions", help="盘点绘画软件扩展与底层接口")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_extensions)
    s = sub.add_parser("accumulate", help="把作品经验/审美/素材/工具写入积累库")
    s.add_argument("--workdir", required=True)
    s.set_defaults(fn=cmd_accumulate)
    s = sub.add_parser("plan", help="从区域与笔势生成真实笔刷作画单")
    s.add_argument("spec"); s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_plan)
    s = sub.add_parser("studies", help="生成明度/色彩/边缘三张作画前小稿")
    s.add_argument("--workdir", required=True); s.add_argument("--image")
    s.set_defaults(fn=cmd_studies)
    s = sub.add_parser("review", help="生成技术/审美分离的固定评审表")
    s.add_argument("--workdir", required=True)
    s.add_argument("--confirm", action="append", default=[], help="人工确认审美项，如 A1=pass")
    s.add_argument("--note", default="")
    s.set_defaults(fn=cmd_review)
    s = sub.add_parser("compare", help="同一参考的临摹/变体/原创对照测试")
    s.add_argument("--reference", required=True); s.add_argument("--workdir", required=True)
    s.add_argument("--size", default="320x420")
    s.add_argument("--token-file", help="可选：从客户端导出的 token 用量 JSON")
    s.set_defaults(fn=cmd_compare)
    s = sub.add_parser("reference-faithful", help="3.4 参考忠实路线：锁定底稿 + 数字笔触（转 reference_faithful_run.py）")
    s.add_argument("args", nargs=argparse.REMAINDER)
    s.set_defaults(fn=cmd_reference_faithful)
    s = sub.add_parser("reference-25d", help="3.5 2.5D 参考材质路线（转 reference_25d_run.py）")
    s.add_argument("args", nargs=argparse.REMAINDER)
    s.set_defaults(fn=cmd_reference_25d)
    a = ap.parse_args()
    sys.exit(a.fn(a))


def cmd_extensions(args):
    import extensions
    data = extensions.write_inventory()
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else
          f"Krita {data['krita']['python_plugins']} 插件 / {len(data['krita']['bundles'])} 资源包；"
          f"GIMP {data['gimp']['plugins']} 插件 / {data['gimp']['brushes']} 笔刷；"
          f"MyPaint {data['mypaint']['brushes']} 笔刷；已写入 knowledge/tools.md")
    return 0


def cmd_accumulate(args):
    import accumulate
    print(json.dumps(accumulate.record(args.workdir), ensure_ascii=False, indent=2))
    return 0


def cmd_plan(args):
    import stroke_planner
    source = Path(args.spec)
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    job = stroke_planner.make_job(json.loads(source.read_text(encoding="utf-8")))
    target.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(dict(layers=len(job["layers"]), strokes=sum(len(layer["strokes"]) for layer in job["layers"])), ensure_ascii=False))
    return 0


def cmd_studies(args):
    import design_sheet
    print(json.dumps(design_sheet.generate(args.workdir, args.image), ensure_ascii=False, indent=2))
    return 0


def cmd_review(args):
    import review_rubric
    result = review_rubric.confirm(args.workdir, args.confirm, args.note) if args.confirm else \
        review_rubric.write_report(review_rubric.evaluate(args.workdir), args.workdir)
    print(json.dumps({"technical": result["technical"]["status"], "aesthetic": result["aesthetic"]["status"],
                      "deliverable": result["deliverable"]}, ensure_ascii=False))
    return 0 if result["technical"]["status"] == "pass" else 1


def cmd_compare(args):
    import compare_runs
    width, height = map(int, args.size.lower().split("x"))
    result = compare_runs.run(args.reference, args.workdir, width, height, args.token_file)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if all(item.get("ok") for item in result.get("modes", {}).values()) else 1


def cmd_reference_faithful(args):
    import subprocess
    r = subprocess.run([sys.executable, _p("scripts", "reference_faithful_run.py"), *args.args])
    return r.returncode


def cmd_reference_25d(args):
    import subprocess
    r = subprocess.run([sys.executable, _p("scripts", "reference_25d_run.py"), *args.args])
    return r.returncode


if __name__ == "__main__":
    main()
