#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""board_server.py — 实时画板服务（painting-studio 的「给你看」那一半）。

只依赖标准库 http.server，不装任何东西。提供：
  GET  /                       画板页面（board.html）
  GET  /api/state              当前阶段、笔数、图层、闸门、状态
  GET  /api/strokes            全量笔触（回放用）
  GET  /api/artwork.svg?upto=N 第 N 笔时的画面（画板逐笔重放）
  GET  /api/reference          参考图（洋葱皮 / 并排）
  GET  /api/feedback           已收到的批注
  POST /api/feedback           写入批注（Ryan 的意见落盘成 feedback.json）
  GET  /api/health             存活检查（脚本等待用）

设计约定：
- 服务只读作品目录里的文件，唯一可写的是 feedback.json。
- 端口被占自动 +1，最多试 20 个；启动后打印一行 JSON（含 url/port）供脚本解析。
- 所有响应带 no-store，避免 Chrome 缓存导致"看不到最新一笔"。
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
BOARD_HTML = os.path.join(SKILL_ROOT, "board.html")

STATE = {
    "workdir": None,
    "artwork": "artwork.svg",
    "strokes": "strokes.json",
    "state": "state.json",
    "reference": "reference.jpg",
    "feedback": "feedback.json",
    "started": time.strftime("%Y-%m-%d %H:%M:%S"),
}


