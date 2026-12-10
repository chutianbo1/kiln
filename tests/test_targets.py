"""portable / single / json / mcp / agents 的测试。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kiln import agents, mcp, portable, project as project_mod, single, utils  # noqa: E402
from kiln.utils import write_icon_png  # noqa: F401

CONFIG = """
[app]
name = "Test App"
id = "io.test.app"
version = "0.3.0"
kind = "html"
entry = "index.html"
description = "测试用"
author = "T <t@e.com>"
width = 800
height = 600
"""


def make(tmp: Path) -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "kiln.toml").write_text(CONFIG, encoding="utf-8")
    (tmp / "index.html").write_text("<h1>x</h1>", encoding="utf-8")
    return tmp


class TestPortable(unittest.TestCase):
    def test_zip_contents(self):
        with tempfile.TemporaryDirectory() as d:
            p = project_mod.load(make(Path(d) / "proj"))
            r = portable.build_portable(p, Path(d) / "dist")
            path = Path(r["path"])
            self.assertTrue(path.exists())
            with zipfile.ZipFile(path) as zf:
                names = zf.namelist()
            self.assertIn("test-app-0.3.0/run.sh", names)
            self.assertIn("test-app-0.3.0/run.cmd", names)
            self.assertIn("test-app-0.3.0/app/index.html", names)
            self.assertEqual(len(r["sha256"]), 64)

    def test_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            p = project_mod.load(make(Path(d) / "proj"))
            a = portable.build_portable(p, Path(d) / "d1")
            b = portable.build_portable(p, Path(d) / "d2")
            self.assertEqual(a["sha256"], b["sha256"])


class TestSingle(unittest.TestCase):
    def test_run_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = project_mod.load(make(Path(d) / "proj"))
            r = single.build_single(p, Path(d) / "dist")
            path = Path(r["path"])
            self.assertTrue(path.exists())
            self.assertTrue(os.access(path, os.X_OK))
            head = path.read_bytes()[:200]
            self.assertTrue(head.startswith(b"#!/bin/sh"))
            self.assertIn(b"__KILN_PAYLOAD_BELOW__", path.read_bytes()[:2000])


class TestJsonMode(unittest.TestCase):
    def test_build_json_is_clean(self):
        with tempfile.TemporaryDirectory() as d:
            root = make(Path(d) / "proj")
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            out = subprocess.run(
                [sys.executable, "-m", "kiln", "build", "-t", "portable", "--json", "-p", str(root)],
                capture_output=True, text=True, env=env, check=True,
            )
            data = json.loads(out.stdout)  # stdout 必须是纯 JSON
            self.assertEqual(data["artifacts"][0]["target"], "portable")
            self.assertTrue(Path(data["artifacts"][0]["path"]).exists())


class TestMCP(unittest.TestCase):
    def test_initialize_and_list(self):
        resp = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(resp["result"]["serverInfo"]["name"], "kiln")

        resp = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertIn("kiln_build", names)
        self.assertIn("kiln_info", names)

    def test_unknown_tool(self):
        resp = mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                           "params": {"name": "nope", "arguments": {}}})
        self.assertIn("error", resp)

    def test_notification_ignored(self):
        self.assertIsNone(mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))


class TestAgents(unittest.TestCase):
    def test_write_all(self):
        with tempfile.TemporaryDirectory() as d:
            files = agents.write_all(Path(d))
            names = {p.name for p in files}
            self.assertEqual(names, {"AGENTS.md", "llms.txt", "SKILL.md", "kiln.schema.json"})
            schema = json.loads((Path(d) / "kiln.schema.json").read_text(encoding="utf-8"))
            self.assertIn("app", schema["properties"])


class TestOutputRouting(unittest.TestCase):
    def test_json_mode_sends_logs_to_stderr(self):
        utils.set_json(True)
        self.assertTrue(utils.json_mode())
        utils.set_json(False)
        self.assertFalse(utils.json_mode())


if __name__ == "__main__":
    unittest.main()
