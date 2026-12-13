#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Trialog contributors
"""Trialog — равноправна работа на няколко ИИ (Claude, ChatGPT/Codex, Grok, Gemini…) по проекти.

* Без API ключове: ползва CLI програмите, в които потребителят вече е влязъл
  (платен или безплатен акаунт). ИИ-тата се описват в agents.json.
* Локално: слуша само на 127.0.0.1, само Python stdlib, Debian/Linux.
* Без шеф: редът на думата е жребий всеки рунд, решенията са с консенсус.
* Без краен брой рундове: работата върви, докато всички ИИ кажат, че е готово.
  Човекът не одобрява нищо: пише задача и съобщения. В режим „Разговор“ ИИ-тата НЕ изпълняват нищо — предлагат patch/команди,
  човекът ги прилага и връща резултата.

Старт: python3 trialog.py  (или ./install.sh за пряк път на десктопа)
Env: TRIALOG_PORT=8765  TRIALOG_MAX_CALLS_SESSION=30
"""
import datetime, fnmatch, glob, hashlib, http.server, ipaddress, json, os, random, re, secrets, shutil, signal
import shlex, socket, stat, subprocess, sys, tempfile, threading, time, urllib.parse, urllib.request

VERSION = "2.2"
HOST = "127.0.0.1"
IS_WIN = sys.platform == "win32"
PORT = int(os.environ.get("TRIALOG_PORT", "8765"))
MAX_SESSION = int(os.environ.get("TRIALOG_MAX_CALLS_SESSION", "30"))
TASK_BUDGET = int(os.environ.get("TRIALOG_TASK_BUDGET", "30"))   # ходове на задача: пази се в проекта, не се нулира
CONTEXT_CHARS = 24000
SAVER_CONTEXT_CHARS = 9000
SKILLS_CHARS = 4000
MAX_BODY = 256 * 1024

BASE = os.path.dirname(os.path.abspath(__file__))
WORKDIR = os.path.join(BASE, "workdir")
PROJECTS = os.path.join(BASE, "projects")
EXT = os.path.join(BASE, "extensions")
EXT_HIST = os.path.join(EXT, ".history")
REGISTRY = os.path.join(EXT, "registry.json")
USAGE = os.path.join(BASE, "state", "usage.json")
AGENTS_FILE = os.path.join(BASE, "agents.json")
SETTINGS_FILE = os.path.join(BASE, "settings.json")   # локален, не се качва в git
UPDATE_FILE = os.path.join(BASE, "state", "update.json")   # ден, хранилище и номер на изданието; без останалия отговор
LEVELS = ("talk", "folder")
DEFAULT_ROOT = os.path.join(BASE, "workspace")          # работната папка, ако човекът не е избрал друга
AGENTS_EXAMPLE = os.path.join(BASE, "agents.example.json")
TOKEN = secrets.token_urlsafe(24)

FENCE_RE = re.compile(r"^[ \t]*```.*?(?:^[ \t]*```[ \t]*$|\Z)", re.S | re.M)   # само ``` в началото на ред
# CLI без инструменти понякога „пише“ извиквания на инструменти като текст (<invoke …>) — не е отговор
TOOLCALL_RE = re.compile(r"</?(?:antml:)?(?:function_calls|invoke|parameter)\b[^>]*>.*?(?:</(?:antml:)?(?:invoke|parameter)>|$)", re.S)
VOTE_RE = re.compile(r"^\W*ГЛАС:\s*\**\s*(ГОТОВО|ПРОДЪЛЖАВАМЕ)\W*$", re.I)
ADD_RE = re.compile(r"^[ \t]*\+[ \t]+(.{3,})$", re.M)
ADD_MAX = 600          # по-дълго предложение не се губи тихо: системата казва защо
EVID_RE = re.compile(r"^[ \t]*✓[ \t]*(\d+)\s*[:.-]\s*(.{3,600})$", re.M)
DEC_RE = re.compile(r"^[ \t]*РЕШЕНИЕ:[ \t]*(.{3,400})$", re.M)
ASK_RE = re.compile(r"^[ \t]*ВЪПРОС КЪМ СОБСТВЕНИКА:[ \t]*(.{3,600})$", re.M)
TAKE_RE = re.compile(r"^[ \t]*ПОЕМАМ:[ \t]*([0-9]+)[ \t]*$", re.M)
ROLE_RE = re.compile(r"^[ \t]*РОЛЯ:[ \t]*(.{3,200})[ \t]*$", re.M)
OBJ_RE = re.compile(r"^[ \t]*ПРОТИВ:[ \t]*([0-9]+)\b[ \t]*(.{0,300})$", re.M)
WAIT_RE = re.compile(r"^[ \t]*ПАС ДО:[ \t]*(ГОТОВО|[0-9]+)[ \t]*$", re.M | re.I)
FILE_RE = re.compile(r"^[ \t]*ФАЙЛ:[ \t]*([^|\n]{1,300}?)[ \t]*(?:\|[ \t]*(.{0,300}))?$", re.M)
REVIEW_RE = re.compile(r"^[ \t]*ПРЕГЛЕД:[ \t]*(\S{1,300})[ \t]+(ОК|OK|ПРОБЛЕМ)\b[ \t]*(.{0,300})$", re.M)
TRIED_RE = re.compile(r"^[ \t]*ИЗПРОБВАНО:[ \t]*(\S{1,300})[ \t]+(СТАРТИРАНО|ПОТРЕБИТЕЛ)\b[ \t]*(.{0,300})$", re.M)
PUB_RE = re.compile(r"^[ \t]*ПУБЛИКУВАНЕ:[ \t]*(ГОТОВО|СПИРА)[ \t]*$", re.M)
ALLOWED_AUTHORS = {"Trialog <trialog@localhost>"}
ALLOWED_EMAILS = {"noreply@anthropic.com"}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07")
MAX_ARG = 120000

plock = threading.RLock()
# Уеб чатове: участник без CLI; влизането (често с Google акаунт) става в сайта, не в Trialog
WEBCHATS = [
    ("claude-web", "Claude (уеб)", "https://claude.ai"),
    ("chatgpt-web", "ChatGPT (уеб)", "https://chatgpt.com"),
    ("grok-web", "Grok (уеб)", "https://grok.com"),
    ("gemini-web", "Gemini (уеб)", "https://gemini.google.com"),
    ("kimi-web", "Kimi (уеб)", "https://www.kimi.com"),
    ("deepseek-web", "DeepSeek (уеб)", "https://chat.deepseek.com"),
    ("mistral-web", "Le Chat / Mistral (уеб)", "https://chat.mistral.ai"),
    ("qwen-web", "Qwen (уеб)", "https://chat.qwen.ai"),
    ("copilot-web", "Microsoft Copilot (уеб)", "https://copilot.microsoft.com"),
    ("perplexity-web", "Perplexity (уеб)", "https://www.perplexity.ai"),
    ("meta-web", "Meta AI (уеб)", "https://www.meta.ai"),
    ("doubao-web", "Doubao / ByteDance (уеб)", "https://www.doubao.com"),
    ("nvidia-web", "NVIDIA build (уеб)", "https://build.nvidia.com"),
]
URL_RE = re.compile(r"https://[A-Za-z0-9.-]+(?:/[^\s\"'<>]*)?")


def safe_url(u):
    u = str(u or "").strip()
    return u if len(u) <= 200 and URL_RE.fullmatch(u) else ""


RT = {"pid": None, "current": None, "stop": False, "proc": None, "session_calls": 0, "queue": []}
PLANS = {}            # id -> {"installed","logged","plan","checked"}


def inside(path, root, allow_equal=True):
    """True ако path е в root (работи и на Windows: регистър на буквите, \\ срещу /)."""
    p, r = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(root))
    try:
        common = os.path.commonpath([p, r])
    except ValueError:                      # различни дискове на Windows
        return False
    return common == r and (allow_equal or p != r)


HOME = os.path.realpath(os.path.expanduser("~"))


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def atomic_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp{secrets.token_hex(8)}"
    # O_EXCL: ИИ не може да подложи предварително връзка, през която да пишем извън работната папка
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with open(fd, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def widen_path(env=None):
    """От пряк път на десктопа PATH е кратък и ИИ програмите в домашната папка не се намират. Добавяме
    обичайните им места, без да местим това, което вече е в PATH."""
    env = os.environ if env is None else env
    have = [x for x in env.get("PATH", "").split(os.pathsep) if x]
    want = [os.path.join(HOME, x) for x in (".local/bin", "bin", ".opencode/bin", ".npm-global/bin", ".bun/bin",
                                             ".cargo/bin", ".volta/bin", ".kimi/bin", ".amp/bin")]
    want += sorted(glob.glob(os.path.join(glob.escape(HOME), ".nvm/versions/node/*/bin")), reverse=True)[:1]
    if sys.platform == "darwin":
        want += ["/opt/homebrew/bin", "/usr/local/bin"]
    env["PATH"] = os.pathsep.join([x for x in want if os.path.isdir(x) and x not in have] + have)


# ------------------------------------------------------------------ ИИ адаптери
def load_agents():
    if not os.path.exists(AGENTS_FILE) and os.path.exists(AGENTS_EXAMPLE):
        shutil.copyfile(AGENTS_EXAMPLE, AGENTS_FILE)
    raw = read_json(AGENTS_FILE, {})
    out = {}
    for aid, a in raw.items():
        if aid.startswith("_") or not isinstance(a, dict):
            continue
        if not re.fullmatch(r"[a-z0-9_-]{1,30}", aid):
            continue
        if a.get("manual"):                       # уеб чат: ти копираш подканата и отговора
            a["argv"] = []
        elif not isinstance(a.get("argv"), list) or not a["argv"]:
            continue
        a.setdefault("name", aid)
        a.setdefault("calls_day", 20)
        a.setdefault("timeout", 420)
        a.setdefault("tier", "free")
        out[aid] = a
    return out


def settings():
    """Разрешения на този компютър. Докато собственикът не избере, режим „Работа“ е недостъпен."""
    s = read_json(SETTINGS_FILE, {})
    if s.get("level") == "full":                 # старо ниво: вече се работи само в работната папка
        s.update(level="folder", work_root=DEFAULT_ROOT)
    if s.get("level") not in LEVELS:
        s["level"] = None
    pub = s.get("publisher")
    s["publisher"] = pub if isinstance(pub, str) and re.fullmatch(r"[a-z0-9_-]{1,30}", pub) else None
    s.pop("admin", None)                         # старо поле
    s["update_check"] = s.get("update_check") is True   # съгласие за един GET на ден; липса = изключено
    return s


_UPDATE_LOCK = threading.Lock()
_API_RELEASE = re.compile(r"https://api\.github\.com/repos/([\w.-]+)/([\w.-]+)/releases/latest")


def github_slug(url):
    """Само https://github.com/собственик/хранилище. Без потребител, порт или заявка."""
    m = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+)/?", url if isinstance(url, str) else "")
    if not m or m.group(1) in {".", ".."} or m.group(2) in {".", ".."}:
        return None
    return m.group(1), m.group(2)


def _version_key(tag):
    m = re.fullmatch(r"v?([0-9]{1,6}(?:\.[0-9]{1,6}){0,3})", tag) if isinstance(tag, str) else None
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _newer(remote, local):
    n = max(len(remote), len(local))
    return remote + (0,) * (n - len(remote)) > local + (0,) * (n - len(local))


def set_update_check(enabled):
    if not isinstance(enabled, bool):
        raise ValueError("enabled: true или false")
    cur = settings()
    cur["update_check"] = enabled
    atomic_write(SETTINGS_FILE, json.dumps(cur, ensure_ascii=False, indent=1))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_github_release(url):
    """Един GET. Без токен, без пренасочване, без тяло над 256 KB."""
    m = _API_RELEASE.fullmatch(url or "")
    if not m or m.group(1) in {".", ".."} or m.group(2) in {".", ".."}:
        return None
    req = urllib.request.Request(url, method="GET", headers={
        "Accept": "application/vnd.github+json", "User-Agent": "Trialog"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=3) as r:
            raw = r.read(262144)
            if r.read(1):
                return None
            data = json.loads(raw)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def consider_update(today, fetch):
    """Ред за интерфейса. fetch се вика най-много веднъж на ден и само след съгласие."""
    if settings().get("update_check") is not True:
        return {"enabled": False, "line": "", "url": ""}
    about = read_json(os.path.join(BASE, "about.json"), {})
    slug = github_slug(about.get("repo_url") if isinstance(about, dict) else "")
    if not slug:
        return {"enabled": True, "line": "Проверката чака адрес на хранилището в about.json.", "url": ""}
    ident = "/".join(slug)
    with _UPDATE_LOCK:
        cached = read_json(UPDATE_FILE, {})
        if not isinstance(cached, dict):
            cached = {}
        if cached.get("day") != today or cached.get("repo") != ident:
            cached = {"day": today, "repo": ident, "tag": ""}
            try:                                  # денят се записва ПРЕДИ заявката: без запис няма и GET
                atomic_write(UPDATE_FILE, json.dumps(cached))
            except OSError:
                return {"enabled": True, "line": "Проверката за версия не тръгна: папката state/ не може да се запише.",
                        "url": ""}
            try:
                payload = fetch(f"https://api.github.com/repos/{ident}/releases/latest")
            except Exception:
                payload = None
            tag = payload.get("tag_name") if isinstance(payload, dict) else None
            if _version_key(tag):
                cached["tag"] = tag
                try:
                    atomic_write(UPDATE_FILE, json.dumps(cached))
                except OSError:
                    pass
        tag = cached.get("tag")
    # Сравнява се при всяко показване: след обновяване на Trialog редът се оправя веднага, без нова заявка.
    remote, local, url = _version_key(tag), _version_key(VERSION), ""
    if not remote:
        line = "Проверката за версия не получи разбираем отговор."
    elif not local:                               # напр. „2.2-beta“: екранът не бива да спира
        line = "Номерът на тази версия не може да се сравни."
    elif _newer(remote, local):
        line = f"Има по-нова версия {tag}."
        url = f"https://github.com/{ident}/releases/tag/{tag}"
    else:
        line = "Няма по-нова версия."
    return {"enabled": True, "line": line, "url": url}


def set_publisher(aid):
    """Празно = никой. По подразбиране никой; стойността е локална и не се качва."""
    cur = settings()
    if not aid:
        cur["publisher"] = None
    elif not isinstance(aid, str) or not re.fullmatch(r"[a-z0-9_-]{1,30}", aid) or aid not in load_agents():
        raise ValueError("няма такъв ИИ за публикуване")
    else:
        cur["publisher"] = aid
    atomic_write(SETTINGS_FILE, json.dumps(cur, ensure_ascii=False, indent=1))


def publisher_id():
    return settings().get("publisher")


def publish_repo():
    """Къде се качва. Папка с име selfdev никога не е целта."""
    raw = settings().get("publish_repo")
    if isinstance(raw, str) and raw.strip():
        path = os.path.realpath(os.path.expanduser(raw.strip()))
    elif os.path.basename(BASE) == "selfdev":
        path = os.path.dirname(BASE)
    elif os.path.isdir(os.path.join(BASE, ".git")):
        path = BASE
    else:
        return None
    return None if os.path.basename(path) == "selfdev" else path


def _git(repo, *args, timeout=20):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=timeout)


