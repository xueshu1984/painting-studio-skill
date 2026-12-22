"""盘点绘画软件扩展、笔刷和底层接口，并写入工具积累库。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import time
import zipfile

SKILL_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE = SKILL_ROOT / "knowledge"
APPS = Path(r"H:\Apps")
KRITA = APPS / "Krita"
GIMP = APPS / "GIMP3"
MYPAINT = APPS / "MyPaint"


def count_files(root, suffixes):
    if not root.is_dir():
        return 0
    return sum(1 for path in root.rglob("*") if path.is_file() and path.suffix.lower() in suffixes)


def bundle_stats(root):
    rows = []
    if not root.is_dir():
        return rows
    for path in sorted(root.glob("*.bundle")):
        try:
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
            rows.append(dict(name=path.name, bytes=path.stat().st_size,
                             brushes=sum(name.endswith((".gbr", ".png")) for name in names),
                             presets=sum(name.endswith(".kpp") for name in names)))
        except (OSError, zipfile.BadZipFile) as error:
            rows.append(dict(name=path.name, error=str(error)))
    return rows


def inventory():
    krita_plugins = KRITA / "share" / "krita" / "pykrita"
    gimp_plugins = GIMP / "lib" / "gimp" / "3.0" / "plug-ins"
    gimp_brushes = GIMP / "share" / "gimp" / "3.0" / "brushes"
    mypaint_brushes = MYPAINT / "mingw64" / "share" / "mypaint-data" / "2.0" / "brushes"
    return dict(
        generated=time.strftime("%Y-%m-%d %H:%M:%S"),
        krita=dict(version="5.3.5", python_plugins=len(list(krita_plugins.glob("*.desktop"))) if krita_plugins.is_dir() else 0,
                   plugin_dirs=len([p for p in krita_plugins.iterdir() if p.is_dir()]) if krita_plugins.is_dir() else 0,
                   bundles=bundle_stats(KRITA / "share" / "krita" / "bundles"),
                   paint_ops=len(list((KRITA / "lib" / "kritaplugins").glob("*paintop*.dll"))) if (KRITA / "lib" / "kritaplugins").is_dir() else 0),
        gimp=dict(version="3.2.6", plugins=len([p for p in gimp_plugins.iterdir() if p.is_dir()]) if gimp_plugins.is_dir() else 0,
                  brushes=count_files(gimp_brushes, {".gbr", ".vbr", ".pat", ".png"}),
                  gegl_ops=len(list((GIMP / "lib" / "gegl-0.4").glob("*.dll"))) if (GIMP / "lib" / "gegl-0.4").is_dir() else 0),
        mypaint=dict(brushes=count_files(mypaint_brushes, {".myb"}),
                     brush_groups=len([p for p in mypaint_brushes.iterdir() if p.is_dir()]) if mypaint_brushes.is_dir() else 0),
        backends=dict(
            mypaint=dict(status="verified", pressure="per-point", snapshots=True, entry="scripts/mypaint_native.py"),
            gimp=dict(status="verified", pressure="none", snapshots=False, entry="scripts/gimp_backend.py"),
            krita=dict(status="experimental", pressure="unverified", snapshots=False, entry="scripts/krita_backend.py"),
        ),
    )


def write_inventory(data=None):
    data = data or inventory()
    KNOWLEDGE.mkdir(parents=True, exist_ok=True)
    (KNOWLEDGE / "tools-registry.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 绘画工具登记", "", f"更新：{data['generated']}", "",
             "| 软件 | 版本 | 已装扩展/资源 | 接入状态 |", "|---|---|---|---|",
             f"| Krita | {data['krita']['version']} | {data['krita']['python_plugins']} 个 Python 插件、{len(data['krita']['bundles'])} 个资源包、{data['krita']['paint_ops']} 个绘制操作 | 实验后端，自动落笔未验证 |",
             f"| GIMP | {data['gimp']['version']} | {data['gimp']['plugins']} 个插件、{data['gimp']['brushes']} 个笔刷资源、{data['gimp']['gegl_ops']} 个 GEGL 操作 | 已验证整层真实笔刷，无逐点压力 |",
             f"| MyPaint | 发行版自带 | {data['mypaint']['brushes']} 个 .myb 笔刷、{data['mypaint']['brush_groups']} 个笔刷组 | 默认主链，支持逐点压力与快照 |", ""]
    (KNOWLEDGE / "tools.md").write_text("\n".join(lines), encoding="utf-8")
    return data


if __name__ == "__main__":
    print(json.dumps(write_inventory(), ensure_ascii=False, indent=2))
