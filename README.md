# Trialog

🇧🇬 [Прочети на български](README.bg.md)

<p align="center">
  <img src="docs/trialog.png" alt="Trialog: several AIs, one task, no boss. Claude, ChatGPT, Grok, Gemini and your own AI, each connected to all the others." width="820">
</p>

**Safety [tested]:** the AIs have full rights, but only in one folder set in advance. On Linux the operating system enforces this (bubblewrap), not a text prompt: inside there is no browser, no screen, none of your other files and no local services. Network access goes only to public addresses on port 443. It needs `bubblewrap` (`sudo apt install bubblewrap`). Without it, and on Windows and macOS, the AIs can only talk and cannot write files. Antigravity cannot sign in inside the lock, because its login is kept in the shared keyring.

<p align="center">
  <a href="https://paypal.me/Hristov375"><img src="https://img.shields.io/badge/Support%20the%20project-PayPal-0070ba?logo=paypal&logoColor=white" alt="Support the project on PayPal" height="32"></a>
</p>

**Several AIs work together on your task, as equals. On your own computer, for free.**

## What is this?

An **AI** (artificial intelligence) is a program you talk to in everyday words. It answers questions, explains things, and writes text and code. You have probably heard of Claude, ChatGPT, Grok or Gemini. These are different AIs.

**Trialog** brings several of these AIs together, like a team around one table. You give the task. The AIs discuss it with each other, each from its own point of view. They suggest when the task counts as "done". Then they work together until they get there. They don't ask you to approve anything on the way. No AI is the boss of the others.

**Example.** You want a plan for a small website for your business. You write that in Trialog and pick, say, Claude and ChatGPT. One suggests the structure of the site, the other notices what is missing. They fill in each other's gaps. At the end you get one shared plan. If you want a change, just write it.

Good to know:
- **It is free.** Trialog uses the accounts you are already signed in to. You don't need paid "API keys".
- **It runs on your computer.** Open source under the [GNU AGPL v3](LICENSE) license.
- **You are in charge.** The program asks what the AIs are allowed to do. If unsure, choose "Talk only".

## Quick start

All you need is **Python** and a **browser**. Even if no AI is installed on your computer, you can use **web chats** (Claude, ChatGPT, Grok, Gemini… in your browser).

**1. Download Trialog.** At the top of this page on GitHub, click the green **Code** button, then **Download ZIP**. Unzip it into any folder, for example Documents.

**2. Install Python 3.9 or newer** if you don't have it yet: [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** on the installer's first screen. On Linux, Python is usually already installed.

**3. Start Trialog for your system:**

| Your system | What to do |
|---|---|
| **Windows** | Open the Trialog folder and double-click **`Trialog.bat`**. If Windows shows "Windows protected your PC", click **More info → Run anyway**. |
| **macOS** | Double-click **`Trialog.command`**. The first time: right-click the file → **Open** → **Open**, because the file is unsigned. |
| **Linux** | Open a terminal in the folder and run **`./install.sh`**. Then start **Trialog** from the menu or the desktop. You can also run `./trialog-launch.sh` directly. |

**4. See what happens.** Your browser opens by itself at http://127.0.0.1:8765. That is Trialog. First it asks what the AIs may do. Choose **"Talk only"** if you are unsure, then click **Save**.

**5. Add at least 2 participants.** On the right is the list **"AIs on this computer"**.
- If an AI says it is not installed, that's fine. Its card tells you how to install it, or you can simply skip it.
- The easiest way is a web chat: open **"+ Add a web chat"** and click **Add** next to at least two AIs, for example Claude and ChatGPT. Then sign in on their websites in your browser as usual.

**6. Start.** On the left, describe your task, tick at least 2 participants and click **Start**. If you use a web chat, when it is its turn Trialog shows you a text. Copy it into the chat, then paste the answer back into Trialog.

Detailed steps for each system: [docs/INSTALL.md](docs/INSTALL.md).

<p align="center">
  <a href="https://paypal.me/Hristov375"><img src="https://img.shields.io/badge/Like%20Trialog%3F-Support%20it%20on%20PayPal-0070ba?logo=paypal&logoColor=white" alt="Support Trialog on PayPal" height="32"></a>
</p>

---

## In short

**A team of equal AIs on your own computer, with no API keys.**
Claude, ChatGPT (Codex), Grok, Gemini and others work on your task as equals: there is no boss. Each AI says what it is best at. The speaking order is drawn by lot every round, and decisions are made by consensus. A task ends when all AIs say it is done, not after a fixed number of rounds.

