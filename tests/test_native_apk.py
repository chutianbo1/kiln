"""原生 APK 引擎的编排测试：用假 SDK 把每一步都跑一遍，验证命令顺序和产物。

真的 aapt2/javac/d8 这台机器上没有（也没网），所以这里造一套同名假工具，
每个假的都会把自己收到的参数写进 log，并产出下游需要的东西。
能证明的是"流程和参数对不对"，不能证明"真 SDK 一定出包"。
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

FAKE = '''#!/usr/bin/env python3
import sys, zipfile, shutil, pathlib
name, args = "{name}", sys.argv[1:]
log = pathlib.Path({log!r})
with log.open("a") as f:
    f.write(name + " " + " ".join(args) + "\\n")

if name == "aapt2" and args and args[0] == "compile":
    out = pathlib.Path(args[args.index("-o") + 1])
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("res/mipmap/ic_launcher.flat", b"flat")
elif name == "aapt2" and args and args[0] == "link":
    out = pathlib.Path(args[args.index("-o") + 1])
    javadir = pathlib.Path(args[args.index("--java") + 1])
    javadir.mkdir(parents=True, exist_ok=True)
    pkg = {pkg!r}
    (javadir / "R.java").write_text("package " + pkg + "; public final class R {{}}")
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("AndroidManifest.xml", b"<binary>")
        z.writestr("assets/www/index.html", b"<h1>hi</h1>")
elif name == "javac":
    d = pathlib.Path(args[args.index("-d") + 1])
    pkg = {pkg!r}
    target = d / pathlib.Path(*pkg.split("."))
    target.mkdir(parents=True, exist_ok=True)
    (target / "MainActivity.class").write_bytes(b"\\xca\\xfe\\xba\\xbe")
elif name == "d8":
    out = pathlib.Path(args[args.index("--output") + 1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "classes.dex").write_bytes(b"dex\\n035\\x00")
elif name == "zipalign":
    shutil.copy2(args[-2], args[-1])
elif name == "apksigner" and args and args[0] == "sign":
    shutil.copy2(args[-1], args[args.index("--out") + 1])
'''

SDK_VARS = ("KILN_ANDROID_HOME", "ANDROID_HOME", "ANDROID_SDK_ROOT")


def _strip_sdk_env(env: dict) -> dict:
    """CI 镜像上带 ANDROID_HOME，不清掉的话"没 SDK"这种用例根本测不到。"""
    for var in SDK_VARS:
        env.pop(var, None)
    return env


class NativeApkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kiln-native-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.sdk = self.tmp / "sdk"
        (self.sdk / "build-tools" / "34.0.0").mkdir(parents=True)
        (self.sdk / "platforms" / "android-34").mkdir(parents=True)
        (self.sdk / "platforms" / "android-34" / "android.jar").write_bytes(b"PK\\x03\\x04")
        self.log = self.tmp / "calls.log"
        self.log.write_text("")
        for tool in ("aapt2", "javac", "d8", "zipalign", "apksigner"):
            f = self.sdk / "build-tools" / "34.0.0" / tool
            f.write_text(FAKE.format(name=tool, log=str(self.log), pkg="io.kiln.demo"))
            f.chmod(f.stat().st_mode | stat.S_IEXEC)

        self.workdir = self.tmp / "w"
        self.workdir.mkdir()
        self.proj = self.workdir / "demo"

    def _env(self):
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        _strip_sdk_env(env)
        env["KILN_ANDROID_HOME"] = str(self.sdk)
        env["PYTHONPATH"] = str(ROOT)
        return env

    def _run(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-m", "kiln", *args],
                              cwd=cwd or self.workdir, env=self._env(),
                              capture_output=True, text=True, timeout=180)

    def _new(self):
        r = self._run("new", "demo", "-t", "html")
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.proj

    def test_dry_run_prints_commands_without_touching_disk(self):
        self._new()
        r = self._run("build", "-t", "apk", "--apk-engine", "native", "--apk-dry", cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        for needle in ("aapt2 compile", "aapt2 link", "javac", "d8", "zipalign", "apksigner sign"):
            self.assertIn(needle, out)
        self.assertEqual(self.log.read_text(), "", "dry-run 不该真的调工具")

    def test_full_pipeline_order_and_artifact(self):
        self._new()
        r = self._run("build", "-t", "apk", "--apk-engine", "native", "--json", cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        payload = json.loads(r.stdout)
        item = payload["artifacts"][0]
        self.assertEqual(item["engine"], "native")
        apk = Path(item["path"])
        self.assertTrue(apk.exists(), "没产出 apk")
        self.assertTrue(apk.name.endswith(".apk"))

        calls = [ln.split()[0] for ln in self.log.read_text().strip().splitlines()]
        order = [c for c in calls if c in ("aapt2", "javac", "d8", "zipalign", "apksigner")]
        # aapt2 先是 compile 再 link，之后 javac → d8 → zipalign → apksigner
        self.assertEqual(order[:2], ["aapt2", "aapt2"])
        self.assertEqual(order[2:6], ["javac", "d8", "zipalign", "apksigner"])

        # classes.dex 被塞进去了
        with zipfile.ZipFile(apk) as zf:
            names = zf.namelist()
        self.assertIn("classes.dex", names)
        self.assertIn("assets/www/index.html", names)

    def test_manifest_and_java_source(self):
        self._new()
        self._run("build", "-t", "apk", "--apk-engine", "native", "--apk-dry", cwd=self.proj)
        work = self.proj / "dist" / ".build" / "demo-apk"
        manifest = (work / "AndroidManifest.xml").read_text()
        self.assertIn('package="io.kiln.demo"', manifest)
        self.assertIn('versionName="0.1.0"', manifest)
        self.assertIn("LAUNCHER", manifest)
        java = next(work.rglob("MainActivity.java")).read_text()
        self.assertIn("file:///android_asset/www/index.html", java)
        self.assertIn("setJavaScriptEnabled(true)", java)

    def test_missing_sdk_explains_magic(self):
        env = _strip_sdk_env(self._env())
        self._new()
        # 显式要 native 但没 SDK：报错，并说清楚要开魔法
        r = subprocess.run([sys.executable, "-m", "kiln", "build", "-t", "apk", "--apk-engine", "native"],
                           cwd=self.proj, env=env, capture_output=True, text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("魔法", r.stdout + r.stderr)
        self.assertIn("build-tools", r.stdout + r.stderr)

        # auto 但没 SDK：退回 kivy 工程，并说明为什么
        r2 = subprocess.run([sys.executable, "-m", "kiln", "build", "-t", "apk", "--apk-engine", "auto"],
                            cwd=self.proj, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("kivy", r2.stdout + r2.stderr)


if __name__ == "__main__":
    unittest.main()
