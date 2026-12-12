"""Local fake CLIs only; no accounts, network, or live project state."""
import importlib.util
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


@unittest.skipIf(sys.platform == "win32", "POSIX process-group regression")
class CliCleanupTests(unittest.TestCase):
    def test_completed_cli_cleans_background_descendants(self):
        for exit_code in (0, 7):
            with self.subTest(exit_code=exit_code), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
                spec = importlib.util.spec_from_file_location("completed_trialog", root / "trialog.py")
                module = importlib.util.module_from_spec(spec)
                with patch.dict(os.environ, {"TRIALOG_PORT": "8799"}):
                    spec.loader.exec_module(module)
                    module._JAIL['why'] = 'изключено в теста'   # тук се проверява самото пускане; заключването е в test_jail.py
                group_file, ready, late = (root / name for name in ("group.pid", "ready", "late"))
                child = (
                    "import signal,time,pathlib,sys; "
                    "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
                    "pathlib.Path(sys.argv[1]).touch(); time.sleep(.5); "
                    "pathlib.Path(sys.argv[2]).touch(); time.sleep(60)"
                )
                parent = (
                    "import os,pathlib,subprocess,sys,time\n"
                    "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
                    "subprocess.Popen([sys.executable,'-c',sys.argv[4],sys.argv[2],sys.argv[3]], "
                    "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
                    "while not pathlib.Path(sys.argv[2]).exists(): time.sleep(.01)\n"
                    "print('ok',flush=True)\n"
                    "sys.exit(int(sys.argv[5]))\n"
                )
                agent = {"argv": [sys.executable, "-c", parent, str(group_file), str(ready),
                                  str(late), child, str(exit_code)], "timeout": 3}
                try:
                    out, error = module.call_agent("fake", agent, "local test")
                    self.assertTrue(ready.exists())
                    if exit_code == 0:
                        self.assertEqual((out, error), ("ok", None))
                    else:
                        self.assertIsNone(out)
                        self.assertIn("код 7", error)
                    self.assertIsNone(module.RT["proc"])
                    time.sleep(.7)
                    self.assertFalse(late.exists(), "background child kept executing after CLI exit")
                finally:
                    if group_file.exists():
                        try:
                            os.killpg(int(group_file.read_text()), signal.SIGKILL)
                        except ProcessLookupError:
                            pass

    def test_timeout_cleans_descendants_even_after_parent_exits(self):
        for parent_exits in (True, False):
            with self.subTest(parent_exits=parent_exits), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
                spec = importlib.util.spec_from_file_location("isolated_trialog", root / "trialog.py")
                module = importlib.util.module_from_spec(spec)
                with patch.dict(os.environ, {"TRIALOG_PORT": "8799"}):
                    spec.loader.exec_module(module)
                    module._JAIL['why'] = 'изключено в теста'   # тук се проверява самото пускане; заключването е в test_jail.py
                group_file = root / "group.pid"
                ready = root / "ready"
                child = (
                    "import signal,time,pathlib,sys; "
                    "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
                    "pathlib.Path(sys.argv[1]).touch(); time.sleep(60)"
                )
                parent = (
                    "import os,pathlib,subprocess,sys,time\n"
                    "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
                    "subprocess.Popen([sys.executable,'-c',sys.argv[3],sys.argv[2]])\n"
                    "while not pathlib.Path(sys.argv[2]).exists(): time.sleep(.01)\n"
                    + ("" if parent_exits else "time.sleep(60)\n")
                )
                agent = {"argv": [sys.executable, "-c", parent, str(group_file), str(ready), child],
                         "timeout": 1}
                try:
                    start = time.monotonic()
                    out, error = module.call_agent("fake", agent, "local test")
                    elapsed = time.monotonic() - start
                    self.assertTrue(ready.exists(), "child installed SIGTERM handler")
                    self.assertIsNone(out)
                    self.assertEqual(error, "таймаут 1s")
                    self.assertIsNone(module.RT["proc"])
                    # The child inherits both pipes: communicate cannot finish
                    # promptly unless cleanup also terminates that child.
                    self.assertLess(elapsed, 4, f"inherited pipes remained open: {elapsed:.1f}s")
                finally:
                    if group_file.exists():
                        try:
                            os.killpg(int(group_file.read_text()), signal.SIGKILL)
                        except ProcessLookupError:
                            pass


if __name__ == "__main__":
    unittest.main()