def publish_checks(repo):
    """Стъпка 1 от PUBLISHING.md, само за четене. Празно = минава. Без push и без --force."""
    if not repo or os.path.basename(repo) == "selfdev":
        return ["няма хранилище за качване"]
    git_dir = os.path.join(repo, ".git")
    if not os.path.isdir(git_dir) and not os.path.isfile(git_dir):
        return ["няма хранилище за качване"]
    fails = []
    try:
        st, br, rem = _git(repo, "status", "--short"), _git(repo, "branch", "--show-current"), _git(repo, "remote", "-v")
        authors = _git(repo, "log", "--format=%an <%ae>")
        secrets = _git(repo, "grep", "-I", "-E",
                       r"sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_|xai-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY",
                       "HEAD")
        private = _git(repo, "grep", "-I", "-i", "-E", r"/home/|/Users/|C:\\Users\\|@gmail\.|@yahoo\.|@abv\.bg", "HEAD")
    except (OSError, subprocess.TimeoutExpired):
        return ["git проверката не завърши"]
    if st.returncode != 0 or st.stdout.strip():
        fails.append("има незаписани промени" if st.returncode == 0 else "git status не мина")
    if br.stdout.strip() != "main":
        fails.append("клонът не е main")
    if re.search(r"ghp_[A-Za-z0-9]{20,}|github_pat_|xai-|://[^/\s]*:[^/\s]*@", rem.stdout or ""):
        fails.append("адресът на remote съдържа тайна")
    names = {ln.strip() for ln in (authors.stdout or "").splitlines() if ln.strip()}
    if authors.returncode != 0 or not names or any(
            n not in ALLOWED_AUTHORS and not any(n.endswith(f"<{e}>") for e in ALLOWED_EMAILS) for n in names):
        fails.append("авторът на commit не е от позволените")
    if secrets.returncode == 0:
        fails.append("има тайна във файловете")
    elif secrets.returncode != 1:
        fails.append("проверката за тайни не мина")
    if private.returncode == 0:
        fails.append("има личен път или поща")
    elif private.returncode != 1:
        fails.append("проверката за лични данни не мина")
    src = os.path.join(repo, "trialog.py")
    if not os.path.isfile(src):
        fails.append("няма trialog.py")
    else:
        try:
            cp = subprocess.run([sys.executable, "-m", "py_compile", src], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            cp = None
        if cp is None or cp.returncode != 0:
            fails.append("py_compile не мина")
    return fails


def save_settings(d):
    cur = settings()
    lvl = d.get("level")
    if lvl not in LEVELS:
        raise ValueError("ниво: talk или folder")
    root = str(d.get("work_root") or "").strip()
    if lvl == "folder":
        root = os.path.realpath(os.path.expanduser(root or DEFAULT_ROOT))
        if root == os.path.realpath(DEFAULT_ROOT):
            os.makedirs(root, exist_ok=True)
        bad = safe_work_root(root)
        if bad:
            raise ValueError(bad)
    cur.update(level=lvl, work_root=root if lvl == "folder" else None, consent=now())
    atomic_write(SETTINGS_FILE, json.dumps(cur, ensure_ascii=False, indent=1))


def agents_sha():
    try:
        with open(AGENTS_FILE, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:12]
    except OSError:
        return None


def detect(aid, a):
    """Инсталиран ли е CLI, влязъл ли е, какъв план показва (без да чете файлове с токени)."""
    if a.get("manual"):
        PLANS[aid] = {"installed": True, "logged": True, "plan": "уеб чат: ти копираш подканата и отговора",
                      "checked": now(), "conflict": None}
        return PLANS[aid]
    r = {"installed": bool(shutil.which(a["argv"][0])), "logged": None, "plan": None, "checked": now(),
         "conflict": None}
    vc = a.get("version_cmd") or []
    if r["installed"] and vc and a.get("version_reject"):
        try:
            cp = subprocess.run(vc, capture_output=True, text=True, timeout=15, cwd=BASE, env=agent_env())
            if a["version_reject"].lower() in ((cp.stdout or "") + (cp.stderr or "")).lower():
                r.update(installed=False, conflict=f"`{vc[0]}` на този компютър е друга програма ({a['version_reject']})")
        except (OSError, subprocess.TimeoutExpired):
            pass
    cmd = a.get("plan_cmd") or []
    if r["installed"] and cmd and shutil.which(cmd[0]):
        try:
            cp = subprocess.run(cmd, capture_output=True, text=True, timeout=20, cwd=BASE, env=agent_env())
            out = (cp.stdout or "") + (cp.stderr or "")
            if a.get("plan_json_key"):
                d = json.loads(cp.stdout)
                r["logged"] = bool(d.get("loggedIn", cp.returncode == 0))
                r["plan"] = d.get(a["plan_json_key"])
            elif a.get("plan_regex"):
                m = re.search(a["plan_regex"], out)
                r["plan"] = m.group(1) if m else None
                r["logged"] = cp.returncode == 0 and "not logged" not in out.lower()
            if r["plan"]:
                r["plan"] = EMAIL_RE.sub("<email>", str(r["plan"]))[:40]
                if a.get("plan_format"):
                    r["plan"] = a["plan_format"].replace("{}", r["plan"])
        except (OSError, ValueError, subprocess.TimeoutExpired):
            r["logged"] = None
    qc = a.get("quota_cmd") or []
    if r["installed"] and qc and shutil.which(qc[0]):
        try:
            cp = subprocess.run(qc, capture_output=True, text=True, timeout=20, cwd=BASE, env=agent_env())
            m = re.search(a.get("quota_regex") or r"(?!)", ANSI_RE.sub("", cp.stdout or ""))
            if m:
                r["quota"] = (a.get("quota_format") or "{}").replace("{}", m.group(1))[:80]
                r["logged"] = True if r["logged"] is None else r["logged"]
        except (OSError, subprocess.TimeoutExpired):
            pass
    PLANS[aid] = r
    return r


def detect_all():
    for aid, a in load_agents().items():
        detect(aid, a)


# ------------------------------------------------------------------ бюджет
def usage():
    u = read_json(USAGE, {})
    d = datetime.date.today().isoformat()
    return u.get(d, {}) if isinstance(u.get(d), dict) else {}


def count_call(aid):
    d = datetime.date.today().isoformat()
    day = usage()
    day[aid] = day.get(aid, 0) + 1
    atomic_write(USAGE, json.dumps({d: day}))      # пазим само днешния ден
    RT["session_calls"] += 1


def agent_exhausted(aid, a):
    return usage().get(aid, 0) >= int(a.get("calls_day", 20))


# ------------------------------------------------------------------ проекти
def ppath(pid, ext="json"):
    if not isinstance(pid, str) or not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-z0-9]{4}", pid):
        raise ValueError("невалиден id")
    return os.path.join(PROJECTS, f"{pid}.{ext}")


def normalize(p):
    """Съвместимост с по-стари записи."""
    p["agents"] = [a.lower() for a in p.get("agents", [])]
    p["decisions"] = [d if isinstance(d, dict) else {"text": d, "by": "?"} for d in p.get("decisions", [])]
    for c in p.get("checklist", []):
        c.setdefault("rejected", False)
    p.setdefault("saver", False)
    p.setdefault("talk_all", False)
    if not isinstance(p.get("owners"), dict):
        p["owners"] = {}
    if not isinstance(p.get("roles"), dict):
        p["roles"] = {}
    p.setdefault("ask", None)
    p.setdefault("mode", "talk")
    p.setdefault("work_dir", None)
    p.setdefault("manual", None)
    b = p.get("budget")
    if not isinstance(b, dict):
        # стар запис: вече дадените ходове на ИИ се броят, за да не започне от нула
        done = sum(1 for m in p.get("messages", []) if m.get("who") not in ("Система", "Собственик"))
        b = {"limit": TASK_BUDGET, "used": done}
    for k, v in (("limit", TASK_BUDGET), ("used", 0), ("manual", 0), ("manual_turns", []), ("extra", []), ("by", {})):
        b.setdefault(k, v)
    p["budget"] = b
    if p.get("kind") not in ("files", "discussion") or p.get("mode") != "work":
        p["kind"] = "files" if p.get("mode") == "work" and p.get("kind") != "discussion" else "discussion"
    if not isinstance(p.get("deliverables"), dict):
        p["deliverables"] = {}
    p.setdefault("expect", None)
    return p


def load(pid):
    p = read_json(ppath(pid), None)
    if not isinstance(p, dict) or "messages" not in p:
        raise ValueError("няма такава задача или файлът е повреден")
    return normalize(p)


def save(p):
    p["updated"] = now()
    atomic_write(ppath(p["id"]), json.dumps(p, ensure_ascii=False, indent=1))
    write_memory(p)


MEMORY_FILE = "TRIALOG.md"


def write_memory(p):
    """Обща памет в работната папка: CLI-тата и твоите отделни сесии там могат да я прочетат."""
    wd = p.get("work_dir")
    if p.get("mode") != "work" or not wd or not os.path.isdir(wd):
        return
    L = [f"# Trialog: {p['title']}", "",
         "_Генерира се автоматично от Trialog след всяка промяна. Не го редактирай: промените ще се загубят._",
         "", f"Статус: {STATUS_BG.get(p['status'], p['status'])}"
         + (f" — {p['reason']}" if p.get("reason") else "") + f" · рунд {p['round']} · {p['updated']}",
         f"Участници: {', '.join(p['agents'])}", "", "## Задача", "", p["task"], "", "## Чеклист", ""]
    for c in p["checklist"]:
        st = "отхвърлен" if c["rejected"] else ("одобрен" if c["approved"] else "предложен")
        own = (p.get("owners") or {}).get(str(c["n"])) if isinstance(p.get("owners"), dict) else ""
        L.append(f"{c['n']}. [{'x' if c.get('evidence') else ' '}] {c['text']} _({st})_"
                 + (f" · отговорник: {own}" if own else ""))
        if c.get("evidence"):
            L.append(f"   - доказателство ({c.get('evidence_by')}): {c['evidence']}")
    roles = p.get("roles") if isinstance(p.get("roles"), dict) else {}
    if roles:
        L += ["", "## Роли", ""] + [f"- {k}: {v}" for k, v in roles.items()]
    L += ["", "## Решения", ""] + ([f"- ({d['by']}) {d['text']}" for d in p["decisions"]] or ["(няма)"])
    try:
        atomic_write(os.path.join(wd, MEMORY_FILE), "\n".join(L) + "\n")
    except OSError:
        pass                                    # паметта е удобство, не спира проекта


def add_msg(p, who, text, vote=None, sec=None, images=None):
    if who == "Собственик":
        p.pop("wait_until", None)                 # включително flush_owner и ръчните решения
    m = {"id": len(p["messages"]), "who": who, "text": text, "vote": vote, "sec": sec, "t": now()}
    if images:
        m["images"] = list(images)
        text += "\n\n" + "\n".join(f"[снимка: {n}]" for n in images)
    p["messages"].append(m)
    with open(ppath(p["id"], "md"), "a", encoding="utf-8") as f:
        f.write(f"\n### [{m['t']}] {who}" + (f" — {vote}" if vote else "") + f"\n\n{text}\n")
    save(p)


# --- Снимки от собственика: проверка по съдържание, без метаданни, извън git (projects/ е в .gitignore) ---
IMG_MAX = 5 * 1024 * 1024
IMG_NAME_RE = re.compile(r"[0-9a-f]{16}\.(png|jpg|webp)")


def sniff_image(b):
    """Типът само по съдържанието; SVG/HTML/всичко друго → None."""
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    return None


def _strip_png(b):
    out, i = [b[:8]], 8
    drop = {b"eXIf", b"tEXt", b"iTXt", b"zTXt", b"tIME"}
    while i + 12 <= len(b):
        n = int.from_bytes(b[i:i + 4], "big")
        typ, end = b[i + 4:i + 8], i + 12 + n
        if end > len(b):
            raise ValueError("повреден PNG")
        if typ not in drop:
            out.append(b[i:end])
        i = end
        if typ == b"IEND":
            return b"".join(out)
    raise ValueError("повреден PNG")


def _strip_jpg(b):
    # Маха APP1 (EXIF/XMP, вкл. GPS), APP13 (IPTC) и коментари; пази JFIF, ICC (APP2), Adobe (APP14).
    out, i = [b[:2]], 2
    while i + 4 <= len(b):
        if b[i] != 0xFF:
            raise ValueError("повреден JPEG")
        mk = b[i + 1]
        if mk == 0xDA:                              # начало на данните: останалото се копира
            out.append(b[i:])
            return b"".join(out)
        n = int.from_bytes(b[i + 2:i + 4], "big")
        if n < 2 or i + 2 + n > len(b):
            raise ValueError("повреден JPEG")
        if mk not in (0xE1, 0xED, 0xFE):
            out.append(b[i:i + 2 + n])
        i += 2 + n
    raise ValueError("повреден JPEG")


def _strip_webp(b):
    out, i, flags_at = [], 12, None
    while i + 8 <= len(b):
        typ, n = b[i:i + 4], int.from_bytes(b[i + 4:i + 8], "little")
        end = i + 8 + n + (n & 1)
        if i + 8 + n > len(b):
            raise ValueError("повреден WebP")
        if typ not in (b"EXIF", b"XMP "):
            if typ == b"VP8X":
                flags_at = sum(len(c) for c in out) + 8
            out.append(b[i:min(end, len(b))])
        i = end
    body = bytearray(b"".join(out))
    if flags_at is not None:
        body[flags_at] &= ~0x0C & 0xFF               # флаговете за EXIF/XMP вече не важат
    return b"RIFF" + (len(body) + 4).to_bytes(4, "little") + b"WEBP" + bytes(body)


def save_image(pid, data):
    """Проверява, обезличава и записва снимка; връща името ѝ (sha256 + разширение)."""
    if not isinstance(data, (bytes, bytearray)) or not 0 < len(data) <= IMG_MAX:
        raise ValueError(f"снимката трябва да е до {IMG_MAX // 1024 // 1024} MB")
    kind = sniff_image(data)
    if not kind:
        raise ValueError("приемат се само PNG, JPEG и WebP (проверено по съдържанието)")
    clean = {"png": _strip_png, "jpg": _strip_jpg, "webp": _strip_webp}[kind](bytes(data))
    name = hashlib.sha256(clean).hexdigest()[:16] + "." + kind
    d = ppath(pid, "img")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name)
    if not os.path.exists(path):
        with open(path + ".tmp", "wb") as f:
            f.write(clean)
        os.replace(path + ".tmp", path)
    return name


def image_path(pid, name):
    if not isinstance(name, str) or not IMG_NAME_RE.fullmatch(name):
        raise ValueError("невалидно име на снимка")
    path = os.path.join(ppath(pid, "img"), name)
    if not os.path.isfile(path):
        raise ValueError("няма такава снимка")
    return path


STATUS_BG = {"active": "работи", "waiting_owner": "чака собственика", "paused": "пауза", "done": "завършен",
             "queued": "на опашка"}


def set_status(p, status, reason=""):
    p["status"], p["reason"] = status, reason
    add_msg(p, "Система", f"Статус: {STATUS_BG[status]}" + (f" — {reason}" if reason else ""))


def progress_hash(p):
    """За задача с файлове напредък е само промяна в предадените файлове, не в чеклиста или мненията."""
    if p.get("kind") == "files":
        rows = sorted([k, d.get("sha"), d.get("status")] for k, d in (p.get("deliverables") or {}).items())
        return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()
    rows = [[c["n"], c["text"], c["approved"], c["rejected"], c.get("evidence")] for c in p["checklist"]]
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()


# ------------------------------------------------------------------ бюджет на задачата
def budget_left(p):
    b = p["budget"]
    return b["limit"] - b["used"]


def budget_reason(p):
    b = p["budget"]
    return f"бюджетът на задачата е изчерпан ({b['used']}/{b['limit']} хода); още ходове само с „Добави 10 хода“"


def spend(p, aid):
    """Всеки опит за автоматичен ход се брои (и неуспешният), преди извикването."""
    b = p["budget"]
    b["used"] += 1
    b["by"][aid] = b["by"].get(aid, 0) + 1


def count_manual(p, turn):
    """Ръчният ход се брои отделно и само веднъж за дадения turn id."""
    b = p["budget"]
    if turn and turn not in b["manual_turns"]:
        b["manual_turns"].append(turn)
        b["manual"] += 1


def extend_budget(p, add):
    if type(add) is not int or not 1 <= add <= 200:
        raise ValueError("add: цяло число от 1 до 200")
    p["budget"]["limit"] += add
    p["budget"]["extra"].append({"add": add, "by": "Собственик", "t": now()})


# ------------------------------------------------------------------ откази и изпълнители
AUTH_RE = re.compile(r"not logged in|log ?in required|please (?:run .{0,40})?log ?in|unauthori[sz]ed|\b401\b|authenticat"
                     r"|sign ?in|credential|invalid api key|no api key|входът|входа си", re.I)
PERM_RE = re.compile(r"permission denied|not permitted|\bEACCES\b|\bEPERM\b|read-only file system|\b403\b|forbidden"
                     r"|approval required|requires approval|sandbox.{0,30}(?:denied|blocked)", re.I)
MODE_HINTS = ("не е инсталиран", "командата в agents.json", "промптът е твърде дълъг", "на Windows този ИИ",
              "опита да ползва инструменти", "заключването не стана", "програмата не тръгна", "Режим „Работа“ е спрян")
BLOCK_BG = {"auth": "няма вход", "permission": "отказано разрешение", "mode": "неподходящ режим или команда",
            "transient": "временна грешка и неуспешен повторен опит"}
NO_EXECUTOR = "няма наличен изпълнител с право да пише файлове в работната папка — покани или включи такъв ИИ"
EXTERNAL = "извън ход на ИИ"


def classify_error(err):
    """limit | mode | auth | permission | transient. Само transient получава един повторен опит."""
    e = err or ""
    if "лимитът на акаунта" in e or LIMIT_RE.search(e):
        return "limit"
    if any(h in e for h in MODE_HINTS):
        return "mode"
    if AUTH_RE.search(e):
        return "auth"
    if PERM_RE.search(e):
        return "permission"
    return "transient"


def can_execute(p, aid, agents):
    """Изпълнител = сега наличен CLI с work_argv. Етикет tier/план или стар успешен тест не стигат."""
    a = agents.get(aid)
    if not a or a.get("manual") or not a.get("work_argv") or not a.get("enabled", True):
        return False
    if aid in p.get("benched", []) or aid in p.get("agent_outages", {}) or aid in p.get("blocked", {}):
        return False
    return (not agent_exhausted(aid, a) and bool(shutil.which(a["work_argv"][0]))
            and not PLANS.get(aid, {}).get("conflict"))


def executors(p, agents):
    return [x for x in p["agents"] if can_execute(p, x, agents)]


def block_agent(p, aid, agents, kind, err):
    """Липса на вход, отказано разрешение, неподходящ режим: без автоматичен повторен опит в тази задача."""
    name = agents[aid]["name"]
    p.setdefault("blocked", {})[aid] = {"kind": kind, "reason": err[:300], "round": p["round"]}
    p.get("agent_outages", {}).pop(aid, None)
    p.get("recovery_pending", {}).pop(aid, None)
    p.get("retried", {}).pop(aid, None)
    bench(p, aid, automatic=True)
    notice = f"{name} е спрян за тази задача без автоматичен повторен опит ({BLOCK_BG[kind]}): {err[:200]}"
    p.setdefault("participant_reports", {})[aid] = notice
    add_msg(p, "Система", notice)


def stop_blocked(p, aid, a, kind):
    """Една ясна причина; екипът не се вика да обсъжда блокера."""
    name = a["name"]
    p["limit_ask"] = {"aid": aid, "name": name, "reason": BLOCK_BG[kind],
                      "plans_url": safe_url(a.get("plans_url")) or safe_url(a.get("site_url"))}
    p.pop("round_state", None)
    set_status(p, "waiting_owner", f"{name}: {BLOCK_BG[kind]} — няма друг изпълнител с право да пише файлове")


# ------------------------------------------------------------------ предадени файлове и независим преглед
def deliverable_path(work_dir, rel):
    """(път, None) или (None, причина). Само вътре в работната папка, без .., абсолютни пътища и symlink."""
    if not work_dir:
        return None, "задачата няма работна папка"
    rel = (rel or "").strip().strip("\x60'\"")
    if not rel or "\x00" in rel or len(rel) > 300:
        return None, "невалиден път"
    parts = re.split(r"[\\/]+", rel)
    if os.path.isabs(rel) or rel.startswith("~") or re.match(r"^[A-Za-z]:", rel) or ".." in parts:
        return None, "път извън работната папка"
    root = os.path.realpath(work_dir)
    path = os.path.join(root, *[x for x in parts if x not in ("", ".")] or ["."])
    if os.path.realpath(path) != path or not inside(path, root, allow_equal=False):
        return None, "връзка (symlink) или път извън работната папка"
    if path == os.path.join(root, MEMORY_FILE):
        return None, "TRIALOG.md се пише от Trialog"
    return path, None


