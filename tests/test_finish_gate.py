# SPDX-License-Identifier: AGPL-3.0-or-later
"""Прост чат: без списък „Проекти“, без одобрения, без „Продължи“, „Потвърди“ и „Копирай за чат“."""
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from tests import test_queue_stop as fixture

A, B = fixture.A, fixture.B
UI = (fixture.ROOT / "ui.html").read_text(encoding="utf-8")
CONT = "ГЛАС: ПРОДЪЛЖАВАМЕ"


class SimpleChatTests(unittest.TestCase):
    setUp = fixture.QueueTests.setUp
    project = fixture.QueueTests.project
    route = fixture.QueueTests.route
    status = fixture.QueueTests.status

    def run_with(self, reply):
        calls = []

        def fake(aid, a, prompt, work_dir=None):
            calls.append(aid)
            return reply, None
        self.m.RT.update(pid=A, stop=False, session_calls=0)
        with patch.object(self.m, "call_agent", fake):
            self.m.run_project(A)
        return calls, self.m.load(A)

    def test_ui_has_no_projects_or_approval_controls(self):
        for gone in ("projectlist", "plist", 'id="resume"', 'id="finish"', 'id="brief"', "/api/checklist",
                     "/api/finish", "/api/resume", "/api/archive", ">Одобри<", "'Одобри'", "SET.admin"):
            self.assertNotIn(gone, UI)

    def test_server_has_no_approval_endpoints(self):
        self.project(A)
        for path in ("resume", "finish", "checklist", "auto", "archive"):
            with self.assertRaises(ValueError):
                self.route("/api/" + path, id=A, n=1, ok=True, on=True)

    def test_every_static_text_has_english(self):
        i18n = json.loads(re.search(r"const I18N=(\{.*?\});", UI, re.S).group(1))
        for bg in ("Нова задача", "Още настройки", "Спри предишната и започни тази", "Опитай пак", "готово", "спряно"):
            self.assertTrue(i18n.get(bg), bg)

    def test_simple_question_finishes_without_checklist(self):
        self.project(A, "active")
        calls, p = self.run_with("Отговорът е 4.\nГЛАС: ГОТОВО")
        self.assertEqual((len(calls), p["status"]), (2, "done"))

    def test_question_to_owner_does_not_stop_work(self):
        self.project(A, "active")
        calls, p = self.run_with("ВЪПРОС КЪМ СОБСТВЕНИКА: кой цвят?\n" + CONT)
        self.assertEqual(len(calls), 4)                     # и вторият рунд се изпълнява
        self.assertNotEqual(p["status"], "waiting_owner")
        self.assertIn("кой цвят?", self.m.plain_status(p))

    def test_one_ready_vote_is_not_the_end(self):
        crit = {"n": 1, "text": "к", "approved": True, "rejected": False, "by": "Claude", "evidence": None}
        self.project(A, "active", checklist=[crit], owners={"1": "Claude"}, sched_mark=0, round=1)
        calls, p = self.run_with("✓ 1: проверено\nГЛАС: ГОТОВО")
        self.assertEqual(calls[0], "claude")
        self.assertIn("grok", calls)                        # и другият трябва да потвърди
        self.assertEqual(p["status"], "done")

    def test_message_reopens_done_paused_and_limited(self):
        for st, extra in (("done", {}), ("paused", {}), ("waiting_owner", {"limit_ask": {"aid": "grok", "name": "Grok"},
                                                                      "benched": ["grok"]})):
            with self.subTest(st=st):
                self.started.clear()
                self.m.RT.update(pid=None, queue=[])
                self.project(A, st, ask="Claude: кой цвят?", stall=2, **extra)
                self.route("/api/say", id=A, text="синьо")
                p = self.m.load(A)
                self.assertEqual((self.started, p["status"], p["ask"], p["stall"]), ([A], "active", None, 0))
                self.assertIsNone(p.get("limit_ask"))

    def test_new_task_waits_then_replaces_previous(self):
        self.project(A, "active")
        self.project(B)
        self.m.RT["pid"] = A
        self.route("/api/say", id=B, text="започнете")
        self.assertEqual(self.status(B), "queued")
        self.assertEqual(self.m.current_project(), A)        # показва се работещият разговор
        self.route("/api/stop")                              # „Спри предишната и започни тази“
        self.m.run_project(A)
        self.assertEqual((self.status(A), self.started), ("paused", [B]))

    def test_default_work_folder_is_created(self):
        self.m.HOME = str(Path(self.m.BASE).parent)
        Path(self.m.SETTINGS_FILE).write_text('{"level": "full"}', encoding="utf-8")
        agents = json.loads(Path(self.m.AGENTS_FILE).read_text(encoding="utf-8"))
        agents["claude"]["work_argv"] = ["unused"]
        Path(self.m.AGENTS_FILE).write_text(json.dumps(agents), encoding="utf-8")
        # Предварителната проверка иска сега наличен изпълнител; тук „unused“ се представя за инсталиран.
        real = self.m.shutil.which
        with patch.object(self.m.shutil, "which", lambda x, *a, **k: "/usr/bin/true" if x == "unused" else real(x, *a, **k)):
            made = self.route("/api/new", task="направи файл", agents=["claude", "grok"], mode="work")
        self.assertEqual(self.m.load(made["id"])["work_dir"], str(Path(self.m.BASE).resolve() / "workspace"))
        self.assertTrue((Path(self.m.BASE) / "workspace").is_dir())


if __name__ == "__main__":
    unittest.main()
