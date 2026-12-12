# SPDX-License-Identifier: AGPL-3.0-or-later
"""Бюджет на задачата, откази без повторения, предадено ≠ проверено. Само ФАЛШИВИ локални агенти, без мрежа.

call_agent е подменен; jail_error()/git_summary() се подменят само в тестовото копие (нищо не се пуска).
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CRIT = "+ Файлът hello.txt съществува и съдържа поздрав\nГЛАС: ПРОДЪЛЖАВАМЕ"


def _agent(name, work=True, cli="true"):
    a = {"name": name, "enabled": True, "argv": [cli], "calls_day": 100, "timeout": 5, "tier": "free"}
    if work:
        a["work_argv"] = [cli]
    return a


def say(text):
    return lambda wd, k: (text, None)


class Base(unittest.TestCase):
    def make(self, agents, env=None, tmp=None):
        if tmp is None:
            t = tempfile.TemporaryDirectory(prefix="trialog-br-")
            self.addCleanup(t.cleanup)
            tmp = t.name
        self.tmp = root = Path(tmp)
        (root / "app").mkdir(exist_ok=True)
        (root / "home" / "work").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "trialog.py", root / "app" / "trialog.py")
        spec = importlib.util.spec_from_file_location("br_trialog_%d" % id(object()), root / "app" / "trialog.py")
        m = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"TRIALOG_PORT": "8799", **(env or {})}):
            spec.loader.exec_module(m)
        m.HOME = str(root / "home")
        self.work = root / "home" / "work"
        (root / "app" / "agents.json").write_text(json.dumps(agents), encoding="utf-8")
        (root / "app" / "settings.json").write_text(json.dumps({"level": "folder", "work_root": str(self.work)}),
                                                    encoding="utf-8")
        os.makedirs(m.PROJECTS, exist_ok=True)
        m.jail_error = lambda: None
        m.git_summary = lambda d: None
        m.random.shuffle = lambda x: None
        self.started = []

        def start(pid, reset_session):
            if reset_session:
                m.RT["session_calls"] = 0
            m.RT.update(pid=pid, stop=False)
            self.started.append(pid)
        m.start_runner = start
        self.calls = []
        self.m = m
        return m

    def new(self, **d):
        return self.m.H.route(None, "/api/new", {"agents": ["claude", "grok"], **d})["id"]

    def run_script(self, pid, script):
        def fake(aid, a, prompt, work_dir=None, image_paths=None):
            seq = script[aid]
            k = sum(1 for x in self.calls if x == aid)
            self.calls.append(aid)
            self.prompts = getattr(self, "prompts", []) + [(aid, prompt)]
            return seq[min(k, len(seq) - 1)](work_dir, k)
        with patch.object(self.m, "call_agent", fake):
            self.m.RT.update(pid=pid, stop=False, current=None)
            self.m.run_project(pid)
        return self.m.load(pid)


class Repro(Base):
    def test_done_without_file_is_not_done(self):
        self.make({"claude": _agent("Claude"), "grok": _agent("Grok")})
        pid = self.new(task="Направи hello.txt", mode="work")
        p = self.run_script(pid, {"claude": [say(CRIT), say("✓ 1: създадох hello.txt\nФАЙЛ: hello.txt\nГЛАС: ГОТОВО")],
                                  "grok": [say(CRIT), say("ПАС\nГЛАС: ГОТОВО")]})
        self.assertNotEqual(p["status"], "done")
        self.assertEqual(p["deliverables"]["hello.txt"]["status"], "missing")
        self.assertIn("не е предаден", p["reason"])
        self.assertTrue(any(m["text"].startswith("ГОТОВО не е доказателство") for m in p["messages"]))

    def test_blocked_login_stops_once_without_convening_team(self):
        self.make({"claude": _agent("Claude"), "grok": _agent("Grok", work=False)})
        pid = self.new(task="Направи hello.txt", mode="work")
        p = self.run_script(pid, {"claude": [lambda wd, k: (None, "код 1: Error: not logged in. Please run claude login")],
                                  "grok": [say("Обсъждам блокера.\nГЛАС: ПРОДЪЛЖАВАМЕ")]})
        self.assertEqual(self.calls, ["claude"])                 # без повторение и без обсъждане на блокера
        self.assertEqual(p["status"], "waiting_owner")
        self.assertIn("няма вход", p["reason"])
        self.assertEqual(p["blocked"]["claude"]["kind"], "auth")
        agents = self.m.load_agents()
        self.m.recover_agents(p, agents)                        # няма автоматичен повторен опит
        self.assertIn("claude", p["benched"])
        self.assertNotIn("claude", p.get("recovery_pending", {}))
        # пак пускане (напр. рестарт/съобщение): никакъв ход, една причина
        p["status"] = "active"
        p.pop("limit_ask", None)
        self.m.save(p)
        p = self.run_script(pid, {"claude": [say("x")], "grok": [say("x")]})
        self.assertEqual(self.calls, ["claude"])
        self.assertEqual(p["reason"], self.m.NO_EXECUTOR)

    def test_all_checkmarks_without_independent_review_is_not_done(self):
        self.make({"claude": _agent("Claude"), "grok": _agent("Grok")})
        pid = self.new(task="Направи hello.txt", mode="work")

        def write(wd, k):
            Path(wd, "hello.txt").write_text("здравей\n", encoding="utf-8")
            return "✓ 1: готово\nФАЙЛ: hello.txt | отвори го\nПРЕГЛЕД: hello.txt ОК сам\nГЛАС: ГОТОВО", None
        p = self.run_script(pid, {"claude": [say(CRIT), write], "grok": [say(CRIT), say("ПАС\nГЛАС: ГОТОВО")]})
        self.assertNotEqual(p["status"], "done")
        d = p["deliverables"]["hello.txt"]
        self.assertEqual((d["status"], d["author"], d.get("verified_by")), ("delivered", "Claude", None))
        self.assertTrue(any("авторът не проверява сам себе си" in m["text"] for m in p["messages"]))

    def test_budget_survives_pause_message_restart_and_manual_only_owner_extends(self):
        env = {"TRIALOG_MAX_CALLS_SESSION": "100", "TRIALOG_TASK_BUDGET": "4"}
        agents = {"claude": _agent("Claude", work=False), "grok": _agent("Grok", work=False)}
        self.make(agents, env)
        pid = self.new(task="Обсъдете дълго")
        n = iter(range(1000))
        grow = lambda wd, k: (f"+ нов критерий {next(n)}\nГЛАС: ПРОДЪЛЖАВАМЕ", None)
        script = {"claude": [grow], "grok": [grow]}
        p = self.run_script(pid, script)
        self.assertEqual((len(self.calls), p["budget"]["used"], p["status"]), (4, 4, "paused"))
        self.assertIn("бюджетът на задачата е изчерпан", p["reason"])
        self.m.H.route(None, "/api/say", {"id": pid, "text": "продължете"})   # съобщение не добавя ходове
        self.assertEqual((self.m.load(pid)["status"], self.started), ("paused", [pid]))
        # рестарт: ново копие на модула върху същите файлове
        tmp = self.tmp
        self.make(agents, env, tmp=str(tmp))
        p = self.m.load(pid)
        p["status"] = "active"
        self.m.save(p)
        p = self.run_script(pid, script)
        self.assertEqual((self.calls, p["budget"]["used"], p["status"]), ([], 4, "paused"))
        # ръчен ход: отделно и само веднъж; не харчи автоматичния бюджет
        p["manual"] = {"aid": "web", "name": "Уеб", "url": "", "prompt": "x", "turn": "t1"}
        self.m.save(p)
        self.m.H.route(None, "/api/manual", {"id": pid, "text": "мнение\nГЛАС: ПРОДЪЛЖАВАМЕ"})
        p = self.m.load(pid)
        self.assertEqual((p["budget"]["manual"], p["budget"]["used"]), (1, 4))
        self.m.count_manual(p, "t1")
        self.assertEqual(p["budget"]["manual"], 1)
        with self.assertRaises(ValueError):
            self.m.H.route(None, "/api/manual", {"id": pid, "text": "пак"})
        # само изрично действие на собственика добавя ходове
        for bad in (0, -1, "5", True, 1000):
            with self.assertRaises(ValueError):
                self.m.H.route(None, "/api/budget", {"id": pid, "add": bad})
        p = self.m.load(pid)
        p["status"] = "paused"
        self.m.save(p)
        self.m.RT["pid"] = None                                  # подменеият start_runner не изпълнява run_project
        self.m.H.route(None, "/api/budget", {"id": pid, "add": 2})
        self.assertEqual(self.m.load(pid)["status"], "active")
        p = self.run_script(pid, script)
        self.assertEqual((len(self.calls), p["budget"]["used"], p["budget"]["limit"]), (2, 6, 6))
        self.assertEqual(p["budget"]["extra"][0]["by"], "Собственик")


class Failures(Base):
    def test_classification(self):
        m = self.make({"claude": _agent("Claude"), "grok": _agent("Grok")})
        for err, kind in (("код 1: Error: not logged in", "auth"), ("код 1: 401 Unauthorized", "auth"),
                          ("код 1: EACCES: permission denied, open '/x'", "permission"),
                          ("claude не е инсталиран", "mode"), ("таймаут 420s", "transient"),
                          ("код 1 (възможно е лимитът на акаунта да е изчерпан): quota", "limit")):
            self.assertEqual(m.classify_error(err), kind, err)

    def test_permission_denied_never_retried_transient_retried_once(self):
        self.make({"claude": _agent("Claude"), "grok": _agent("Grok"), "kiro": _agent("Kiro")})
        pid = self.new(task="Направи hello.txt", mode="work", agents=["claude", "grok", "kiro"])
        p = self.run_script(pid, {"claude": [lambda wd, k: (None, "код 1: permission denied")],
                                  "grok": [lambda wd, k: (None, "таймаут 5s")],
                                  "kiro": [say(CRIT)]})
        self.assertEqual(self.calls.count("claude"), 1)
        self.assertEqual(self.calls.count("grok"), 2)                   # един опит + най-много един повторен
        self.assertEqual(p["blocked"]["claude"]["kind"], "permission")
        self.assertEqual(p["blocked"]["grok"]["kind"], "transient")

    def test_work_needs_available_executor_not_label_or_old_test(self):
        m = self.make({"claude": _agent("Claude", cli="no-such-cli-xyz"), "grok": _agent("Grok", work=False)})
        a = json.loads(Path(m.AGENTS_FILE).read_text(encoding="utf-8"))
        a["claude"].update(verified=True, tier="paid")
        Path(m.AGENTS_FILE).write_text(json.dumps(a), encoding="utf-8")
        m.PLANS["claude"] = {"installed": True, "logged": True, "plan": "Max"}
        with self.assertRaises(ValueError) as cm:
            self.new(task="x", mode="work")
        self.assertIn("не може да пише файлове сега", str(cm.exception))


class Files(Base):
    def test_paths_outside_workdir_are_refused(self):
        m = self.make({"claude": _agent("Claude"), "grok": _agent("Grok")})
        (self.tmp / "secret.txt").write_text("x", encoding="utf-8")
        os.symlink(self.tmp / "secret.txt", self.work / "link.txt")
        (self.work / "sub").mkdir()
        os.symlink(self.tmp, self.work / "sub" / "up")
        for bad in ("../secret.txt", "/etc/passwd", "~/x", "link.txt", "sub/up/secret.txt", "a/../../x", "TRIALOG.md", ""):
            path, why = m.deliverable_path(str(self.work), bad)
            self.assertIsNone(path, bad)
            self.assertTrue(why, bad)
        with self.assertRaises(ValueError):
            self.new(task="x", mode="work", deliverables=["../secret.txt"])
        pid = self.new(task="x", mode="work", deliverables=["out/app.py"])
        p = m.load(pid)
        self.assertEqual((p["expect"]["files"], p["expect"]["by"]), (["out/app.py"], "Собственик"))
        m.file_markers(p, "Claude", "ФАЙЛ: ../secret.txt\nФАЙЛ: link.txt")
        self.assertEqual(list(p["deliverables"]), ["out/app.py"])
        self.assertEqual(p["expect"]["files"], ["out/app.py"])         # фиксирано в началото

    def test_normal_task_stops_after_verification_without_vote_round(self):
        self.make({"claude": _agent("Claude"), "grok": _agent("Grok")})
        pid = self.new(task="Направи hello.txt", mode="work")

        def write(wd, k):
            Path(wd, "hello.txt").write_text("здравей\n", encoding="utf-8")
            return "✓ 1: hello.txt\nФАЙЛ: hello.txt | cat hello.txt\nГЛАС: ПРОДЪЛЖАВАМЕ", None
        p = self.run_script(pid, {"claude": [say(CRIT), write],
                                  "grok": [say(CRIT), say("ПАС\nГЛАС: ПРОДЪЛЖАВАМЕ"),
                                           say("ПРЕГЛЕД: hello.txt ОК поздравът е там\nГЛАС: ПРОДЪЛЖАВАМЕ")]})
        self.assertEqual(p["status"], "done")
        self.assertEqual(p["reason"], "файловете са предадени и проверени независимо")
        self.assertEqual(self.calls, ["claude", "grok", "claude", "grok", "grok"])   # рунд 3: само проверяващият
        self.assertEqual(p["round"], 3)
        d = p["deliverables"]["hello.txt"]
        self.assertEqual((d["status"], d["author"], d["verified_by"]), ("verified", "Claude", "Grok"))
        review_prompt = self.prompts[-1][1]
        self.assertIn("ПРЕГЛЕД НА ФАЙЛ", review_prompt)
        self.assertIn(d["sha"][:12], review_prompt)
        self.assertIn("начален файл".capitalize(), review_prompt)       # общите инструкции искат начален файл
        lines = self.m.summary_lines(p)
        self.assertTrue(lines[0].startswith("Ходове: 5/30"))
        self.assertIn("стартиран: не е проверено", lines[1])
        self.assertIn("изпробван като потребител: не е проверено", lines[1])

    def test_changed_file_after_review_rereviews_only_that_file(self):
        m = self.make({"claude": _agent("Claude"), "grok": _agent("Grok")})
        pid = self.new(task="Два файла", mode="work", deliverables=["a.txt", "b.txt"])
        p = m.load(pid)
        (self.work / "a.txt").write_text("a1", encoding="utf-8")
        (self.work / "b.txt").write_text("b1", encoding="utf-8")
        m.file_markers(p, "Claude", "ФАЙЛ: a.txt\nФАЙЛ: b.txt")
        m.file_markers(p, "Grok", "ПРЕГЛЕД: a.txt ОК\nПРЕГЛЕД: b.txt ОК\nИЗПРОБВАНО: a.txt СТАРТИРАНО cat")
        self.assertIsNone(m.files_verdict(p))
        (self.work / "a.txt").write_text("a2", encoding="utf-8")       # промяна след преглед
        m.file_markers(p, "Claude", "поправих a.txt")
        a, b = p["deliverables"]["a.txt"], p["deliverables"]["b.txt"]
        self.assertEqual((a["status"], a.get("verified_by"), a.get("tried")), ("delivered", None, None))
        self.assertEqual(b["status"], "verified")
        self.assertIn("a.txt: предаден, но не е проверен", m.files_verdict(p))
        p["sched_mark"] = len(p["messages"])
        calls = m.select_round(p, ["claude", "grok"], m.load_agents())
        self.assertEqual(calls, [("grok", "преглед на файл a.txt (Claude)")])
        self.assertEqual(p["file_review_targets"], {"grok": {"a.txt": a["sha"]}})
        m.file_markers(p, "Grok", "ПРЕГЛЕД: a.txt ОК", p["file_review_targets"]["grok"])
        self.assertIsNone(m.files_verdict(p))
        # преглед на стара версия не се зачита
        (self.work / "b.txt").write_text("b2", encoding="utf-8")
        old = {"b.txt": b["sha"]}
        m.file_markers(p, "Claude", "ФАЙЛ: b.txt")
        m.file_markers(p, "Grok", "ПРЕГЛЕД: b.txt ОК", old)
        self.assertEqual(p["deliverables"]["b.txt"]["status"], "delivered")

    def test_discussion_only_task_needs_no_files(self):
        self.make({"claude": _agent("Claude"), "grok": _agent("Grok")})
        for kw in ({}, {"mode": "work", "kind": "discussion"}):
            with self.subTest(**kw):
                self.calls = []
                pid = self.new(task="Колко е 2+2?", **kw)
                p = self.run_script(pid, {"claude": [say("Отговорът е 4.\nГЛАС: ГОТОВО")],
                                          "grok": [say("Да, 4.\nГЛАС: ГОТОВО")]})
                self.assertEqual((p["status"], p["kind"], p["deliverables"]), ("done", "discussion", {}))
                self.assertEqual(len(self.calls), 2)

    def test_checklist_churn_is_not_progress_on_file_task(self):
        self.make({"claude": _agent("Claude"), "grok": _agent("Grok")})
        pid = self.new(task="Направи hello.txt", mode="work")
        n = iter(range(100))
        grow = lambda wd, k: (f"+ още критерий {next(n)}\nГЛАС: ПРОДЪЛЖАВАМЕ", None)
        p = self.run_script(pid, {"claude": [grow], "grok": [grow]})
        self.assertEqual(p["status"], "paused")
        self.assertIn("без напредък по файловете", p["reason"])


if __name__ == "__main__":
    unittest.main()
