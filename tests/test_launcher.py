#!/usr/bin/env python3
"""kiln.exe 这个启动器的检查。

大部分在 Linux CI 上做不了（跑不了 Windows 程序），能验的先验：
  - 产出的 exe 是不是 PE32+ 控制台程序
  - 里面内嵌的 kiln 源码包完不完整
  - 起步那份源码跟仓库里的 kiln 包对不对得上

没编 exe 的环境自动跳过。
"""

import io
import unittest
import zipfile
from pathlib import Path

from kiln import pe

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "bootstrap" / "kiln.exe"


@unittest.skipUnless(EXE.exists(), "还没编 exe：python bootstrap/build.py")
class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.raw = EXE.read_bytes()

    def test_is_windows_console_app(self):
        info = pe.parse(EXE)
        self.assertTrue(info.valid)
        self.assertEqual(info.machine, "x64")
        # 双击要能看到菜单，所以必须是控制台子系统，不能是 gui
        self.assertEqual(info.subsystem, "console")

    def test_embedded_zip_intact(self):
        start = self.raw.find(b"PK\x03\x04")
        eocd = self.raw.rfind(b"PK\x05\x06")
        self.assertTrue(start > 0 and eocd > start)
        end = eocd + 22 + int.from_bytes(self.raw[eocd + 20:eocd + 22], "little")
        z = zipfile.ZipFile(io.BytesIO(self.raw[start:end]))
        self.assertIsNone(z.testzip())
        names = z.namelist()
        for need in ("kiln/cli.py", "kiln/__main__.py", "kiln/android_native.py"):
            self.assertIn(need, names)

    def test_embedded_version_matches(self):
        start = self.raw.find(b"PK\x03\x04")
        eocd = self.raw.rfind(b"PK\x05\x06")
        end = eocd + 22 + int.from_bytes(self.raw[eocd + 20:eocd + 22], "little")
        z = zipfile.ZipFile(io.BytesIO(self.raw[start:end]))
        init = z.read("kiln/__init__.py").decode()
        version = init.split('__version__ = "')[1].split('"')[0]
        csrc = (ROOT / "bootstrap" / "launcher.c").read_text()
        self.assertIn(f'KILN_VERSION_A "{version}"', csrc,
                      "launcher.c 的版本号和 kiln 包不一致，用户会反复重解压")


class BatchTest(unittest.TestCase):
    """kiln.bat 跑不了就只能静态看：编码、换行、跳转标签，这三样错了双击必然翻车。"""

    def setUp(self):
        self.raw = (ROOT / "bootstrap" / "kiln.bat").read_bytes()
        self.text = self.raw.decode("utf-8")

    def test_no_bom_and_crlf(self):
        self.assertNotEqual(self.raw[:3], b"\xef\xbb\xbf", "带 BOM 的 bat 第一行会被当成命令，报错")
        self.assertEqual(self.raw.count(b"\n"), self.raw.count(b"\r\n"), "有裸 LF，cmd 解析 goto 会出岔")

    def test_chcp_first(self):
        # 中文要能显示，必须先切 65001，而且不能晚于任何中文输出
        head = self.text.splitlines()[:3]
        self.assertTrue(any("chcp 65001" in l for l in head), head)

    def test_all_labels_defined(self):
        import re
        defined = set(re.findall(r"(?m)^:(\w+)", self.text))
        used = set(re.findall(r"goto\s+(\w+)", self.text))
        used |= set(re.findall(r"call\s+:(\w+)", self.text))
        missing = used - defined
        self.assertFalse(missing, f"这些标签没定义：{missing}")

    def test_pipe_not_escaped_inside_quotes(self):
        # "-Command \"... ^| ...\" 里的 ^ 会被原样送进 PowerShell，直接语法错
        for line in self.text.splitlines():
            if "-Command" in line:
                self.assertNotIn("^|", line, line)

    def test_shares_python_with_exe(self):
        # bat 和 exe 得用同一个 %LOCALAPPDATA%\Kiln，不然装两遍
        self.assertIn("%LOCALAPPDATA%\\Kiln", self.text)
        self.assertIn("%PYDIR%\\python.exe", self.text)


if __name__ == "__main__":
    unittest.main()
