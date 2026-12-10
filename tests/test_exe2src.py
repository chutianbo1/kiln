"""exe2src：从 exe 反推源码工程。

exe 都是现造的假 PE（结构按格式拼，内容随便），重点验证：
识别对不对、asar/pyinstaller 能不能真拆出文件、拿不回源码时给的骨架在不在。
"""

import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kiln import asar, pe, pyinstaller  # noqa: E402


def make_pe(overlay: bytes = b"", marks: bytes = b"", subsystem: int = 2) -> bytes:
    """拼一个最小的 PE：DOS 头 + PE 头 + 一个 .text 节 + 附加数据。"""
    text = b"\x90" * 0x40
    e_lfanew = 0x80
    head = bytearray(b"\0" * e_lfanew)
    head[0:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, e_lfanew)

    coff = struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, 0xF0, 0x22)
    opt = bytearray(0xF0)
    struct.pack_into("<H", opt, 0, 0x20B)          # PE32+
    struct.pack_into("<H", opt, 68, subsystem)
    sect_ptr = e_lfanew + 4 + len(coff) + 0xF0
    sect = b".text\0\0\0" + struct.pack("<IIII", len(text), sect_ptr, len(text), sect_ptr + len(text))
    sect += b"\0" * 16
    body = b"PE\0\0" + coff + bytes(opt) + sect + text
    return bytes(head) + body + marks + overlay


def make_asar(files: dict) -> bytes:
    """按 asar 的格式打包：4 / header 大小 / json 长度 / json / 内容。"""
    tree = {"files": {}}
    blobs = []
    offset = 0
    for path, content in files.items():
        parts = path.split("/")
        node = tree
        for part in parts[:-1]:
            node = node["files"].setdefault(part, {"files": {}})
        node["files"][parts[-1]] = {"size": len(content), "offset": str(offset)}
        blobs.append(content)
        offset += len(content)
    raw = json.dumps(tree).encode("utf-8")
    header = struct.pack("<I", 4 + len(raw)) + struct.pack("<I", len(raw))
    return struct.pack("<I", 4) + header + raw + b"".join(blobs)


def make_pyinstaller(files: dict) -> bytes:
    """自己拼一份 PyInstaller 档案，格式照它源码来。"""
    archive = bytearray()
    toc = []
    for name, content in files.items():
        data = zlib.compress(content)
        toc.append((name, len(archive), len(data), len(content), 1, "s"))
        archive += data
    toc_offset = len(archive)
    table = bytearray()
    for name, off, csize, usize, flag, typecode in toc:
        raw_name = name.encode()
        entry_len = 18 + len(raw_name)
        entry = struct.pack("<IIIIB c", entry_len, off, csize, usize, flag, typecode.encode())
        table += entry + raw_name
    archive += table
    pkg_len = len(archive) + 88          # PyInstaller 把 cookie 自己也算进去
    cookie = struct.pack("!8sIIII64s", pyinstaller.MAGIC, pkg_len, toc_offset,
                         len(table), 311, b"python311.dll")
    return bytes(archive) + cookie


class Exe2SrcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kiln-exe2src-"))

    def _run(self, exe: Path, out: Path):
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.tmp), "PYTHONPATH": str(ROOT)}
        return subprocess.run([sys.executable, "-m", "kiln", "exe2src", str(exe), "-o", str(out)],
                              env=env, capture_output=True, text=True, timeout=120)

    # ---------- 基础解析 ----------
    def test_pe_header_parsing(self):
        f = self.tmp / "a.exe"
        f.write_bytes(make_pe())
        info = pe.parse(f)
        self.assertTrue(info.valid)
        self.assertEqual(info.machine, "x64")
        self.assertEqual(info.subsystem, "gui")
        self.assertGreater(info.overlay_offset, 0)

    def test_asar_roundtrip(self):
        blob = make_asar({"index.html": b"<h1>hi</h1>", "js/app.js": b"console.log(1)"})
        dest = self.tmp / "asar-out"
        files = asar.extract(blob, dest)
        self.assertIn("index.html", files)
        self.assertEqual((dest / "index.html").read_bytes(), b"<h1>hi</h1>")
        self.assertEqual((dest / "js" / "app.js").read_bytes(), b"console.log(1)")

    def test_pyinstaller_roundtrip(self):
        blob = make_pyinstaller({"app/main.py": b'print("hello")\n', "app/data.txt": b"xyz"})
        dest = self.tmp / "pyi-out"
        files = pyinstaller.extract(blob, dest)
        self.assertIn("app/main.py", files)
        self.assertEqual((dest / "app" / "main.py").read_text(), 'print("hello")\n')

    # ---------- 三条路线 ----------
    def test_electron_exe_becomes_web_project(self):
        asar_blob = make_asar({"index.html": b"<h1>electron app</h1>",
                               "assets/a.css": b"body{}"})
        exe = self.tmp / "MyApp.exe"
        exe.write_bytes(make_pe(overlay=asar_blob, marks=b"app.asar electron"))

        out = self.tmp / "MyApp-src"
        r = self._run(exe, out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cfg = (out / "kiln.toml").read_text()
        self.assertIn('kind = "web"', cfg)
        self.assertTrue((out / "index.html").exists(), "网页没掏出来")
        self.assertTrue((out / "assets" / "a.css").exists())
        self.assertIn("Electron", (out / "REPORT.md").read_text())

    def test_pyinstaller_exe_becomes_python_project(self):
        blob = make_pyinstaller({"main.py": b'print("packed")\n'})
        exe = self.tmp / "tool.exe"
        exe.write_bytes(make_pe(overlay=blob, marks=b"_MEIPASS PyInstaller"))

        out = self.tmp / "tool-src"
        r = self._run(exe, out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cfg = (out / "kiln.toml").read_text()
        self.assertIn('kind = "python"', cfg)
        self.assertEqual((out / "main.py").read_text(), 'print("packed")\n')
        self.assertIn(".pyc", (out / "REPORT.md").read_text())

    def test_native_exe_gets_scaffold_and_honest_report(self):
        exe = self.tmp / "plain.exe"
        exe.write_bytes(make_pe())
        out = self.tmp / "plain-src"
        r = self._run(exe, out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cfg = (out / "kiln.toml").read_text()
        self.assertIn('kind = "c"', cfg)
        self.assertTrue((out / "main.c").exists())
        report = (out / "REPORT.md").read_text()
        self.assertIn("不可恢复", report)
        self.assertIn("x86 翻成 ARM", report)

    def test_generated_project_can_be_built(self):
        asar_blob = make_asar({"index.html": b"<h1>ok</h1>"})
        exe = self.tmp / "webapp.exe"
        exe.write_bytes(make_pe(overlay=asar_blob, marks=b"app.asar"))
        out = self.tmp / "webapp-src"
        self.assertEqual(self._run(exe, out).returncode, 0)

        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.tmp / "h"), "PYTHONPATH": str(ROOT)}
        build = subprocess.run([sys.executable, "-m", "kiln", "build", "-t", "portable"],
                               cwd=out, env=env, capture_output=True, text=True, timeout=180)
        self.assertEqual(build.returncode, 0, build.stdout + build.stderr)


if __name__ == "__main__":
    unittest.main()
