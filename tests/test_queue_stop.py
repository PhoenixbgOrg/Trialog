# SPDX-License-Identifier: AGPL-3.0-or-later
"""„Стоп“ за проект на опашка, стари проекти не тръгват сами, броят на предложените.

Фалшиви агенти, без мрежа, без сървър и без живи проекти: копие на trialog.py във временна папка.
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
A, B, C = (f"20261212-10000{i}-ab0{i}" for i in (1, 2, 3))


def _agent(name):
    return {"name": name, "enabled": True, "argv": ["unused"], "calls_day": 20, "timeout": 5, "tier": "free"}


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="trialog-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copyfile(ROOT / "trialog.py", root / "trialog.py")
        spec = importlib.util.spec_from_file_location("queue_trialog", root / "trialog.py")
        self.m = m = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"TRIALOG_PORT": "8799"}):
            spec.loader.exec_module(m)
        (root / "agents.json").write_text(json.dumps({"claude": _agent("Claude"), "grok": _agent("Grok")}),
                                          encoding="utf-8")
        os.makedirs(m.PROJECTS, exist_ok=True)
        self.started, self.killed = [], []

        def start(pid, reset_session):
            self.started.append(pid)
            m.RT.update(pid=pid, stop=False)
        for name, fn in (("start_runner", start), ("kill_proc", lambda p=None: self.killed.append(p))):
            pt = patch.object(m, name, fn)
            pt.start()
            self.addCleanup(pt.stop)

    def project(self, pid, status="paused", **kw):
        self.m.save({"id": pid, "title": "т", "task": "задача", "agents": ["claude", "grok"], "mode": "talk",
                     "work_dir": None, "lang": "български", "saver": True, "status": status, "reason": "",
                     "created": "t", "updated": "t", "round": 0, "messages": [], "checklist": [], "decisions": [],
                     "pending_user": [], "stall": 0, "no_checklist": 0, "ask": None, **kw})

    def route(self, path, **d):
        return self.m.H.route(None, path, d)

    def status(self, pid):
        return self.m.load(pid)["status"]

    def finish_current(self):
        """Истинският край на runner-а: текущият проект вече чака собственика."""
        p = self.m.load(A)
        p["status"] = "waiting_owner"
        self.m.save(p)
        self.m.run_project(A)

    def test_stop_queued_leaves_current_and_others(self):
        self.project(A, "active")
        self.project(B)
        self.project(C)
        self.m.RT["pid"] = A
        self.route("/api/say", id=B, text="продължете")
        self.route("/api/say", id=C, text="продължете")
        self.assertEqual(self.m.RT["queue"], [B, C])
        self.route("/api/stop", id=B)
        self.assertEqual(self.m.RT["queue"], [C])
        self.assertEqual((self.status(A), self.status(B), self.status(C)), ("active", "paused", "queued"))
        self.assertIs(self.m.RT["stop"], False)
        self.assertEqual((self.killed, self.started), ([], []))

    def test_stop_current_by_id(self):
        self.project(A, "active")
        self.m.RT["pid"] = A
        self.route("/api/stop", id=A)
        self.assertIs(self.m.RT["stop"], True)
        self.assertEqual(len(self.killed), 1)

    def test_stop_idle_project_does_not_stop_current(self):
        self.project(A, "active")
        self.project(B)
        self.m.RT["pid"] = A
        self.route("/api/stop", id=B)
        self.assertIs(self.m.RT["stop"], False)
        self.assertEqual((self.killed, self.status(B)), ([], "paused"))

    def test_recent_click_starts_from_queue(self):
        self.project(A, "active")
        self.project(B)
        self.m.RT["pid"] = A
        self.route("/api/say", id=B, text="продължете")
        self.finish_current()
        self.assertEqual((self.started, self.status(B)), ([B], "active"))

    def test_old_or_unclicked_is_paused_and_next_recent_starts(self):
        self.project(A, "active")
        self.project(B, user_start=time.time() - 25 * 3600)
        self.project(C)                                    # стар файл без user_start
        self.m.RT["pid"] = A
        for pid in (B, C):                                 # автоматично връщане, не бутон
            self.m.enqueue(self.m.load(pid))
        D = "20261212-100004-ab04"
        self.project(D)
        self.route("/api/say", id=D, text="продължете")
        self.finish_current()
        self.assertEqual(self.started, [D])
        for pid in (B, C):
            p = self.m.load(pid)
            self.assertEqual((p["status"], p["reason"]), ("paused", self.m.QUEUE_STALE))

    def test_project_queued_during_agent_test_starts_after_it(self):
        self.project(B)

        def call(*a, **k):
            self.route("/api/say", id=B, text="продължете")
            return None, "грешка"
        with patch.object(self.m, "call_agent", call):
            self.route("/api/agent", id="claude", action="test")
        self.assertEqual(self.started, [B])

    def test_plain_status_counts_proposed(self):
        def c(n, ok, ev=None, rej=False):
            return {"n": n, "text": "к", "approved": ok, "rejected": rej, "evidence": ev, "by": "Grok"}
        self.project(A, "active", checklist=[c(1, True, "x"), c(2, True), c(3, False), c(4, False, rej=True)])
        self.assertTrue(self.m.plain_status(self.m.load(A)).startswith("Готови 1 от 2 (още 1 предложени)."))

    def test_ui_stop_button_and_english(self):
        ui = (ROOT / "ui.html").read_text(encoding="utf-8")
        self.assertIn("$('#stop').hidden=!running&&p.status!=='queued'", ui)
        self.assertIn("post('/api/stop',{id:cur})", ui)
        for text in (self.m.QUEUE_STALE, "махнат от опашката от собственика"):
            self.assertIn(f'"{text}": "', ui)


if __name__ == "__main__":
    unittest.main()