def _p(rel):
    return os.path.join(STATE["workdir"], rel)


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _feedback_list():
    p = _p(STATE["feedback"])
    if not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _append_feedback(item):
    items = _feedback_list()
    items.append(item)
    with open(_p(STATE["feedback"]), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    return items


def artwork_at(upto):
    """用笔触 JSON 重建第 N 笔的画面（与最终交付同一渲染函数，避免两套逻辑漂移）。"""
    sys.path.insert(0, HERE)
    import brush_engine as BE
    sp = _p(STATE["strokes"])
    status = _p(STATE["state"])
    if os.path.isfile(status) and json.loads(_read_text(status)).get("mode") == "native-paint":
        ap = _p(STATE["artwork"])
        return _read_text(ap) if os.path.isfile(ap) else "<svg xmlns='http://www.w3.org/2000/svg'/>"
    if not os.path.exists(sp):
        ap = _p(STATE["artwork"])
        return _read_text(ap) if os.path.exists(ap) else "<svg xmlns='http://www.w3.org/2000/svg'/>"
    c = BE.Canvas.from_strokes(sp)
    return c.build_svg(upto=upto)


class Handler(BaseHTTPRequestHandler):
    server_version = "PaintingStudioBoard/1.0"

    def log_message(self, fmt, *args):  # 静音：日志写文件即可，不刷屏
        pass

    # ---------- 工具 ----------
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("Access-Control-Allow-Origin", "*")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    # ---------- GET ----------
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = u.path

        if path in ("/", "/index.html", "/board"):
            if not os.path.exists(BOARD_HTML):
                return self._send(500, "board.html 缺失", "text/plain; charset=utf-8")
            return self._send(200, _read_bytes(BOARD_HTML),
                              "text/html; charset=utf-8")

        if path == "/api/health":
            return self._json(dict(ok=True, workdir=STATE["workdir"],
                                   started=STATE["started"]))

        if path == "/api/state":
            p = _p(STATE["state"])
            if os.path.exists(p):
                try:
                    return self._json(json.loads(_read_text(p)))
                except Exception as e:
                    return self._json(dict(error=f"state.json 解析失败: {e}"), 500)
            return self._json(dict(status="waiting", note="state.json 尚未生成"))

        if path == "/api/strokes":
            p = _p(STATE["strokes"])
            state_path = _p(STATE["state"])
            if os.path.isfile(state_path):
                state = json.loads(_read_text(state_path))
                if state.get("mode") == "native-paint":
                    run = state["run"]
                    if len(run) == 32 and all(ch in "0123456789abcdef" for ch in run):
                        p = _p(os.path.join("paint-runs", run, "strokes.json"))
            if not os.path.exists(p):
                return self._json(dict(strokes=[], layers=[], note="尚未落盘"))
            try:
                return self._json(json.loads(_read_text(p)))
            except Exception as e:
                return self._json(dict(error=str(e)), 500)

        if path == "/api/artwork.svg":
            upto = q.get("upto", [None])[0]
            try:
                svg = artwork_at(int(upto) if upto not in (None, "", "all") else None)
            except Exception as e:
                return self._json(dict(error=f"重建失败: {e}"), 500)
            return self._send(200, svg, "image/svg+xml; charset=utf-8")

        if path == "/api/paint-frame":
            run = q.get("run", [""])[0]
            count = q.get("count", [""])[0]
            if len(run) != 32 or any(ch not in "0123456789abcdef" for ch in run):
                return self._json(dict(error="invalid run"), 400)
            if not count.isascii() or not count.isdecimal():
                return self._json(dict(error="invalid stroke count"), 400)
            frame = _p(os.path.join("paint-runs", run, f"frame-{count}.png"))
            if not os.path.isfile(frame):
                return self._json(dict(error="frame not found"), 404)
            return self._send(200, _read_bytes(frame), "image/png")

        if path == "/api/reference":
            for cand in ("reference.jpg", "reference.png", "reference.webp"):
                p = _p(cand)
                if os.path.exists(p):
                    ct = mimetypes.guess_type(p)[0] or "image/jpeg"
                    return self._send(200, _read_bytes(p), ct)
            # 没有参考图是正常状态（自设蓝本作品），返回 204 而不是 404，
            # 避免浏览器控制台刷错误、也让画板能明确区分"没有"与"出错"。
            return self._send(204, b"", "text/plain; charset=utf-8")

        if path == "/api/feedback":
            return self._json(_feedback_list())

        if path == "/api/files":
            out = []
            wd = STATE["workdir"]
            for root, dirs, files in os.walk(wd):
                dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
                for fn in files:
                    full = os.path.join(root, fn)
                    out.append(dict(path=os.path.relpath(full, wd).replace("\\", "/"),
                                    size=os.path.getsize(full)))
            return self._json(sorted(out, key=lambda x: x["path"]))

        if path.startswith("/raw/"):
            rel = path[len("/raw/"):]
            full = os.path.normpath(os.path.join(STATE["workdir"], rel))
            if not full.startswith(os.path.normpath(STATE["workdir"])) or not os.path.exists(full):
                return self._json(dict(error="not found"), 404)
            ct = mimetypes.guess_type(full)[0] or "application/octet-stream"
            return self._send(200, _read_bytes(full), ct)

        return self._json(dict(error="unknown route", path=path), 404)

    # ---------- POST ----------
    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return self._json(dict(error="body 不是合法 JSON"), 400)

        if u.path == "/api/feedback":
            text = (data.get("text") or "").strip()
            if not text:
                return self._json(dict(error="批注内容为空"), 400)
            item = dict(
                id=f"fb-{int(time.time()*1000)}",
                at=time.strftime("%Y-%m-%d %H:%M:%S"),
                text=text,
                target=data.get("target") or "",
                severity=data.get("severity") or "意见",
                stage=data.get("stage") or "",
                stroke=data.get("stroke"),
                handled=False,
            )
            items = _append_feedback(item)
            return self._json(dict(ok=True, count=len(items), item=item))

        if u.path == "/api/feedback/handled":
            fid = data.get("id")
            items = _feedback_list()
            hit = 0
            for it in items:
                if it.get("id") == fid:
                    it["handled"] = True
                    it["handled_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                    hit += 1
            with open(_p(STATE["feedback"]), "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            return self._json(dict(ok=bool(hit), hit=hit))

        return self._json(dict(error="unknown route"), 404)


def free_port(start=8765, tries=20):
    for p in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError(f"{start}-{start+tries} 都被占用")


def serve(workdir, port=None, open_browser=False, block=True):
    STATE["workdir"] = os.path.abspath(workdir)
    os.makedirs(STATE["workdir"], exist_ok=True)
    port = port or free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    url = f"http://127.0.0.1:{port}/"
    print(json.dumps(dict(url=url, port=port, workdir=STATE["workdir"]), ensure_ascii=False),
          flush=True)
    if open_browser:
        threading.Thread(target=_open, args=(url,), daemon=True).start()
    if block:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\n画板已停止", flush=True)
        finally:
            srv.server_close()
    return srv, url


def _open(url):
    import webbrowser
    for exe in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(exe):
            try:
                import subprocess
                subprocess.Popen([exe, "--new-window", url])
                return
            except Exception:
                pass
    webbrowser.open(url)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    serve(a.workdir, a.port, a.open)