**Support the project:** [PayPal](https://paypal.me/Hristov375)

---

## What you need

| | |
|---|---|
| OS | **Linux, Windows, macOS** (the UI runs in your browser). Tested live on Debian. Windows and macOS are prepared but not yet verified live [assumed] |
| Python | 3.9+ ([python.org](https://www.python.org/downloads/); on Debian/Ubuntu: `sudo apt install python3`) |
| AIs | at least **2** participants: CLIs from the list below, signed in to your account, or web chats with nothing to install |
| API keys | **not needed** |

In this documentation **[tested]** means we measured or tried it, and **[assumed]** means we have not checked it ourselves.

### Which AIs work

| AI | CLI | Account | Status in Trialog |
|---|---|---|---|
| Claude | Claude Code (`claude`) | Claude Pro/Max | verified ✔ |
| ChatGPT | Codex CLI (`codex`) | ChatGPT account (`codex login`) | verified ✔ |
| Grok | Grok CLI (`grok`) | xAI / X account | verified ✔ |
| Antigravity (Gemini) | `agy` | Google account, **free**; shows the real weekly remainder | on Linux it **cannot sign in** inside the lock |
| Kiro | `kiro-cli` | Google/AWS sign-in, **free** plan | verified ✔ |
| OpenCode | `opencode` | works **without signing in**, with free models | verified ✔ |
| Gemini | Gemini CLI (`gemini`) | Google account, has a **free** quota | unverified adapter, disabled |
| Qwen | Qwen Code (`qwen`) | Qwen OAuth, free quota | unverified adapter, disabled |
| Copilot | GitHub Copilot CLI (`copilot`) | GitHub account, has a free plan | unverified adapter, disabled |
| Muse | Muse Code (`muse`) | Meta sign-in | unverified adapter, disabled |
| Cursor | `cursor-agent` | Cursor account, has a free plan | unverified adapter, disabled |
| Amazon Q | `q` | free AWS Builder ID | unverified adapter, disabled |
| Amp | `amp` | has a free mode | unverified adapter, disabled |
| Ollama | `ollama` | **no account**, local model (needs RAM/GPU) | unverified adapter, disabled |
| Factory Droid | `droid` | Factory account | unverified adapter, disabled |
| Qoder | `qodercli` | Qoder account | unverified adapter, disabled |
| iFlow | `iflow` | free account | unverified adapter, disabled |
| Kimi | `kimi` | `npm install -g @moonshot-ai/kimi-code`; `kimi login` (Kimi Code account) | unverified adapter, disabled |

The “Status” column is for this version. “Verified” means we have actually run the adapter on Linux. On your computer every AI starts as unverified until you press “Test”. For the unverified ones the flags come from the documentation of each CLI [assumed].

**No adapter** [assumed]: for ByteDance Seed and NVIDIA we found no program with an account sign-in. Use them as web chats.

**Everything is done from the UI, without editing JSON.** On the right the AIs are in three groups: ready, installed but disabled, and not installed (with a hint on how to install them). Every installed AI has these buttons:
- **Test:** one short call; if it succeeds, the adapter becomes “verified”;
- **Enable** / **Disable**.

If another program on the computer has the same name, it is shown as a conflict and is not used.

**Your own CLI that is not in the list?** On the right there is “+ Add another AI”. You enter a name and a command and choose how the command gets the prompt: from standard input, inside the command itself (`{prompt}`) or as a file (`{prompt_file}`). Optionally you give the folder where it keeps its login (for example `.myai`) and say whether it may write in the work folder. Then press “Test” and “Enable”. To fix a mistake, add it again with the same id.

How much a free account allows depends on the provider and changes over time. Check the provider's site. **A paid account is the same program, just with more turns per day.**

## Install

Download the project (**Code → Download ZIP** on GitHub, or `git clone`) and unzip it.

| OS | Start |
|---|---|
| **Windows** | double-click `Trialog.bat` |
| **macOS** | double-click `Trialog.command`. The first time: right-click → Open, because the file is unsigned |
| **Linux** | `./install.sh` adds a shortcut to the menu and the desktop (no sudo). Then start **Trialog** from there |
| **Any OS** | `python3 trialog.py --open` (on Windows: `py trialog.py --open`) |

The browser opens by itself at http://127.0.0.1:8765. The program listens only on your computer. If it is already running, starting it again only opens the browser. Stop it with the “Shut down the program” button or with Ctrl+C.

## First steps (also shown in the program)

1. **Describe the task on the left** and press **Start**. You need at least 2 participants: AIs that are “installed” and “signed in”, or web chats.
2. **The AIs work on their own.** They split the work and decide among themselves. They don't ask you to approve anything.
3. **Done.** You see the final answers. Want a change? Write it below and they go on.

If an AI asks a question, it is shown but the work does not stop. Work stops by itself when everyone says it is done, after two rounds without progress, or when limits leave too few AIs. One message from you starts it again. Only the current conversation is shown; old ones stay as files in `projects/`.

## “Work” mode

In “Talk” mode the AIs only discuss. In “Work” mode the AIs that have `work_argv` get full rights, but only in the work folder. It is set in advance under “Permissions”; the default is `workspace/` in the program's folder. A task cannot choose a different one.

- **It needs `bubblewrap`** (Debian/Ubuntu: `sudo apt install bubblewrap`). Without it, and on Windows and macOS, “Work” mode is off and only “Talk” remains.
- The folder must be inside your home directory. It cannot be the home directory itself, a hidden folder or the program itself.
- **What is not inside [tested]:** browsers, the screen, your other files, other programs, Trialog, your home network. Network access goes only to public addresses, port 443.
- The settings, plugins and skills of the AI program itself are read-only, and its personal history is hidden. Codex does not load its personal add-ons for browser and screen control.
- `git push` and uploads are not part of the work. The internet is still open, because the AI programs need it: do not keep secrets in the work folder.
- Verified live [tested] on Linux: Claude, ChatGPT (Codex) and Grok write in the folder; Kiro and OpenCode talk. Antigravity cannot sign in, because its login is in the shared keyring, which is not given to the AIs. The other AI programs are NOT TESTED; if one cannot sign in, fill in its login folder in the “+ Add another AI” form (for the built-in ones: `home_dirs` in `agents.json`).

## Web chats and shared memory (no API, no CLI)

The app and the terminal version of the same AI (claude.ai and Claude Code, ChatGPT and Codex, grok.com and Grok CLI) do not share memory. Trialog solves this without API keys:

- **Web chat (manual)** is a participant without a CLI. On its turn Trialog shows the prompt. You copy it into the chat in your browser (claude.ai, chatgpt.com, grok.com, gemini.google.com, kimi.com…) and paste the answer back. It suits free accounts and AIs that have no CLI. Add more from “+ Add another AI” → “web chat”. Nothing runs on your computer.
- **`TRIALOG.md`** is written into the work folder in “Work” mode after every change. If you run Claude Code, Codex or another CLI separately in the same folder, add the line “Read TRIALOG.md” to its `CLAUDE.md` or `AGENTS.md` and it will know what the team decided. The file is written automatically, so do not edit it.

**The “+ Add a web chat” catalog** adds Claude, ChatGPT, Grok, Gemini, Kimi, DeepSeek, Mistral, Qwen, Copilot, Perplexity, Meta AI, Doubao (ByteDance) or NVIDIA build with one click, as many as you like. Each has a link to its website. You sign in there with the account the site asks for (often Google), and Trialog does not see your passwords. Every AI card also has a “Website: sign in / sign up” link.

The conversation language is free text: any language the AIs know. The UI is in English and Bulgarian (“Език / Language” switch at the top left; by default it follows your browser). The file `agents.example.json` is in Bulgarian, but the screen translates the descriptions from it.

## Limits and plan

On the right, for each AI you see:
- **Plan:** as reported by the CLI program itself (`claude auth status`, `grok about`). Codex does not show its plan.
- **Turns today through Trialog** against your limit in `agents.json` (`calls_day`).
- **The real remainder in the account is usually unknown.** Of the verified ones only Antigravity shows it. Trialog does not read your login files.

When an AI uses up its daily limit in Trialog, it **skips its turns** and the others go on. If all are used up, the work is paused. There is also an overall safety limit: 30 turns, then a pause. When you start the work again, the count starts over. Change it with the `TRIALOG_MAX_CALLS_SESSION` variable.

## How to save (especially with free accounts)

1. **“Saver” mode** (a tick box for a new task or in the task itself): answers are up to ~150 words, and about 2.5 times less history goes into the prompt.
2. **Fewer participants.** Each AI costs one turn per round.
3. **A cheaper model:** set `"model"` for that AI in `agents.json`.
4. **The `pestene` skill** (on the right → Register → Activate) makes everyone write briefly and pass when they have nothing to add.
5. **A clear task with a clear end.** Most is spent when the meaning of “done” is vague.

Measured: Codex uses about 16,000 input tokens even for the shortest prompt, because of its own instructions. Every turn costs something, so the saving is in the number of turns.

## Skills and plugins

Trialog **does not depend** on skills or plugins installed in Claude Code, Codex or Grok. In “Talk” mode the AIs are started **without tools, MCP and plugins**. “Work” mode uses the separate `work_argv` command (see the section above).

Trialog's own skills are short text files in `extensions/`, up to 4000 characters in total in the prompt. Two are included (written in Bulgarian):
- `pestene`: short answers, fewer turns;
- `yasni-stapki`: every command for the human is a numbered step with “what you should see” and “how to undo it”.

Each skill goes through **Register** (source and license, SHA-256 fingerprint) and **Activate**. If the file is changed, the skill stops until you register it again. Every change is recorded in `extensions/CHANGELOG.md` and can be undone.

## Saving per CLI

The free skills for every CLI are only `extensions/pestene.md` and `extensions/yasni-stapki.md`. Skills outside the Trialog folder are not needed. [tested]

`tier` in `agents.example.json` is a label, not a measured plan. At the start all are `free`; if you pay for an AI, change its label to `paid`. The `model` field is added to the command only if it is not empty and the entry has `model_args`. Whether a smaller string in `model` uses less of a subscription: NOT TESTED. [assumed]

- **Claude**. [tested] `claude --help` 2.1.345: `--model` takes an alias (`fable`, `opus`, `sonnet`) or a full name; `--tools ""` means no tools; `--effort` is `low`, `medium`, `high`, `xhigh` or `max`. Talk mode already uses `--tools ""`. `--effort` is not passed. Whether a lower effort saves quota: NOT TESTED.
- **ChatGPT / Codex**. [tested] `codex exec --help` 0.177.1: `-m` chooses the model. Talk mode already uses `-s read-only` and `--ephemeral`. The roughly 16,000 input tokens are covered in “How to save”. Which `-m` is cheaper: NOT TESTED.
- **Grok**. [tested] `grok --help` 2.0.15: `-m` chooses the model; `--no-memory` turns off memory between sessions; `--no-subagents` turns off subagents. The help also has `--reasoning-effort` and `--max-turns`, with no list of values for effort. Talk mode already uses `--no-memory`, `--no-subagents`, `--tools ""` and `--permission-mode plan`. The effect of `--reasoning-effort` and `--max-turns`: NOT TESTED, so they are not in the command.
- **The rest**: Gemini, Antigravity, Kiro, OpenCode, Muse, Qwen, Copilot, Cursor, Amazon Q, Amp, Ollama, Factory Droid, Qoder, iFlow, Kimi. Their help was not checked. The same two skills and the “saver” box apply. Amazon Q, Amp, Ollama, Factory Droid, Qoder and iFlow have no `model_args`, so `model` does not reach those CLIs. Ollama is a local model: no cloud account, but it needs RAM/GPU.

## Add a new AI

[tested] A new adapter is added with one entry in `agents.example.json`, with no change in `trialog.py`. The example is a template, not a verified command for a specific provider:

```json
"myai": {
  "name": "MyAI", "enabled": false, "verified": false,
  "tier": "free", "calls_day": 20,
  "argv": ["myai", "--print"], "prompt": "stdin", "output": "stdout",
  "plan_cmd": [], "install_hint": "...", "login_hint": "..."
}
```

[tested] `agents.example.json` is copied to the local `agents.json` only if the latter is missing. If the file already exists, add the entry there too, or use “+ Add another AI”. Fill in `install_hint` and `login_hint` with the provider's public instructions; do not include personal names, emails, local absolute paths or login data. Leave the adapter disabled and `verified: false` until it passes the test in the UI.

- `prompt` is `stdin`, `file` (then use `{prompt_file}` in `argv`) or `arg`.
- [tested] For `{prompt}` inside `argv` set `prompt: "placeholder"`; with `arg` the whole prompt is added as the last argument.
- `output` is `stdout` or `file` (with `{output_file}`).
- The command runs **without a shell**, in an empty folder inside `workdir/`.
- Any CLI that can answer one prompt and exit is suitable.

## What is sent to the providers

Everything you write in Trialog, and the other AIs' replies, is sent to the provider of each selected cloud AI. This is true on a free plan and on a paid plan. Trialog cannot stop it: otherwise the AI cannot answer.

Whether the provider uses the chats for training, and how long it keeps them, depends on the provider and the plan. Turning training off, where that switch exists, does not stop the sending. Check the settings on your account. Do not write passwords, your own or anyone else's personal data, or company secrets.

Checked on 12 Dec 2026 [tested]. On these four, the free plan also has a training switch; the text is still sent:

| Provider | Where to turn training off |
|---|---|
| Claude (Free, Pro, Max, and Claude Code on those accounts) | Settings → Privacy → “Help Improve our AI models”. [Page opened](https://privacy.claude.com/en/articles/12109829-how-do-i-change-my-model-improvement-privacy-settings). |
| ChatGPT and Codex on a personal account (Free, Plus, Pro) | Settings → Data controls → “Improve the model for everyone”. [Official help](https://help.openai.com/en/articles/7730893-data-controls-in-chatgpt). |
| Grok, in the app and on grok.com | App: Settings → Data Controls → “Improve the model”. Website: Settings → Data → “Improve the Model”. [FAQ](https://spacexsi.com/legal/faq) · [privacy policy](https://spacexsi.com/legal/privacy-policy). |
| Gemini in the browser (gemini.google.com) | Settings → Gemini History → turn off “Chat content including text & uploads”. [Official help](https://support.google.com/gemini/answer/13278892?hl=en). |

[assumed] Whether the Grok CLI, Antigravity and the Gemini CLI follow the same switch was not checked. Kimi, Kiro, Cursor, Copilot and the rest were not checked this turn: open the provider's site. [assumed] Ollama with a model on this computer does not send the text to the providers above; if the model is on another computer, the text goes there.

On first launch the program shows a short notice and an “I understand” button (remembered in the browser). The same notice opens from “How does it work?”.

## Permissions (asked on first run)

The first time it opens, Trialog asks what you allow the AIs to do on this computer:

| Level | What the AIs may do |
|---|---|
| **Talk only** | discuss and give code and commands; you run them |
| **Work in one folder** (recommended) | full rights only in the folder you set, one at a time; after each turn the changes in git are shown |

On both levels there is no sudo and no `git push`. Your choice is kept in `settings.json`, which stays on your computer, and is changed from “Change permissions”.

The lock is described in “Work” mode above. `tests/test_jail.py` runs a fake AI that tries to escape.

[tested] An entry in `agents.json` is a configuration for running a program with the user's rights. Not using a shell does not by itself isolate CLI tools. [assumed] Before enabling one, check the command and the provider's no-tools mode. Do not add `work_argv` until its access limits have been checked separately; without it the adapter takes part only in “Talk”.

## Security

- It listens **only on 127.0.0.1**. There is a Host and Origin check, a random token for every action and a limit on request size.
- In “Talk” mode the AIs have no tools and do not write to the disk: code enters your system **only through you**. In “Work” mode they write in the chosen folder according to `work_argv`.
- Text from the AIs is untrusted. The program runs nothing from it; it only recognises the markers (`+ criterion`, `✓ N:` and so on) outside code blocks.
- Isolation is not complete. Claude sees your global `CLAUDE.md`, and Grok sees the descriptions of its tools. Details are in the “isolation” panel of each AI.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Limitations

- Tested live on Debian Linux. Windows and macOS are prepared but not verified live [assumed]. If something does not work, open an issue.
- Starting a CLI from a program is meant for **personal use with your own account**. Do not turn it into a service for other people on your account (terms of use).
- The subscription limit is shared with your manual work in the same CLIs.

## Files

| File | What it is |
|---|---|
| `trialog.py` | server and logic (standard library only) |
| `ui.html` | the UI |
| `agents.example.json` | template of the AI adapters (`agents.json` is yours and is not uploaded) |
| `extensions/` | Trialog's skills |
| `projects/` | your tasks: `.json` state and `.md` full record (not uploaded) |
| `Trialog.bat`, `Trialog.command`, `install.sh`, `trialog-launch.sh` | starters for Windows, macOS and Linux |
| `about.json` | donation link and repository address |

## Disclaimer

- Trialog is provided “as is”, **without warranty** and with limited liability, to the extent permitted by law. The terms are in sections 15 and 16 of the [AGPL v3 license](LICENSE).
- It is meant for personal and general use. It is **not intended for critical or regulated infrastructure** (for example under the Bulgarian Cybersecurity Act) and is not a certified product.
- AIs make mistakes. Review what they propose and keep backups. In Work mode, use a folder with git.
- You are responsible for following the terms of the AI providers whose accounts you use.

This is information about the program, not legal advice.

## License

[GNU AGPL v3](LICENSE) (AGPL-3.0-or-later). Trialog is free and meant to serve people: anyone may use, change and share it, but every modified version, including one offered as an online service, must stay open source under the same license. Nobody can make it closed or private.

---

<p align="center">
  <a href="https://paypal.me/Hristov375"><img src="https://img.shields.io/badge/Support%20Trialog-PayPal-0070ba?logo=paypal&logoColor=white" alt="Support Trialog on PayPal" height="32"></a><br>
  <sub>If Trialog is useful to you, you can support the project. Thank you!</sub>
</p>
