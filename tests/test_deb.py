"""deb 构建的核心行为测试：能在没有任何 dpkg 工具的环境下跑通。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kiln import deb, project as project_mod, utils  # noqa: E402

SAMPLE_CONFIG = """
[app]
name = "Kiln Demo"
id = "io.kiln.demo"
version = "1.2.3"
kind = "html"
entry = "index.html"
description = "示例应用\\n第二行说明"
author = "Tester <tester@example.com>"
"""


def make_project(tmp: Path, kind: str = "html") -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "kiln.toml").write_text(SAMPLE_CONFIG.replace('"html"', f'"{kind}"'), encoding="utf-8")
    if kind == "html":
        (tmp / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
    else:
        (tmp / "main.py").write_text("print('hi')", encoding="utf-8")
    (tmp / "assets").mkdir(exist_ok=True)
    (tmp / "assets" / "app.css").write_text("body{}", encoding="utf-8")
    return tmp


class TestSlug(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(utils.slugify("Kiln Demo"), "kiln-demo")
        self.assertEqual(utils.slugify("  中文 名字 "), "app")

    def test_deb_name_strips_invalid(self):
        self.assertEqual(utils.deb_package_name("io.kiln.demo", "fallback"), "io.kiln.demo")
        self.assertEqual(utils.deb_package_name("IO Kiln_Demo!", "fb"), "io-kiln-demo")

    def test_arch_map(self):
        self.assertIn(deb.detect_arch(), ("amd64", "arm64", "armhf", "i386"))


class TestDebBuild(unittest.TestCase):
    def test_build_deb_structure(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = make_project(Path(tmpdir) / "proj")
            p = project_mod.load(root)
            out = Path(tmpdir) / "dist"
            result = deb.build_deb(p, out, engine="python")

            path = Path(result["path"])
            self.assertTrue(path.exists())
            self.assertEqual(path.name, "kiln-demo_1.2.3_amd64.deb"
                             if deb.detect_arch() == "amd64" else path.name)

            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"!<arch>\n"))
            for member in (b"debian-binary", b"control.tar.gz", b"data.tar.gz"):
                self.assertIn(member, raw)

            # 长度必须是偶数对齐的 ar 归档
            self.assertEqual(len(raw) % 2, 0)

    def test_control_contents(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = make_project(Path(tmpdir) / "proj")
            p = project_mod.load(root)
            stage_control = deb._control_file(p, 123, "amd64")
            self.assertIn("Package: io.kiln.demo", stage_control)
            self.assertIn("Version: 1.2.3", stage_control)
            self.assertIn("Architecture: amd64", stage_control)
            self.assertIn("Depends: xdg-utils", stage_control)
            self.assertIn("Description: 示例应用", stage_control)
            self.assertIn(" 第二行说明", stage_control)

    @unittest.skipUnless(utils.which("dpkg-deb"), "需要 dpkg-deb")
    def test_dpkg_validates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = make_project(Path(tmpdir) / "proj")
            p = project_mod.load(root)
            path = Path(deb.build_deb(p, Path(tmpdir) / "dist")["path"])
            info = subprocess.run(["dpkg-deb", "-f", str(path), "Package", "Version"],
                                  capture_output=True, text=True, check=True).stdout
            self.assertIn("io.kiln.demo", info)
            listing = subprocess.run(["dpkg-deb", "-c", str(path)],
                                     capture_output=True, text=True, check=True).stdout
            self.assertIn("./usr/bin/kiln-demo", listing)
            self.assertIn("./opt/kiln-demo/index.html", listing)
            self.assertIn("./usr/share/applications/kiln-demo.desktop", listing)

    def test_python_kind_depends_python3(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = make_project(Path(tmpdir) / "proj", kind="python")
            p = project_mod.load(root)
            control = deb._control_file(p, 1, "amd64")
            self.assertIn("Depends: python3 (>= 3.9)", control)


class TestIcon(unittest.TestCase):
    def test_icon_is_png(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "icon.png"
            utils.write_icon_png(target)
            data = target.read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(data), 1000)


if __name__ == "__main__":
    unittest.main()
