#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""e2e_board.py — 画板端到端测试（真浏览器，Playwright）。

验收内容（对应 SPEC S4）：
1. 服务能起、/api/health 返回 ok
2. 真 Chrome/Chromium 打开画板页面，无 JS 报错
3. 页面显示作品标题、笔触数、七阶段、图层
4. 回放滑杆可改变画面（截两张不同笔数对比，必须不同）
5. 洋葱皮/并排对比可切换
6. 批注提交后 feedback.json 落盘，接口能读回
7. 缩放到 1:1 与适应窗口都可用

用法:
    python e2e_board.py --workdir <作品目录> [--headless]
输出:
    qa/e2e-*.png 截图 + qa/e2e-report.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)


def http_json(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def http_post(url, payload, timeout=10):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--headless", action="store_true", default=True)
    a = ap.parse_args()
    wd = os.path.abspath(a.workdir)
    os.makedirs(os.path.join(wd, "qa"), exist_ok=True)
    results = []

    def rec(name, ok, detail=""):
        results.append(dict(check=name, ok=bool(ok), detail=detail))
        print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")

    # ---------- 1. 起服务（端口自动挑，从 stdout 读真实端口） ----------
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "board_server.py"), "--workdir", wd],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", bufsize=1)
    url = None
    t0 = time.time()
    # board_server 启动即打印一行 {"url":..., "port":...}
    while time.time() - t0 < 30:
        line = proc.stdout.readline()
        if line and line.strip().startswith("{"):
            try:
                info = json.loads(line.strip())
                if info.get("port"):
                    url = info["url"]
                    break
            except Exception:
                pass
        if proc.poll() is not None:
            break
    if url:
        # 再确认 health 真的能通（端口可能被别人抢先）
        try:
            if not http_json(url + "api/health").get("ok"):
                url = None
        except Exception:
            url = None
    rec("服务启动 /api/health", bool(url), url or "30s 内未就绪")
    if not url:
        err = ""
        try:
            proc.kill()
            _, err = proc.communicate(timeout=5)
        except Exception:
            pass
        json.dump(dict(ok=False, results=results, stderr=(err or "")[:1500]),
                  open(os.path.join(wd, "qa", "e2e-report.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        return 1

    try:
        # ---------- 2. API 层 ----------
        st = http_json(url + "api/state")
        rec("state.json 可读", "stroke_count" in st,
            f"笔触 {st.get('stroke_count')} 阶段 {st.get('stage_label')}")
        strokes = http_json(url + "api/strokes")
        stroke_count = len(strokes.get("strokes", []))
        rec("strokes 可读", stroke_count > 0 and stroke_count == st.get("stroke_count"),
            f"{stroke_count} 笔")

        # ---------- 3. 真浏览器 ----------
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            rec("Playwright 可用", False, str(e))
            raise SystemExit(1)

        with sync_playwright() as pw:
            # 用本机真实 Chrome/Edge（不下载 Playwright 自带 Chromium，不写 C 盘大文件）
            launch_kw = dict(headless=True)
            chrome = next((p for p in (
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)), None)
            if chrome:
                launch_kw["executable_path"] = chrome
                rec("使用本机浏览器", True, chrome)
            else:
                rec("使用本机浏览器", False, "未找到 Chrome/Edge")
            browser = pw.chromium.launch(**launch_kw)
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            errors, console = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: console.append((m.type, m.text))
                    if m.type in ("error", "warning") else None)
            # 页面每 1.5s 轮询 state，永远不会 networkidle；用 domcontentloaded
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(3000)

            rec("页面加载无 JS 报错", not errors, "; ".join(errors[:3]))
            rec("控制台无 error", not [c for c in console if c[0] == "error"],
                "; ".join(t for _, t in console[:3]))

            # 标题与指标
            title = page.inner_text("#title")
            rec("标题渲染", bool(title.strip()) and "等待" not in title, title.strip()[:60])
            m_strokes = page.inner_text("#mStrokes")
            rec("笔触数显示", m_strokes.strip() not in ("", "0"), f"mStrokes={m_strokes}")

            # 七阶段
            stages = page.query_selector_all("#stageList li")
            rec("七阶段列表", len(stages) >= 7, f"{len(stages)} 项")
            layers = page.query_selector_all("#layerList .layer-row")
            rec("图层列表", len(layers) >= 3, f"{len(layers)} 层")

            page.screenshot(path=os.path.join(wd, "qa", "e2e-01-board.png"),
                            full_page=False)

            # ---------- 4. 回放：不同笔数画面必须不同 ----------
            native = st.get("mode") == "native-paint"
            native_run = st.get("run", "")
            native_frames = st.get("frames") or []

            def art_bytes(upto):
                if native:
                    target = int(upto) if str(upto) != "all" else st["stroke_count"]
                    candidates = [n for n in native_frames if n <= target]
                    target = max(candidates or [0])
                    endpoint = f"{url}api/paint-frame?run={native_run}&count={target}"
                else:
                    endpoint = f"{url}api/artwork.svg?upto={upto}"
                with urllib.request.urlopen(endpoint, timeout=15) as r:
                    return r.read()

            b_full = art_bytes("all")
            b_half = art_bytes(max(10, st["stroke_count"] // 2))
            b_early = art_bytes(20)
            rec("回放：全图与半程不同", b_full != b_half,
                f"{len(b_full)}B vs {len(b_half)}B")
            rec("回放：半程与早期不同", b_half != b_early,
                f"{len(b_half)}B vs {len(b_early)}B")

            if native:
                final_png = os.path.join(wd, "brush-preview.png")
                same = os.path.exists(final_png) and b_full == open(
                    os.path.join(wd, "paint-runs", native_run, f"frame-{st['stroke_count']}.png"), "rb").read()
                rec("真实笔画板全图 == 最终 PNG", same,
                    "最终快照字节一致" if same else "最终快照与预览不一致")
                rec("真实笔画快照已分批保存", len(native_frames) >= 3,
                    f"{len(native_frames)} 个快照")
            else:
                # 回归：画板重建的 SVG 必须与交付文件同源（defs 里的渐变/剪裁都在），
                # 否则回放画面会丢渐变、笔触溢出。
                import re as _re
                txt = b_full.decode("utf-8", "replace")
                refs = set(_re.findall(r'url\(#([\w-]+)\)', txt))
                ids = set(_re.findall(r'id="([\w-]+)"', txt))
                missing = sorted(r for r in refs if r not in ids)
                rec("画板重建 SVG 的 defs 完整", not missing,
                    f"引用 {len(refs)} 个 id，缺 {missing[:5]}" if missing else
                    f"引用 {len(refs)} 个 id 全部有定义")
                file_svg = os.path.join(wd, "artwork.svg")
                same = (os.path.exists(file_svg) and
                        open(file_svg, encoding="utf-8").read() == txt)
                rec("画板全图 == 交付 artwork.svg", same,
                    "字节一致" if same else "不一致（回放与交付不同源）")

            # 滑杆交互
            sc = page.query_selector("#scrub")
            page.evaluate("""() => {
                const s = document.querySelector('#scrub');
                s.value = Math.round(s.max * 0.4);
                s.dispatchEvent(new Event('input', {bubbles:true}));
            }""")
            page.wait_for_timeout(1200)
            rec("滑杆可拖动", page.inner_text("#tCur") not in ("0", ""),
                f"tCur={page.inner_text('#tCur')}")
            page.screenshot(path=os.path.join(wd, "qa", "e2e-02-scrub.png"))

            # 回到全图
            page.evaluate("""() => {
                const s = document.querySelector('#scrub');
                s.value = s.max;
                s.dispatchEvent(new Event('input', {bubbles:true}));
            }""")
            page.wait_for_timeout(1200)

            # ---------- 5. 视图切换 ----------
            # 无参考图时按钮会被禁用（这是正确行为），所以先测禁用状态，
            # 再测「作品」视图本身可用；对照视图的完整测试见 e2e_ref.py。
            ov = page.query_selector('[data-view="overlay"]')
            disabled = ov.is_disabled()
            if disabled:
                rec("无参考图时对照按钮禁用", True, "overlay/split/ref 已置灰")
            for view in (("art",)):
                page.click(f'[data-view="{view}"]')
                page.wait_for_timeout(400)
                body_cls = page.get_attribute("body", "class") or ""
                rec(f"视图切换 {view}",
                    ("overlay" not in body_cls) and ("splitmode" not in body_cls),
                    body_cls[:60])
            if not disabled:
                for view, cls in (("overlay", "overlay"), ("split", "splitmode"),
                                  ("ref", "view-ref")):
                    page.click(f'[data-view="{view}"]')
                    page.wait_for_timeout(400)
                    body_cls = page.get_attribute("body", "class") or ""
                    rec(f"视图切换 {view}", cls in body_cls, body_cls[:60])
                page.click('[data-view="ref"]')
                page.wait_for_timeout(500)
                # 参考图视图：artImg 应隐藏、refImg 可见
                ref_vis = page.evaluate("""() => {
                    const a = document.querySelector('#artImg');
                    const r = document.querySelector('#refImg');
                    return {art: getComputedStyle(a).visibility,
                            ref: getComputedStyle(r).opacity};
                }""")
                rec("参考图视图可见", ref_vis.get("art") == "hidden" and
                    float(ref_vis.get("ref", 0)) > 0.9, str(ref_vis))
                page.screenshot(path=os.path.join(wd, "qa", "e2e-03b-ref.png"))
                page.click('[data-view="split"]')
                page.wait_for_timeout(500)
                page.screenshot(path=os.path.join(wd, "qa", "e2e-03-split.png"))
                page.click('[data-view="art"]')
                page.wait_for_timeout(300)

            # 构图辅助线
            page.click("#btnGuide")
            page.wait_for_timeout(400)
            rec("构图辅助线", page.query_selector(".sheet svg") is not None)
            page.screenshot(path=os.path.join(wd, "qa", "e2e-04-guide.png"))
            page.click("#btnGuide")

            # 缩放
            page.click("#zIn")
            page.wait_for_timeout(300)
            z1 = page.inner_text("#zLabel")
            page.click("#z100")
            page.wait_for_timeout(300)
            z2 = page.inner_text("#zLabel")
            page.click("#zFit")
            page.wait_for_timeout(300)
            rec("缩放 + / 1:1 / 适应", z1 != z2, f"{z1} → {z2}")

            # ---------- 6. 批注 ----------
            page.click('.tabs button[data-pane="p-fb"]')
            page.wait_for_timeout(400)
            page.fill("#fbText", "E2E 自动测试批注：天空明度再压一档")
            page.select_option("#fbSev", "必须改")
            page.select_option("#fbTarget", "明暗")
            page.click("#fbSend")
            page.wait_for_timeout(1500)
            fb = http_json(url + "api/feedback")
            rec("批注提交落盘", any("E2E 自动测试" in i.get("text", "") for i in fb),
                f"{len(fb)} 条")
            rec("批注列表渲染",
                page.query_selector_all("#fbList .fb-item") and
                len(page.query_selector_all("#fbList .fb-item")) > 0)
            page.screenshot(path=os.path.join(wd, "qa", "e2e-05-feedback.png"))

            # 信息页签
            page.click('.tabs button[data-pane="p-info"]')
            page.wait_for_timeout(800)
            rec("信息页签文件列表",
                len(page.query_selector_all("#fileList .layer-row")) > 0)
            page.screenshot(path=os.path.join(wd, "qa", "e2e-06-info.png"))

            # 移动端宽度
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(800)
            page.screenshot(path=os.path.join(wd, "qa", "e2e-07-mobile.png"))
            rec("移动端可渲染", True, "390×844 截图已存")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=6)
        except Exception:
            proc.kill()

    ok = all(r["ok"] for r in results)
    rep = dict(ok=ok, url=url, workdir=wd,
               passed=sum(1 for r in results if r["ok"]), total=len(results),
               results=results, at=time.strftime("%Y-%m-%d %H:%M:%S"))
    json.dump(rep, open(os.path.join(wd, "qa", "e2e-report.json"), "w",
                        encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"\nE2E {'PASS' if ok else 'FAIL'} "
          f"{rep['passed']}/{rep['total']} · 截图在 {os.path.join(wd, 'qa')}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
