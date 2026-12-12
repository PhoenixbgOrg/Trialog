# SPDX-License-Identifier: AGPL-3.0-or-later
"""Изчакване без CLI извиквания и ограничен контекст; само временни проекти."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tests.test_ready_vote import PID, _agent, _project


class WaitReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
        spec = importlib.util.spec_from_file_location("wait_review_trialog", root / "trialog.py")
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        Path(self.m.PROJECTS).mkdir(exist_ok=True)
        self.agents = {"a": _agent("Alpha"), "b": _agent("Beta")}
        (root / "agents.json").write_text(json.dumps(self.agents))
        self.p = _project(list(self.agents))
        self.p["checklist"][0]["evidence"] = None

    def test_wait_survives_reload_and_releases_only_on_evidence(self):
        m, p = self.m, self.p
        m.apply_markers(p, "Alpha", "ПАС ДО: 1")
        m.save(p)
        p = m.load(PID)
        self.assertTrue(m.agent_waiting(p, "a", self.agents))
        m.apply_markers(p, "Beta", "```\n✓ 1: не е доказателство\n```")
        self.assertTrue(m.agent_waiting(p, "a", self.agents))
        m.apply_markers(p, "Beta", "✓ 1: тестът мина")
        self.assertFalse(m.agent_waiting(p, "a", self.agents))

    def test_ready_wait_and_owner_wakeup(self):
        m, p = self.m, self.p
        m.apply_markers(p, "Alpha", "ПАС ДО: ГОТОВО")
        self.assertTrue(m.agent_waiting(p, "a", self.agents))
        p["checklist"][0]["evidence"] = "проверено"
        self.assertFalse(m.agent_waiting(p, "a", self.agents))
        p["checklist"][0]["evidence"] = None
        m.apply_markers(p, "Alpha", "ПАС ДО: ГОТОВО")
        m.save(p)
        with patch.object(m, "start_runner"):
            m.H.route(None, "/api/say", {"id": PID, "text": "нова насока"})
        self.assertFalse(m.agent_waiting(m.load(PID), "a", self.agents))
        m.apply_markers(p, "Alpha", "ПАС ДО: 1")
        p["pending_user"] = ["чакаща насока"]
        m.flush_owner(p)
        self.assertFalse(m.agent_waiting(p, "a", self.agents))

    def test_invalid_and_fenced_waits_are_ignored(self):
        for text in ("```\nПАС ДО: 1\n```", "ПАС ДО: 999", "ПАС ДО: 0"):
            self.m.apply_markers(self.p, "Alpha", text)
            self.assertFalse(self.m.agent_waiting(self.p, "a", self.agents))

    def test_waiting_agent_is_not_called_or_counted_as_ready_vote(self):
        m, p = self.m, self.p
        m.apply_markers(p, "Alpha", "ПАС ДО: 1")
        m.save(p)
        calls = []

        def fake(aid, a, prompt, work_dir=None):
            calls.append(aid)
            return "ВЪПРОС КЪМ СОБСТВЕНИКА: проверка?\nГЛАС: ПРОДЪЛЖАВАМЕ", None

        m.RT.update(pid=PID, stop=False, session_calls=0)
        with patch.object(m, "call_agent", fake):
            m.run_project(PID)
        self.assertEqual(set(calls), {"b"})          # въпросът не спира работата
        self.assertNotIn("ГОТОВО", m.load(PID)["reason"])

    def test_all_waiting_releases_each_other_and_ends(self):
        m, p = self.m, self.p
        for a in self.agents.values():
            m.apply_markers(p, a["name"], "ПАС ДО: 1")
        m.save(p)
        calls = []

        def fake(aid, a, prompt, work_dir=None):
            calls.append(aid)
            return "ГЛАС: ПРОДЪЛЖАВАМЕ", None

        m.RT.update(pid=PID, stop=False, session_calls=0)
        with patch.object(m, "call_agent", fake):
            m.run_project(PID)
        self.assertTrue(calls)                       # никой не чака човека: продължават
        self.assertEqual(m.load(PID)["status"], "paused")

    def test_review_excludes_unrelated_context_and_bounds_related_messages(self):
        p = self.p
        p["checklist"][0].update(text="проверка на изчакване", evidence="седем проверки")
        p["task"] = "важната задача"
        p["messages"] = [{"who": "Alpha", "text": "СТАРА НЕСВЪРЗАНА РЕПЛИКА"}]
        p["messages"] += [{"who": "Beta", "text": f"✓ 1: свързана реплика {i}"} for i in range(10)]
        p["review_targets"] = {"a": 1}
        prompt = self.m.build_prompt(p, "a", self.agents)
        for text in ("важната задача", "проверка на изчакване", "седем проверки", "свързана реплика 9"):
            self.assertIn(text, prompt)
        self.assertNotIn("СТАРА НЕСВЪРЗАНА РЕПЛИКА", prompt)
        self.assertNotIn("свързана реплика 0", prompt)
        self.assertLessEqual(prompt.count("свързана реплика"), 4)

    def test_review_bounds_large_messages_and_includes_tagged_turn(self):
        p = self.p
        p["messages"] = [{"who": "Beta", "criterion": 1,
                          "text": "СВЪРЗАН ХОД " + "x" * 10000}]
        p["review_targets"] = {"a": 1}
        prompt = self.m.build_prompt(p, "a", self.agents)
        self.assertIn("СВЪРЗАН ХОД", prompt)
        self.assertNotIn("x" * 2001, prompt)

    def test_new_participant_full_history_takes_precedence_over_review(self):
        p = self.p
        p["messages"] = [{"who": "Beta", "text": "ПОКАНЕНИЯТ ВИЖДА И ТОВА"}]
        p["full_context_agents"] = ["a"]
        p["review_targets"] = {"a": 1}
        self.assertIn("ПОКАНЕНИЯТ ВИЖДА И ТОВА", self.m.build_prompt(p, "a", self.agents))


if __name__ == "__main__":
    unittest.main()