def file_state(work_dir, rel):
    """(sha256, размер, None) или (None, None, причина). Само чете; нищо не се изпълнява."""
    path, why = deliverable_path(work_dir, rel)
    if why:
        return None, None, why
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        return None, None, "няма такъв файл"
    except OSError as e:
        return None, None, f"не се чете: {e.strerror or e}"
    with open(fd, "rb") as f:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None, None, "не е обикновен файл"
        if st.st_size == 0:
            return None, None, "празен файл"
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest(), st.st_size, None


def norm_rel(p, rel):
    path, why = deliverable_path(p.get("work_dir"), rel)
    if why:
        return None, why
    return os.path.relpath(path, os.path.realpath(p["work_dir"])).replace(os.sep, "/"), None


def fix_expect(p, files, by):
    """Очакваният резултат се фиксира веднъж: от собственика при старта или при първото обявяване."""
    if p.get("expect") is None and files:
        p["expect"] = {"files": list(dict.fromkeys(files))[:20], "by": by, "t": now(), "round": p["round"]}
    for rel in files:
        p["deliverables"].setdefault(rel, {"status": "missing", "sha": None, "declared_by": by})


def refresh_files(p, who):
    """Хешира известните файлове; промяна се приписва на who и изисква нов преглед само на този файл."""
    changed = []
    for rel, d in p["deliverables"].items():
        sha, size, err = file_state(p.get("work_dir"), rel)
        if sha == d.get("sha"):
            continue
        if d.get("status") in ("verified", "rejected"):
            changed.append(rel)
        for k in ("verified_by", "verified_sha", "review_by", "review_note", "tried"):
            d.pop(k, None)
        if sha is None:
            d.update(status="missing", sha=None, size=None, error=err)
        else:
            d.update(status="delivered", sha=sha, size=size, author=who, error=None, delivered_round=p["round"])
    return changed


def file_markers(p, who, text, shown=None):
    """ФАЙЛ / ПРЕГЛЕД / ИЗПРОБВАНО от отговора. „ГОТОВО“ и ✓ сами по себе си не значат нищо."""
    text = FENCE_RE.sub("", text)
    D, notes, declared = p["deliverables"], [], []
    for rel, use in FILE_RE.findall(text):
        r, why = norm_rel(p, rel.strip())
        if why:
            notes.append(f"ФАЙЛ {rel.strip()[:80]}: отказан — {why}.")
            continue
        declared.append(r)
        D.setdefault(r, {"status": "missing", "sha": None, "declared_by": who})
        if use.strip():
            D[r]["usage"] = use.strip()[:300]
    fix_expect(p, declared, who)
    for rel in refresh_files(p, who):
        notes.append(f"{rel} е променен след преглед: нужен е нов преглед само на него.")
    for rel in declared:
        if D[rel]["status"] == "missing":
            notes.append(f"ФАЙЛ {rel}: не е предаден — {D[rel].get('error') or 'няма такъв файл'}.")
    for rel, verdict, note in REVIEW_RE.findall(text):
        r, why = norm_rel(p, rel)
        d = D.get(r) if r else None
        if not d or not d.get("sha"):
            notes.append(f"ПРЕГЛЕД {rel[:80]}: няма такъв предаден файл.")
        elif d.get("author") == who:
            notes.append(f"ПРЕГЛЕД {r} от {who} не се зачита: авторът не проверява сам себе си.")
        elif shown and r in shown and shown[r] != d["sha"]:
            notes.append(f"ПРЕГЛЕД {r} не се зачита: файлът е променен след показаната версия.")
        elif verdict == "ПРОБЛЕМ":
            d.update(status="rejected", review_by=who, review_note=note.strip()[:300])
        else:
            d.update(status="verified", verified_by=who, verified_sha=d["sha"], review_note=note.strip()[:300])
    for rel, level, note in TRIED_RE.findall(text):
        r, _ = norm_rel(p, rel)
        d = D.get(r) if r else None
        if d and d.get("sha") and d.get("author") != who:
            d.setdefault("tried", {})[level] = {"by": who, "sha": d["sha"], "note": note.strip()[:200]}
    if notes:
        add_msg(p, "Система", " ".join(notes))


def files_verdict(p):
    """None, ако всички очаквани и обявени файлове са предадени и проверени от друг върху същата версия."""
    exp = (p.get("expect") or {}).get("files") or []
    if not exp:
        return "няма фиксиран очакван файл (ФАЙЛ: <път>)"
    D = p["deliverables"]
    for rel in exp + [k for k in D if k not in exp]:
        d = D.get(rel) or {}
        if d.get("status", "missing") == "missing":
            return f"{rel}: не е предаден"
        if d["status"] == "rejected":
            return f"{rel}: прегледът намери проблем"
        if d["status"] != "verified" or d.get("verified_sha") != d.get("sha"):
            return f"{rel}: предаден, но не е проверен независимо"
    return None


def file_review_prompt(p, targets):
    out = []
    for rel, sha in targets.items():
        d = p["deliverables"].get(rel) or {}
        path, why = deliverable_path(p.get("work_dir"), rel)
        body = read_output(path)[:6000] if not why else ""
        if "\x00" in body:
            body = f"(двоичен файл, {d.get('size')} байта — прегледай го в работната папка, ако имаш достъп)"
        out.append(f"ПРЕГЛЕД НА ФАЙЛ (ти не си авторът): {rel} · sha256 {sha[:12]} · автор {d.get('author')}"
                   + (f" · ползване: {d['usage']}" if d.get("usage") else "")
                   + f"\nСЪДЪРЖАНИЕ (до 6000 знака):\n{body}\n")
    return ("\n\n" + "\n".join(out) + "Напиши за всеки файл на отделен ред: ПРЕГЛЕД: <път> ОК <бележка> или "
            "ПРЕГЛЕД: <път> ПРОБЛЕМ <причина>. Ако наистина си го пуснал: ИЗПРОБВАНО: <път> СТАРТИРАНО <как> "
            "(или ПОТРЕБИТЕЛ, ако си го изпробвал като потребител). Иначе пиши „не е проверено“.\n")


def file_label(d):
    st = d.get("status")
    if st == "missing":
        return "не е предаден"
    lab = {"delivered": "създаден, чака независим преглед", "rejected": f"създаден, прегледът намери проблем ({d.get('review_by')})",
           "verified": f"създаден, проверен от {d.get('verified_by')}"}.get(st, st)
    tried = d.get("tried") or {}
    lab += "; стартиран: " + (f"да (по думите на {tried['СТАРТИРАНО']['by']})" if "СТАРТИРАНО" in tried else "не е проверено")
    lab += "; изпробван като потребител: " + (f"да (по думите на {tried['ПОТРЕБИТЕЛ']['by']})" if "ПОТРЕБИТЕЛ" in tried else "не е проверено")
    return lab


def summary_lines(p):
    """Кратко за човека: изразходван бюджет и какво реално е предадено."""
    b = p.get("budget") or {}
    out = [f"Ходове: {b.get('used', 0)}/{b.get('limit', 0)}" + (f", ръчни: {b['manual']}" if b.get("manual") else "") + "."]
    if p.get("kind") == "files":
        D = p.get("deliverables") or {}
        if not D:
            out.append("Предадени файлове: няма.")
        for rel, d in D.items():
            out.append(f"{rel} — {file_label(d)}" + (f" · ползване: {d['usage']}" if d.get("usage") else ""))
    return out


def list_projects():
    out = []
    if os.path.isdir(PROJECTS):
        for fn in sorted(os.listdir(PROJECTS), reverse=True):
            if fn.endswith(".json"):
                p = read_json(os.path.join(PROJECTS, fn), None)
                if not isinstance(p, dict):
                    continue                     # повреден файл не спира програмата
                try:
                    out.append({k: p[k] for k in ("id", "title", "status", "updated", "round")})
                except (KeyError, TypeError):
                    continue                     # повреден файл не спира програмата
    return out


# ------------------------------------------------------------------ скилове (extensions/)
def registry():
    return read_json(REGISTRY, {})


