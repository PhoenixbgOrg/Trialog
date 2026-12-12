# SPDX-License-Identifier: AGPL-3.0-or-later
"""Фалшив процес с pid 1 не бива да затваря всички програми на човека.
killpg е подменен: тестът не праща истински сигнали."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("kill_guard_trialog", ROOT / "trialog.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class KillGuardTests(unittest.TestCase):
    def test_never_signals_session_or_own_group(self):
        own = os.getpgrp()
        for pid in (MagicMock(), None, True, -1, 0, 1, "5", own):
            with self.subTest(pid=repr(pid)), patch.object(m.os, "killpg") as kill:
                m.kill_proc(MagicMock(pid=pid))
                kill.assert_not_called()

    def test_real_child_group_is_still_stopped(self):
        with patch.object(m.os, "killpg", side_effect=ProcessLookupError) as kill:
            m.kill_proc(MagicMock(pid=os.getpgrp() + 100000))
            kill.assert_called_once()


if __name__ == "__main__":
    unittest.main()
