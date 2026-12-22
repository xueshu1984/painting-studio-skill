"""用独立 GIMP 3 实例渲染一批真笔刷笔触。"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


GIMP_CONSOLE = r"H:\Apps\GIMP3\bin\gimp-console-3.2.exe"
GIMP_TIMEOUT_SEC = 240


def _paint(job, png_path):
    # 这段在 GIMP 自带的 Python 解释器中运行。
    from gi.repository import Gegl, Gimp, Gio

    brushes = {}
    for stroke in job["strokes"]:
        name = stroke["brush"]
        if name not in brushes:
            brush = Gimp.Brush.get_by_name(name)
            if brush is None:
                raise RuntimeError(f"GIMP 笔刷不存在: {name}")
            brushes[name] = brush

    width, height = job["width"], job["height"]
    image = Gimp.Image.new(width, height, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(image, "paint", width, height,
                           Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    if not image.insert_layer(layer, None, 0):
        raise RuntimeError("GIMP 无法插入绘画图层")

    fill_type = Gimp.FillType.TRANSPARENT
    if job["background"]:
        if not Gimp.context_set_foreground(Gegl.Color.new(job["background"])):
            raise RuntimeError("GIMP 无法设置背景色")
        fill_type = Gimp.FillType.FOREGROUND
    if not layer.fill(fill_type) or not Gimp.context_enable_dynamics(False):
        raise RuntimeError("GIMP 无法初始化绘画图层或关闭笔刷动态")

    strokes_done = 0
    for index, stroke in enumerate(job["strokes"], start=1):
        if not (Gimp.context_set_brush(brushes[stroke["brush"]])
                and Gimp.context_set_brush_size(stroke["size"])
                and Gimp.context_set_foreground(Gegl.Color.new(stroke["color"]))
                and Gimp.context_set_opacity(stroke["opacity"] * 100.0)):
            raise RuntimeError(f"GIMP 第 {index} 笔的笔刷设置失败")
        coordinates = [value for point in stroke["pts"] for value in point]
        if not Gimp.paintbrush_default(layer, coordinates):
            raise RuntimeError(f"GIMP 第 {index} 笔落笔失败")
        strokes_done += 1

    procedure = Gimp.get_pdb().lookup_procedure("file-png-export")
    if procedure is None:
        raise RuntimeError("GIMP 找不到 PNG 导出插件")
    config = procedure.create_config()
    config.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    config.set_property("image", image)
    config.set_property("file", Gio.File.new_for_path(str(png_path)))
    config.set_property("format", "rgba8")
    config.set_property("time", False)
    result = procedure.run(config)
    if result.index(0) != Gimp.PDBStatusType.SUCCESS:
        raise RuntimeError(f"GIMP PNG 导出失败: {result.index(0)}")
    return strokes_done


def _render_job(job_directory):
    directory = Path(job_directory)
    try:
        job = json.loads((directory / "job.json").read_text(encoding="utf-8"))
        draft_png = directory / "writing.png"
        strokes_done = _paint(job, draft_png)
        draft_png.replace(directory / "export.png")
        receipt = {"strokes_done": strokes_done}
    except Exception as error:
        receipt = {"error": str(error)}

    # 这里只通知宿主导出阶段结束；宿主校验并提交正式文件后才返回成功。
    draft = directory / "receipt.tmp"
    draft.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    draft.replace(directory / "receipt.json")


def _isolated_environment(directory):
    profile = directory / "profile"
    profile.mkdir()
    # 复用读到的插件索引，避免每个独立实例都重新探测 GIMP 插件。
    default_profile = Path(os.environ.get("APPDATA", Path.home())) / "GIMP" / "3.2"
    source = Path(os.environ.get("GIMP3_DIRECTORY") or default_profile)
    if not source.is_absolute():
        source = Path.home() / source
    registry = source / "pluginrc"
    if registry.is_file():
        shutil.copyfile(registry, profile / registry.name)

    # 单批的配置与缓存留在临时目录。默认用户笔刷目录只用于读取。
    brush_paths = os.pathsep.join((r"${gimp_dir}\brushes", str(source / "brushes"),
                                    r"${gimp_data_dir}\brushes"))
    config = f'(check-updates no)\n(brush-path {json.dumps(brush_paths, ensure_ascii=False)})\n'
    (profile / "gimprc").write_text(config, encoding="utf-8")
    return dict(os.environ, GIMP3_DIRECTORY=str(profile))


def _wait_for_receipt(command, directory):
    receipt = directory / "receipt.json"
    env = _isolated_environment(directory)
    with (directory / "console.log").open("w+b") as log:
        process = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + GIMP_TIMEOUT_SEC
            while not receipt.exists() and process.poll() is None:
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"GIMP 批处理等待超过 {GIMP_TIMEOUT_SEC} 秒")
                time.sleep(0.05)

            if not receipt.exists():
                log.seek(max(0, log.seek(0, os.SEEK_END) - 2000))
                details = log.read().decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"GIMP 没有导出回执 (退出码 {process.returncode}): {details}")

            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
            return json.loads(receipt.read_text(encoding="utf-8"))
        finally:
            # --new-instance 保证只有本次启动的进程句柄在这里被清理。
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


class GimpPainter:
    """使用 GIMP 自带笔刷。保留旧输入里的压力字段并记录忽略的笔数。"""

    pressure_supported = False

    def __init__(self, width, height, background="#FFFFFF"):
        self.w, self.h, self.bg = int(width), int(height), background
        self.strokes = []
        self._pressure_ignored = 0

    def stroke(self, pts, brush="2. Hardness 050", size=20, color="#1a1a1a",
               opacity=1.0, pressure=None):
        """排入一笔。按旧接口接受压力参数及三元坐标，GIMP 只使用 x、y。"""
        points = []
        pressure_ignored = pressure is not None
        for point in pts:
            if len(point) < 2:
                raise ValueError("GIMP 笔触的每个点至少需要 x 和 y")
            x, y = float(point[0]), float(point[1])
            if not (math.isfinite(x) and math.isfinite(y)):
                raise ValueError("GIMP 笔触坐标必须是有限数值")
            points.append([x, y])
            pressure_ignored |= len(point) >= 3
        if len(points) < 2:
            raise ValueError("GIMP 每笔至少需要两个点")
        size, opacity = float(size), float(opacity)
        if not math.isfinite(size) or size <= 0:
            raise ValueError("GIMP 笔刷大小必须是有限正数")
        if not 0 <= opacity <= 1:
            raise ValueError("GIMP 不透明度必须在 0 到 1 之间")

        self.strokes.append(dict(pts=points, brush=brush, size=size, color=color,
                                 opacity=opacity))
        self._pressure_ignored += int(pressure_ignored)
        return self

    def save_png(self, path):
        from PIL import Image

        start = time.perf_counter()
        path = os.fspath(path)
        out = Path(os.path.abspath(path))
        info = dict(ok=False, out=path, png=path, strokes_done=0,
                    pressure_supported=self.pressure_supported,
                    pressure_ignored_strokes=self._pressure_ignored)
        try:
            if not os.path.isfile(GIMP_CONSOLE):
                raise RuntimeError(f"找不到 GIMP: {GIMP_CONSOLE}")
            out.parent.mkdir(parents=True, exist_ok=True)
            # 在同一文件系统暂存，保留既有输出直至新文件通过解码校验。
            with tempfile.TemporaryDirectory(prefix=".painting-gimp-", dir=out.parent,
                                             ignore_cleanup_errors=True) as temp_dir:
                directory = Path(temp_dir)
                job = dict(width=self.w, height=self.h, background=self.bg, strokes=list(self.strokes))
                (directory / "job.json").write_text(json.dumps(job, ensure_ascii=False),
                                                    encoding="utf-8")
                module = ascii(str(Path(__file__).resolve()))
                batch = f"import runpy; runpy.run_path({module})['_render_job']({ascii(temp_dir)})"
                command = [GIMP_CONSOLE, "--new-instance", "--no-interface", "--no-fonts",
                           "--batch-interpreter=python-fu-eval", "-b", batch, "--quit"]
                receipt = _wait_for_receipt(command, directory)
                if "error" in receipt:
                    raise RuntimeError(receipt["error"])
                strokes_done = receipt.get("strokes_done")
                if strokes_done != len(job["strokes"]):
                    raise RuntimeError(f"GIMP 落笔计数异常: {strokes_done}/{len(job['strokes'])}")
                rendered = directory / "export.png"
                with Image.open(rendered) as image:
                    if (image.format, image.mode, image.size) != ("PNG", "RGBA", (self.w, self.h)):
                        raise RuntimeError("GIMP 导出的 PNG 尺寸或 RGBA 模式不符")
                    image.verify()
                with Image.open(rendered) as image:
                    image.load()
                rendered.replace(out)
                info.update(ok=True, strokes_done=strokes_done)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            info["error"] = str(error)

        self.last_result = dict(info, exists=out.is_file(),
                                wall_sec=round(time.perf_counter() - start, 3))
        return self.last_result
