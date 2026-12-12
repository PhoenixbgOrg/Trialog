# SPDX-License-Identifier: AGPL-3.0-or-later
"""Дълго „+“ предложение не се губи тихо (причина за зацикляне в рунд 13–15)."""
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch


class LongProposalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
        spec = importlib.util.spec_from_file_location("long_trialog", root / "trialog.py")
        self.m = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"TRIALOG_PORT": "8799"}):
            spec.loader.exec_module(self.m)
        os.makedirs(self.m.PROJECTS, exist_ok=True)
        self.p = {"id": "20261212-140000-ab12", "checklist": [], "messages": [], "decisions": [], "owners": {}}

    def tearDown(self):
        self.tmp.cleanup()

    def test_350_chars_is_added(self):
        t = "а" * 350                       # старото ограничение (300) го губеше без следа
        self.m.apply_markers(self.p, "Claude", "+ " + t + "\nГЛАС: ПРОДЪЛЖАВАМЕ")
        self.assertEqual([c["text"] for c in self.p["checklist"]], [t])

    def test_too_long_is_reported(self):
        self.m.apply_markers(self.p, "Grok", "+ " + "б" * 700)
        self.assertEqual(self.p["checklist"], [])
        self.assertTrue(any("НЕ е добавено" in x.get("text", "") for x in self.p["messages"]))


if __name__ == "__main__":
    unittest.main()
