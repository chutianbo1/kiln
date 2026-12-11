"""扩展能力测试：web 资源包、PHP、ABI、工具链管理。"""

import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kiln import apk, deb, payload, project as project_mod, toolchain, utils  # noqa: E402

WEB_CONFIG = """
[app]
name = "Web Bundle"
id = "io.test.web"
version = "1.0.0"
kind = "web"
source = "site.zip"
entry = "index.html"
description = "前端包"
author = "T <t@e.com>"
archs = ["arm64-v8a", "x86_64"]
"""

PHP_CONFIG = """
[app]
name = "Php App"
id = "io.test.php"
version = "1.0.0"
kind = "php"
entry = "index.php"
description = "PHP 站"
author = "T <t@e.com>"
"""


def _site_zip(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("site/index.html", "<h1>x</h1>")
        zf.writestr("site/assets/app.js", "console.log(1)")
    return path


class TestWebPayload(unittest.TestCase):
    def test_zip_is_flattened(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "proj"
            root.mkdir()
            (root / "kiln.toml").write_text(WEB_CONFIG, encoding="utf-8")
            _site_zip(root / "site.zip")
            p = project_mod.load(root)
            dest = Path(d) / "out"
            payload.prepare(p, dest)
            self.assertTrue((dest / "index.html").exists())
            self.assertTrue((dest / "assets" / "app.js").exists())

    def test_missing_archive_message(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "proj"
            root.mkdir()
            (root / "kiln.toml").write_text(WEB_CONFIG, encoding="utf-8")
            with self.assertRaises(SystemExit):
                project_mod.load(root)

    def test_seven_zip_without_tool(self):
        if utils.which("7z") or utils.which("7za") or utils.which("7zr"):
            self.skipTest("本机装了 7z")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "proj"
            root.mkdir()
            (root / "kiln.toml").write_text(WEB_CONFIG.replace("site.zip", "site.7z"), encoding="utf-8")
            (root / "site.7z").write_bytes(b"7z\xbc\xaf\x27\x1c")
            p = project_mod.load(root)
            with self.assertRaises(SystemExit):
                payload.prepare(p, Path(d) / "out")


class TestDeploymentKinds(unittest.TestCase):
    def test_web_deb_depends_xdg(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "proj"
            root.mkdir()
            (root / "kiln.toml").write_text(WEB_CONFIG, encoding="utf-8")
            _site_zip(root / "site.zip")
            p = project_mod.load(root)
            control = deb._control_file(p, 10, "amd64")
            self.assertIn("Depends: xdg-utils", control)

    def test_apk_archs_from_config(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "proj"
            root.mkdir()
            (root / "kiln.toml").write_text(WEB_CONFIG, encoding="utf-8")
            _site_zip(root / "site.zip")
            p = project_mod.load(root)
            # 显式指定 kivy：auto 会去探本机 SDK，CI 镜像里正好装了 Android SDK，
            # 那就变成跑原生流水线了，测的就不是这里想验的东西。
            apk.build_apk(p, Path(d) / "dist", engine="kivy")
            spec = (root / "android" / "buildozer.spec").read_text(encoding="utf-8")
            self.assertIn("android.archs = arm64-v8a, x86_64", spec)
            self.assertTrue((root / "android" / "site" / "index.html").exists())

    def test_php_launcher_uses_builtin_server(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "proj"
            root.mkdir()
            (root / "kiln.toml").write_text(PHP_CONFIG, encoding="utf-8")
            (root / "index.php").write_text("<?php echo 1;", encoding="utf-8")
            p = project_mod.load(root)
            result = deb.build_deb(p, Path(d) / "dist")
            self.assertTrue(Path(result["path"]).exists())
            control = deb._control_file(p, 1, "amd64")
            self.assertIn("php-cli", control)
            script = deb._launcher_script(p)
            self.assertIn("php -S", script)
            self.assertIn("kill $SERVER_PID", script)


class TestToolchain(unittest.TestCase):
    def test_install_from_file_url_and_env(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "cmdline-tools.zip"
            with zipfile.ZipFile(src, "w") as zf:
                zf.writestr("fake/bin/sdkmanager", "#!/bin/sh\n")
                zf.writestr("fake/source.properties", "v=34")
            os.environ["KILN_HOME"] = str(Path(d) / "home")
            import importlib

            importlib.reload(toolchain)
            try:
                result = toolchain.install("android-sdk", url=f"file://{src}")
                self.assertTrue(result["installed"])
                base = Path(d) / "home" / "toolchains" / "android-sdk"
                self.assertTrue((base / "cmdline-tools" / "latest" / "bin" / "sdkmanager").exists())
                env = toolchain.env_for(["android-sdk"])
                self.assertIn("ANDROID_HOME", env)
                self.assertTrue(env["ANDROID_HOME"].endswith("cmdline-tools/latest"))
            finally:
                os.environ.pop("KILN_HOME", None)
                importlib.reload(toolchain)

    def test_status_uninstalled(self):
        rows = toolchain.list_status()
        self.assertTrue(any(r["key"] == "android-sdk" for r in rows))


if __name__ == "__main__":
    unittest.main()
