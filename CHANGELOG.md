# CHANGELOG

## 2.2

### English

**What changed**
- Per-task turn budget: stored in the task (TRIALOG_TASK_BUDGET, default 30), checked before every turn. It is separate from the per-session MAX_SESSION counter and is not reset by pause, an owner message, a restart or a hand-off to a manual participant. Failed attempts count. Manual turns are counted separately and only once. Extra turns only by an explicit owner action. [tested with fake agents]
- Executor check before "Work" mode: at least one executor must be available now (installed, enabled, with work_argv, not out of quota, not set aside or blocked). A paid-plan label or an old successful login test is not enough. [tested with fake agents]
- Failure handling: missing login, denied permission and wrong mode are not retried automatically; the agent is set aside for that task. A temporary technical failure gets at most one retry. If no capable executor is left, the task stops with one clear reason, and the rest of the team is not called to discuss the blocker. [tested with fake agents]
- Delivered vs verified: for file tasks, "DONE" and checkmarks are not evidence. Declared files must exist and be readable. "Verified" is set only after a review by an AI other than the author on the same file version (content hash). A changed file loses its review and only that file is reviewed again. A task without an independent review is never closed as done; a task closes after verification without a final vote round. Discussion tasks need no files. Checklist edits and new opinions are not progress on a file task. [tested with fake agents]
- Path confinement: file references must be inside the work folder. Absolute paths, "..", "~", symlinks (including through a linked folder), empty files and TRIALOG.md are refused. Nothing from an agent reply is executed. [tested with fake agents]
- Status for the person: short status with turns used (manual turns separately), the stop reason and each delivered file. "Created", "started" and "tried from the user's perspective" are kept apart; started and tried are agent reports and default to "not verified". The shared instructions ask for an entry file and short usage for the target system (Windows .exe, macOS .app, Linux package, web, CLI or document); HTML and packages for every OS are not required. [tested with fake agents; UI not checked in a browser]
- No new dependencies; isolation and sandboxing are unchanged.

**How to use**
- Budget per task: set the environment variable TRIALOG_TASK_BUDGET (default 30) before starting Trialog.
- Extra budget: the owner presses "Add 10 turns" when the budget is used up, or calls POST /api/budget with {"id": <task id>, "add": <1-200>}. An ordinary message does not add turns.
- Expected files: POST /api/new accepts "deliverables": ["path/one", "path/two"] (relative paths, up to 20). If not given, the first "ФАЙЛ:" line fixes the expected result.
- Declaring a file: an agent writes ФАЙЛ: <relative path> | <short usage on the target system>
- Independent review: another agent writes ПРЕГЛЕД: <path> ОК <note> or ПРЕГЛЕД: <path> ПРОБЛЕМ <reason>. Optional: ИЗПРОБВАНО: <path> СТАРТИРАНО <how> or ИЗПРОБВАНО: <path> ПОТРЕБИТЕЛ <how>.
- Discussion-only task in "Work" mode: POST /api/new with "kind": "discussion" (talk mode is always discussion).

**Known limits**
- Tested only with fake local agents and automated tests. No live run with real AIs or people.
- The UI additions (summary lines, "Add 10 turns" button) were not checked in a browser.
- Expected files (deliverables) can be set at the start only through the API; the new-task form has no field for them.
- Paths with spaces are not supported in "ПРЕГЛЕД:" and "ИЗПРОБВАНО:" lines.
- Failure types are recognised from the error text (for example "not logged in", "permission denied").
- Old saved tasks without a budget start with their earlier AI replies counted as used turns.

**Changed existing tests**
- tests/test_ready_vote.py, test_single_cli_error_skips_turn: a timeout that keeps repeating now ends after one retry with a clear reason for the owner instead of retrying; the test now checks that.
- tests/test_finish_gate.py, test_default_work_folder_is_created: the fake CLI "unused" is treated as installed, because the new check requires an installed executor.
- New: tests/test_budget_review.py (12 tests) and repro/fake_agents_repro.py.

### Български

