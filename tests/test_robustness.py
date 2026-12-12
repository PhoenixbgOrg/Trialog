# SPDX-License-Identifier: AGPL-3.0-or-later
"""Поправени дефекти: фалшив „лимит“, програма, която не тръгва, и лични файлове, четими от други."""
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("robust_trialog", ROOT / "trialog.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m._JAIL["why"] = "изключено в теста"


class Robustness(unittest.TestCase):
    def test_only_real_limits_count_as_limits(self):
        for t in ("rate limit exceeded", "HTTP 429 Too Many Requests", "You have hit your usage limit", "quota used up",
                  "You've reached your 5-hour limit", "Limit reached. Resets at 5pm"):
            self.assertTrue(m.LIMIT_RE.search(t), t)
        for t in ("failed to generate a response", "operation not permitted", "could not migrate settings",
                  "port 14290 is busy", "unlimited plan: network error"):
            self.assertFalse(m.LIMIT_RE.search(t), t)

    def test_program_that_cannot_start_does_not_stop_the_task(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, "WORKDIR", tmp), \
                patch.object(m.subprocess, "Popen", side_effect=OSError(7, "Argument list too long")):
            out, err = m.call_agent("fake", {"argv": ["sh"]}, "x")
        self.assertIsNone(out)
        self.assertIn("програмата не тръгна", err)

    @unittest.skipIf(sys.platform == "win32", "права на файлове в Linux и macOS")
    def test_saved_files_are_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, "x.json")
            m.atomic_write(f, "{}")
            self.assertEqual(stat.S_IMODE(os.stat(f).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
