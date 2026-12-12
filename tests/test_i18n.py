# SPDX-License-Identifier: AGPL-3.0-or-later
"""Английският екран не показва български текст: всеки видим текст минава през истинската функция tr() в Node."""
import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CY = re.compile("[а-яА-Я]")
UI = (ROOT / "ui.html").read_text(encoding="utf-8")


def render(n):
    """Текст от израз; всяка променлива става „7“ (пасва и на число, и на име)."""
    if isinstance(n, ast.Constant):
        return n.value if isinstance(n.value, str) else "7"
    if isinstance(n, ast.JoinedStr):
        return "".join(c.value if isinstance(c, ast.Constant) else "7" for c in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        return render(n.left) + render(n.right)
    return "7"


def server_texts():
    out = set()
    tree = ast.parse((ROOT / "trialog.py").read_text(encoding="utf-8"))
    for fn in (x for x in ast.walk(tree) if isinstance(x, (ast.FunctionDef, ast.ClassDef))):
        for n in ast.walk(fn):
            got = []
            if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and n.exc.args \
                    and getattr(n.exc.func, "id", "") in ("ValueError", "RuntimeError"):
                got = [n.exc.args[0]]
            elif isinstance(n, ast.Call) and getattr(n.func, "id", "") == "set_status":
                got = n.args[2:3]
            elif isinstance(n, ast.Call) and getattr(n.func, "id", "") == "add_msg" \
                    and render(n.args[1]) == "Система":
                got = n.args[2:3]
            elif isinstance(n, ast.Return) and isinstance(n.value, ast.Tuple) and fn.name in ("call_agent", "_call_agent"):
                got = n.value.elts[1:2]
            elif isinstance(n, ast.Return) and n.value is not None and fn.name in ("unavailable", "safe_work_root", "jail_error"):
                got = [n.value]
            out |= {render(x) for x in got}
    for a in json.loads((ROOT / "agents.example.json").read_text(encoding="utf-8")).values():
        if isinstance(a, dict):
            out |= {str(a.get(k) or "") for k in ("name", "isolation", "login_hint", "install_hint")}
            out |= {a[k].replace("{}", "7") for k in ("plan_format", "quota_format") if k in a}
    return out


def page_texts():
    body = UI[UI.index("<body>"):UI.index("<script>")]
    body = re.sub(r"<(\w+)[^>]*\bdata-nt\b[^>]*>.*?</\1>", "", body, flags=re.S)
    return {t.strip() for t in re.split(r"<[^>]*>", body)} | set(re.findall(r'(?:title|placeholder)="([^"]*)"', body))


def script_texts():
    js = UI[UI.index("const TOKEN="):]
    js = "\n".join(x for x in js.splitlines() if not re.search(r"LANG===|const en=|const x?=?en\?|\ben\?|MARK_RE=|^\s*//", x))
    out = set(re.findall(r"(?:textContent|title|label):\s*(?:\w+\([^)]*\)\s*)?'([^'\n]*[а-яА-Я][^'\n]*)'", js))
    out |= {re.sub(r"\$\{[^{}]*\}", "7", x) for x in re.findall(r"textContent[:=]\s*`([^`]*)`", js)}
    out |= set(re.findall(r"[?:]'([^'\n]*[а-яА-Я][^'\n]*)'", js))
    return out


EXTRA = [   # съставни изречения, които програмата сглобява по време на работа
    "Готови 1 от 3 (още 2 предложени). Сега пише Claude (уеб). Въпрос към теб: ok?",
    "Спряно: спряно от собственика. Напиши съобщение и продължават.",
    "Спряно: лимитът от 30 хода за тази сесия е достигнат. Напиши съобщение и продължават.",
    "Готово. Можеш да го провериш; ако искаш промяна, напиши я отдолу.", "Подготвя следващия ход.",
    "Готови 0 от 2. Чака предишната задача да свърши.",
    "ход на Grok (уеб): копирай подканата в уеб чата и постави отговора.",
    "Сега пише Grok. Kiro не даде отчет (таймаут 420s); пропуска този ход. Критериите 1, 2 минават към Claude. "
    "Ще опита пак в следващия рунд. Върна се и даде отчет.",
    "Grok не даде отчет (изчерпа дневния си лимит в Trialog); пропуска този ход. Ще опита пак при следващия дневен "
    "бюджет на Trialog; лимитът при доставчика може още да е изчерпан.",
    "Grok не даде отчет (код 1 (възможно е лимитът на акаунта да е изчерпан): quota); пропуска този ход. Ще опита пак в следващия рунд.",
    "Рунд 2: викани — Claude (реплика на собственика събужда всички); Grok (отговорник на критерий 1). Не са викани: Kiro",
    "Рунд 3: викани — Claude (проверка на ✓ 2 (Grok)); Kiro (извикан от Grok)",
    "Работна папка след хода на Grok: 2 променени/нови файла спрямо последния commit: a.txt",
    "Работна папка след хода на Grok: няма промени спрямо последния commit",
    "Статус: пауза — два кръга без напредък", "Статус: работи", "Статус: чака собственика — Grok: изключен — избери как да продължим",
    "Предложението на Grok НЕ е добавено: над 400 знака (512). Съкрати го: „x…“",
    "Поканих Claude (уеб) (claude-web) на мястото на Grok; вижда целия разговор и участва от следващия ход.",
    "Поканих Kiro (kiro) в задачата; участва от следващия ход.",
    "Продължете без Grok: не гласува в тази задача, докато не го поканя отново.",
    "отговорник: Grok", "работа в /x/workspace", "План: ChatGPT акаунт (планът не се показва) · paid · модел: по подразбиране",
    "Акаунт: остават 80% от седмичния лимит", "Режим „Работа“ е спрян: без заключване в една папка ИИ не може да пише файлове. Заключването работи само на Linux.",
]


class EnglishScreen(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "няма node")
    def test_nothing_visible_stays_in_bulgarian(self):
        texts = sorted(t for t in server_texts() | page_texts() | script_texts() | set(EXTRA) if CY.search(t)
                       and t not in ('Статус: 77', 'отговорник: ', 'работа в '))   # части, слепени с друг текст
        self.assertGreater(len(texts), 200)
        js = UI[UI.index("const I18N="):UI.index("function trNode")]
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "t.js"
            f.write_text("const LANG='en';\n" + js + "\nconst T=" + json.dumps(texts) +
                         ";console.log(JSON.stringify(T.map(t=>[t,tr(t)])))", encoding="utf-8")
            cp = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=60)
        self.assertEqual(cp.returncode, 0, cp.stderr[-500:])
        left = [(a, b) for a, b in json.loads(cp.stdout) if CY.search(b.replace("ПАС", "").replace("РОЛЯ", ""))]
        self.assertEqual(left, [], "\n".join(f"{a} => {b}" for a, b in left))


if __name__ == "__main__":
    sys.exit(unittest.main())
