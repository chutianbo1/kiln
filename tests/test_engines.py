"""deb 官方工具链 / Windows 原生 exe 两条扩展路径的测试。

MinGW 和 WebView2 在这台机器上没有，所以仍然用假编译器验证编排：
命令怎么拼、资源清单怎么生成、最后 zip 里有没有 exe 和 Loader。
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FAKE_CXX = '''#!/usr/bin/env python3
import sys, pathlib
args = sys.argv[1:]
log = pathlib.Path({log!r})
log.write_text(log.read_text() + "cxx " + " ".join(args) + "\\n")
if "-o" in args:
    out = pathlib.Path(args[args.index("-o") + 1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"MZ" + b"\\x00" * 512)
'''

FAKE_WINDRES = '''#!/usr/bin/env python3
import sys, pathlib
args = sys.argv[1:]
log = pathlib.Path({log!r})
log.write_text(log.read_text() + "windres " + " ".join(args) + "\\n")
out = pathlib.Path(args[args.index("-o") + 1])
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(b"\\x00resobj")
'''


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kiln-eng-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.log = self.tmp / "calls.log"
        self.log.write_text("")
        for name, tpl in (("x86_64-w64-mingw32-g++", FAKE_CXX),
                          ("x86_64-w64-mingw32-windres", FAKE_WINDRES)):
            f = self.bin / name
            f.write_text(tpl.format(log=str(self.log)))
            f.chmod(f.stat().st_mode | stat.S_IEXEC)

        self.wv2 = self.tmp / "wv2"
        (self.wv2 / "include").mkdir(parents=True)
        (self.wv2 / "include" / "WebView2.h").write_text("// fake header\n")
        (self.wv2 / "x64").mkdir()
        (self.wv2 / "x64" / "WebView2Loader.dll").write_bytes(b"MZloader")

        self.workdir = self.tmp / "w"
        self.workdir.mkdir()
        self.proj = self.workdir / "demo"

    def _env(self):
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        env["PATH"] = str(self.bin) + os.pathsep + env.get("PATH", "")
        env["PYTHONPATH"] = str(ROOT)
        env["WEBVIEW2_INCLUDE"] = str(self.wv2 / "include")
        env["WEBVIEW2_DLL_DIR"] = str(self.wv2 / "x64")
        return env

    def _run(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-m", "kiln", *args],
                              cwd=cwd or self.workdir, env=self._env(),
                              capture_output=True, text=True, timeout=240)

    def _new(self, kind="html"):
        r = self._run("new", "demo", "-t", kind)
        self.assertEqual(r.returncode, 0, r.stderr)

    # ---------- deb ----------
    def test_deb_native_engine_uses_dpkg(self):
        self._new()
        r = self._run("build", "-t", "deb", "--deb-engine", "native", "--json", cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        item = json.loads(r.stdout)["artifacts"][0]
        self.assertEqual(item["engine"], "native")
        deb = Path(item["path"])
        self.assertTrue(deb.exists())
        check = subprocess.run(["dpkg-deb", "-I", str(deb)], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stdout)
        self.assertIn("Package: io.kiln.demo", check.stdout)

    def test_deb_python_engine_still_works(self):
        self._new()
        r = self._run("build", "-t", "deb", "--deb-engine", "python", "--json", cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        item = json.loads(r.stdout)["artifacts"][0]
        self.assertFalse(item.get("engine") == "native")
        deb = Path(item["path"])
        with deb.open("rb") as fh:
            self.assertEqual(fh.read(8), b"!<arch>\n")

    # ---------- win 原生 ----------
    def test_win_native_dry_run(self):
        self._new()
        r = self._run("build", "-t", "win", "--win-engine", "native", "--win-dry", cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout + r.stderr
        self.assertIn("windres", out)
        self.assertIn("-mwindows", out)
        self.assertIn("wv2", out)  # -I 指向 WebView2 头文件目录
        self.assertEqual(self.log.read_text(), "", "dry-run 不该真的调编译器")

    def test_win_native_builds_bundle(self):
        self._new()
        r = self._run("build", "-t", "win", "--win-engine", "native", "--json", cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        item = json.loads(r.stdout)["artifacts"][0]
        self.assertEqual(item["engine"], "native")
        bundle = Path(item["path"])
        self.assertTrue(bundle.exists())
        with zipfile.ZipFile(bundle) as zf:
            names = zf.namelist()
        self.assertIn("demo.exe", names)
        self.assertIn("WebView2Loader.dll", names)

        calls = self.log.read_text()
        self.assertLess(calls.index("windres"), calls.index("cxx"))
        work = self.proj / "dist" / ".build" / "demo-win-native"
        rc = (work / "resources.rc").read_text()
        self.assertIn("RCDATA", rc)
        self.assertIn("index.html", rc)
        self.assertIn("1 24 \"app.manifest\"", rc)
        header = (work / "assets.h").read_text()
        self.assertIn("L\"index.html\"", header)
        self.assertIn("ASSET_COUNT", header)

    def test_win_native_refuses_python(self):
        self._new("python")
        r = self._run("build", "-t", "win", "--win-engine", "native", cwd=self.proj)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("解释器", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
