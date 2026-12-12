# CHANGELOG

## Unreleased (local repair, not published)

- Per-task turn budget (TRIALOG_TASK_BUDGET, default 30) stored in the task, checked before every turn, not reset by pause, owner message, restart or manual hand-off; failed attempts count; manual turns counted separately and once; extra turns only via the explicit "Add 10 turns" owner action (/api/budget). [tested with fake agents]
- "Work" mode needs an executor available now (installed, enabled, work_argv, not exhausted); a plan label or old test is not enough. Missing login, denied permission and wrong mode are not retried; a temporary failure gets at most one retry; with no capable substitute the task stops with one reason. [tested with fake agents]
- File tasks: DONE and checkmarks are not evidence. Declared files (ФАЙЛ:) must exist, be readable and stay inside the work folder; "verified" only after ПРЕГЛЕД: by another AI on the same content hash; a changed file is re-reviewed alone; the task closes after verification without a final vote round. Discussion tasks need no files. [tested with fake agents]
- Short status: turns used, stop reason, delivered files with created / started / tried-as-user kept apart ("not verified" by default). [tested with fake agents; UI not checked in a browser]

## 2.1

- Several AIs work together as equals on one task. No API keys: everyone uses their own accounts.
- Simple chat: you describe the task, the AIs agree among themselves and give the result. They don't ask for approval.
- “Work” mode (Linux): full rights only in one folder set in advance, locked by the system with `bubblewrap`. No browser, screen, other files or local services. Without the lock the AIs only talk.
- If an AI uses up its limit or does not answer, the others go on, and it catches up when it returns.
- Web chats as participants, with nothing to install.
- Add another AI from the screen: command, login folder and permission to write in the work folder.
- Images in the conversation, skills, “saver” mode, a check for a new version only with consent.
- The UI is in Bulgarian and English.
- License: GNU AGPL v3 or later.

### Български

- Няколко ИИ работят заедно като равни по една задача. Без API ключове: всеки ползва собствените си акаунти.
- Прост чат: описваш задачата, ИИ-тата се разбират помежду си и дават резултата. Не питат за одобрение.
- Режим „Работа“ (Linux): пълни права само в една предварително зададена папка, заключена от системата с `bubblewrap`. Без браузър, екран, други файлове и локални услуги. Без заключване ИИ-тата само разговарят.
- Ако ИИ изчерпа лимита си или не отговори, останалите продължават, а той наваксва, когато се върне.
- Уеб чатове като участници, без инсталиране.
- Добавяне на друг ИИ от екрана: команда, папка с входа и право за писане в работната папка.
- Снимки в разговора, скилове, режим „пестене“, проверка за нова версия само със съгласие.
- Екран на български и английски.
- Лиценз: GNU AGPL v3 или по-нова версия.
