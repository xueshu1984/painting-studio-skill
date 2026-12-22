"""Paint PNG layers in Krita's native canvas using process-local tablet events.

This backend uses the Krita 5 Windows distribution and its bundled Python/Qt.
Kritarunner uses its own resource cache. Its painting preferences are temporary,
and the worker window runs on a Windows desktop that is never made active.
"""

import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid


KRITA_BIN = Path(r"H:\Apps\Krita\bin")
DEFAULT_BRUSH = "b) Basic-5 Size"
TIMEOUT_SECONDS = 60


def _number(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Krita coordinates, size, opacity and pressure must be finite")
    return value


def _fraction(value):
    value = _number(value)
    if not 0.0 <= value <= 1.0:
        raise ValueError("Krita opacity and pressure must be between 0 and 1")
    return value


def _stroke(spec):
    points = spec["pts"]
    if not points:
        raise ValueError("Krita strokes need at least one point")
    pressure = spec.get("pressure", 1.0)
    first, last = pressure if isinstance(pressure, (list, tuple)) else (pressure, pressure)
    first, last = _fraction(first), _fraction(last)
    count = max(1, len(points) - 1)
    normalized = []
    for index, point in enumerate(points):
        if len(point) not in (2, 3):
            raise ValueError("Krita points must be [x, y] or [x, y, pressure]")
        force = _fraction(point[2]) if len(point) == 3 else first + (last - first) * index / count
        normalized.append((_number(point[0]), _number(point[1]), force))
    size = _number(spec.get("size", 20))
    if size <= 0:
        raise ValueError("Krita brush size must be positive")
    return dict(pts=normalized, brush=spec.get("brush", DEFAULT_BRUSH),
                size=size, color=spec.get("color", "#1a1a1a"),
                opacity=_fraction(spec.get("opacity", 1.0)))


def run_krita(job):
    """Run one Krita job and publish its PNG only after all strokes paint pixels.

    Pressure is a scalar, a start/end pair, or a value on each point. Use exact
    Krita preset names. Strokes that leave the paint layer unchanged fail the job.
    """
    started = time.perf_counter()
    count = 0
    out = os.fspath(job["out"])
    staged = None
    try:
        if os.name != "nt" or not (KRITA_BIN / "kritarunner.exe").is_file():
            raise RuntimeError(f"Krita script runner was not found in {KRITA_BIN}")
        width, height = int(job["width"]), int(job["height"])
        if width <= 0 or height <= 0:
            raise ValueError("Krita canvas dimensions must be positive")
        target = Path(out).absolute()
        if target.suffix.lower() != ".png":
            raise ValueError("Krita output must be a PNG path")
        strokes = [_stroke(spec) for spec in job.get("strokes", [])]
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_root = Path(tempfile.gettempdir()) / "opencode"
        if not temp_root.is_dir():
            temp_root = Path(tempfile.gettempdir())
        with tempfile.TemporaryDirectory(prefix="painting-krita-", dir=temp_root) as directory:
            workspace = Path(directory)
            with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".png", delete=False) as stream:
                staged = Path(stream.name)
            payload = workspace / "job.json"
            payload.write_text(json.dumps(dict(width=width, height=height,
                                               background=job.get("background"), strokes=strokes,
                                               staged=os.fspath(staged))), encoding="utf-8")
            code = _launch_worker(workspace, payload)
            receipt = workspace / "receipt.json"
            if not receipt.is_file():
                raise RuntimeError(f"Krita worker ended without a receipt (Windows exit {code:#x})")
            result = json.loads(receipt.read_text(encoding="utf-8"))
            count = result["strokes_done"]
            if code or not result["ok"] or count != len(strokes):
                raise RuntimeError(result.get("error", f"Krita worker ended with Windows exit {code:#x}"))
            if staged.stat().st_size < 33:
                raise RuntimeError("Krita returned an empty PNG")
            os.replace(staged, target)
        return dict(ok=True, out=out, strokes_done=count, wall_sec=round(time.perf_counter() - started, 3))
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
        return dict(ok=False, out=out, strokes_done=count, wall_sec=round(time.perf_counter() - started, 3),
                    error=str(exc))
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def _launch_worker(workspace, payload):
    import ctypes as ct
    from ctypes import wintypes as win

    class StartupInfo(ct.Structure):
        _fields_ = [
            ("cb", win.DWORD), ("reserved", win.LPWSTR), ("desktop", win.LPWSTR),
            ("title", win.LPWSTR), ("x", win.DWORD), ("y", win.DWORD),
            ("width", win.DWORD), ("height", win.DWORD), ("columns", win.DWORD),
            ("rows", win.DWORD), ("fill", win.DWORD), ("flags", win.DWORD),
            ("show", win.WORD), ("reserved_size", win.WORD), ("reserved_data", ct.c_void_p),
            ("stdin", win.HANDLE), ("stdout", win.HANDLE), ("stderr", win.HANDLE),
        ]

    class ProcessInfo(ct.Structure):
        _fields_ = [("process", win.HANDLE), ("thread", win.HANDLE), ("pid", win.DWORD), ("tid", win.DWORD)]

    user = ct.WinDLL("user32", use_last_error=True)
    system = ct.WinDLL("kernel32", use_last_error=True)
    user.CreateDesktopW.argtypes = [win.LPCWSTR, win.LPCWSTR, ct.c_void_p, win.DWORD, win.DWORD, ct.c_void_p]
    user.CreateDesktopW.restype = win.HANDLE
    user.CloseDesktop.argtypes = [win.HANDLE]
    system.CreateProcessW.argtypes = [win.LPCWSTR, win.LPWSTR, ct.c_void_p, ct.c_void_p, win.BOOL,
                                      win.DWORD, ct.c_void_p, win.LPCWSTR,
                                      ct.POINTER(StartupInfo), ct.POINTER(ProcessInfo)]
    system.CreateProcessW.restype = win.BOOL
    system.GetExitCodeProcess.argtypes = [win.HANDLE, ct.POINTER(win.DWORD)]
    system.WaitForSingleObject.argtypes = [win.HANDLE, win.DWORD]
    system.WaitForSingleObject.restype = win.DWORD
    system.TerminateProcess.argtypes = [win.HANDLE, win.UINT]
    system.CloseHandle.argtypes = [win.HANDLE]

    runner = KRITA_BIN / "kritarunner.exe"
    # kritarunner 的 -s 不是 Python 模块搜索，而是脚本文件路径，必须给绝对路径且省略 .py。
    script = Path(__file__).resolve().with_suffix("")
    arguments = [os.fspath(runner), "-s", os.fspath(script), "-f", "_paint_worker", os.fspath(payload)]
    command = ct.create_unicode_buffer(subprocess.list2cmdline(arguments))
    env = {key.upper(): val for key, val in os.environ.items()}
    for key in ("PYTHONHOME", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_OPENGL"):
        env.pop(key, None)
    env.update(PYTHONPATH=os.fspath(Path(__file__).resolve().parent), PYTHONDONTWRITEBYTECODE="1",
               QT_QPA_PLATFORM="windows", QT_LOGGING_TO_CONSOLE="0",
               PATH=os.pathsep.join((os.fspath(KRITA_BIN), os.fspath(KRITA_BIN.parent / "lib"), env["PATH"])),
               TEMP=os.fspath(workspace), TMP=os.fspath(workspace))
    environment = ct.create_unicode_buffer("\0".join(f"{key}={value}" for key, value in sorted(env.items())) + "\0\0")
    name = "PaintingStudio-" + uuid.uuid4().hex
    desktop = user.CreateDesktopW(name, None, None, 0, 0x01FF, None)
    if not desktop:
        raise ct.WinError(ct.get_last_error())
    process = ProcessInfo()
    try:
        startup = StartupInfo(cb=ct.sizeof(StartupInfo), desktop=name)
        flags = subprocess.CREATE_NO_WINDOW | 0x00000400  # CREATE_UNICODE_ENVIRONMENT
        if not system.CreateProcessW(os.fspath(runner), command, None, None, False, flags, environment,
                                     os.fspath(workspace), ct.byref(startup), ct.byref(process)):
            raise ct.WinError(ct.get_last_error())
        if system.WaitForSingleObject(process.process, TIMEOUT_SECONDS * 1000) != 0:
            system.TerminateProcess(process.process, 1)
            system.WaitForSingleObject(process.process, 3000)
            raise RuntimeError("Krita timed out on its private desktop")
        code = win.DWORD()
        if not system.GetExitCodeProcess(process.process, ct.byref(code)):
            raise ct.WinError(ct.get_last_error())
        return code.value
    finally:
        if process.thread:
            system.CloseHandle(process.thread)
        if process.process:
            system.CloseHandle(process.process)
        user.CloseDesktop(desktop)


def _worker_preferences(path):
    """Redirect KConfig before constructing the native view (Krita 5 MinGW)."""
    import ctypes as ct

    path.write_text("useOpenGL=false\n", encoding="utf-8")
    qt = ct.WinDLL(os.fspath(KRITA_BIN / "Qt5Core.dll"))
    kconfig = ct.WinDLL(os.fspath(KRITA_BIN / "libKF5ConfigCore.dll"))
    construct = qt["_ZN7QStringC1EPK5QChari"]  # QString(const QChar *, int)
    construct.argtypes = [ct.c_void_p, ct.c_wchar_p, ct.c_int]
    construct.restype = None
    use_config = kconfig["_ZN7KConfig17setMainConfigNameERK7QString"]
    use_config.argtypes = [ct.c_void_p]
    use_config.restype = None
    filename = path.as_posix()
    qt_filename = ct.c_void_p()
    construct(ct.byref(qt_filename), filename, len(filename.encode("utf-16-le")) // 2)
    use_config(ct.byref(qt_filename))


def _paint_worker(arguments):
    """Entry point called inside kritarunner, where Krita's Python API exists."""
    import ctypes as ct
    from ctypes import wintypes as win

    payload = Path(arguments[0])
    receipt = payload.with_name("receipt.json")
    result = dict(ok=False, strokes_done=0)
    exit_code = 1
    try:
        job = json.loads(payload.read_text(encoding="utf-8"))
        _worker_preferences(payload.with_name("runner.ini"))
        _paint_canvas(job, result)
        result["ok"] = True
        exit_code = 0
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    receipt.write_text(json.dumps(result), encoding="utf-8")
    # Kritarunner 5.3.5 tears down embedded Python twice after opening a view.
    # This worker owns only a disposable canvas and already closed its outputs.
    system = ct.WinDLL("kernel32")
    system.GetCurrentProcess.restype = win.HANDLE
    system.TerminateProcess.argtypes = [win.HANDLE, win.UINT]
    system.TerminateProcess(system.GetCurrentProcess(), exit_code)


def _paint_canvas(job, result):
    import ctypes as ct
    from PyQt5.QtCore import QEvent, QFile, QPoint, QPointF
    from PyQt5.QtGui import QColor, QImage
    from PyQt5.QtWidgets import QApplication, QWidget
    from krita import Krita, ManagedColor

    app = Krita.instance()
    if QApplication.applicationName() != "kritarunner" or app.documents():
        raise RuntimeError("Krita paint requires an empty, independent script runner")
    # Kritarunner does not link the main executable's canvas UI resources.
    if not QFile.exists(":/kxmlgui5/krita5.xmlgui"):
        ct.WinDLL(os.fspath(KRITA_BIN / "krita.dll"))
        if not QFile.exists(":/kxmlgui5/krita5.xmlgui"):
            raise RuntimeError("Krita's native canvas UI resources are missing")

    presets = app.resources("preset")
    background = QColor(job["background"] or "transparent")
    if not background.isValid():
        raise ValueError(f"Invalid Krita background color: {job['background']}")
    colors = []
    for stroke in job["strokes"]:
        if stroke["brush"] not in presets:
            raise ValueError(f"Unknown Krita brush preset: {stroke['brush']}")
        color = QColor(stroke["color"])
        if not color.isValid():
            raise ValueError(f"Invalid Krita brush color: {stroke['color']}")
        colors.append(color)

    app.setBatchmode(True)
    window = app.openWindow()
    width, height = job["width"], job["height"]
    doc = app.createDocument(width, height, "Painting Studio", "RGBA", "U8", "", 72.0)
    view = window.addView(doc)
    main_window = window.qwindow()
    main_window.show()
    view.setVisible()
    QApplication.processEvents()

    base = doc.activeNode()
    base.setVisible(False)
    if background.alpha():
        pixels = QImage(width, height, QImage.Format_ARGB32)
        if pixels.isNull():
            raise RuntimeError("Krita could not allocate the requested background")
        pixels.fill(background)
        data = pixels.constBits()
        data.setsize(pixels.sizeInBytes())
        base.setPixelData(data.asstring(pixels.sizeInBytes()), 0, 0, width, height)
        base.setVisible(True)
    layer = doc.createNode("Brush strokes", "paintlayer")
    if not doc.rootNode().addChildNode(layer, base):
        raise RuntimeError("Krita could not create the paint layer")
    doc.setActiveNode(layer)
    doc.refreshProjection()
    doc.waitForDone()
    QApplication.processEvents()

    widget = next((child for child in main_window.findChildren(QWidget)
                   if child.isVisible() and (child.inherits("KisQPainterCanvas")
                                             or child.inherits("KisOpenGLCanvas2"))), None)
    if widget is None:
        raise RuntimeError("The private Krita document has no canvas widget")
    inverse, invertible = view.flakeToImageTransform().inverted()
    if not invertible:
        raise RuntimeError("Krita canvas has no document-to-widget transform")
    transform = inverse * view.flakeToCanvasTransform()
    origin = QPointF(widget.mapToGlobal(QPoint(0, 0)))
    QApplication.sendEvent(widget, QEvent(QEvent.Enter))
    timestamp = 1
    for stroke, color in zip(job["strokes"], colors):
        view.setCurrentBrushPreset(presets[stroke["brush"]])
        view.setDisablePressure(False)
        view.setBrushSize(stroke["size"])
        view.setPaintingOpacity(stroke["opacity"])
        view.setForeGroundColor(ManagedColor.fromQColor(color))
        area = _stroke_area(stroke, width, height)
        before = layer.pixelData(*area) if area else None
        points = [(transform.map(QPointF(x, y)), pressure) for x, y, pressure in stroke["pts"]]
        timestamp = _send_stroke(widget, origin, points, timestamp)
        doc.waitForDone()
        if area is None or layer.pixelData(*area) == before:
            raise RuntimeError(f"Krita stroke {result['strokes_done'] + 1} did not change canvas pixels")
        result["strokes_done"] += 1

    image = doc.projection(0, 0, width, height)
    if image.width() != width or image.height() != height or not image.save(job["staged"], "PNG"):
        raise RuntimeError("Krita could not write the PNG at the requested dimensions")


def _stroke_area(stroke, width, height):
    xs, ys, _ = zip(*stroke["pts"])
    margin = stroke["size"] + 2
    left = max(0, math.floor(min(xs) - margin))
    top = max(0, math.floor(min(ys) - margin))
    right = min(width, math.ceil(max(xs) + margin))
    bottom = min(height, math.ceil(max(ys) + margin))
    if left < right and top < bottom:
        return left, top, right - left, bottom - top
    return None


def _send_stroke(widget, origin, points, timestamp):
    from PyQt5.QtCore import QEvent, Qt
    from PyQt5.QtGui import QTabletEvent
    from PyQt5.QtWidgets import QApplication

    position, force = points[0]
    events = [(QEvent.TabletPress, position, force, Qt.LeftButton, Qt.LeftButton)]
    events.extend((QEvent.TabletMove, position, force, Qt.NoButton, Qt.LeftButton) for position, force in points[1:])
    events.append((QEvent.TabletRelease, points[-1][0], 0.0, Qt.LeftButton, Qt.NoButton))
    for kind, pos, force, button, buttons in events:
        timestamp += 10
        event = QTabletEvent(kind, pos, origin + pos, QTabletEvent.Stylus, QTabletEvent.Pen,
                             force, 0, 0, 0.0, 0.0, 0, Qt.NoModifier, 2, button, buttons)
        event.setTimestamp(timestamp)
        QApplication.sendEvent(widget, event)
    return timestamp
