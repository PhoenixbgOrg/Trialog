# SPDX-License-Identifier: AGPL-3.0-or-later
"""Автономен режим по подразбиране и прост ред за статуса. Фалшиви агенти, без мрежа."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

PID = "20261212-130000-ab12"
WORK = "работа\nГЛАС: ПРОДЪЛЖАВАМЕ\n"
AGENTS = {x: {"name": n, "enabled": True, "argv": ["unused"], "calls_day": 99, "timeout": 5, "tier": "free"}
          for x, n in (("claude", "Claude"), ("chatgpt", "ChatGPT"), ("grok", "Grok"))}


def _project(**extra):
    crit = lambda n: {"n": n, "text": f"критерий {n}", "approved": True, "rejected": False,
                      "by": "Claude", "evidence": None}
    p = {"id": PID, "title": "тест", "task": "задача", "agents": list(AGENTS), "mode": "talk",
         "work_dir": None, "lang": "български", "saver": True, "status": "active", "reason": "",
         "created": "t", "updated": "t", "round": 1, "stall": 0, "no_checklist": 0, "ask": None,
         "messages": [], "checklist": [crit(1), crit(2)], "decisions": [], "pending_user": [],
         "owners": {"1": "Claude", "2": "Grok"}, "sched_mark": 0}
    p.update(extra)
    return p


class AutonomousTests(unittest.TestCase):
    def _run(self, claude_reply, **extra):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
            spec = importlib.util.spec_from_file_location("auto_trialog", root / "trialog.py")
            m = importlib.util.module_from_spec(spec)
            with patch.dict(os.environ, {"TRIALOG_PORT": "8799"}):
                spec.loader.exec_module(m)
            (root / "agents.json").write_text(json.dumps(AGENTS), encoding="utf-8")
            os.makedirs(m.PROJECTS, exist_ok=True)
            m.save(_project(**extra))
            m.RT.update(pid=PID, stop=False, current=None, session_calls=0)

            def fake(aid, _a, prompt, work_dir=None):
                return (claude_reply(m.load(PID)["round"]) if aid == "claude" else WORK), None

            with patch.object(m, "call_agent", fake):
                m.run_project(PID)
            return m, m.load(PID)

    def test_default_auto_approves_without_asking_owner(self):
        _, p = self._run(lambda r: "+ нов критерий\nГЛАС: ПРОДЪЛЖАВАМЕ\n" if r == 2 else WORK)
        c3 = p["checklist"][2]
        self.assertTrue(c3["approved"] and c3.get("auto"))
        self.assertNotIn("одобри или отхвърли", p["reason"])
        self.assertIn("Приети критерии (никой не възрази): 3", [x["text"] for x in p["messages"]])

    def test_objection_keeps_pending_and_does_not_stop(self):
        _, p = self._run(lambda r: "+ спорен критерий\nПРОТИВ: 3 дублира 1\nГЛАС: ПРОДЪЛЖАВАМЕ\n"
                         if r == 2 else WORK)
        c3 = p["checklist"][2]
        self.assertFalse(c3["approved"])
        self.assertEqual(c3["objections"], ["Claude"])
        self.assertNotIn("одобри или отхвърли", p["reason"])

    def test_plain_status_line(self):
        m, p = self._run(lambda r: WORK)
        p["checklist"][0]["evidence"] = "x"
        p["status"] = "active"
        self.assertEqual(m.plain_status(p, {"pid": PID, "current": "Grok"}),
                         "Готови 1 от 2. Сега пише Grok.")
        p.update(status="done", reason="")
        self.assertIn("Готово. Можеш да го провериш", m.plain_status(p, {}))


if __name__ == "__main__":
    unittest.main()
