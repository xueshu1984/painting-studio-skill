"""把一次作品的经验、审美、素材和工具结果写入积累库。"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import time

from PIL import Image

SKILL_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE = SKILL_ROOT / "knowledge"


def _append(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(text)


def record(workdir):
    work = Path(workdir).resolve()
    meta = json.loads((work / "artwork.json").read_text(encoding="utf-8")) if (work / "artwork.json").is_file() else {}
    title = meta.get("title", work.name)
    date = time.strftime("%Y-%m-%d")
    KNOWLEDGE.mkdir(parents=True, exist_ok=True)
    for name, header in (("experience.md", "# 绘画经验\n\n"), ("aesthetics.md", "# 审美记录\n\n")):
        path = KNOWLEDGE / name
        if not path.exists():
            path.write_text(header, encoding="utf-8")

    style = work / "style-card.md"
    if style.is_file():
        _append(KNOWLEDGE / "experience.md", f"## {date} · {title}\n\n- 作品：`{work}`\n- 风格卡：`{style}`\n- 可复用：先看 `style-card.md` 的笔法与明度，再决定下一幅的变体。\n\n")

    qa = work / "qa" / "report.json"
    if qa.is_file():
        report = json.loads(qa.read_text(encoding="utf-8"))
        _append(KNOWLEDGE / "aesthetics.md", f"## {date} · {title}\n\n- 客观 QA：`{report.get('status')}`；错误 {report.get('errors')}；警告 {report.get('warns')}\n- 审美清单：待人工逐条确认；脚本不代判。\n- 作品目录：`{work}`\n\n")

    assets = KNOWLEDGE / "assets" / work.name
    assets.mkdir(parents=True, exist_ok=True)
    for source, target in (("reference.jpg", "reference-thumb.jpg"), ("reference.png", "reference-thumb.png"), ("palette.json", "palette.json"), ("anchors.json", "anchors.json")):
        path = work / source
        if not path.is_file():
            continue
        if source.startswith("reference"):
            with Image.open(path) as image:
                image.thumbnail((320, 320))
                image.convert("RGB").save(assets / target, quality=85)
        else:
            shutil.copyfile(path, assets / target)
    _append(KNOWLEDGE / "tools.md", f"\n- {date}：作品 `{title}` 使用真实笔刷管线；工具状态见 `tools-registry.json`。\n")
    return dict(experience=str(KNOWLEDGE / "experience.md"), aesthetics=str(KNOWLEDGE / "aesthetics.md"), assets=str(assets), tools=str(KNOWLEDGE / "tools.md"))


if __name__ == "__main__":
    import sys
    print(json.dumps(record(sys.argv[1]), ensure_ascii=False, indent=2))
