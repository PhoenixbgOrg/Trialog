# Security / Сигурност

*Българският текст е по-долу.*

## Reporting a vulnerability

**Do not open a public issue.** Use the **“Report a vulnerability”** button in the repository's **Security** tab on GitHub. The report stays private until it is fixed.

Describe: the version (`VERSION` in `trialog.py`), the OS, the steps to reproduce and what an attacker can achieve. Do not attach tokens, passwords or personal files.

## Security model

- The server listens **only on 127.0.0.1**. It checks Host and Origin, requires a random token for every action and limits the size of requests.
- There is a check for a new version only after “Turn the check on”: at most one GET a day to `api.github.com` for the release of `repo_url`. No token, no redirects and no data from the computer. It is off by default.
- The AIs' answers are **untrusted text**. Trialog does not run them, it only recognises the markers in them.
- CLI programs are started without a shell, and on Linux they are locked with bubblewrap: separate processes and network, with no browsers, screen or other files. Without the lock “Work” mode is off.
- There is no “Full access” level. If an AI leaves the work folder, starts a browser or reaches the screen, that is a vulnerability: please report it. Known limit: the internet is open through port 443.
- Trialog does not see or store the passwords of web chats and AI accounts. You sign in on the provider's website or in its CLI.
- `agents.json`, `settings.json` and `projects/` stay only on the user's computer.

## Out of scope

- Actions of the AI providers themselves and their CLIs.
- Attacks that need an already compromised user account on the same computer.

---

## Български

### Съобщаване за уязвимост

**Не отваряй публичен issue.** Ползвай бутона **„Report a vulnerability“** в раздела **Security** на хранилището в GitHub. Така съобщението остава лично, докато не бъде поправено.

Опиши: версията (`VERSION` в `trialog.py`), ОС, стъпките за повторение и какво може да постигне нападателят. Не прилагай токени, пароли и лични файлове.

### Модел на защита

- Сървърът слуша **само на 127.0.0.1**. Проверява Host и Origin, изисква случаен токен за всяко действие и ограничава размера на заявките.
- Проверка за нова версия има само след „Включи проверката“: най-много един GET на ден към `api.github.com` за изданието на `repo_url`. Без токен, без пренасочване и без данни от компютъра. По подразбиране е изключена.
- Отговорите на ИИ-тата са **недоверен текст**. Trialog не ги изпълнява, само разпознава маркерите в тях.
- CLI програмите се пускат без shell и на Linux са заключени с bubblewrap: отделни процеси и мрежа, без браузъри, екран и други файлове. Без заключване режим „Работа“ е спрян.
- Ниво „Пълен достъп“ няма. Ако ИИ излезе от работната папка, пусне браузър или стигне до екрана, това е уязвимост: съобщи я. Известна граница: интернетът през порт 443 е отворен.
- Trialog не вижда и не пази паролите за уеб чатовете и акаунтите на ИИ. Входът става в сайта или в CLI-то на доставчика.
- `agents.json`, `settings.json` и `projects/` остават само на компютъра на потребителя.

### Извън обхвата

- Действия на самите ИИ доставчици и техните CLI.
- Атаки, които изискват вече компрометиран потребителски акаунт на същия компютър.
