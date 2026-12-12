"""ГОТОВО се решава само от ИИ, които говориха в рунда. Без мрежа и без живи проекти."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch


READY = "ПАС\nГЛАС: ГОТОВО\n"
PID = "20261211-120000-ab12"


def _agent(name, enabled=True, calls_day=20):
    return {"name": name, "enabled": enabled, "argv": ["unused"], "calls_day": calls_day,
            "timeout": 5, "tier": "free"}


def _project(agents):
    return {
        "id": PID, "title": "тест", "task": "завърши чеклиста", "agents": agents,
        "mode": "talk", "work_dir": None, "lang": "български", "saver": True,
        "status": "active", "reason": "", "created": "t", "updated": "t", "round": 0,
        "messages": [], "checklist": [{
            "n": 1, "text": "има доказателство", "approved": True, "rejected": False,
            "by": "Claude", "evidence": "проверено", "evidence_by": "Claude"}],
        "decisions": [], "pending_user": [], "stall": 0, "no_checklist": 0, "ask": None,
    }


class ReadyVoteTests(unittest.TestCase):
    def _run(self, agents, replies, usage=None, evidence=True, then_continue=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
            spec = importlib.util.spec_from_file_location("ready_vote_trialog", root / "trialog.py")
            module = importlib.util.module_from_spec(spec)
            with patch.dict(os.environ, {"TRIALOG_PORT": "8799"}):
                spec.loader.exec_module(module)
            (root / "agents.json").write_text(json.dumps(agents), encoding="utf-8")
            if usage:
                module.atomic_write(module.USAGE, json.dumps({module.datetime.date.today().isoformat(): usage}))
            project = _project(list(agents))
            if not evidence:
                project["checklist"][0]["evidence"] = None
            os.makedirs(module.PROJECTS, exist_ok=True)
            module.save(project)
            module.RT.update(pid=PID, stop=False, current=None, session_calls=0)

            def fake(aid, _a, _prompt, work_dir=None):
                return replies[aid]

            with patch.object(module, "call_agent", fake):
                module.run_project(PID)
                first = module.load(PID)
                if then_continue and first.get("limit_ask"):   # бутон „Продължи с останалите“
                    p = module.load(PID)
                    module.bench(p, p["limit_ask"]["aid"])
                    p.pop("limit_ask")
                    module.add_msg(p, "Собственик", "продължете без него")
                    module.set_status(p, "active")
                    module.RT.update(pid=PID, stop=False, current=None)
                    module.run_project(PID)
            return first, module.load(PID)

    def test_disabled_or_exhausted_agent_does_not_stop_the_others(self):
        """Изключен или изчерпан ИИ не спира останалите двама."""
        replies = {"claude": (READY, None), "chatgpt": (READY, None), "grok": (READY, None)}
        for label, agents, usage in (
            ("disabled", {
                "claude": _agent("Claude"), "chatgpt": _agent("ChatGPT"),
                "grok": _agent("Grok", enabled=False)}, None),
            ("exhausted", {
                "claude": _agent("Claude"), "chatgpt": _agent("ChatGPT"),
                "grok": _agent("Grok", calls_day=1)}, {"grok": 1}),
        ):
            with self.subTest(label=label):
                first, project = self._run(agents, replies, usage, then_continue=True)
                self.assertEqual(first["status"], "done")        # двама налични → завършват сами, без въпрос
                self.assertIsNone(first.get("limit_ask"))
                self.assertIn("grok", first["agent_outages"] if label == "exhausted" else first["benched"])

    def test_all_enabled_still_ready(self):
        agents = {"claude": _agent("Claude"), "chatgpt": _agent("ChatGPT")}
        _, project = self._run(agents, {"claude": (READY, None), "chatgpt": (READY, None)})
        self.assertEqual(project["status"], "done")

    def test_single_cli_error_skips_turn(self):
        # Еднократна грешка/таймаут не спира екипа и не е ГОТОВО.
        # Ремонт (бюджет/откази): временна грешка получава най-много ЕДИН повторен опит; ако и той не мине и
        # няма заместник, собственикът получава една ясна причина вместо безкрайни повторения.
        agents = {"claude": _agent("Claude"), "chatgpt": _agent("ChatGPT")}
        _, project = self._run(agents, {"claude": (READY, None), "chatgpt": (None, "таймаут 420s")})
        self.assertNotEqual(project["status"], "done")
        self.assertTrue(any("пропуска този ход" in m["text"] for m in project["messages"]))
        self.assertIn("повторен опит", project["limit_ask"]["reason"])
        self.assertEqual(project["budget"]["by"]["chatgpt"], 2)          # един опит + един повторен

    def test_limit_error_benches_and_continues_in_autonomous(self):
        # Изчерпан лимит, но остават двама → без питане; ИИ-то е настрана, екипът продължава.
        agents = {"claude": _agent("Claude"), "chatgpt": _agent("ChatGPT"), "grok": _agent("Grok")}
        _, project = self._run(agents, {"claude": (READY, None), "chatgpt": (READY, None),
                                        "grok": (None, "код 1 (възможно е лимитът на акаунта да е изчерпан)")})
        self.assertIsNone(project.get("limit_ask"))
        self.assertIn("grok", project.get("benched", []))

    def test_limit_error_asks_owner_when_too_few_left(self):
        # Изчерпан лимит, а остава само един ИИ → питане на собственика.
        agents = {"claude": _agent("Claude"), "chatgpt": _agent("ChatGPT")}
        _, project = self._run(agents, {"claude": (READY, None),
                                        "chatgpt": (None, "код 1 (възможно е лимитът на акаунта да е изчерпан)")})
        self.assertEqual(project["status"], "waiting_owner")
        self.assertEqual(project["limit_ask"]["aid"], "chatgpt")
        self.assertNotEqual(project["status"], "done")

    def test_continue_or_missing_evidence_is_not_ready(self):
        agents = {"claude": _agent("Claude"), "chatgpt": _agent("ChatGPT")}
        for label, replies, evidence in (
            ("continue", {"claude": (READY, None), "chatgpt": ("ПАС\nГЛАС: ПРОДЪЛЖАВАМЕ\n", None)}, True),
            ("no-evidence", {"claude": (READY, None), "chatgpt": (READY, None)}, False),
        ):
            with self.subTest(label=label):
                _, project = self._run(agents, replies, evidence=evidence)
                self.assertEqual(project["status"], "paused")
                self.assertIn("без напредък", project["reason"])
                self.assertNotEqual(project["status"], "done")

if __name__ == "__main__":
    unittest.main()
