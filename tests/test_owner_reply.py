"""Отговор на собственика в момента, в който рундът спира с „чака собственика“, не се губи.

Без мрежа, без сървър и без живи проекти: копие на trialog.py във временна папка.
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch


PID = "20261211-130000-cd34"
ASK = "ВЪПРОС КЪМ СОБСТВЕНИКА: кой вариант?\nГЛАС: ПРОДЪЛЖАВАМЕ\n"


def _agent(name):
    return {"name": name, "enabled": True, "argv": ["unused"], "calls_day": 20, "timeout": 5, "tier": "free"}


def _project(agents):
    return {
        "id": PID, "title": "тест", "task": "задача", "agents": agents, "mode": "talk", "work_dir": None,
        "lang": "български", "saver": True, "status": "active", "reason": "", "created": "t", "updated": "t",
        "round": 0, "messages": [], "checklist": [], "decisions": [], "pending_user": [],
        "stall": 0, "no_checklist": 0, "ask": None,
    }


class OwnerReplyRaceTests(unittest.TestCase):
    def test_reply_between_waiting_owner_and_runner_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
            spec = importlib.util.spec_from_file_location("owner_reply_trialog", root / "trialog.py")
            assert spec and spec.loader
            m = importlib.util.module_from_spec(spec)
            with patch.dict(os.environ, {"TRIALOG_PORT": "8799"}):
                spec.loader.exec_module(m)
            agents = {"claude": _agent("Claude"), "grok": _agent("Grok")}
            (root / "agents.json").write_text(json.dumps(agents), encoding="utf-8")
            os.makedirs(m.PROJECTS, exist_ok=True)
            m.save(_project(list(agents)))
            m.RT.update(pid=PID, stop=False, current=None, session_calls=0)

            real_load_agents, calls, restarts = m.load_agents, [0], []

            def load_agents_with_reply():
                calls[0] += 1
                if calls[0] == 3:    # вторият рунд вече е записал „спряно“, нишката още не е излязла
                    m.H.route(None, "/api/say", {"id": PID, "text": "вариант 2"})
                return real_load_agents()

            with patch.object(m, "call_agent", lambda *a, **k: (ASK, None)), \
                    patch.object(m, "load_agents", load_agents_with_reply), \
                    patch.object(m, "start_runner", lambda pid, reset_session: restarts.append((pid, reset_session))):
                m.run_project(PID)
            p = m.load(PID)

            self.assertEqual(p["pending_user"], [])
            self.assertIn("вариант 2", [x["text"] for x in p["messages"] if x["who"] == "Собственик"])
            self.assertEqual(p["status"], "active")              # отговорът продължава работата
            self.assertEqual(restarts, [(PID, True)])


if __name__ == "__main__":
    unittest.main()