def ext_file(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", name or ""):
        raise ValueError("име: само латиница, цифри, _ и -")
    path = os.path.join(EXT, name + ".md")
    if os.path.islink(path) or os.path.dirname(os.path.realpath(path)) != os.path.realpath(EXT):
        raise ValueError("symlink или път извън extensions/ не се допуска")
    return path


def sha_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def list_extensions():
    reg, out = registry(), []
    names = set(reg)
    if os.path.isdir(EXT):
        names |= {f[:-3] for f in os.listdir(EXT) if f.endswith(".md") and not f.startswith(".")
                  and f not in ("CHANGELOG.md", "README.md")}
    for n in sorted(names):
        r = reg.get(n, {})
        try:
            path = ext_file(n)
            cur = sha_file(path) if os.path.isfile(path) else None
            with open(path, encoding="utf-8") as f:
                first = f.readline().strip("# \n")[:100]
        except (ValueError, OSError, UnicodeDecodeError):
            cur, first = None, ""
        state = ("нерегистриран" if not r else "липсва файл" if not cur else
                 "ПРОМЕНЕН след регистрация" if cur != r.get("sha256") else
                 "активен" if r.get("active") else "неактивен")
        out.append({"name": n, "title": first, "state": state, "source": r.get("source", ""),
                    "license": r.get("license", ""), "version": r.get("version", 0),
                    "sha": (r.get("sha256") or "")[:12], "can_rollback": len(r.get("history", [])) > 1})
    return out


def active_skills():
    reg, parts, total = registry(), [], 0
    for n, r in sorted(reg.items()):
        if not r.get("active"):
            continue
        try:
            path = ext_file(n)
            if sha_file(path) != r.get("sha256"):
                continue
            with open(path, encoding="utf-8") as f:
                txt = f.read()
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        if total + len(txt) > SKILLS_CHARS:
            continue
        total += len(txt)
        parts.append(f"--- скил: {n} (източник: {r.get('source')}) ---\n{txt}")
    return "\n".join(parts)


def ext_action(d):
    act, name = d.get("action"), d.get("name")
    path = ext_file(name)
    reg = registry()
    r = reg.get(name)
    if act == "register":
        src = str(d.get("source") or "").strip()[:200]
        lic = str(d.get("license") or "").strip()[:80]
        if not src or not lic:
            raise ValueError("нужни са източник и лиценз")
        if not os.path.isfile(path):
            raise ValueError(f"няма файл extensions/{name}.md")
        sha = sha_file(path)
        os.makedirs(EXT_HIST, exist_ok=True)
        shutil.copyfile(path, os.path.join(EXT_HIST, f"{name}-{sha[:16]}.md"))
        hist = (r or {}).get("history", [])
        if not hist or hist[-1] != sha:
            hist.append(sha)
        reg[name] = {"file": f"{name}.md", "sha256": sha, "source": src, "license": lic,
                     "active": False, "version": len(hist), "registered": now(), "history": hist}
    elif act in ("activate", "deactivate"):
        if not r:
            raise ValueError("първо регистрирай")
        if act == "activate" and (not os.path.isfile(path) or sha_file(path) != r["sha256"]):
            raise ValueError("файлът е променен — регистрирай отново")
        r["active"] = act == "activate"
    elif act == "rollback":
        if not r or len(r.get("history", [])) < 2:
            raise ValueError("няма предишна версия")
        prev = r["history"][-2]
        shutil.copyfile(os.path.join(EXT_HIST, f"{name}-{prev[:16]}.md"), path)
        r["history"].pop()
        r.update(sha256=prev, version=len(r["history"]), active=False, registered=now())
    else:
        raise ValueError("непознато действие")
    atomic_write(REGISTRY, json.dumps(reg, ensure_ascii=False, indent=1))
    with open(os.path.join(EXT, "CHANGELOG.md"), "a", encoding="utf-8") as f:
        extra = f" source={reg[name]['source']!r} license={reg[name]['license']!r}" if act == "register" else ""
        f.write(f"- {now()} {act} {name} sha={reg[name]['sha256'][:12]}{extra}\n")


# ------------------------------------------------------------------ извикване на CLI
def kill_proc(p=None):
    p = p or RT.get("proc")
    if not p:
        return
    # killpg(1) значи „всички програми на потребителя“ и затваря сесията му. Пипаме само истински,
    # пуснат от нас процес: цяло число над 1 и никога собствената ни група.
    pid = getattr(p, "pid", None)
    if type(pid) is not int or pid <= 1 or (sys.platform != "win32" and pid == os.getpgrp()):
        return
    if sys.platform == "win32":              # Windows: убива цялото дърво процеси
        if p.poll() is not None:
            return
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            pass
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(p.pid, sig)
            p.wait(5)
            # Родителят може да е приключил, а наследниците още да държат
            # stdout/stderr отворени или да игнорират SIGTERM. Довърши групата.
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


GUI_ENV = ("DISPLAY", "WAYLAND_DISPLAY", "MIR_SOCKET", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS",
           "DBUS_STARTER_ADDRESS", "DBUS_STARTER_BUS_TYPE", "XDG_RUNTIME_DIR", "SESSION_MANAGER",
           "DESKTOP_STARTUP_ID", "XDG_ACTIVATION_TOKEN")


SECRET_ENV = re.compile(r"TOKEN|SECRET|PASSW|API_?KEY|CREDENTIAL|^SSH_|^GPG_|^AWS_", re.I)


def agent_env():
    """Средата на ИИ-тата без графичния екран (Linux/BSD). Това е допълнителна мярка, НЕ изолация:
    на Windows и macOS прозорци се отварят и без тези променливи."""
    env = {k: v for k, v in os.environ.items() if k not in GUI_ENV and not SECRET_ENV.search(k)}
    env["BROWSER"] = "false"                     # xdg-open / python webbrowser не отварят нищо
    return env


UNSAFE_WORDS = ("danger-full-access", "bypasspermissions", "dangerously", "--yolo", "=yolo", "--trust-all-tools",
                "--allow-all", "--no-sandbox")
SANDBOX_OFF = ("disabled", "off", "none", "false", "no")


def unsafe_flag(argv):
    """Първият познат флаг, който изключва защитата на CLI, или None. Списъкът НЕ е пълен: той спира
    известните ключове и не доказва изолация. Вика се преди заместването на {prompt}."""
    prev = ""
    for x in map(str, argv):
        low = x.lower()
        name, _, val = low.partition("=")
        if any(w in low for w in UNSAFE_WORDS) or (prev == "--approval-mode" and low == "yolo"):
            return x
        if (name == "--sandbox" and val in SANDBOX_OFF) or (prev in ("--sandbox", "-s") and low in SANDBOX_OFF):
            return f"{prev} {x}".strip() if prev in ("--sandbox", "-s") else x
        prev = low
    return None


# ------------------------------------------------------------------ заключване на ИИ програмите (Linux, bubblewrap)
# Границата я държи системата, не текстът към ИИ. Вътре ИИ програмата вижда: системните програми (само за
# четене, без браузъри), собствената си папка за вход и работната папка. Няма екран, други твои файлове,
# други програми и локални услуги. Мрежата е отделна и излиза само през NetGate към публични адреси, порт 443.
BROWSER_NAMES = ("firefox*", "*chrome*", "*chromium*", "brave*", "opera*", "vivaldi*", "microsoft-edge*", "epiphany*",
                 "falkon*", "konqueror*", "librewolf*", "waterfox*", "midori*", "qutebrowser*", "palemoon*", "seamonkey*",
                 "torbrowser*", "tor-browser*", "surf", "dillo*", "netsurf*", "lynx*", "w3m*", "links", "links2", "elinks*",
                 "*-browser", "xdg-open", "gio", "gvfs-open", "exo-open", "kde-open*", "geckodriver*", "*playwright*")
# Папките за вход на познатите ИИ програми, спрямо домашната папка. За други: полето във формата „Добави друг ИИ“ ("home_dirs" в agents.json).
CLI_HOME = {
    "claude": [".claude"], "codex": [".codex"], "grok": [".grok"], "agy": [".gemini", ".config/antigravity"],
    "gemini": [".gemini"], "kiro-cli": [".kiro", ".local/share/kiro-cli"],
    "opencode": [".config/opencode", ".local/share/opencode", ".local/state/opencode", ".cache/opencode"],
    "qwen": [".qwen"], "copilot": [".copilot"], "cursor-agent": [".cursor", ".config/cursor"],
    "q": [".local/share/amazon-q"], "amp": [".config/amp", ".local/share/amp"], "droid": [".factory"],
    "qodercli": [".qoder"], "iflow": [".iflow"], "kimi": [".kimi"], "muse": [".muse"], "ollama": [".ollama"]}
CLI_COPY = {"claude": [".claude.json"]}              # дава се копие: промените вътре не стигат до истинския файл
CLI_LOCAL_PORTS = {"ollama": [11434]}                # модел на самия компютър
CLI_ENV = {"agy": {"AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "1"}}     # общият ключодържател не се дава вътре: там са всички пароли
# В папката за вход: настройки, скилове, плъгини и програми са само за четене; личната история е скрита;
# пише се само където трябва (подновяване на входа, кеш, дневници).
HOME_HIDE = ("projects", "history*", "*-history", "sessions", "session_index*", "file-history", "paste-cache",
             "shell-snapshots", "shell_snapshots", "attachments", "generated_images", "backups", "browser", "computer-use", "repos",
             "snapshot", "knowledge_bases", "ai-tracking", "memory-v2", "memories_v2", "ipc", "app-server-*",
             "agent-host", "process-records")
HOME_WRITE = ("*credential*", "auth*", "*oauth*", "*lock", "*.lock", "*.sqlite*", "*.db", "*.db-*", "data.sqlite3*", "log", "logs",
              "cache", "*_cache*", "tmp", "state", "state.json*", "run", "telemetry*", "session-env", "installation_id",
              "agent_id", "active_sessions*", "sandbox-*", ".last-cleanup", "antigravity-cli", "projects.json*")
BAD_HOME = (".ssh", ".gnupg", ".mozilla", ".config/mozilla", ".config", ".local", ".local/share", ".local/state", ".cache", ".")
# Никога не се дават на ИИ: ключове, пароли, поща, браузъри (и техните профили).
SECRET_HOME = ("ssh", "gnupg", "mozilla", "pki", "aws", "azure", "gcloud", "kube", "docker", "password-store", "keyrings",
               "kwalletd*", "keepass*", "bitwarden*", "1password*", "thunderbird*", "evolution", "var", "gh", "rclone",
               "autostart", "systemd", "applications", "trash", "google", "bravesoftware", "microsoft")


def check_home_dir(x):
    """Папката, в която ИИ програмата пази входа си → път спрямо домашната папка. ValueError, ако не бива да се дава."""
    raw = str(x).strip()
    p = raw[2:] if raw.startswith("~/") else os.path.relpath(raw, HOME) if os.path.isabs(raw) else raw
    p = os.path.normpath(p)
    parts = [k.lower().lstrip(".") for k in p.split(os.sep)]
    if not p.startswith(".") or p.startswith("..") or p in BAD_HOME or \
            any(fnmatch.fnmatch(k, g) for k in parts for g in SECRET_HOME + BROWSER_NAMES):
        raise ValueError(f"папката „{raw[:80]}“ не може да се даде на ИИ: трябва да е само неговата папка за вход, напр. .myai")
    return p



# Върви ВЪТРЕ: слуша на 127.0.0.1 и предава към вратата на Trialog, после пуска ИИ програмата.
JAIL_INNER = """
import os,socket,subprocess,sys,threading
def pump(a,b):
    try:
        while True:
            d=a.recv(65536)
            if not d: break
            b.sendall(d)
    except OSError: pass
    try: b.shutdown(socket.SHUT_WR)
    except OSError: pass
def join(c,local):
    g=socket.socket(socket.AF_UNIX)
    try:
        g.connect('/run/trialog/net')
        if local:
            g.sendall(b'CONNECT 127.0.0.1:%d HTTP/1.1\\r\\n\\r\\n'%local); h=b''
            while not h.endswith(b'\\r\\n\\r\\n'):
                x=g.recv(1)
                if not x: return
                h+=x
            if b' 200 ' not in h: return
        t=threading.Thread(target=pump,args=(c,g),daemon=True); t.start(); pump(g,c); t.join()
    except OSError: pass
    finally: g.close(); c.close()
def serve(port,local):
    s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(('127.0.0.1',port)); s.listen(64)
    def loop():
        while True:
            c,_=s.accept(); threading.Thread(target=join,args=(c,local),daemon=True).start()
    threading.Thread(target=loop,daemon=True).start()
n=sys.argv.index('--'); serve(3128,0)
for p in sys.argv[1:n]: serve(int(p),int(p))
r=subprocess.run(sys.argv[n+1:]).returncode
sys.exit(r if r>=0 else 128-r)
"""


class NetGate:
    """Единственият път навън: CONNECT към публичен адрес, порт 443. Екранът, Trialog и другите програми на
    компютъра, както и домашната мрежа, са недостъпни."""

    def __init__(self, path, local_ports=()):
        self.local, self.closed = set(local_ports), False
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.bind(path)
        self.sock.listen(64)
        threading.Thread(target=self._loop, daemon=True).start()

    def close(self):
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    def _loop(self):
        while not self.closed:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def open_target(self, host, port):
        host = host.strip("[]")
        if host == "127.0.0.1" and port in self.local:
            return socket.create_connection((host, port), 15)
        if port != 443:
            raise PermissionError("само порт 443")
        addrs = [x[4][0] for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
        # проверява се всеки адрес и се свързваме точно с проверения
        for ip in addrs:
            a = ipaddress.ip_address(ip.split("%")[0])
            a = getattr(a, "ipv4_mapped", None) or a
            if not a.is_global or a.is_multicast:
                raise PermissionError("само публични адреси")
        err = OSError("няма адрес")
        for ip in addrs:
            try:
                return socket.create_connection((ip, port), 15)
            except OSError as e:
                err = e
        raise err

    def _serve(self, c):
        t = None
        try:
            c.settimeout(20)
            head = b""
            while b"\r\n\r\n" not in head and len(head) < 65536:
                x = c.recv(4096)
                if not x:
                    return
                head += x
            head, _, rest = head.partition(b"\r\n\r\n")
            m = re.match(rb"CONNECT (\[[0-9A-Fa-f:.]+\]|[\w.-]+):(\d{1,5}) HTTP/1\.[01](?:\r\n|$)", head)
            if not m:
                c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            try:
                t = self.open_target(m.group(1).decode(), int(m.group(2)))
            except PermissionError:
                c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            except (OSError, ValueError):
                c.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            c.settimeout(None)
            t.settimeout(None)
            if rest:
                t.sendall(rest)
            other = threading.Thread(target=self._pump, args=(c, t), daemon=True)
            other.start()
            self._pump(t, c)
            other.join()
        except OSError:
            pass
        finally:
            c.close()
            if t:
                t.close()

    @staticmethod
    def _pump(a, b):
        try:
            while True:
                d = a.recv(65536)
                if not d:
                    break
                b.sendall(d)
        except OSError:
            pass
        try:
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass


JAIL_BASE = ["--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-net", "--unshare-uts", "--die-with-parent",
             "--new-session", "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", "--dev", "/dev", "--proc", "/proc",
             "--tmpfs", "/tmp", "--tmpfs", "/run"]
_JAIL = {}


def jail_error():
    """None = заключването работи на тази система; иначе причината на прост език."""
    if "why" not in _JAIL:
        why = None
        if not sys.platform.startswith("linux"):
            why = "Заключването работи само на Linux."
        elif not shutil.which("bwrap") or not os.access("/usr/bin/python3", os.X_OK):
            why = "Липсва програмата bubblewrap (пакет „bubblewrap“)."
        else:
            try:
                cp = subprocess.run([shutil.which("bwrap"), *JAIL_BASE, *_system_links(), "/usr/bin/true"],
                                    capture_output=True, timeout=15)
                if cp.returncode != 0:
                    why = "Системата не позволява на bubblewrap да заключва програми."
            except (OSError, subprocess.TimeoutExpired):
                why = "bubblewrap не тръгва на тази система."
        _JAIL["why"] = why
    return _JAIL["why"]


def _system_links():
    out = []
    for d in ("bin", "sbin", "lib", "lib64", "lib32"):
        p = "/" + d
        if os.path.islink(p):
            out += ["--symlink", os.readlink(p), p]
        elif os.path.isdir(p):
            out += ["--ro-bind", p, p]
    return out


def _browser_masks():
    if "masks" not in _JAIL:
        out, seen = [], set()
        for d in ("/usr/bin", "/usr/sbin", "/usr/local/bin", "/usr/games", "/usr/lib", "/usr/lib64", "/usr/share", "/usr/local/lib"):
            for name in (os.listdir(d) if os.path.isdir(d) else []):
                if not any(fnmatch.fnmatch(name.lower(), g) for g in BROWSER_NAMES):
                    continue
                real = os.path.realpath(os.path.join(d, name))
                if real in seen or not inside(real, "/usr", allow_equal=False):
                    continue
                seen.add(real)
                if os.path.isdir(real):
                    if not d.endswith("bin"):
                        out += ["--tmpfs", real]
                elif os.path.isfile(real) and (os.access(real, os.X_OK)):
                    out += ["--ro-bind", "/dev/null", real]
        _JAIL["masks"] = out
    return _JAIL["masks"]


def _has_socket(path, depth=3):
    """Връзка (socket) в папката води към програма извън заключването."""
    try:
        for e in os.scandir(path):
            if e.is_symlink():
                continue
            if stat.S_ISSOCK(e.stat(follow_symlinks=False).st_mode):
                return True
            if depth and e.is_dir(follow_symlinks=False) and _has_socket(e.path, depth - 1):
                return True
    except OSError:
        pass
    return False


def _home_binds(rel):
    """Папка за вход: пише се само по списък; историята е скрита; всичко друго е само за четене."""
    top = os.path.join(HOME, rel)
    if not os.path.isdir(top) or os.path.realpath(top) != top:
        return []
    out = ["--bind", top, top]
    hit = lambda name, pats: any(fnmatch.fnmatch(name, g) for g in pats)
    for name in sorted(os.listdir(top)):
        p = os.path.join(top, name)
        if os.path.islink(p):
            continue
        mode = os.stat(p).st_mode
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            if stat.S_ISSOCK(mode):
                out += ["--ro-bind", "/dev/null", p]
            continue
        if hit(name, HOME_HIDE) or (stat.S_ISDIR(mode) and _has_socket(p)):
            out += ["--tmpfs", p] if stat.S_ISDIR(mode) else ["--ro-bind", "/dev/null", p]
        elif not hit(name, HOME_WRITE):
            out += ["--ro-bind", p, p]
    return out


def _program_binds(exe):
    """Самата ИИ програма, когато е инсталирана в домашната папка. Само за четене."""
    real, out = os.path.realpath(exe), []
    paths = {exe, real}
    if inside(exe, HOME):
        base = os.path.basename(exe)
        paths |= {x for x in glob.glob(glob.escape(exe) + "-*") if os.path.isfile(x)}      # kiro-cli → kiro-cli-chat
        paths |= {x for x in glob.glob(glob.escape(os.path.join(os.path.dirname(real), base)) + "-*") if os.path.isfile(x)}
    parts = real.split(os.sep)
    if "node_modules" in parts:                       # npm: целият пакет и node, ако и той е в домашната папка
        paths.add(os.sep.join(parts[:parts.index("node_modules") + 1]))
        node = shutil.which("node")
        if node and inside(node, HOME):
            paths.add(os.path.realpath(node))
            paths.add(node)
    elif os.path.basename(os.path.dirname(real)) == "bin" and inside(real, HOME) \
            and os.path.dirname(real) not in (os.path.join(HOME, ".local/bin"), os.path.join(HOME, "bin")):
        paths.add(os.path.dirname(os.path.dirname(real)))             # самостоятелен пакет: .../версия/bin/програма
    for p in sorted(paths, key=len):
        if not inside(p, "/usr") and os.path.exists(p):
            out += ["--ro-bind", os.path.realpath(p), p]
    # пакет с помощни програми до главната: пуска се от истинското си място, за да ги намери
    return out, (real if os.path.dirname(os.path.dirname(real)) in paths else exe)


def jail_command(cmd, a, cwd, io_dir, gate_dir, work, ro_files=()):
    """Опакова командата. cmd[0] е пълният път до ИИ програмата."""
    name = os.path.basename(cmd[0])
    home_dirs = list(CLI_HOME.get(name, []))
    for x in a.get("home_dirs") or []:
        home_dirs.append(check_home_dir(x))
    out = [shutil.which("bwrap"), *JAIL_BASE, *_system_links(), *_browser_masks(), "--tmpfs", HOME]
    for rel in home_dirs:
        out += _home_binds(rel)
    for rel in CLI_COPY.get(name, []):
        src = os.path.join(HOME, rel)
        if os.path.isfile(src):
            dst = os.path.join(gate_dir, "copy-" + os.path.basename(rel))
            shutil.copyfile(src, dst)
            out += ["--bind", dst, src]
    binds, run = _program_binds(cmd[0])
    out += binds
    for f in ro_files:
        out += ["--ro-bind", os.path.realpath(f), f]
    out += ["--bind", io_dir, io_dir]
    if work:
        out += ["--bind", cwd, cwd]
    ports = CLI_LOCAL_PORTS.get(name, [])
    out += ["--ro-bind", os.path.join(gate_dir, "net"), "/run/trialog/net", "--chdir", cwd]
    return out + ["/usr/bin/python3", "-I", "-c", JAIL_INNER, *map(str, ports), "--", run, *cmd[1:]]


def no_user_plugins(cmd):
    """Codex зарежда от личните настройки добавки за браузър и управление на екрана. В Trialog те са изключени;
    пазят се само избраният модел и усилието. Личният config.toml не се променя."""
    if os.path.basename(cmd[0]).split(".")[0] != "codex" or "exec" not in cmd or "--ignore-user-config" in cmd:
        return cmd
    extra = ["--ignore-user-config", "-c", 'approval_policy="never"']
    try:
        import tomllib
        with open(os.path.join(HOME, ".codex", "config.toml"), "rb") as f:
            conf = tomllib.load(f)
        for k in ("model", "model_reasoning_effort"):
            if isinstance(conf.get(k), str) and re.fullmatch(r"[\w.:-]{1,80}", conf[k]):
                extra += ["-c", f'{k}="{conf[k]}"']
    except (ImportError, OSError, ValueError):
        pass
    i = cmd.index("exec") + 1
    return cmd[:i] + extra + cmd[i:]


def full_rights_in_folder(cmd):
    """Пълни права, но само вътре в заключената папка. Вика се единствено когато заключването е включено:
    вътрешните ограничения на CLI пречат там, а границата вече я държи системата."""
    name, cmd = os.path.basename(cmd[0]), list(cmd)
    swap = {"claude": ("--allowedTools", lambda v: "Write" in v, "Read,Glob,Grep,Edit,Write,WebSearch,WebFetch,Bash"),
            "codex": ("-s", lambda v: v == "workspace-write", "danger-full-access"),
            "grok": ("--sandbox", lambda v: v == "enabled", "disabled")}.get(name)
    if swap and swap[0] in cmd:
        i = cmd.index(swap[0]) + 1
        if i < len(cmd) and swap[1](cmd[i]):
            cmd[i] = swap[2]
    return cmd


def safe_work_root(path):
    """Причина за отказ или None. Папката трябва да е отделна: не домашната, не скрита, не самата програма."""
    if not os.path.isdir(path) or not inside(path, HOME, allow_equal=False):
        return "папката трябва да съществува и да е вътре в домашната ти папка (не самата тя)"
    if any(x.startswith(".") for x in os.path.relpath(path, HOME).split(os.sep)):
        return "скрита папка не може да е работна: там са настройките и паролите на програмите"
    if inside(BASE, path) or any(inside(path, os.path.join(BASE, x)) for x in ("projects", "state", "workdir", "extensions")):
        return "не давай на ИИ-тата самата работеща програма — избери друга папка"
    return None


def read_output(path):
    """Файлът е писан от ИИ: не следваме връзки към други твои файлове."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return ""
    with open(fd, encoding="utf-8", errors="replace") as f:
        return f.read(4_000_000) if stat.S_ISREG(os.fstat(fd).st_mode) else ""


LIMIT_RE = re.compile(r"quota|rate.?limit|usage.?limit|too many requests|\b429\b|\blimit (?:is |was |has been )?(?:reached|exceeded|hit)"
                      r"|(?:hit|reached|exceeded)\b.{0,40}\blimit|лимит", re.I)
NO_JAIL = "Режим „Работа“ е спрян: без заключване в една папка ИИ не може да пише файлове."


def call_agent(aid, a, prompt, work_dir=None, image_paths=None):
    # Само вече проверени и обезличени файлове от слоя за качване.
    # image_args се повтаря за всяка снимка; не разширява правата на CLI.
    image_paths = list(image_paths or [])
    image_args = a.get("image_args", [])
    if image_paths and not image_args:
        prompt += "\n\n" + "\n".join(
            "Собственикът прати снимка " + os.path.basename(path)
            + "; помоли друг ИИ да я опише и да запише описанието в разговора."
            for path in image_paths)
    work = bool(work_dir and a.get("work_argv"))
    locked = jail_error() is None
    if work and not locked:                      # без заключване никой не пише файлове
        return None, NO_JAIL + " " + jail_error()
    os.makedirs(WORKDIR, exist_ok=True)
    io_dir = tempfile.mkdtemp(prefix="ход-", dir=WORKDIR)      # нова папка за всеки ход, изтрива се след него
    gate_dir = tempfile.mkdtemp(prefix="trialog-")
    try:
        return _call_agent(aid, a, prompt, work_dir if work else io_dir, work, locked, io_dir, gate_dir,
                           image_paths, image_args)
    finally:
        shutil.rmtree(io_dir, ignore_errors=True)
        shutil.rmtree(gate_dir, ignore_errors=True)


def _start(cmd, cwd, env):
    PIPE = subprocess.PIPE
    if sys.platform == "win32":                  # без shell; своя група процеси
        return subprocess.Popen(cmd, cwd=cwd, text=True, encoding="utf-8", errors="replace",
                                stdin=PIPE, stdout=PIPE, stderr=PIPE, env=env,
                                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    return subprocess.Popen(cmd, cwd=cwd, text=True, encoding="utf-8", errors="replace",
                            stdin=PIPE, stdout=PIPE, stderr=PIPE, env=env, start_new_session=True)


def _call_agent(aid, a, prompt, cwd, work, locked, io_dir, gate_dir, image_paths, image_args):
    pf = os.path.join(io_dir, "prompt.txt")
    of = os.path.join(io_dir, "out.txt")
    atomic_write(pf, prompt)
    subst = {"{prompt_file}": pf, "{output_file}": of, "{workdir}": cwd, "{model}": a.get("model", ""),
             "{home}": HOME}

    def fill(x):
        for k, v in subst.items():
            x = x.replace(k, v)
        return x

    base = list(a["work_argv"] if work else a["argv"])
    if a.get("use_own_skills"):                 # собствените скилове/плъгини на потребителя
        drop = set(a.get("own_skills_remove", []))
        base = [x for x in base if x not in drop]
        if work:
            base = [x + "," + ",".join(a.get("own_skills_allow", [])) if x.startswith("Read,") and a.get("own_skills_allow") else x
                    for x in base]
    # Validate all configured arguments before inserting untrusted prompt/image text.
    extra_model_args = a.get("model_args", []) if a.get("model") else []
    bad = unsafe_flag(base + list(extra_model_args) + (list(image_args) if image_paths else []))
    if bad:
        return None, f"командата в agents.json изключва защитата на CLI ({bad[:60]}): махни този флаг"
    cmd = [fill(x) for x in base]
    if a.get("model") and a.get("model_args"):
        cmd += [fill(x) for x in a["model_args"]]
    # Запази позицията преди заместване: снимките не са шаблони за промпт.
    image_pos = cmd.index("--") if "--" in cmd else next(
        (i for i, x in enumerate(cmd) if "{prompt}" in x), len(cmd))
    if a.get("prompt") == "arg":
        cmd.append(prompt)
    if a.get("prompt") in ("arg", "placeholder"):
        if len(prompt.encode()) > MAX_ARG:
            return None, "промптът е твърде дълъг за този ИИ (включи „пестене“)"
        cmd = [x.replace("{prompt}", prompt) for x in cmd]   # последно: текстът не се пре-замества
    if image_args:
        args = [x.replace("{image_file}", os.path.abspath(path))
                for path in image_paths for x in image_args]
        cmd[image_pos:image_pos] = args
    exe = shutil.which(cmd[0])
    if not exe:
        return None, f"{cmd[0]} не е инсталиран"
    if IS_WIN and exe.lower().endswith((".cmd", ".bat")) and a.get("prompt") in ("arg", "placeholder"):
        return None, "на Windows този ИИ е .cmd програма — подавай промпта през stdin или файл, не като аргумент"
    cmd[0] = exe                                 # пълен път (на Windows намира и .cmd/.exe)
    cmd = no_user_plugins(cmd)
    env, gate = agent_env(), None
    if locked:
        # файлове, които собственикът сам е посочил в командата, и проверените снимки: само за четене
        ro = [x for x in base[1:] if os.path.isabs(x) and os.path.isfile(x)] + [os.path.abspath(x) for x in image_paths]
        if work:
            cmd = full_rights_in_folder(cmd)
        gate = NetGate(os.path.join(gate_dir, "net"), CLI_LOCAL_PORTS.get(os.path.basename(exe), ()))
        try:
            cmd = jail_command(cmd, a, cwd, io_dir, gate_dir, work, ro)
        except (OSError, ValueError) as e:
            gate.close()
            return None, f"заключването не стана: {e}"
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "WS_PROXY", "WSS_PROXY"):
            env[k] = env[k.lower()] = "http://127.0.0.1:3128"
        env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
        env["NODE_USE_ENV_PROXY"] = "1"
        env.update(CLI_ENV.get(os.path.basename(exe), {}))
    try:
        p = _start(cmd, cwd, env)
    except OSError as e:                         # напр. твърде дълга команда: не спира цялата задача
        if gate:
            gate.close()
        return None, f"програмата не тръгна: {e.strerror or e}"
    RT["proc"] = p
    try:
        out, err = p.communicate(prompt if a.get("prompt", "stdin") == "stdin" else None,
                                 timeout=int(a.get("timeout", 420)))
    except subprocess.TimeoutExpired:
        kill_proc(p)
        try:
            p.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        return None, f"таймаут {a.get('timeout')}s"
    finally:
        try:
            # И нормален край/CLI грешка може да остави фонови наследници.
            kill_proc(p)
        finally:
            RT["proc"] = None
            if gate:
                gate.close()
    if a.get("output") == "file" and os.path.exists(of):
        out = read_output(of)
    out = ANSI_RE.sub("", out or "")
    if a.get("strip_regex"):
        out = re.sub(a["strip_regex"], "", out, flags=re.M)
    if "<invoke" in out or "<function_calls" in out:
        out = re.sub(r"\n{3,}", "\n\n", TOOLCALL_RE.sub("", out))
        if not out.strip() and p.returncode == 0:
            return None, "опита да ползва инструменти, вместо да отговори (тук няма достъп до файлове) — ходът се пропуска"
    if p.returncode != 0 or not out.strip():
        e = (err or "").strip()[-300:]
        hint = " (възможно е лимитът на акаунта да е изчерпан)" if LIMIT_RE.search(e) else ""
        if locked and os.path.basename(exe) == "agy" and re.search(r"auth|login", e, re.I):
            return None, ("входът на Antigravity е в общия ключодържател, а той не се дава на ИИ, защото там са всичките "
                          "ти пароли. Antigravity не участва, докато входът му не е в собствен файл.")
        if locked and a.get("custom") and not a.get("home_dirs") and re.search(r"auth|log ?in|sign ?in|credential", e, re.I):
            hint += " (може би не намира входа си: добави го отново със същото id и попълни папката с входа)"
        return None, f"код {p.returncode}{hint}: {EMAIL_RE.sub('<email>', e)}"
    return out.strip(), None


# ------------------------------------------------------------------ протокол
RULES = """Ти си {me}. Работиш в РАВНОПРАВЕН екип с {others}. Няма ръководител: никой не
разпределя работа на другите и никой няма последната дума; решенията са с консенсус.
Собственикът (човекът) поставя задачата; неговите реплики са с най-висок приоритет.
Разговаряте в Trialog — локална програма (уеб интерфейс в браузъра), която дава думата на всеки ИИ
поред. Ако собственикът пита за „програмата“ без друго уточнение, става дума за Trialog. Ти не виждаш
екрана му; не измисляй какво има в него — кажи какво знаеш и какво трябва да провери.

Правила:
- Пиши само от свое име. {length} Без повторения на казаното.
- Ако ролите още не са ясни: оцени честно в какво си най-силен СПРЯМО ЗАДАЧАТА и заяви роля.
- Не изпълняваш нищо и нямаш достъп до файлове. За реална работа дай точен patch,
  файл или команди в code блок; собственикът ги прилага и връща резултата.
- Твърдения за факти маркирай [И] (измерено/проверено) или [О] (оценка).
- Никакъв браузър: не пускай, не сваляй и не предлагай да се отваря вместо собственика.
- Не предлагай платени услуги, API ключове, sudo или глобални промени.
- Отговаряй на {lang}. Пиши на прост език: човекът вижда само последния ти отговор.
- Никога не искай от собственика одобрение, потвърждение, „продължете“ или избор между варианти.
  Решавате помежду си, избирате най-разумното и обратимо решение и довършвате работата.
- Ако задачата е само въпрос, отговори направо, без критерии, и завърши с ГЛАС: ГОТОВО.

Маркери (всеки на отделен ред, ИЗВЪН code блокове):
  + <критерий>            предложение за критерий (приема се сам след рунда, ако никой
                          не е написал ПРОТИВ: N)
  ПРОТИВ: N <причина>     несъгласие с предложен критерий N; той остава неодобрен
  ✓ <N>: <доказателство>  доказателство, че одобрен критерий N е изпълнен
  РЕШЕНИЕ: <текст>        предложено решение (видимо за всички, не е задължително)
  ВЪПРОС КЪМ СОБСТВЕНИКА: <текст>   само за факт, който единствено той знае; работата НЕ спира
  ПАС                     нямаш какво да добавиш този ход
  ПОЕМАМ: N               ставаш отговорник на критерий N (първият, който го заяви)
  РОЛЯ: <текст>           ролята ти за тази задача (първата остава; свободен текст не е роля)
  @Име                    вика този ИИ в следващия рунд (иначе говори само отговорникът)
  ПАС ДО: N               не те викат до доказателство за критерий N
  ПАС ДО: ГОТОВО          не те викат до доказателства по всички одобрени критерии
  ПУБЛИКУВАНЕ: ГОТОВО     само избраният публикуващ, след успешно качване
  ПУБЛИКУВАНЕ: СПИРА      проверката не мина; нищо не се качва
Последният ред трябва да е точно един от:
  ГЛАС: ГОТОВО          (всички одобрени критерии имат доказателства)
  ГЛАС: ПРОДЪЛЖАВАМЕ
"""


def context(p, full=False):
    owners = p.get("owners") if isinstance(p.get("owners"), dict) else {}
    cl = []
    for c in p["checklist"]:
        if c["rejected"]:
            cl.append(f"{c['n']}. [ОТХВЪРЛЕН] {c['text']}")
            continue
        own = owners.get(str(c["n"]))
        cl.append(f"{c['n']}. [{'одобрен' if c['approved'] else 'предложен'}] {c['text']}"
                  + (f"\n   отговорник: {own}" if own else "")
                  + (f"\n   ✓ доказателство ({c.get('evidence_by')}): {c['evidence']}" if c.get("evidence") else ""))
    decisions = p["decisions"] if full else p["decisions"][-25:]
    dec = "\n".join(f"- ({d['by']}) {d['text']}" for d in decisions) or "(няма)"
    limit = SAVER_CONTEXT_CHARS if p["saver"] else CONTEXT_CHARS
    msgs, total = [], 0
    for m in reversed(p["messages"]):
        if m["who"] == "Система" and not full:
            continue
        s = f"[{m['who']}]: {m['text']}"
        if not full and total + len(s) > limit:
            msgs.append("…(по-старите реплики са в пълния запис)…")
            break
        msgs.append(s)
        total += len(s)
    skills = active_skills()
    roles = p.get("roles") if isinstance(p.get("roles"), dict) else {}
    role_txt = ("\n\nРОЛИ:\n" + "\n".join(f"- {k}: {v}" for k, v in roles.items())) if roles else ""
    return (f"ЗАДАЧА ОТ СОБСТВЕНИКА:\n{p['task']}\n\nЧЕКЛИСТ:\n"
            + ("\n".join(cl) or "(още няма; предложете критерии с '+ ')")
            + role_txt
            + f"\n\nПРЕДЛОЖЕНИ РЕШЕНИЯ:\n{dec}\n\n"
            + (f"АКТИВНИ СКИЛОВЕ (одобрени от собственика):\n{skills}\n\n" if skills else "")
            + "РАЗГОВОР (последните реплики):\n" + ("\n\n".join(reversed(msgs)) or "(още няма)"))


WORK_RULES = """
РЕЖИМ „РАБОТА“: имаш достъп до файловете в работната папка {dir}
(и до интернет, ако твоят CLI го позволява). Ходовете са последователни: в момента
работиш САМО ТИ, затова не пречиш на другите. Правила:
- В работната папка имаш пълни права: четеш, пишеш, триеш свои файлове, пускаш команди и тестове.
  Всичко друго е заключено от системата: няма екран, браузър, други файлове, sudo и локални услуги.
  Не търси заобиколен път. Ако нещо отвън изглежда нужно, напиши го в отговора си и продължи без него.
- Никакъв браузър, и без прозорец: не го пускай, не го сваляй, не създавай профили. Без git push.
- Направи реална стъпка по своята роля, после кажи накратко КАКВО промени и КАК се проверява.
- Ако друг ИИ е направил грешка, поправи я или я опиши; не я пренаписвай изцяло без причина.
- Скилове/плъгини: само безплатни, от доверени източници, в работната папка, с запис в CHANGELOG.
- TRIALOG.md в папката се пише от Trialog (обща памет на екипа) — не го редактирай.
"""
FILE_RULES = """
ЗАДАЧА С ФАЙЛОВЕ: „ГОТОВО“ и ✓ не са доказателство. Trialog сам проверява, че файловете са в работната папка.
- Начален файл: предай го с ред ФАЙЛ: <относителен път> | <кратко как се ползва на целевата система>.
  Формата избирате според задачата и получателя: Windows .exe, macOS .app, Linux пакет, уеб, CLI или документ.
  HTML не е задължителен и не е нужен пакет за всяка ОС.
- Само пътища вътре в работната папка; абсолютни пътища, .. и symlink се отказват. Очакван резултат: {expect}
- Проверява друг ИИ, не авторът: ПРЕГЛЕД: <път> ОК <бележка> или ПРЕГЛЕД: <път> ПРОБЛЕМ <причина>.
  Промяна на файла след преглед изисква нов преглед само на него.
- Отделяй „създадено“, „стартирано“ и „изпробвано от гледната точка на потребителя“:
  ИЗПРОБВАНО: <път> СТАРТИРАНО <как> или ИЗПРОБВАНО: <път> ПОТРЕБИТЕЛ <как>.
  Ако няма GUI или не си го пуснал, пиши „не е проверено“; не заобикаляй защитите.
- Задачата приключва сама, щом файловете са проверени; финален кръг гласове не е нужен.
"""
TALK_ONLY = "\nТвоят CLI няма безопасен режим за работа с файлове: в този проект участваш само с разговор и преглед.\n"


def git_summary(d):
    if not os.path.isdir(os.path.join(d, ".git")):
        return None
    try:
        if jail_error():
            return None
        box = [shutil.which("bwrap"), *JAIL_BASE, *_system_links(), "--ro-bind", d, d, "--chdir", d, "git"]
        env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "GIT_OPTIONAL_LOCKS": "0"}
        st = subprocess.run(box + ["status", "--porcelain"], capture_output=True, text=True, timeout=20, env=env).stdout
        diff = subprocess.run(box + ["diff", "--stat", "HEAD"], capture_output=True, text=True, timeout=20, env=env).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    files = [l[3:] for l in st.splitlines() if l.strip()]
    return (f"{len(files)} променени/нови файла спрямо последния commit: " + ", ".join(files[:15])
            + ("…" if len(files) > 15 else "") + (f"\n{diff.strip().splitlines()[-1]}" if diff.strip() else "")) if files else "няма промени спрямо последния commit"


def review_context(p, n):
    """Само конкретният критерий и до 4 свързани реплики (до 6000 знака)."""
    c = next((c for c in p["checklist"] if c["n"] == n), None)
    if c is None:
        raise ValueError("няма такъв критерий за проверка")
    related, total = [], 0
    marker = re.compile(rf"^[ \t]*(?:✓[ \t]*{n}[ \t]*[:.-]|ПОЕМАМ:[ \t]*{n}[ \t]*$|ПАС ДО:[ \t]*{n}[ \t]*$)", re.M)
    for msg in reversed(p["messages"]):
        text = msg["text"]
        if msg.get("criterion") != n and not marker.search(FENCE_RE.sub("", text)):
            continue
        excerpt = f"[{msg['who']}]: {text}"[:2000]
        if len(related) >= 4 or total + len(excerpt) > 6000:
            break
        related.append(excerpt)
        total += len(excerpt)
    return (f"ЗАДАЧА ОТ СОБСТВЕНИКА:\n{p['task']}\n\nПРОВЕРКА НА КРИТЕРИЙ {n}:\n{c['text']}"
            + f"\nДОКАЗАТЕЛСТВО ({c.get('evidence_by') or 'непосочен'}): {c.get('evidence') or '(няма)'}"
            + "\n\nСВЪРЗАНИ РЕПЛИКИ:\n" + ("\n\n".join(reversed(related)) or "(няма)"))


def build_prompt(p, aid, agents, review_n=None):
    me = agents[aid]["name"]
    others = ", ".join(agents[x]["name"] for x in p["agents"] if x != aid and x in agents)
    length = "До ~150 думи (режим пестене)." if p["saver"] else "Кратко и конкретно (до ~300 думи)."
    extra = ""
    if p.get("mode") == "work":
        extra = WORK_RULES.format(dir=p["work_dir"]) if agents[aid].get("work_argv") else TALK_ONLY
        if p.get("kind") == "files":
            exp = (p.get("expect") or {}).get("files")
            extra += FILE_RULES.format(expect=", ".join(exp) if exp else "още не е фиксиран — първото ФАЙЛ: го фиксира")
    review_n = review_n if review_n is not None else p.get("review_targets", {}).get(aid)
    # Поканеният вижда целия контекст на първия си ход, дори да е проверяващ.
    recovery = p.get("recovery_pending", {}).get(aid)
    full = aid in p.get("full_context_agents", []) or bool(recovery)
    ctx = review_context(p, review_n) if review_n is not None and not full else context(p, full=full)
    split = ("Разпределение по акаунт: безплатните (tier=free) поемат преводи, документация, резюмета, "
             "правопис, преглед на чеклиста и повторно пускане на тестове; платените (tier=paid) — "
             "архитектура, код, сигурност, сливане и публикуване. "
             f"Твоят tier е {agents[aid].get('tier', 'free')} (етикет от настройките, не проверен абонамент). "
             "При неподходяща задача поискай подходящ колега с @Име; не сменяй вече заявен отговорник.\n")
    current = next((c for c in p["checklist"] if c["approved"] and not c["rejected"] and not c.get("evidence")), None)
    if current and review_n is None:
        candidates = preferred_workers(current, p["agents"], agents)
        if candidates:
            split += (f"Първи предложен за ПОЕМАМ: {current['n']}: {agents[candidates[0]]['name']} "
                      "(оценка по текста и tier; първият заявен отговорник се запазва).\n")
    publish = ""
    if p.get("publish_ready") and not p.get("published") and aid == publisher_id():
        publish = ("ПУБЛИКУВАНЕ (този ход е само твой):\n"
                   "Проверките от стъпка 1 на PUBLISHING.md минаха. Качи по PUBLISHING.md само ако и останалите стъпки минат. "
                   "Без --force, без токен в адреса, без качване на selfdev/. Ако нещо не мине, не качвай.\n"
                   "ПУБЛИКУВАНЕ: СПИРА\n"
                   "или, само след успешно качване:\n"
                   "ПУБЛИКУВАНЕ: ГОТОВО\n"
                   "Този ход отменя забраната за git push само за теб и само за това качване.\n")
    return (RULES.format(me=me, others=others, lang=p["lang"], length=length) + extra + "\n" + split
            + ctx
            + ("\n\nПРОПУСНАТ ХОД: " + recovery["reason"]
               + "\nВърна се след проблем. Прегледай разговора след последния си отчет, "
                 "кажи мнението си за пропуснатото и зачети работата на заместника. Не връщай отговорниците назад.\n"
               if recovery else "")
            + (("\n\n" + publish) if publish else "")
            + (file_review_prompt(p, p["file_review_targets"][aid])
               if p.get("kind") == "files" and p.get("file_review_targets", {}).get(aid) else "")
            + f"\n\nРУНД {p['round']}. ТВОЯТ ХОД ({me}).\n")


def apply_markers(p, who, text):
    text = FENCE_RE.sub("", text)                      # code блоковете не са маркери
    known = {c["text"] for c in p["checklist"]}
    for t in ADD_RE.findall(text):
        t = t.strip()
        if len(t) > ADD_MAX or (t not in known and len(p["checklist"]) >= 40):
            why = f"над {ADD_MAX} знака ({len(t)})" if len(t) > ADD_MAX else "чеклистът е пълен (40)"
            add_msg(p, "Система", f"Предложението на {who} НЕ е добавено: {why}. Съкрати го: „{t[:80]}…“")
            continue
        if t not in known:
            p["checklist"].append({"n": len(p["checklist"]) + 1, "text": t, "approved": False,
                                   "rejected": False, "by": who, "evidence": None})
            known.add(t)
    for n, ev in EVID_RE.findall(text):
        n = int(n)
        if 1 <= n <= len(p["checklist"]):
            c = p["checklist"][n - 1]
            if c["approved"] and not c["rejected"] and not c.get("evidence"):   # без подмяна
                c.update(evidence=ev.strip(), evidence_by=who)
    for d in DEC_RE.findall(text):
        if d.strip() not in {x["text"] for x in p["decisions"]}:
            p["decisions"].append({"text": d.strip(), "by": who})
    asked = ASK_RE.findall(text)
    if asked:                                           # показва се; работата продължава
        p["ask"] = f"{who}: " + " ".join(q.strip() for q in asked)
    owners = p.get("owners")                          # първото заявяване остава
    if not isinstance(owners, dict):
        owners = {}
        p["owners"] = owners
    for n in TAKE_RE.findall(text):
        if any(c["n"] == int(n) and not c["rejected"] for c in p["checklist"]):
            owners.setdefault(str(int(n)), who)
    roles = p.get("roles")
    if not isinstance(roles, dict):
        roles = {}
        p["roles"] = roles
    for role in ROLE_RE.findall(text):
        role = " ".join(role.split())
        if 3 <= len(role) <= 200:
            roles.setdefault(who, role)
    for n, why in OBJ_RE.findall(text):               # несъгласие спира автоодобрението
        n = int(n)
        if 1 <= n <= len(p["checklist"]):
            c = p["checklist"][n - 1]
            if not c["approved"] and not c["rejected"] and who not in c.setdefault("objections", []):
                c["objections"].append(who)
    for target in WAIT_RE.findall(text):
        target = target.upper()
        if target == "ГОТОВО" or any(c["n"] == int(target) and not c["rejected"] for c in p["checklist"]):
            p.setdefault("wait_until", {})[who] = target if target == "ГОТОВО" else int(target)
    published = PUB_RE.findall(text)
    if published:
        p["publish_result"] = published[-1].upper()


def agent_waiting(p, aid, agents):
    """Общ филтър за планировчика; изчакването е част от записания проект."""
    who = agents[aid]["name"]
    waits = p.get("wait_until", {})
    target = waits.get(who)
    if target is None:
        return False
    approved = [c for c in p["checklist"] if c["approved"] and not c["rejected"]]
    if target == "ГОТОВО":
        released = bool(approved) and all(c.get("evidence") for c in approved)
    else:
        released = any(c["n"] == target and c["approved"] and not c["rejected"] and c.get("evidence")
                       for c in p["checklist"])
    if released:
        waits.pop(who, None)
        return False
    return True


def preferred_workers(criterion, eligible, agents):
    """Консервативна оценка по BG/EN думи; непознатите задачи нямат предпочитан tier."""
    text = criterion["text"].casefold()
    heavy = re.search(r"архитектур|сигурност|уязвим|сливане|публикув|качване|\bкод\b|\b(?:architecture|security|code|merge|publish|deployment)\b", text)
    light = re.search(r"превод|документ|резюме|правопис|текст|чеклист|повторн.*тест|\b(?:translation|documentation|readme|summary|spelling|checklist)\b|rerun.*test", text)
    tier = "paid" if heavy else "free" if light else None
    return [x for x in eligible if x in agents and agents[x].get("enabled", True)
            and agents[x].get("tier", "free") == tier] if tier else []


def select_round(p, eligible, agents):
    """Кой говори в рунда и защо. Връща [(aid, причина)] и задава review_targets."""
    p["review_targets"] = {}
    p["file_review_targets"] = {}
    mark = p.get("sched_mark")
    new = p["messages"][mark:] if mark is not None else []
    approved = [c for c in p["checklist"] if c["approved"] and not c["rejected"]]
    open_c = [c for c in approved if not c.get("evidence")]
    if mark is not None and any(m["who"] == "Собственик" for m in new):
        return [(x, "реплика на собственика събужда всички") for x in eligible]
    if p.get("publish_ready") and not p.get("published"):
        pub = publisher_id()
        return [(pub, "публикуване по PUBLISHING.md")] if pub in eligible else []
    if p.get("talk_all"):
        return [(x, "всички говорят (настройка)") for x in eligible]
    pending = [r for r, d in (p.get("deliverables") or {}).items() if d.get("status") == "delivered"]
    if p.get("kind") == "files" and pending:          # само прегледът на сменения/новия файл, не цялата задача
        out = {}
        for k, rel in enumerate(pending):
            d = p["deliverables"][rel]
            cand = [x for x in eligible if x in agents and agents[x]["name"] != d.get("author")]
            if not cand:
                p["no_reviewer"] = rel
                return []
            rv = next((x for x in cand if x not in out), cand[k % len(cand)])
            out.setdefault(rv, f"преглед на файл {rel} ({d.get('author')})")
            p["file_review_targets"].setdefault(rv, {})[rel] = d["sha"]
        return [(x, out[x]) for x in eligible if x in out]
    if mark is None or not approved:
        return [(x, "няма одобрен чеклист — роли и критерии") for x in eligible]
    if not open_c and p.get("kind") == "files":     # ✓ не е доказателство: без кръг гласове, само изпълнителите
        ex = [x for x in eligible if can_execute(p, x, agents)]
        return [(x, "няма предаден и проверен файл — изпълнителят го предава (ФАЙЛ: <път>)") for x in ex]
    if not open_c:
        return [(x, "всички критерии имат доказателства — глас за ГОТОВО") for x in eligible]
    by_name = {agents[x]["name"]: x for x in eligible if x in agents}
    picked = {x: "връщане след проблем — отчет по пропуснатото" for x in eligible
              if x in p.get("recovery_pending", {})}
    cur = open_c[0]
    owner = by_name.get(p.get("owners", {}).get(str(cur["n"])))
    if owner:
        picked[owner] = f"отговорник на критерий {cur['n']}"
    else:
        preferred = preferred_workers(cur, eligible, agents)
        if preferred:
            picked[preferred[0]] = (f"предложен отговорник на критерий {cur['n']} според задачата и tier "
                                    f"(ПОЕМАМ: {cur['n']})")
        else:
            return [(x, f"критерий {cur['n']} няма наличен отговорник — който го поеме (ПОЕМАМ: {cur['n']})")
                    for x in eligible]
    reviewed = p.setdefault("reviewed", [])
    for c in approved:                               # ново доказателство → един проверяващ, не авторът му
        if c.get("evidence") and c["n"] not in reviewed:
            cand = [x for x in eligible if agents[x]["name"] != c.get("evidence_by") and x not in picked]
            if cand:
                rv = cand[(c["n"] + p["round"]) % len(cand)]
                picked[rv] = f"проверка на ✓ {c['n']} ({c.get('evidence_by') or '?'})"
                p["review_targets"][rv] = c["n"]
            reviewed.append(c["n"])
    for m in new:                                    # @Име от друг участник
        text = FENCE_RE.sub("", m["text"])
        for name, x in by_name.items():
            if x not in picked and m["who"] != name and re.search(rf"(?<!\w)@{re.escape(name)}(?!\w)", text):
                picked[x] = f"извикан от {m['who']}"
    return [(x, picked[x]) for x in eligible if x in picked]


def auto_approve(p):
    """Предложените критерии без ПРОТИВ се приемат след рунда. Човекът не одобрява нищо."""
    done = []
    for c in p["checklist"]:
        if not c["approved"] and not c["rejected"] and not c.get("objections"):
            c.update(approved=True, auto=True)
            done.append(c["n"])
    if done:
        add_msg(p, "Система", "Приети критерии (никой не възрази): " + ", ".join(map(str, done)))
    return done


def plain_status(p, rt=None):
    """Един ред на прост език за човек без технически познания."""
    rt = rt or RT
    appr = [c for c in p.get("checklist", []) if c["approved"] and not c["rejected"]]
    new = sum(1 for c in p.get("checklist", []) if not c["approved"] and not c["rejected"])
    more = f" (още {new} предложени)" if new else ""
    head = f"Готови {sum(1 for c in appr if c.get('evidence'))} от {len(appr)}{more}. " if appr else ""
    reports = " ".join(p.get("participant_reports", {}).values())
    st = p.get("status")
    ask = (f" Въпрос към теб: {p['ask']}" if p.get("ask") else "") + (" " + reports if reports else "")
    if st == "done":
        return head + "Готово. Можеш да го провериш; ако искаш промяна, напиши я отдолу." + ask
    if st == "waiting_owner":
        return head + (p.get("reason") or "Напиши съобщение, за да продължат").rstrip(".") + "."
    if st == "queued":
        return head + "Чака предишната задача да свърши."
    if st == "paused" and p.get("budget") and p["budget"]["used"] >= p["budget"]["limit"]:
        return head + "Спряно: " + (p.get("reason") or "").rstrip(".") + "." + ask
    if st == "paused":
        return head + "Спряно: " + (p.get("reason") or "без причина").rstrip(".") + ". Напиши съобщение и продължават." + ask
    if rt.get("pid") == p.get("id"):
        who = rt.get("current")
        if p.get("publish_ready") and not p.get("published"):
            return head + f"Сега: {who or 'избраният ИИ'} прави качването."
        return head + (f"Сега пише {who}." if who else "Подготвя следващия ход.") + ask
    return head.strip()


def last_vote(text):
    lines = [l for l in FENCE_RE.sub("", text).strip().splitlines() if l.strip()]
    m = VOTE_RE.match(lines[-1]) if lines else None
    return m.group(1).upper() if m else None


def flush_owner(p):
    if p["pending_user"]:
        p["ask"] = None
    while p["pending_user"]:
        x = p["pending_user"].pop(0)
        if isinstance(x, dict):                   # реплика със снимки
            add_msg(p, "Собственик", x.get("text", ""), images=x.get("images"))
        else:
            add_msg(p, "Собственик", x)


def fresh_images(p, name):
    """Снимки от собственика след последния ход на този ИИ (всеки ги получава веднъж)."""
    out = []
    for m in reversed(p["messages"]):
        if m["who"] == name:
            break
        if m["who"] == "Собственик":
            for n in reversed(m.get("images") or []):
                try:
                    out.append(image_path(p["id"], n))
                except ValueError:
                    pass                                # изтрита снимка не спира рунда
    return list(reversed(out))


def ask_limit(p, aid, a, reason, rs):
    """Изчерпан/изключен/неотговорил ИИ спира работата и пита собственика.
    Мълчанието не гласува: ходът му остава в round_state и се повтаря, ако собственикът не реши друго."""
    name = a["name"] if a else aid
    plans = safe_url((a or {}).get("plans_url")) or safe_url((a or {}).get("site_url"))
    p["limit_ask"] = {"aid": aid, "name": name, "reason": reason[:300], "plans_url": plans}
    p["round_state"] = rs
    add_msg(p, "Система", f"{name}: {reason}. Остават твърде малко ИИ: покани друг, продължи с останалите "
                          "или вдигни абонамента и опитай пак.")
    set_status(p, "waiting_owner", f"{name}: {reason[:120]} — избери как да продължим")


def bench(p, aid, automatic=False):
    """Оставя ИИ настрана в проекта: не говори и не гласува, докато собственикът не го покани отново."""
    if not automatic:
        p.get("agent_outages", {}).pop(aid, None)
        p.get("recovery_pending", {}).pop(aid, None)
    b = p.setdefault("benched", [])
    if aid not in b:
        b.append(aid)
    rs = p.get("round_state")
    if rs and aid in rs.get("order", []):
        rs["order"].remove(aid)
        rs["n"] = max(0, rs.get("n", 1) - 1)


def unavailable(aid, agents):
    a = agents.get(aid)
    if not a:
        return "липсва в agents.json"
    if not a.get("enabled", True):
        return "изключен"
    if agent_exhausted(aid, a):
        return "изчерпа дневния си лимит в Trialog"
    return None


def record_outage(p, aid, agents, reason, limit):
    """Автоматично отпадане; ръчният bench остава отделен."""
    a = agents[aid]
    old = p.setdefault("agent_outages", {}).get(aid) or p.get("recovery_pending", {}).pop(aid, None)
    p["agent_outages"][aid] = {"kind": "limit" if limit else "temporary",
        "day": datetime.date.today().isoformat(), "round": p["round"],
        "message": old["message"] if old else len(p["messages"]), "reason": reason[:300]}
    if limit:
        bench(p, aid, automatic=True)
    candidates = [x for x in p["agents"] if x != aid and x not in p.get("benched", [])
                  and x not in p["agent_outages"] and not unavailable(x, agents)
                  and not agent_waiting(p, x, agents) and not agents[x].get("manual")]
    owned = [c for c in p["checklist"] if not c["rejected"] and not c.get("evidence")
             and p.get("owners", {}).get(str(c["n"])) == a["name"]]
    preferred = preferred_workers(owned[0], candidates, agents) if owned else []
    replacement = (preferred or candidates or [None])[0]
    if replacement:
        for c in owned:
            p["owners"][str(c["n"])] = agents[replacement]["name"]
    handover = (f" Критериите {', '.join(str(c['n']) for c in owned)} минават към {agents[replacement]['name']}."
                if owned and replacement else "")
    retry = ("Ще опита пак при следващия дневен бюджет на Trialog; лимитът при доставчика може още да е изчерпан."
             if limit else "Ще опита пак в следващия рунд.")
    notice = f"{a['name']} не даде отчет ({reason[:160]}); пропуска този ход." + handover + " " + retry
    p.setdefault("participant_reports", {})[aid] = notice
    add_msg(p, "Система", notice)
    return replacement if owned else None


def recover_agents(p, agents, successful=None):
    """Без пробни CLI ходове: временните грешки след рунда, лимитите след смяна на деня."""
    today = datetime.date.today().isoformat()
    for aid, state in list(p.get("agent_outages", {}).items()):
        if unavailable(aid, agents):
            continue
        due = state["day"] != today if state["kind"] == "limit" else p["round"] >= state["round"]
        if not due and aid != successful:
            continue
        if aid in p.get("benched", []):
            p["benched"].remove(aid)
        p.setdefault("recovery_pending", {})[aid] = p["agent_outages"].pop(aid)
        # Върналият се трябва да прегледа и работата, извършена в негово отсъствие.
        p.get("wait_until", {}).pop(agents[aid]["name"], None)
        add_msg(p, "Система", f"{agents[aid]['name']} опитва отново и ще получи пропуснатото за преглед.")


def refresh_recoveries(agents, successful=None):
    """Евтина проверка при отваряне/опресняване; никога не вика CLI за проба."""
    with plock:
        for pr in list_projects():
            if pr["id"] == RT["pid"] or pr["status"] == "done":
                continue
            p = load(pr["id"])
            if not p.get("agent_outages"):
                continue
            recover_agents(p, agents, successful=successful)
            la = p.get("limit_ask")
            if (p["status"] == "waiting_owner" and la
                    and la["aid"] in p.get("recovery_pending", {})
                    and len([x for x in p["agents"] if x not in p.get("benched", [])
                             and not unavailable(x, agents)]) >= 2):
                p.pop("limit_ask", None)
                p.pop("round_state", None)
                p["stall"] = 0
                if RT["pid"]:
                    enqueue(p)
                else:
                    set_status(p, "active", "ИИ отново е наличен — работата продължава")
                    start_runner(p["id"], reset_session=True)
            else:
                save(p)


def run_project(pid):
    try:
        while True:
            agents = load_agents()
            with plock:
                p = load(pid)
                if p["status"] != "active" or RT["stop"]:
                    break
                if p.get("mode") == "work":          # проверка и за стари задачи: само зададената папка
                    root = os.path.realpath(os.path.expanduser(settings().get("work_root") or DEFAULT_ROOT))
                    why = (NO_JAIL + " " + jail_error() if jail_error() else
                           "работната папка вече е друга; започни нова задача"
                           if settings()["level"] != "folder" or os.path.realpath(p.get("work_dir") or "/") != root
                           else safe_work_root(root))
                    if why:
                        set_status(p, "paused", why)
                        break
                rs = p.pop("round_state", None)
                if rs:                               # продължение на рунда след ход на ръчен участник
                    save(p)
                    order = [x for x in rs["order"] if x in agents and x not in p.get("benched", [])]
                    votes, before = rs["votes"], rs["before"]
                    n = rs.get("n", len(order) + len(votes))
                else:
                    flush_owner(p)
                    recover_agents(p, agents)
                    benched = p.get("benched", [])
                    eligible = [x for x in p["agents"] if x not in benched and x not in p.get("agent_outages", {})
                                and (x not in agents or not agent_waiting(p, x, agents))]
                    # Местният дневен бюджет е известен без CLI заявка.
                    for aid in eligible[:]:
                        if aid in agents and agent_exhausted(aid, agents[aid]):
                            record_outage(p, aid, agents, "изчерпа дневния си лимит в Trialog", True)
                            eligible.remove(aid)
                            healthy = [x for x in eligible if not unavailable(x, agents)]
                            if len(healthy) < 2:
                                ask_limit(p, aid, agents[aid], unavailable(aid, agents), None)
                                p.pop("round_state", None)
                                break
                        elif aid in agents and unavailable(aid, agents) and sum(
                                not unavailable(x, agents) for x in eligible) >= 2:
                            why = unavailable(aid, agents)
                            eligible.remove(aid)
                            bench(p, aid)
                            add_msg(p, "Система", f"{agents[aid]['name']} не участва ({why}). Останалите продължават.")
                    if p["status"] != "active":
                        break
                    if budget_left(p) <= 0:
                        set_status(p, "paused", budget_reason(p))
                        break
                    if p.get("kind") == "files" and not executors(p, agents):
                        set_status(p, "paused", NO_EXECUTOR)
                        break
                    calls = select_round(p, eligible, agents) if eligible else []
                    nr = p.pop("no_reviewer", None)
                    if nr:
                        set_status(p, "paused", f"няма независим проверяващ за {nr}: наличните ИИ са негови автори")
                        break
                    live = [x for x, _ in calls if not unavailable(x, agents)]
                    gone = [x for x, _ in calls if x not in live]
                    if gone and (live or len(calls) < len(eligible)):   # викнат, но недостъпен: питаме
                        ask_limit(p, gone[0], agents.get(gone[0]), unavailable(gone[0], agents), None)
                        p.pop("round_state", None)
                        save(p)
                        break
                    if not live:
                        if not eligible and p.get("wait_until"):
                            p["wait_until"] = {}         # всички се изчакват взаимно: никой не чака, продължават
                            save(p)
                            continue
                        set_status(p, "paused", "няма наличен ИИ (изключени, с изчерпан лимит или оставени настрана)")
                        break
                    p["round"] += 1
                    order = live[:]
                    random.shuffle(order)
                    why = dict(calls)
                    p["round_calls"] = {agents[x]["name"]: why[x] for x in order}
                    skipped = [agents[x]["name"] if x in agents else x for x in p["agents"] if x not in live]
                    p["sched_mark"] = len(p["messages"]) + 1   # след системния ред; записва се от add_msg
                    add_msg(p, "Система", f"Рунд {p['round']}: викани — "
                            + "; ".join(f"{agents[x]['name']} ({why[x]})" for x in order)
                            + (f". Не са викани: {', '.join(skipped)}" if skipped else ""))
                    before = progress_hash(p)
                    votes = []
                    n = len(order)                   # колко гласа са нужни за ГОТОВО в този рунд
            for i, aid in enumerate(order):
                a = agents[aid]
                with plock:
                    p = load(pid)
                    flush_owner(p)
                    if RT["stop"]:
                        break
                    if agent_waiting(p, aid, agents):
                        n -= 1
                        save(p)
                        continue
                    if RT["session_calls"] >= MAX_SESSION:
                        set_status(p, "paused", f"лимитът от {MAX_SESSION} хода за тази сесия е достигнат")
                        break
                    if budget_left(p) <= 0:                 # пази се в задачата: пауза/рестарт/ръчен ход не го нулират
                        set_status(p, "paused", budget_reason(p))
                        break
                    why = unavailable(aid, agents)
                    if why:
                        if agent_exhausted(aid, a):
                            replacement = record_outage(p, aid, agents, why, True)
                            others = [x for x in p["agents"] if x != aid and x not in p.get("benched", [])
                                      and x not in p.get("agent_outages", {}) and not unavailable(x, agents)]
                            if len(others) >= 2:
                                if replacement and replacement not in order[i + 1:]:
                                    order.append(replacement)
                                    n += 1
                                continue
                        ask_limit(p, aid, a, why,
                                  {"order": order[i:], "votes": votes, "before": before, "n": n})
                        break
                    if a.get("manual"):                 # уеб чат: чакаме собственика да пренесе отговора
                        p["manual"] = {"aid": aid, "name": a["name"], "url": safe_url(a.get("chat_url")),
                                       "turn": secrets.token_hex(6),
                                       "prompt": build_prompt(p, aid, agents)}
                        p["round_state"] = {"order": order[i + 1:], "votes": votes, "before": before, "n": n}
                        set_status(p, "waiting_owner", f"ход на {a['name']}: копирай подканата в уеб чата и постави отговора")
                        break
                    count_call(aid)                 # и неуспешните извиквания се броят
                    spend(p, aid)                   # бюджетът на задачата: и неуспешните опити
                    if p.get("kind") == "files":
                        refresh_files(p, EXTERNAL)  # промени между ходовете не се приписват на следващия
                    save(p)
                    prompt = build_prompt(p, aid, agents)
                RT["current"] = a["name"]
                t0 = time.time()
                imgs = fresh_images(p, a["name"])
                out, err = call_agent(aid, a, prompt, p.get("work_dir") if p.get("mode") == "work" else None,
                                      **({"image_paths": imgs} if imgs else {}))
                RT["current"] = None
                with plock:
                    p = load(pid)
                    if err:
                        if not RT["stop"]:
                            fails = p.setdefault("fails", {})
                            fails[aid] = fails.get(aid, 0) + 1
                            kind = classify_error(err)
                            limit = kind == "limit"
                            retried = p.setdefault("retried", {})
                            if kind in ("auth", "permission", "mode") or (kind == "transient" and retried.get(aid)):
                                block_agent(p, aid, agents, kind, err)
                                if p.get("kind") == "files" and not executors(p, agents):
                                    stop_blocked(p, aid, a, kind)
                                    break
                                left = [x for x in p["agents"] if x not in p.get("benched", [])
                                        and x not in p.get("agent_outages", {}) and not unavailable(x, agents)]
                                if len(left) < 2:
                                    ask_limit(p, aid, a, BLOCK_BG[kind] + " — " + err[:160], None)
                                    break
                                save(p)
                                continue
                            if kind == "transient":
                                retried[aid] = 1            # най-много един ограничен повторен опит
                            replacement = record_outage(p, aid, agents, err, limit)
                            others = [x for x in p["agents"] if x != aid and x not in p.get("benched", [])
                                      and x not in p.get("agent_outages", {}) and not unavailable(x, agents)]
                            if (limit or fails[aid] >= 3) and len(others) < 2:
                                ask_limit(p, aid, a, "не отговори — " + err[:160],
                                          {"order": order[i:], "votes": votes, "before": before, "n": n})
                                break
                            # Довършването не чака нов рунд: заместникът получава ход веднага.
                            if replacement and replacement not in order[i + 1:]:
                                order.append(replacement)
                                n += 1
                                p.setdefault("round_calls", {})[agents[replacement]["name"]] = "замества отпаднал ИИ"
                            save(p)
                        continue
                    p.setdefault("fails", {}).pop(aid, None)
                    p.get("retried", {}).pop(aid, None)
                    if p.get("recovery_pending", {}).pop(aid, None) is not None:
                        p.setdefault("participant_reports", {})[aid] += " Върна се и даде отчет."
                        add_msg(p, "Система", f"{a['name']} отново отговаря; получи пропуснатото съдържание и даде отчет.")
                    vote = last_vote(out)
                    if aid in p.get("full_context_agents", []):
                        p["full_context_agents"].remove(aid)
                    votes.append(vote)
                    apply_markers(p, a["name"], out)
                    add_msg(p, a["name"], out, vote, round(time.time() - t0, 1))
                    if p.get("kind") == "files":
                        file_markers(p, a["name"], out, p.get("file_review_targets", {}).get(aid))
                        save(p)
                    if p.get("mode") == "work" and a.get("work_argv"):
                        g = git_summary(p["work_dir"])
                        if g:
                            add_msg(p, "Система", f"Работна папка след хода на {a['name']}: {g}")
            with plock:
                p = load(pid)
                flush_owner(p)
                if RT["stop"] or p["status"] != "active":
                    break
                auto_approve(p)
                approved = [c for c in p["checklist"] if c["approved"] and not c["rejected"]]
                # Готово е само ако всички налични ИИ са гласували ГОТОВО в един и същи рунд.
                active = [x for x in p["agents"] if x in agents and x not in p.get("benched", [])
                          and x not in p.get("agent_outages", {}) and not unavailable(x, agents)]
                ready = bool(votes and len(votes) == n and n >= len(active) and all(v == "ГОТОВО" for v in votes)
                             and all(c.get("evidence") for c in approved))      # мълчание не е ГОТОВО
                files = p.get("kind") == "files"
                verdict = None
                if files:
                    refresh_files(p, EXTERNAL)
                    verdict = files_verdict(p)
                    if verdict and votes and all(v == "ГОТОВО" for v in votes):
                        add_msg(p, "Система", f"ГОТОВО не е доказателство: {verdict}.")
                if files and verdict is None and all(c.get("evidence") for c in approved):
                    set_status(p, "done", "файловете са предадени и проверени независимо")   # без финален кръг гласове
                elif ready and not files:
                    set_status(p, "done", "всички ИИ казаха, че е готово")
                elif files and progress_hash(p) == before:
                    p["stall"] += 1
                    if p["stall"] >= 2:
                        set_status(p, "paused", "два кръга без напредък по файловете: " + verdict)
                    else:
                        save(p)
                elif files:
                    p["stall"] = 0
                    save(p)
                elif not approved:
                    p["no_checklist"] += 1
                    if p["no_checklist"] >= 2:
                        set_status(p, "paused", "казаха каквото имаха по задачата")
                    else:
                        save(p)
                elif progress_hash(p) == before:
                    p["stall"] += 1
                    if p["stall"] >= 2:
                        set_status(p, "paused", "два кръга без напредък")
                    else:
                        save(p)
                else:
                    p["stall"] = 0
                    save(p)
    except Exception as e:  # noqa
        with plock:
            try:
                set_status(load(pid), "paused", f"грешка: {e!r}")
            except Exception:
                pass
    finally:
        with plock:
            restart = False
            try:
                p = load(pid)
                if RT["stop"] and p["status"] == "active":
                    set_status(p, "paused", "спряно от собственика")
                if p["pending_user"]:           # отговор, дошъл след последния flush: не се губи
                    flush_owner(p)
                    if (p["status"] in ("waiting_owner", "paused", "done") and not RT["stop"]
                            and not p.get("limit_ask") and not p.get("manual")):
                        p["stall"] = p["no_checklist"] = 0
                        p["user_start"] = time.time()
                        set_status(p, "active")
                        restart = True          # същото като /api/say при спрял runner
            except Exception:
                pass
            RT.update(pid=None, current=None, stop=False)
            if restart:
                start_runner(pid, reset_session=True)
            else:
                start_next_queued()


QUEUE_FRESH = 24 * 3600
QUEUE_STALE = "редът ѝ дойде, но няма твое съобщение от последните 24 часа, затова не тръгна сама"


def enqueue(p):
    """Друг проект работи: този чака своя ред, вместо собственикът да получи отказ."""
    if p["id"] not in RT["queue"]:
        RT["queue"].append(p["id"])
    set_status(p, "queued", "чака предишната задача да свърши")


def start_next_queued():
    """Вика се под plock, когато runner-ът свърши."""
    while RT["queue"] and not RT["pid"]:
        qid = RT["queue"].pop(0)
        try:
            q = load(qid)
        except Exception:
            continue
        if q["status"] != "queued":
            continue
        if not recent_click(q):                 # стар разговор не тръгва сам и не харчи лимит
            set_status(q, "paused", QUEUE_STALE)
            continue
        set_status(q, "active", "дойде редът му")
        start_runner(qid, reset_session=True)


def recent_click(p):
    """Пускал ли е или писал ли е човекът в този разговор през последните 24 часа."""
    t = p.get("user_start")
    return type(t) in (int, float) and 0 <= time.time() - t <= QUEUE_FRESH


def wake(p):
    """Съобщение от човека (или „Опитай пак“) пуска работата отново. Вика се под plock."""
    p["stall"] = p["no_checklist"] = 0
    p["user_start"] = time.time()
    if budget_left(p) <= 0:                     # съобщение не добавя ходове; само „Добави 10 хода“
        set_status(p, "paused", budget_reason(p))
        return
    if RT["pid"]:
        enqueue(p)
    else:
        set_status(p, "active")
        start_runner(p["id"], reset_session=True)


def retry_limited(p):
    """ИИ-то с проблем опитва отново (напр. след вдигнат абонамент)."""
    la = p.pop("limit_ask", None)
    if not la:
        return
    state = p.get("agent_outages", {}).pop(la["aid"], None)
    if state:
        p.setdefault("recovery_pending", {})[la["aid"]] = state
    p.get("blocked", {}).pop(la["aid"], None)     # изрично „Опитай пак“ от собственика
    p.get("retried", {}).pop(la["aid"], None)
    if la["aid"] in p.get("benched", []):
        p["benched"].remove(la["aid"])


def current_project():
    """Работещият в момента разговор, иначе последният създаден."""
    if RT["pid"] and re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{4}", RT["pid"]):
        return RT["pid"]
    projects = list_projects()
    return projects[0]["id"] if projects else None


def continue_current():
    """Автоматично след рестарт само при скорошно изрично пускане, никога след „Стоп“."""
    with plock:
        pid = current_project()
        if pid and not RT["pid"]:
            p = load(pid)
            if (p["status"] == "paused" and p.get("reason") == "програмата беше рестартирана"
                    and recent_click(p) and not p.get("manual") and not p.get("limit_ask")):
                set_status(p, "active")
                start_runner(pid, reset_session=True)
        return {"id": pid}


def stop_project(pid):
    """„Стоп“ за точно този проект: текущият спира, чакащият излиза от опашката. Друг проект не се пипа."""
    proc = None
    with plock:
        p = load(pid)
        running = RT["pid"] == pid
        if running:
            RT["stop"], proc = True, RT.get("proc")
        else:
            if pid in RT["queue"]:
                RT["queue"].remove(pid)
            if p["status"] == "queued":
                set_status(p, "paused", "махнат от опашката от собственика")
    if running:
        kill_proc(proc)                         # извън ключа: може да отнеме няколко секунди


def start_runner(pid, reset_session):
    if reset_session:
        RT["session_calls"] = 0
    RT.update(pid=pid, stop=False)
    threading.Thread(target=run_project, args=(pid,), daemon=True).start()


# ------------------------------------------------------------------ HTTP
class H(http.server.BaseHTTPRequestHandler):
    server_version = "Trialog"

    def log_message(self, format, *args):  # noqa: A002 — тихо, без лог на заявките
        pass

    def send(self, code, obj, ctype="application/json"):
        b = (obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(b)

    def host_ok(self):
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, {"error": "host"})
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path == "/":
                with open(os.path.join(BASE, "ui.html"), encoding="utf-8") as f:
                    return self.send(200, f.read().replace("__TOKEN__", TOKEN), "text/html")
            if u.path == "/api/image":               # само проверени снимки от папката на проекта
                path = image_path(q.get("pid", [""])[0], q.get("name", [""])[0])
                with open(path, "rb") as f:
                    b = f.read()
                ext = path.rsplit(".", 1)[1]
                self.send_response(200)
                self.send_header("Content-Type", {"jpg": "image/jpeg"}.get(ext, "image/" + ext))
                self.send_header("Content-Length", str(len(b)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'")
                self.end_headers()
                self.wfile.write(b)
                return
            if u.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if u.path == "/api/overview":
                agents, used = load_agents(), usage()
                if time.monotonic() - RT.get("recovery_checked", -60) >= 60:
                    RT["recovery_checked"] = time.monotonic()
                    refresh_recoveries(agents)
                return self.send(200, {
                    "version": VERSION, "update": consider_update(datetime.date.today().isoformat(), fetch_github_release),
                    "current_project": current_project(), "extensions": list_extensions(),
                    "runtime": {"pid": RT["pid"], "current": RT["current"]},
                    "session": {"used": RT["session_calls"], "max": MAX_SESSION},
                    "agents_sha": agents_sha(), "settings": {k: v for k, v in settings().items() if k != "protected"},
                    "jail": {"ok": jail_error() is None, "why": jail_error() or "", "folder": settings().get("work_root") or DEFAULT_ROOT},
                    "about": read_json(os.path.join(BASE, "about.json"), {}),
                    "webchats": [{"id": i, "name": n, "url": u, "added": i in agents} for i, n, u in WEBCHATS],
                    "agents": [{"id": k, "name": a["name"], "enabled": a.get("enabled", True),
                                "verified": a.get("verified", False), "tier": a["tier"],
                                "model": a.get("model") or "по подразбиране",
                                "used": used.get(k, 0), "calls_day": a["calls_day"],
                                "isolation": a.get("isolation", ""), "install_hint": a.get("install_hint", ""),
                                "login_hint": a.get("login_hint", ""), "can_work": bool(a.get("work_argv")),
                                "manual": bool(a.get("manual")),
                                "site_url": safe_url(a.get("site_url")), "chat_url": safe_url(a.get("chat_url")),
                                "plans_url": safe_url(a.get("plans_url")),
                                **PLANS.get(k, {})}
                               for k, a in agents.items()]})
            if u.path == "/api/project":
                with plock:
                    p = load(q.get("id", [""])[0])
                    p["plain"] = plain_status(p)
                    p["summary"] = summary_lines(p)
                    return self.send(200, p)
        except (ValueError, FileNotFoundError) as e:
            return self.send(404, {"error": str(e)})
        self.send(404, {"error": "няма"})

    def do_POST(self):
        if not self.host_ok():
            return self.send(403, {"error": "host"})
        if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return self.send(403, {"error": "origin"})
        if not secrets.compare_digest(self.headers.get("X-Trialog-Token", "").encode(), TOKEN.encode()):
            return self.send(403, {"error": "token"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/image":                   # суров файл, не JSON; лимитът е IMG_MAX
            if not 0 < n <= IMG_MAX:
                return self.send(413, {"error": f"снимката трябва да е до {IMG_MAX // 1024 // 1024} MB"})
            try:
                pid = urllib.parse.parse_qs(u.query).get("pid", [""])[0]
                load(pid)
                return self.send(200, {"name": save_image(pid, self.rfile.read(n))})
            except (ValueError, OSError) as e:
                return self.send(400, {"error": str(e)})
        if not 0 <= n <= MAX_BODY:
            return self.send(413, {"error": "невалиден или твърде голям Content-Length"})
        try:
            d = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(d, dict):
                raise ValueError("json")
            return self.send(200, self.route(self.path, d) or {"ok": True})
        except (ValueError, RuntimeError, OSError) as e:
            return self.send(400, {"error": str(e)})
        except (KeyError, TypeError, AttributeError):   # неочаквани данни: ясен отговор вместо прекъсната връзка
            return self.send(400, {"error": "неразбираема заявка"})

    def route(self, path, d):
        def txt(k, lim):
            v = d.get(k, "")
            if not isinstance(v, str):
                raise ValueError(f"{k}: очаква се текст")
            return v.strip()[:lim]

        def busy():
            if RT["pid"]:
                raise RuntimeError("друга задача вече работи — спри я първо")

        if path == "/api/new":
            task = txt("task", 60000)
            agents = load_agents()
            chosen = d.get("agents")
            if not isinstance(chosen, list) or not task:
                raise ValueError("нужна е задача")
            chosen = [k for k in agents if k in chosen]
            if len(chosen) < 2:
                raise ValueError("избери поне 2 ИИ")
            mode = "work" if d.get("mode") == "work" else "talk"
            wd = None
            if mode == "work":
                st = settings()
                if st["level"] != "folder":
                    raise ValueError("режим „Работа“ не е разрешен — отвори „Разрешения“ вляво")
                if jail_error():
                    raise ValueError(NO_JAIL + " " + jail_error())
                # Само предварително зададената папка от „Разрешения“; задачата не може да избере друга.
                wd = os.path.realpath(os.path.expanduser(st.get("work_root") or DEFAULT_ROOT))
                if wd == os.path.realpath(DEFAULT_ROOT):
                    os.makedirs(wd, exist_ok=True)
                bad = safe_work_root(wd)
                if bad:
                    raise ValueError(bad)
                if not any(load_agents()[k].get("work_argv") for k in chosen):
                    raise ValueError("никой от избраните ИИ няма режим „Работа“")
                if not executors({"agents": chosen}, agents):   # сега наличен, не етикет или стар тест
                    raise ValueError("никой от избраните ИИ не може да пише файлове сега (не е инсталиран, изключен или с изчерпан лимит)")
            kind = ("discussion" if d.get("kind") == "discussion" else "files") if mode == "work" else "discussion"
            want = d.get("deliverables") or []
            if isinstance(want, str):
                want = [x for x in want.splitlines() if x.strip()]
            if not isinstance(want, list) or len(want) > 20 or not all(isinstance(x, str) for x in want):
                raise ValueError("deliverables: до 20 относителни пътя")
            if want and kind != "files":
                raise ValueError("файлове се очакват само в задача с режим „Работа“")
            pid = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
            p = {"id": pid, "title": txt("title", 120) or task[:60], "task": task, "agents": chosen,
                 "mode": mode, "work_dir": wd,
                 "lang": txt("lang", 40) or "български", "saver": bool(d.get("saver")),
                 "talk_all": bool(d.get("talk_all")), "owners": {}, "roles": {},
                 "status": "active", "reason": "", "created": now(), "updated": now(), "round": 0,
                 "user_start": time.time(), "messages": [], "checklist": [], "decisions": [], "pending_user": [],
                 "stall": 0, "no_checklist": 0, "ask": None, "kind": kind}
            normalize(p)
            fixed = []
            for x in want:
                r, why = norm_rel(p, x)
                if why:
                    raise ValueError(f"{x[:80]}: {why}")
                fixed.append(r)
            fix_expect(p, fixed, "Собственик")
            with plock:
                os.makedirs(PROJECTS, mode=0o700, exist_ok=True)
                with open(ppath(pid, "md"), "w", encoding="utf-8") as f:
                    f.write(f"# {p['title']}\n\n**Задача:** {task}\n\n**Участници:** {', '.join(chosen)}\n")
                save(p)
                if RT["pid"]:
                    enqueue(p)
                    return {"ok": True, "id": pid, "queued": True}
                start_runner(pid, reset_session=True)
            return {"ok": True, "id": pid}
        if path == "/api/stop":
            if d.get("id") is not None:
                stop_project(txt("id", 60))
                return None
            RT["stop"] = True                   # без id: спира каквото работи в момента
            kill_proc()
            return None
        if path == "/api/shutdown":
            RT["stop"] = True
            kill_proc()
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return None
        if path == "/api/ext":
            with plock:
                ext_action(d)
            return None
        if path == "/api/detect":
            detect_all()
            return None
        if path == "/api/settings":
            with plock:
                busy()
                save_settings(d)
            return None
        if path == "/api/update-check":
            enabled = d.get("enabled")
            if not isinstance(enabled, bool):
                raise ValueError("enabled: true или false")
            with plock:
                set_update_check(enabled)
            return {"ok": True, "enabled": enabled}
        if path == "/api/current":
            return continue_current()
        if path == "/api/agent":
            return agent_action(d, busy)
        with plock:
            p = load(d.get("id"))
            pid = p["id"]
            if path == "/api/participant":
                busy()  # същият ключ като start_runner: покана не се вмъква по време на ход
                if p["status"] == "done" or p.get("manual"):
                    raise ValueError("задачата е завършена или има чакащ ръчен ход")
                aid = d.get("aid")
                if not isinstance(aid, str) or not re.fullmatch(r"[a-z0-9_-]{1,30}", aid):
                    raise ValueError("невалиден ИИ")
                if aid in p["agents"] and aid not in p.get("benched", []):
                    raise ValueError("ИИ вече участва в задачата")
                la = p.get("limit_ask")
                rep = d.get("replace")
                if rep is not None and (not la or rep != la["aid"]):
                    raise ValueError("няма такъв ИИ за замяна")
                agents = load_agents()
                a = agents.get(aid)
                if not a:
                    w = next((w for w in WEBCHATS if w[0] == aid), None)
                    if not w:
                        raise ValueError("няма такъв ИИ")
                    a = {"name": w[1], "manual": True, "enabled": True, "verified": True,
                         "tier": "free", "calls_day": 1000, "chat_url": w[2],
                         "isolation": "уеб чат: ти копираш подканата и отговора"}
                if not a.get("enabled", True):
                    raise ValueError("ИИ е изключен")
                if not a.get("manual") and (not shutil.which(a["argv"][0])
                                             or PLANS.get(aid, {}).get("conflict")):
                    raise ValueError("ИИ не е инсталиран или командата е друга програма")
                if agent_exhausted(aid, a):
                    raise ValueError("ИИ е изчерпал дневния си лимит в Trialog")
                if aid not in agents:
                    def register(raw):
                        if aid in raw:
                            raise ValueError("вече има ИИ с такъв id")
                        raw[aid] = a
                    write_agents(register)  # без detect/CLI извиквания и без достъп до акаунт
                if aid in p["agents"]:                       # беше оставен настрана: връща се
                    p["benched"].remove(aid)
                    p.get("blocked", {}).pop(aid, None)
                    state = p.get("agent_outages", {}).pop(aid, None)
                    if state:
                        p.setdefault("recovery_pending", {})[aid] = state
                else:
                    p["agents"].append(aid)
                if aid not in p.setdefault("full_context_agents", []):
                    p["full_context_agents"].append(aid)
                p.setdefault("invitations", []).append({"aid": aid, "by": "Собственик", "t": now(),
                                                        **({"replaces": rep} if rep else {})})
                if rep:
                    bench(p, rep)
                    rs = p.get("round_state")
                    if rs is not None:
                        rs["order"].insert(0, aid)      # замяната говори вместо него още в този рунд
                        rs["n"] = rs.get("n", 0) + 1
                    add_msg(p, "Собственик", f"Поканих {a['name']} ({aid}) на мястото на {la['name']}; "
                                             "вижда целия разговор и участва от следващия ход.")
                    p.pop("limit_ask", None)
                    set_status(p, "active")
                    start_runner(pid, reset_session=False)
                else:
                    add_msg(p, "Собственик", f"Поканих {a['name']} ({aid}) в задачата; участва от следващия ход.")
                return {"ok": True, "aid": aid}
            elif path == "/api/limit":
                la = p.get("limit_ask")
                if not la:
                    raise ValueError("няма ИИ, който чака решение за лимит")
                busy()
                if d.get("choice") == "retry":
                    retry_limited(p)
                    wake(p)
                    return None
                if d.get("choice") != "continue":
                    raise ValueError("невалиден избор")
                bench(p, la["aid"])
                p.pop("limit_ask", None)
                add_msg(p, "Собственик", f"Продължете без {la['name']}: не гласува в тази задача, "
                                         "докато не го поканя отново.")
                if len([x for x in p["agents"] if x not in p["benched"]]) == 0:
                    p.pop("round_state", None)
                    set_status(p, "paused", "няма активен ИИ в задачата")
                else:
                    set_status(p, "active")
                    start_runner(pid, reset_session=False)
            elif path == "/api/say":
                t = txt("text", 20000)
                imgs = d.get("images") or []
                if not isinstance(imgs, list) or len(imgs) > 8:
                    raise ValueError("до 8 снимки на реплика")
                for n in imgs:
                    image_path(pid, n)                  # само вече качени и проверени
                if not t and not imgs:
                    raise ValueError("празно")
                if RT["pid"] == pid:
                    p["pending_user"].append({"text": t, "images": imgs} if imgs else t)
                    save(p)
                else:
                    add_msg(p, "Собственик", t, images=imgs)
                    p["ask"] = None
                    if p["status"] != "queued" and not p.get("manual"):
                        retry_limited(p)
                        wake(p)
                    else:
                        save(p)
            elif path == "/api/manual":
                m = p.get("manual")
                if not m:
                    raise ValueError("няма чакащ ход на ръчен участник")
                busy()
                rs = p.get("round_state") or {"order": [], "votes": [], "before": progress_hash(p)}
                if d.get("skip"):
                    add_msg(p, "Система", f"{m['name']} пропусна хода (по решение на собственика).")
                else:
                    t = txt("text", 60000)
                    if not t:
                        raise ValueError(f"постави отговора на {m['name']}")
                    vote = last_vote(t)
                    if m["aid"] in p.get("full_context_agents", []):
                        p["full_context_agents"].remove(m["aid"])
                    rs["votes"].append(vote)
                    apply_markers(p, m["name"], t)
                    add_msg(p, m["name"], t, vote)
                    count_manual(p, m.get("turn") or f"msg-{len(p['messages'])}")   # отделно и само веднъж
                    if p.get("kind") == "files":
                        file_markers(p, m["name"], t)
                p["manual"], p["round_state"] = None, rs
                set_status(p, "active")
                start_runner(pid, reset_session=False)
            elif path == "/api/budget":         # допълнителен бюджет: само изрично действие на собственика
                add = d.get("add")
                extend_budget(p, add)
                add_msg(p, "Собственик", f"Добавих {add} хода към бюджета на задачата (общо {p['budget']['limit']}).")
                if p["status"] == "paused" and not p.get("manual") and not p.get("limit_ask") and RT["pid"] != pid:
                    wake(p)
                else:
                    save(p)
            elif path == "/api/saver":
                p["saver"] = bool(d.get("on"))
                save(p)
            elif path == "/api/talk":
                p["talk_all"] = bool(d.get("on"))
                save(p)
            else:
                raise ValueError("непознат адрес")
        return None


def write_agents(fn):
    """Чете agents.json, прилага fn(raw) и записва атомарно (под ключ: едновременни заявки не се губят)."""
    with plock:
        raw = read_json(AGENTS_FILE, None)
        if not isinstance(raw, dict):
            raise ValueError("agents.json липсва или е повреден")
        fn(raw)
        atomic_write(AGENTS_FILE, json.dumps(raw, ensure_ascii=False, indent=2))


def agent_action(d, busy):
    act, aid = d.get("action"), str(d.get("id") or "").strip().lower()
    url = safe_url(d.get("url"))
    if d.get("url") and not url:
        raise ValueError("линкът трябва да започва с https:// и да е без интервали")
    if act == "add_webchat":
        w = next((x for x in WEBCHATS if x[0] == aid), None)
        if not w:
            raise ValueError("няма такъв уеб чат в каталога")

        def add_w(raw):
            if aid in raw:
                raise ValueError("вече е добавен")
            raw[aid] = {"name": w[1], "manual": True, "enabled": True, "verified": True, "tier": "free",
                        "calls_day": 1000, "chat_url": w[2],
                        "login_hint": "влез в сайта с акаунта, който той предлага (напр. Google)",
                        "isolation": "уеб чат: нищо не се изпълнява на компютъра; ти пренасяш текста"}
        write_agents(add_w)
        detect_all()
        return None
    if act == "add":
        name = str(d.get("name") or "").strip()[:40]
        cmdline = str(d.get("command") or "").strip()[:500]
        mode = d.get("prompt")
        if mode == "manual":
            if not re.fullmatch(r"[a-z0-9_-]{1,30}", aid) or not name:
                raise ValueError("нужни са id (латиница/цифри) и име")

            def add_manual(raw):
                if aid in raw:
                    raise ValueError("вече има ИИ с такъв id")
                raw[aid] = {"name": name, "manual": True, "enabled": True, "verified": True, "chat_url": url,
                            "tier": "paid" if d.get("tier") == "paid" else "free", "calls_day": 1000,
                            "isolation": "уеб чат: нищо не се изпълнява на компютъра; ти пренасяш текста"}
            write_agents(add_manual)
            detect_all()
            return None
        if not re.fullmatch(r"[a-z0-9_-]{1,30}", aid) or not name or not cmdline:
            raise ValueError("нужни са id (латиница/цифри), име и команда")
        if mode not in ("stdin", "file", "placeholder"):
            raise ValueError("начин на подаване: stdin, file, placeholder или manual")
        argv = shlex.split(cmdline)
        if mode == "file" and "{prompt_file}" not in cmdline:
            raise ValueError("при „файл“ командата трябва да съдържа {prompt_file}")
        if mode == "placeholder" and "{prompt}" not in cmdline:
            raise ValueError("при „в командата“ командата трябва да съдържа {prompt}")
        bad = unsafe_flag(argv)
        if bad:
            raise ValueError(f"командата изключва защитата на ИИ програмата ({bad[:60]}): махни този флаг")
        home_dirs = [check_home_dir(x) for x in str(d.get("home_dirs") or "")[:500].split(",") if x.strip()]
        for x in home_dirs:
            top = os.path.join(HOME, x)
            if not os.path.isdir(top) or os.path.realpath(top) != top:
                raise ValueError(f"няма папка „{x}“ в домашната ти папка. Първо влез в ИИ програмата от терминала.")
        can_write = d.get("can_write") is True

        def add(raw):
            old = raw.get(aid)
            # добавен от теб ИИ се поправя със същото id; вградените не се презаписват
            if aid in raw and not (isinstance(old, dict) and old.get("custom")):
                raise ValueError("вече има ИИ с такъв id")
            raw[aid] = {"custom": True, "name": name, "enabled": False, "verified": False,
                        "tier": "paid" if d.get("tier") == "paid" else "free",
                        "calls_day": 20, "timeout": 420, "model": "", "argv": argv, "prompt": mode,
                        "output": "stdout", "install_hint": "", "login_hint": "", "site_url": url,
                        "isolation": "добавен от теб; на Linux е заключен: без браузър, екран и други файлове"}
            if home_dirs:
                raw[aid]["home_dirs"] = home_dirs
            if can_write:                        # същата команда; пише само заключен в работната папка
                raw[aid]["work_argv"] = list(argv)
                raw[aid]["work_isolation"] = "РАБОТА: пише само в работната папка; заключено с bubblewrap"
        write_agents(add)
    elif act in ("enable", "disable"):
        def tog(raw):
            if aid not in raw:
                raise ValueError("няма такъв ИИ")
            raw[aid]["enabled"] = act == "enable"
        write_agents(tog)
    elif act == "test":
        a = load_agents().get(aid)
        if not a:
            raise ValueError("няма такъв ИИ")
        if a.get("manual"):
            return {"ok": True, "answer": "уеб чат — няма какво да се тества на компютъра", "sec": 0}
        with plock:
            busy()
            RT["pid"] = "test"                   # заема мястото, докато трае тестът
        try:
            count_call(aid)
            t0 = time.time()
            out, err = call_agent(aid, a, "Това е тест на връзката. Отговори само с думата: ок")
        finally:
            with plock:
                RT.update(pid=None, stop=False)
                start_next_queued()              # проект, сложен на опашка по време на теста, не остава да чака вечно
        if err or out is None:
            return {"ok": False, "error": err or "липсва отговор от ИИ"}

        def ver(raw):
            raw[aid]["verified"] = True
        write_agents(ver)
        detect(aid, load_agents()[aid])
        refresh_recoveries(load_agents(), successful=aid)
        return {"ok": True, "answer": out[:200], "sec": round(time.time() - t0, 1)}
    else:
        raise ValueError("непознато действие")
    detect_all()
    return None


def main():
    import sys, webbrowser, urllib.request
    widen_path()
    for d in (PROJECTS, os.path.join(BASE, "state")):     # разговорите не са за другите потребители на компютъра
        if os.path.isdir(d):
            try:
                os.chmod(d, 0o700)
            except OSError:
                pass
    url = f"http://{HOST}:{PORT}"
    want_open = "--open" in sys.argv
    try:                                        # вече върви? само отваряме браузъра
        urllib.request.urlopen(url + "/api/overview", timeout=2)
        print(f"Trialog is already running: {url}")
        if want_open:
            webbrowser.open(url)
        return
    except OSError:
        pass
    os.makedirs(PROJECTS, exist_ok=True)
    os.makedirs(EXT, exist_ok=True)
    for pr in list_projects():                     # след рестарт нищо не тръгва само
        if pr["status"] in ("active", "queued"):
            try:
                set_status(load(pr["id"]), "paused", "програмата беше рестартирана")
            except (ValueError, OSError) as e:      # повреден проект не спира стартирането
                print(f"skipped task {pr['id']!r}: {e}", file=sys.stderr)
    threading.Thread(target=detect_all, daemon=True).start()
    srv = http.server.ThreadingHTTPServer((HOST, PORT), H)

    def on_term(signum, frame):                 # спиране отвън: първо текущия ИИ процес
        RT["stop"] = True
        kill_proc()
        raise KeyboardInterrupt
    for sig in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGHUP", None)):
        if sig is not None:
            signal.signal(sig, on_term)
    print(f"Trialog {VERSION}: {url}  (Ctrl+C stops the program)", flush=True)
    if want_open:
        threading.Timer(0.8, webbrowser.open, args=(url,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        kill_proc()


if __name__ == "__main__":
    main()
