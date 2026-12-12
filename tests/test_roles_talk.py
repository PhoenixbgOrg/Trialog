# SPDX-License-Identifier: AGPL-3.0-or-later
"""Роля, отговорник в проекта и настройка „всички говорят“. Без мрежа."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tests.test_ready_vote import PID, _agent, _project

UI = Path(__file__).resolve().parents[1] / "ui.html"


class RolesTalkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
        spec = importlib.util.spec_from_file_location("roles_talk_trialog", root / "trialog.py")
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.agents = {"a": _agent("Alpha"), "b": _agent("Beta")}
        (root / "agents.json").write_text(json.dumps(self.agents), encoding="utf-8")
        self.p = _project(["a", "b"])
        self.p["checklist"] = [
            {"n": 1, "text": "първи", "approved": True, "rejected": False, "by": "Alpha", "evidence": None},
            {"n": 2, "text": "втори", "approved": True, "rejected": False, "by": "Alpha", "evidence": None},
            {"n": 3, "text": "отхвърлен", "approved": False, "rejected": True, "by": "Alpha", "evidence": None},
        ]

    def test_role_marker_only_and_first_owner_stays(self):
        m, p = self.m, self.p
        m.apply_markers(p, "Alpha", "аз съм силен в тестовете\nПОЕМАМ: 1\nРОЛЯ: тестове и състояния")
        m.apply_markers(p, "Beta", "```\nРОЛЯ: скрита\nПОЕМАМ: 2\n```")
        self.assertEqual(p["owners"], {"1": "Alpha"})
        self.assertNotIn("Beta", p["roles"])
        m.apply_markers(p, "Beta", "ПОЕМАМ: 1\nРОЛЯ: проверка\nПОЕМАМ: 2")
        m.apply_markers(p, "Beta", "РОЛЯ: втората не минава")
        m.apply_markers(p, "Gamma", "РОЛЯ: аб")
        m.apply_markers(p, "Alpha", "ПОЕМАМ: 3")
        self.assertEqual(p["roles"], {"Alpha": "тестове и състояния", "Beta": "проверка"})
        self.assertEqual(p["owners"], {"1": "Alpha", "2": "Beta"})
        text = m.context(p)
        self.assertIn("РОЛИ:\n- Alpha: тестове и състояния", text)
        self.assertIn("отговорник: Alpha", text)
        self.assertNotIn("скрит", text)
        self.assertNotIn("силен в тестовете", text)
        self.assertIn("РОЛЯ:", m.RULES)

    def test_old_project_and_talk_toggle(self):
        m = self.m
        m.save(self.p)
        loaded = m.load(PID)
        self.assertIs(loaded["talk_all"], False)
        self.assertEqual(loaded["owners"], {})
        self.assertEqual(loaded["roles"], {})
        with patch.object(m, "start_runner"):
            made = m.H.route(None, "/api/new", {"task": "задача за настройката", "agents": ["a", "b"]})
            opened = m.H.route(None, "/api/new", {
                "task": "задача за всички", "agents": ["a", "b"], "talk_all": True})
        self.assertFalse(m.load(made["id"])["talk_all"])
        self.assertTrue(m.load(opened["id"])["talk_all"])
        p = m.load(made["id"])
        p["checklist"] = [self.p["checklist"][0]]
        p["owners"] = {"1": "Alpha"}
        p["messages"] = [{"who": "Система", "text": "старт"}]
        p["sched_mark"] = 1
        p["round"] = 1
        m.save(p)
        one = m.select_round(m.load(p["id"]), ["a", "b"], self.agents)
        self.assertEqual([a for a, _ in one], ["a"])
        m.H.route(None, "/api/talk", {"id": p["id"], "on": True})
        both = m.select_round(m.load(p["id"]), ["a", "b"], self.agents)
        self.assertEqual([a for a, _ in both], ["a", "b"])
        self.assertTrue(all(why == "всички говорят (настройка)" for _, why in both))
        m.H.route(None, "/api/talk", {"id": p["id"], "on": False})
        self.assertIs(m.load(p["id"])["talk_all"], False)

    def test_ui_shows_owner_and_talk_switch(self):
        html = UI.read_text(encoding="utf-8")
        for needle in ('id="newtalk"', 'id="roles"', "отговорник:"):
            self.assertIn(needle, html)
