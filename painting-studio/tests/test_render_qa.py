"""Regression checks for fresh render evidence in painting QA."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import painting_qa as qa


class RenderEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.svg = self.root / "art.svg"
        self.svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        self.png = self.root / "qa" / "render.png"
        self.png.parent.mkdir()
        Image.new("RGB", (64, 64), "red").save(self.png)
        self.stub = self.root / "renderer.py"
        self.stub.write_text("raise SystemExit(1)", encoding="utf-8")

    def test_failed_renderer_cannot_accept_stale_png(self):
        # Hide fallback binaries, run a real failing subprocess.
        real_exists = os.path.exists
        def exists(path):
            return False if str(path).startswith(("C:\\Program Files\\", "C:\\Program Files (x86)\\")) else real_exists(path)
        with patch.object(qa, "VECTOR_RENDER", str(self.stub)), \
             patch("shutil.which", return_value=None), \
             patch("os.path.exists", side_effect=exists):
            result = qa.luminance_report(str(self.svg), str(self.root))
        self.assertFalse(result["rendered"])
        self.assertFalse(self.png.exists())

    def test_failed_or_corrupt_attempt_falls_back(self):
        def run(cmd, **kwargs):
            if "--out" in cmd:
                Path(cmd[-1]).write_bytes(b"not a PNG")
                return subprocess.CompletedProcess(cmd, 0)
            target = Path(cmd[cmd.index("--export-filename") + 1])
            Image.new("RGB", (32, 24), "blue").save(target)
            return subprocess.CompletedProcess(cmd, 0)
        with patch.object(qa, "VECTOR_RENDER", str(self.stub)), \
             patch("shutil.which", side_effect=lambda name: sys.executable if name == "inkscape" else None), \
             patch.object(qa.subprocess, "run", side_effect=run):
            result = qa.luminance_report(str(self.svg), str(self.root))
        self.assertTrue(result["rendered"], result)
        self.assertEqual(result["renderer"], "inkscape")
        self.assertEqual(result["size"], [32, 24])
        with Image.open(self.png) as image:
            self.assertEqual(image.getpixel((0, 0)), (0, 0, 255))


if __name__ == "__main__":
    unittest.main()
