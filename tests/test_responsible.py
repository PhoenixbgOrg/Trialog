# SPDX-License-Identifier: AGPL-3.0-or-later
"""Брой извиквания на рунд с фалшиви агенти. Без мрежа, без живи проекти."""
from collections import Counter
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

PID = "20261212-120000-cd34"
WORK = "работа\nГЛАС: ПРОДЪЛЖАВАМЕ\n"
AGENTS = {x: {"name": n, "enabled": True, "argv": ["unused"], "calls_day": 99, "timeout": 5, "tier": "free"}
          for x, n in (("claude", "Claude"), ("chatgpt", "ChatGPT"), ("grok", "Grok"))}


def _project(talk_all=False):
    crit = lambda n: {"n": n, "text": f"критерий {n}", "approved": True, "rejected": False,
                      "by": "Claude", "evidence": None}
    return {
        "id": PID, "title": "тест", "task": "задача", "agents": list(AGENTS), "mode": "talk",
        "work_dir": None, "lang": "български", "saver": True, "status": "active", "reason": "",
        "created": "t", "updated": "t", "round": 1, "stall": 0, "no_checklist": 0, "ask": None,
        "messages": [{"id": 0, "who": "Grok", "text": "стара несвързана реплика", "vote": None, "sec": None, "t": "t"}],
        "checklist": [crit(1), crit(2)], "decisions": [], "pending_user": [],
        "owners": {"1": "Claude", "2": "Grok"}, "sched_mark": 1, "talk_all": talk_all,
    }


class ResponsibleTests(unittest.TestCase):
    def _run(self, replies, talk_all=False):
        """replies[aid] = функция(round) -> текст. Връща Counter(round -> брой извиквания), проекта, подканите."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", root / "trialog.py")
            spec = importlib.util.spec_from_file_location("responsible_trialog", root / "trialog.py")
            m = importlib.util.module_from_spec(spec)
            with patch.dict(os.environ, {"TRIALOG_PORT": "8799"}):
                spec.loader.exec_module(m)
            (root / "agents.json").write_text(json.dumps(AGENTS), encoding="utf-8")
            os.makedirs(m.PROJECTS, exist_ok=True)
            m.save(_project(talk_all))
            m.RT.update(pid=PID, stop=False, current=None, session_calls=0)
            calls, prompts = Counter(), []

            def fake(aid, _a, prompt, work_dir=None):
                rnd = m.load(PID)["round"]
                calls[rnd] += 1
                prompts.append((rnd, aid, prompt))
                return replies.get(aid, lambda r: WORK)(rnd), None

            with patch.object(m, "call_agent", fake):
                m.run_project(PID)
            return calls, m.load(PID), prompts

    def test_talk_all_calls_three_responsible_calls_one(self):
        before, _, _ = self._run({}, talk_all=True)
        after, p, _ = self._run({})
        self.assertEqual(dict(before), {2: 3, 3: 3})          # стар режим: всички, 2 рунда до „без напредък“
        self.assertEqual(dict(after), {2: 1, 3: 1})           # отговорник: само Claude (критерий 1)
        self.assertEqual(p["round_calls"], {"Claude": "отговорник на критерий 1"})
        self.assertIn("Рунд 2: викани — Claude (отговорник на критерий 1). Не са викани: ChatGPT, Grok",
                      [x["text"] for x in p["messages"]])

    def test_evidence_calls_next_owner_and_one_reviewer(self):
        replies = {"claude": lambda r: "✓ 1: тестът минава\nГЛАС: ПРОДЪЛЖАВАМЕ\n" if r == 2 else WORK}
        calls, p, prompts = self._run(replies)
        self.assertEqual(calls[2], 1)                         # Claude дава доказателство
        self.assertEqual(calls[3], 2)                         # Grok (отговорник на 2) + един проверяващ
        self.assertEqual(calls[4], 1)                         # проверката не се повтаря
        rev = [(a, t) for r, a, t in prompts if r == 3 and a != "grok"]
        self.assertEqual(rev[0][0], "chatgpt")                # не авторът на доказателството
        self.assertIn("ПРОВЕРКА НА КРИТЕРИЙ 1", rev[0][1])
        self.assertNotIn("стара несвързана реплика", rev[0][1])

    def test_mention_and_owner_reply_wake(self):
        replies = {"claude": lambda r: "@Grok виж това\nГЛАС: ПРОДЪЛЖАВАМЕ\n" if r == 2 else WORK}
        calls, p, _ = self._run(replies)
        self.assertEqual(calls[3], 2)                         # Claude + Grok (@Grok)
        self.assertTrue(any("Grok (извикан от Claude)" in x["text"] for x in p["messages"]))

    def test_owner_message_wakes_everyone(self):
        p0 = _project()
        p0["messages"].append({"id": 1, "who": "Собственик", "text": "как върви?", "vote": None, "sec": None, "t": "t"})
        with patch(__name__ + "._project", lambda talk_all=False: p0):
            calls, _, _ = self._run({})
        self.assertEqual(calls[2], 3)
        self.assertEqual(calls[3], 1)


if __name__ == "__main__":
    unittest.main()
