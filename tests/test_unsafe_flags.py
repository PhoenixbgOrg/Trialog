# SPDX-License-Identifier: AGPL-3.0-or-later
"""Изключена защита на CLI и стара настройка „Пълен достъп“ спират преди стартиране. Без мрежа и без CLI."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("flags_trialog", ROOT / "trialog.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m._JAIL['why'] = None   # тук се проверява самото пускане; заключването е в test_jail.py


class UnsafeFlags(unittest.TestCase):
    BAD = (["codex", "exec", "-s", "danger-full-access"], ["codex", "-c", 'sandbox_mode="danger-full-access"'],
           ["codex", "--dangerously-bypass-approvals-and-sandbox"], ["claude", "--dangerously-skip-permissions"],
           ["claude", "--permission-mode", "bypassPermissions"], ["grok", "--sandbox", "disabled"],
           ["grok", "--sandbox=off"], ["gemini", "--yolo"], ["gemini", "--approval-mode", "yolo"],
           ["kiro-cli", "chat", "--trust-all-tools"])

    def test_known_bypasses_never_start(self):
        for argv in self.BAD:
            for key, wd in (("argv", None), ("work_argv", str(ROOT))):
                a = {"argv": ["fake"], key: argv}
                with self.subTest(argv=argv, key=key), tempfile.TemporaryDirectory(prefix='trialog-flags-', dir='/tmp') as tmp, \
                        patch.object(m, "WORKDIR", tmp), \
                        patch.object(m, "settings", return_value={"level": "folder"}), \
                        patch.object(m.subprocess, "Popen") as launch:
                    out, err = m.call_agent("fake", a, "x", work_dir=wd)
                    self.assertIsNone(out)
                    self.assertIn("изключва защитата", err)
                    launch.assert_not_called()

    def test_extra_configured_arguments_never_bypass_check(self):
        cases = (
            ({"model": "fake", "model_args": ["--dangerously-skip-permissions"]}, None),
            ({"model": "fake", "model_args": ["off"], "argv": ["fake", "--sandbox"]}, None),
            ({"image_args": ["--no-sandbox", "{image_file}"]}, ["fake.png"]),
        )
        for extra, images in cases:
            adapter = {"argv": ["fake"], **extra}
            with self.subTest(extra=extra), \
                    tempfile.TemporaryDirectory(prefix='trialog-flags-', dir='/tmp') as tmp, \
                    patch.object(m, "WORKDIR", tmp), \
                    patch.object(m.subprocess, "Popen") as launch:
                out, err = m.call_agent("fake", adapter, "hello", image_paths=images)
                self.assertIsNone(out)
                self.assertIn("изключва защитата", err)
                launch.assert_not_called()

    def test_shipped_commands_are_allowed(self):
        for aid, a in json.loads((ROOT / "agents.example.json").read_text(encoding="utf-8")).items():
            if isinstance(a, dict):
                for key in ("argv", "work_argv"):
                    self.assertIsNone(m.unsafe_flag(a.get(key) or []), (aid, key))

    def test_detection_commands_have_no_desktop(self):
        done = Mock(returncode=0, stdout="", stderr="")
        a = {"argv": ["x"], "version_cmd": ["x"], "version_reject": "zzz", "plan_cmd": ["x"],
             "plan_regex": "q", "quota_cmd": ["x"]}
        with patch.dict(m.os.environ, {"DISPLAY": ":0"}), patch.object(m.shutil, "which", return_value="/x"), \
                patch.object(m.subprocess, "run", return_value=done) as run:
            m.detect("fake", a)
        self.assertEqual(run.call_count, 3)
        for call in run.call_args_list:
            self.assertNotIn("DISPLAY", call.kwargs["env"])
            self.assertEqual(call.kwargs["env"]["BROWSER"], "false")

    def test_ui_does_not_offer_full_access(self):
        ui = (ROOT / "ui.html").read_text(encoding="utf-8")
        self.assertNotIn('name="lvl" value="full"', ui)
        self.assertNotIn("само ако знаеш какво правиш", ui)


if __name__ == "__main__":
    unittest.main()
