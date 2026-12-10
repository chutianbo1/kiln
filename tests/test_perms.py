"""APK 权限开关的测试：增减逻辑、风险提示、写回配置。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kiln import perms, project as project_mod  # noqa: E402

CONFIG = '''[app]
name = "shop"
id = "io.kiln.shop"
version = "0.1.0"
kind = "html"
entry = "index.html"

[apk]
permissions = ["INTERNET", "CAMERA", "SEND_SMS"]
api = 34
'''


class PermsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kiln-perms-"))
        self.proj = self.tmp / "shop"
        self.proj.mkdir()
        (self.proj / "kiln.toml").write_text(CONFIG, encoding="utf-8")
        (self.proj / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
        self.p = project_mod.load(self.proj)

    def test_current_always_has_internet(self):
        self.assertEqual(perms.current(self.p), ["INTERNET", "CAMERA", "SEND_SMS"])

    def test_add_and_remove(self):
        names = perms.apply_cli(self.p, add=["record_audio"], remove=["SEND_SMS"])
        self.assertIn("RECORD_AUDIO", names)
        self.assertNotIn("SEND_SMS", names)

    def test_cannot_remove_internet(self):
        names = perms.apply_cli(self.p, remove=["INTERNET"])
        self.assertIn("INTERNET", names)

    def test_only_resets_the_list(self):
        names = perms.apply_cli(self.p, only=["INTERNET", "NFC"])
        self.assertEqual(names, ["INTERNET", "NFC"])

    def test_risk_points_out_the_scary_ones(self):
        count, notes = perms.risk(["INTERNET", "SEND_SMS", "CAMERA", "READ_CONTACTS"])
        self.assertEqual(count, 3)
        self.assertTrue(any("SEND_SMS" in n for n in notes))

    def test_many_dangerous_gets_a_warning(self):
        many = ["INTERNET", "CAMERA", "RECORD_AUDIO", "READ_CONTACTS", "READ_CALENDAR",
                "ACCESS_FINE_LOCATION"]
        _count, notes = perms.risk(many)
        self.assertTrue(any("够多了" in n for n in notes))

    def test_write_config_keeps_other_sections(self):
        perms.write_config(self.p, ["INTERNET", "NFC"])
        text = (self.proj / "kiln.toml").read_text()
        self.assertIn('permissions = ["INTERNET", "NFC"]', text)
        self.assertIn("[app]", text)
        self.assertIn("api = 34", text, "写回时把别的键弄丢了")

    def test_write_config_creates_apk_section_if_missing(self):
        (self.proj / "kiln.toml").write_text(
            '[app]\nname = "shop"\nid = "io.kiln.shop"\nkind = "html"\n', encoding="utf-8")
        p = project_mod.load(self.proj)
        perms.write_config(p, ["INTERNET", "CAMERA"])
        text = (self.proj / "kiln.toml").read_text()
        self.assertIn("[apk]", text)
        self.assertIn('permissions = ["INTERNET", "CAMERA"]', text)


class PermsCliTest(unittest.TestCase):
    def test_perms_add_write_and_json(self):
        tmp = Path(tempfile.mkdtemp(prefix="kiln-permscli-"))
        env = dict(os.environ)
        env["HOME"] = str(tmp / "home")
        env["PYTHONPATH"] = str(ROOT)
        subprocess.run([sys.executable, "-m", "kiln", "new", "shop", "-t", "html"],
                       cwd=tmp, env=env, capture_output=True)
        proj = tmp / "shop"

        r = subprocess.run([sys.executable, "-m", "kiln", "perms", "--add", "CAMERA",
                            "--rm", "INTERNET", "--json"],
                           cwd=proj, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        names = json.loads(r.stdout)["permissions"]
        self.assertIn("CAMERA", names)
        self.assertIn("INTERNET", names, "INTERNET 不该被删掉")

        r2 = subprocess.run([sys.executable, "-m", "kiln", "perms", "--add", "NFC", "-w"],
                            cwd=proj, env=env, capture_output=True, text=True)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        text = (proj / "kiln.toml").read_text()
        self.assertIn('"NFC"', text)


if __name__ == "__main__":
    unittest.main()
