# Contributing / Как да помогнеш

*Българският текст е по-долу.*

Trialog is a free project: a team of equal AIs (Claude, ChatGPT/Codex, Grok, Gemini, Kimi, web chats…) that work together on the owner's task. Help is welcome, from a new AI adapter to a translation or a bug fix.

## Rules

1. **No API keys.** Trialog uses only the CLIs and web chats the user is already signed in to, paid or free. Do not add code that needs a paid API key.
2. **Python standard library only.** `trialog.py` has no dependencies and must stay that way. `ui.html` is one file, without external scripts or CDNs.
3. **No personal data.** Do not put names, emails, absolute paths (`/home/...`, `C:\Users\...`), tokens or screenshots with accounts in commits. `agents.json`, `settings.json` and `projects/` are never uploaded.
4. **Every OS.** Changes must work on Linux, macOS and Windows. If you did not check one of them, say so in the PR.
5. **Secure by default.** The server listens only on 127.0.0.1. Text from an AI is untrusted and is not executed. New actions go through the token and the Origin check.
6. **License.** The project is under [GNU AGPL v3](LICENSE). By sending a change you agree that it is under the same license.

## A new AI

The easiest contribution is a new entry in `agents.example.json`. The fields are described in [README.md](README.md#add-a-new-ai). The entry stays disabled (`enabled: false`, `verified: false`) until it passes “Test” in the UI. Add `work_argv` only if you checked that the CLI cannot write outside the work folder, and describe in the PR how you checked it.

For AIs without a CLI there are web chats (the `WEBCHATS` catalog in `trialog.py`). Only the official `https://` address of the chat goes there.

## Before a PR

```bash
python3 -m py_compile trialog.py
```

Start the program, run a short task with at least 2 AIs and describe in the PR what you checked: [tested] or [assumed]. Add a line to `CHANGELOG.md`.

---

## Български

Trialog е свободен проект: равноправен екип от ИИ (Claude, ChatGPT/Codex, Grok, Gemini, Kimi, уеб чатове…), които работят заедно по задачата на собственика. Помощта е добре дошла: от нов адаптер за ИИ до превод или поправка на грешка.

### Правила

1. **Без API ключове.** Trialog ползва само CLI програмите и уеб чатовете, в които потребителят вече е влязъл, платени или безплатни. Не добавяй код, който изисква платен API ключ.
2. **Само стандартната библиотека на Python.** `trialog.py` няма зависимости и така трябва да остане. `ui.html` е един файл, без външни скриптове и CDN.
3. **Без лични данни.** В commit-ите не слагай имена, имейли, абсолютни пътища (`/home/...`, `C:\Users\...`), токени и снимки на екрана с акаунти. `agents.json`, `settings.json` и `projects/` никога не се качват.
4. **Всяка ОС.** Промените трябва да работят на Linux, macOS и Windows. Ако не си проверил някоя от тях, напиши го в PR.
5. **Сигурност по подразбиране.** Сървърът слуша само на 127.0.0.1. Текстът от ИИ е недоверен и не се изпълнява. Новите действия минават през токена и проверката на Origin.
6. **Лиценз.** Проектът е под [GNU AGPL v3](LICENSE). С изпращането на промяна се съгласяваш тя да бъде под същия лиценз.

### Нов ИИ

Най-лесният принос е нов запис в `agents.example.json`. Описание на полетата има в [README.bg.md](README.bg.md#добави-нов-ии). Записът е изключен (`enabled: false`, `verified: false`), докато не мине „Тествай“ в интерфейса. Добавяй `work_argv` само ако си проверил, че CLI-то не може да пише извън работната папка. Опиши в PR как си го проверил.

За ИИ без CLI има уеб чатове (каталогът `WEBCHATS` в `trialog.py`). Там се слага само официалният `https://` адрес на чата.

### Преди PR

```bash
python3 -m py_compile trialog.py
```

Пусни програмата, направи кратък проект с поне 2 ИИ и опиши в PR какво си проверил: [И] за изпробвано, [О] за предположение. Добави ред в `CHANGELOG.md`.
