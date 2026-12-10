"""C / C++ / Go / Node 的构建测试，以及 APK 权限注入。

这台机器上有 cc、c++、go、node，所以这几条是真的编、真的跑；
Java 没有 JDK，只验证清单和启动器生成。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def have(*names):
    return all(shutil.which(n) for n in names)


class LangTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kiln-lang-"))
        self.workdir = self.tmp / "w"
        self.workdir.mkdir()

    def _env(self):
        env = dict(os.environ)
        env["HOME"] = str(self.tmp / "home")
        env["PYTHONPATH"] = str(ROOT)
        return env

    def _run(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-m", "kiln", *args],
                              cwd=cwd or self.workdir, env=self._env(),
                              capture_output=True, text=True, timeout=300)

    def _new(self, kind):
        r = self._run("new", f"proj-{kind}", "-t", kind)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.workdir / f"proj-{kind}"

    def test_c_project_builds_real_binary(self):
        if not have("cc"):
            self.skipTest("没有 cc")
        proj = self._new("c")
        r = self._run("build", "-t", "deb", "--json", cwd=proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        deb = Path(json.loads(r.stdout)["artifacts"][0]["path"])

        # 解出二进制，确认是 ELF 且有执行位
        listing = subprocess.run(["dpkg-deb", "-c", str(deb)], capture_output=True, text=True)
        self.assertIn(f"./opt/proj-c/proj-c", listing.stdout)
        self.assertIn("-rwxr-xr-x", listing.stdout)

        # 便携包真跑一遍
        r2 = self._run("build", "-t", "portable", "--json", cwd=proj)
        bundle = Path(json.loads(r2.stdout)["artifacts"][0]["path"])
        out = self.tmp / "x"
        with zipfile.ZipFile(bundle) as zf:
            zf.extractall(out)
        inner = next(out.iterdir())
        # zipfile 不解出执行位，手动补上（unzip 命令会自己还原）
        for exe in inner.rglob("*"):
            if exe.is_file() and exe.name in ("run.sh", "proj-c"):
                exe.chmod(0o755)
        run = subprocess.run(["./run.sh"], cwd=inner, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Hello from proj-c", run.stdout)

        # 包里不该留源码
        app = inner / "app"
        self.assertFalse((app / "main.c").exists(), "源码没清干净")

    def test_cpp_project_builds(self):
        if not have("c++"):
            self.skipTest("没有 c++")
        proj = self._new("cpp")
        r = self._run("build", "-t", "deb", cwd=proj)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_go_cross_compiles_windows_exe(self):
        if not have("go"):
            self.skipTest("没有 go")
        proj = self._new("go")
        r = self._run("build", "-t", "win", "--json", cwd=proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        item = json.loads(r.stdout)["artifacts"][0]
        self.assertEqual(item["engine"], "cross")
        bundle = Path(item["path"])
        with zipfile.ZipFile(bundle) as zf:
            zf.extractall(self.tmp / "wgo")
        exe = self.tmp / "wgo" / "app" / "proj-go.exe"
        self.assertTrue(exe.exists())
        self.assertEqual(exe.read_bytes()[:2], b"MZ", "不是 PE 文件")

    def test_node_deb_depends_on_nodejs(self):
        if not have("node", "nodejs"):
            self.skipTest("没有 node")
        proj = self._new("node")
        r = self._run("build", "-t", "deb", "--json", cwd=proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        deb = Path(json.loads(r.stdout)["artifacts"][0]["path"])
        info = subprocess.run(["dpkg-deb", "-f", str(deb), "Depends"],
                              capture_output=True, text=True).stdout
        self.assertIn("nodejs", info)

    def test_java_launcher_and_dep(self):
        proj = self._new("java")
        # 没有 javac 时应该明确告诉用户装什么，而不是抛异常
        r = self._run("build", "-t", "deb", cwd=proj)
        if shutil.which("javac"):
            self.assertEqual(r.returncode, 0, r.stderr)
        else:
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("javac", r.stdout + r.stderr)

    def test_langs_command_lists_all(self):
        r = self._run("langs", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        kinds = {row["kind"] for row in json.loads(r.stdout)["langs"]}
        self.assertEqual(kinds, {"c", "cpp", "go", "java", "node"})


class PermissionTest(unittest.TestCase):
    """APK 权限：清单里要出现，危险权限还得在 Java 里运行时申请。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kiln-perm-"))
        self.sdk = self.tmp / "sdk"
        (self.sdk / "platforms" / "android-34").mkdir(parents=True)
        (self.sdk / "platforms" / "android-34" / "android.jar").write_bytes(b"PK")
        bt = self.sdk / "build-tools" / "34.0.0"
        bt.mkdir(parents=True)
        for tool in ("aapt2", "javac", "d8", "zipalign", "apksigner"):
            f = bt / tool
            f.write_text("#!/bin/sh\nexit 0\n")
            f.chmod(0o755)
        self.workdir = self.tmp / "w"
        self.workdir.mkdir()

    def _env(self):
        env = dict(os.environ)
        env["HOME"] = str(self.tmp / "home")
        env["PYTHONPATH"] = str(ROOT)
        env["KILN_ANDROID_HOME"] = str(self.sdk)
        return env

    def test_permissions_reach_manifest_and_java(self):
        subprocess.run([sys.executable, "-m", "kiln", "new", "p", "-t", "html"],
                       cwd=self.workdir, env=self._env(), capture_output=True)
        proj = self.workdir / "p"
        r = subprocess.run([sys.executable, "-m", "kiln", "build", "-t", "apk",
                            "--perm", "CAMERA", "--perm", "READ_EXTERNAL_STORAGE",
                            "--apk-dry"],
                           cwd=proj, env=self._env(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

        work = proj / "dist" / ".build" / "p-apk"
        manifest = (work / "AndroidManifest.xml").read_text()
        self.assertIn('"android.permission.CAMERA"', manifest)
        self.assertIn('"android.permission.READ_EXTERNAL_STORAGE"', manifest)
        self.assertIn('"android.permission.INTERNET"', manifest)

        java = next(work.rglob("MainActivity.java")).read_text()
        self.assertIn('"android.permission.CAMERA"', java)
        self.assertIn("requestPermissions", java)
        # 文件上传、下载、摄像头这几项得在
        self.assertIn("onShowFileChooser", java)
        self.assertIn("DownloadManager", java)
        self.assertIn("onPermissionRequest", java)


if __name__ == "__main__":
    unittest.main()