**Какво се промени**
- Бюджет на задачата: пази се в задачата (TRIALOG_TASK_BUDGET, по подразбиране 30) и се проверява преди всеки ход. Отделен е от брояча на сесията MAX_SESSION и не се нулира при пауза, съобщение на собственика, рестарт или предаване към ръчен участник. Неуспешните опити се броят. Ръчните ходове се броят отделно и само веднъж. Още ходове само с изрично действие на собственика. [проверено с фалшиви агенти]
- Проверка за изпълнител преди режим „Работа“: поне един изпълнител трябва да е наличен сега (инсталиран, включен, с work_argv, без изчерпан лимит, не оставен настрана или спрян). Етикет за платен план или стар успешен тест за вход не е достатъчен. [проверено с фалшиви агенти]
- Откази: липса на вход, отказано разрешение и неподходящ режим не се повтарят автоматично; ИИ е оставен настрана за тази задача. Временен технически отказ получава най-много един повторен опит. Ако не остане способен изпълнител, задачата спира с една ясна причина, а останалият екип не се вика да обсъжда блокера. [проверено с фалшиви агенти]
- Предадено и проверено: при задача с файлове „ГОТОВО“ и отметките не са доказателство. Обявените файлове трябва да съществуват и да се четат. „Проверено“ се поставя само след преглед от друг ИИ, различен от автора, върху същата версия на файла (хеш на съдържанието). Променен файл губи прегледа си и се преглежда само той. Без независим преглед задачата не се затваря като готова; затваря се след проверката, без финален кръг от гласове. Задачите за обсъждане не изискват файлове. Промяна на чеклист или ново мнение не е напредък по задача с файлове. [проверено с фалшиви агенти]
- Ограничение до папката: препратките към файлове трябва да са в работната папка. Абсолютни пътища, „..“, „~“, symlink (включително през свързана папка), празни файлове и TRIALOG.md се отказват. Нищо от отговора на агент не се изпълнява. [проверено с фалшиви агенти]
- Статус за човека: кратък статус с изразходвани ходове (ръчните отделно), причина за спиране и всеки предаден файл. „Създадено“, „стартирано“ и „изпробвано от гледната точка на потребителя“ са отделени; стартирано и изпробвано са по думите на агентите и по подразбиране са „не е проверено“. Общите инструкции искат начален файл и кратко как се ползва на целевата система (Windows .exe, macOS .app, Linux пакет, уеб, CLI или документ); HTML и пакет за всяка ОС не са задължителни. [проверено с фалшиви агенти; интерфейсът не е проверен в браузър]
- Без нови зависимости; изолацията и заключването не са променени.

**Как се ползва**
- Бюджет на задача: задай променливата на средата TRIALOG_TASK_BUDGET (по подразбиране 30) преди пускане на Trialog.
- Допълнителен бюджет: собственикът натиска „Добави 10 хода“, когато бюджетът е изчерпан, или праща POST /api/budget с {"id": <id на задачата>, "add": <1-200>}. Обикновено съобщение не добавя ходове.
- Очаквани файлове: POST /api/new приема "deliverables": ["път/едно", "път/две"] (относителни пътища, до 20). Ако не е дадено, първият ред „ФАЙЛ:“ фиксира очаквания резултат.
- Обявяване на файл: агентът пише ФАЙЛ: <относителен път> | <кратко как се ползва на целевата система>
- Независим преглед: друг агент пише ПРЕГЛЕД: <път> ОК <бележка> или ПРЕГЛЕД: <път> ПРОБЛЕМ <причина>. По желание: ИЗПРОБВАНО: <път> СТАРТИРАНО <как> или ИЗПРОБВАНО: <път> ПОТРЕБИТЕЛ <как>.
- Задача само за обсъждане в режим „Работа“: POST /api/new с "kind": "discussion" (режим разговор винаги е обсъждане).

**Известни ограничения**
- Проверено само с фалшиви локални агенти и автоматични тестове. Няма жив тест с истински ИИ или хора.
- Добавките в интерфейса (редовете с обобщение, бутонът „Добави 10 хода“) не са проверени в браузър.
- Очакваните файлове (deliverables) се задават в началото само през API; формата за нова задача няма поле за тях.
- Пътища с интервали не се поддържат в редовете „ПРЕГЛЕД:“ и „ИЗПРОБВАНО:“.
- Видът на отказа се разпознава по текста на грешката (например „not logged in“, „permission denied“).
- Стари запазени задачи без бюджет започват с предишните реплики на ИИ, броени като изразходвани ходове.

**Променени съществуващи тестове**
- tests/test_ready_vote.py, test_single_cli_error_skips_turn: таймаут, който се повтаря, сега спира след един повторен опит с ясна причина за собственика, вместо да се повтаря; тестът вече проверява това.
- tests/test_finish_gate.py, test_default_work_folder_is_created: фалшивата команда „unused“ се приема за инсталирана, защото новата проверка изисква инсталиран изпълнител.
- Нови: tests/test_budget_review.py (12 теста) и repro/fake_agents_repro.py.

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
