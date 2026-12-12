# SPDX-License-Identifier: AGPL-3.0-or-later
"""Възпроизвеждане с ФАЛШИВИ локални агенти (без мрежа, без платени ходове, без истински CLI).

python3 repro/fake_agents_repro.py <път към trialog.py>

Всяко копие на trialog.py се зарежда във временна папка; HOME, работната папка и проектите са там.
jail_error() и git_summary() се подменят само тук (call_agent също е подменен, затова bubblewrap не е нужен).
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

SRC = Path(sys.argv[1]).resolve()


def _agent(name, work=True):
    a = {"name": name, "enabled": True, "argv": ["true"], "calls_day": 100, "timeout": 5, "tier": "free"}
    if work:
        a["work_argv"] = ["true"]
    return a


class Env:
    def __init__(self, agents, env=None, keep=None):
        self.tmp = keep or tempfile.mkdtemp(prefix="trialog-repro-")
        root = Path(self.tmp)
        (root / "app").mkdir(exist_ok=True)
        (root / "home" / "work").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SRC, root / "app" / "trialog.py")
        spec = importlib.util.spec_from_file_location("repro_trialog_%d" % id(self), root / "app" / "trialog.py")
        self.m = m = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"TRIALOG_PORT": "8799", **(env or {})}):
            spec.loader.exec_module(m)
        m.HOME = str(root / "home")
        self.work = root / "home" / "work"
        (root / "app" / "agents.json").write_text(json.dumps(agents), encoding="utf-8")
        (root / "app" / "settings.json").write_text(json.dumps({"level": "folder", "work_root": str(self.work)}),
                                                    encoding="utf-8")
        os.makedirs(m.PROJECTS, exist_ok=True)
        m.jail_error = lambda: None           # само в този тест: call_agent е фалшив, нищо не се пуска
        m.git_summary = lambda d: None
        m.random.shuffle = lambda x: None     # детерминиран ред
        self.started = []

        def start(pid, reset_session):
            if reset_session:
                m.RT["session_calls"] = 0
            m.RT.update(pid=pid, stop=False)
            self.started.append(pid)
        m.start_runner = start
        self.calls = []

    def fake(self, script):
        """script: aid -> list of callables(work_dir, n) -> (text, err); последният се повтаря."""
        def call_agent(aid, a, prompt, work_dir=None, image_paths=None):
            seq = script[aid]
            k = sum(1 for x in self.calls if x == aid)
            self.calls.append(aid)
            return seq[min(k, len(seq) - 1)](work_dir, k)
        return call_agent

    def run(self, pid, script):
        with patch.object(self.m, "call_agent", self.fake(script)):
            self.m.RT.update(pid=pid, stop=False, current=None)
            self.m.run_project(pid)
        return self.m.load(pid)


def say(text):
    return lambda wd, k: (text, None)


def summary(label, env, p, extra=""):
    from collections import Counter
    sysmsgs = [x["text"] for x in p["messages"] if x["who"] == "Система"]
    print(f"--- {label}")
    print(f"calls={dict(Counter(env.calls))} total={len(env.calls)} status={p['status']} reason={p.get('reason')!r}")
    if p.get("budget"):
        print("budget=" + json.dumps(p["budget"], ensure_ascii=False))
    if p.get("deliverables") is not None:
        print("deliverables=" + json.dumps({k: {x: v.get(x) for x in ("status", "author", "verified_by")}
                                            for k, v in (p.get("deliverables") or {}).items()}, ensure_ascii=False))
    print("plain=" + env.m.plain_status(p, {"pid": None}))
    for t in sysmsgs[-4:]:
        print("  sys: " + t[:230].replace("\n", " "))
    if extra:
        print(extra)


CRIT = "+ Файлът hello.txt съществува и съдържа поздрав\nГЛАС: ПРОДЪЛЖАВАМЕ"


def scenario_done_without_file():
    e = Env({"claude": _agent("Claude"), "grok": _agent("Grok")})
    pid = e.m.H.route(None, "/api/new", {"task": "Направи hello.txt с поздрав", "agents": ["claude", "grok"],
                                         "mode": "work"})["id"]
    script = {"claude": [say(CRIT), say("✓ 1: създадох hello.txt\nФАЙЛ: hello.txt\nГЛАС: ГОТОВО")],
              "grok": [say(CRIT), say("ПАС\nГЛАС: ГОТОВО")]}
    p = e.run(pid, script)
    summary("1. „ГОТОВО“ без файл (hello.txt никога не е създаден)", e, p,
            f"  file exists on disk: {(e.work / 'hello.txt').exists()}")


def scenario_blocked_login():
    e = Env({"claude": _agent("Claude"), "grok": _agent("Grok", work=False)})
    pid = e.m.H.route(None, "/api/new", {"task": "Направи hello.txt", "agents": ["claude", "grok"],
                                         "mode": "work"})["id"]
    script = {"claude": [lambda wd, k: (None, "код 1: Error: not logged in. Please run claude login")],
              "grok": [say(CRIT), say("Обсъждам блокера.\nГЛАС: ПРОДЪЛЖАВАМЕ")]}
    p = e.run(pid, script)
    summary("2. Блокиран вход (единственият изпълнител няма вход)", e, p)


def scenario_no_independent_review():
    e = Env({"claude": _agent("Claude"), "grok": _agent("Grok")})
    pid = e.m.H.route(None, "/api/new", {"task": "Направи hello.txt с поздрав", "agents": ["claude", "grok"],
                                         "mode": "work"})["id"]

    def write(wd, k):
        Path(wd, "hello.txt").write_text("здравей\n", encoding="utf-8")
        return ("✓ 1: hello.txt е създаден\nФАЙЛ: hello.txt | отвори го с текстов редактор\n"
                "ПРЕГЛЕД: hello.txt ОК (сам го прегледах)\nГЛАС: ГОТОВО", None)
    script = {"claude": [say(CRIT), write], "grok": [say(CRIT), say("ПАС\nГЛАС: ГОТОВО")]}
    p = e.run(pid, script)
    summary("3. Всички отметки готови, файлът е налице, но няма независим преглед", e, p)


def scenario_budget():
    agents = {"claude": _agent("Claude", work=False), "grok": _agent("Grok", work=False)}
    env = {"TRIALOG_MAX_CALLS_SESSION": "4", "TRIALOG_TASK_BUDGET": "4"}
    e = Env(agents, env)
    pid = e.m.H.route(None, "/api/new", {"task": "Обсъдете дълго", "agents": ["claude", "grok"]})["id"]
    n = iter(range(1000))
    grow = lambda wd, k: (f"+ нов критерий {next(n)}\nГЛАС: ПРОДЪЛЖАВАМЕ", None)
    script = {"claude": [grow], "grok": [grow]}
    p = e.run(pid, script)
    summary("4a. Бюджет 4 (сесия 4): първо пускане", e, p)
    e.m.H.route(None, "/api/say", {"id": pid, "text": "продължете"})   # wake → start_runner(reset_session=True)
    p = e.run(pid, script) if e.m.load(pid)["status"] == "active" else e.m.load(pid)
    summary("4b. След съобщение на собственика (подновяване)", e, p)
    # „рестарт“: ново зареждане на модула върху същите файлове, както main() маркира active→paused
    e2 = Env(agents, env, keep=e.tmp)
    e2.calls = e.calls
    p = e2.m.load(pid)
    e2.m.set_status(p, "paused", "програмата беше рестартирана")
    p = e2.m.load(pid)
    p["user_start"] = e2.m.time.time()
    e2.m.save(p)
    e2.m.continue_current()
    p = e2.run(pid, script) if e2.m.load(pid)["status"] == "active" else e2.m.load(pid)
    summary("4c. След рестарт на програмата", e2, p)
    if "/api/budget" in (SRC.read_text(encoding="utf-8")):
        e2.m.H.route(None, "/api/budget", {"id": pid, "add": 2})
        p = e2.run(pid, script) if e2.m.load(pid)["status"] == "active" else e2.m.load(pid)
        summary("4d. Изрично действие на собственика: +2 хода", e2, p)
    else:
        print("--- 4d. (няма /api/budget в тази версия)")


if __name__ == "__main__":
    print(f"trialog.py: {SRC}")
    for f in (scenario_done_without_file, scenario_blocked_login, scenario_no_independent_review, scenario_budget):
        try:
            f()
        except Exception as ex:  # noqa
            import traceback
            print(f"--- {f.__name__}: EXCEPTION {ex!r}")
            traceback.print_exc(limit=3)
