# Step-by-step install

*[Български](INSTALL.bg.md)*

Trialog is a single Python program with a web UI. It runs only on your computer at http://127.0.0.1:8765. No API keys: it uses AIs you are already signed in to, either terminal programs (CLIs) or web chats in your browser.

> **Shortest path:** all you need is **Python** and a **browser**. Add participants as **web chats** (Claude, ChatGPT, Grok, Gemini, Kimi…) and install nothing else. CLIs are optional: with them the AIs answer by themselves, without copy and paste.

Only Debian Linux was tested live [tested]. The Windows and macOS steps follow the official instructions but were not run live [assumed]. If something fails, please open an issue.

## 1. Download Trialog

On GitHub press **Code → Download ZIP** and unzip it into any folder, for example `Documents/Trialog`. If you use git:

```bash
git clone https://github.com/PhoenixbgOrg/Trialog.git
```

## 2. Python and starting

### Windows 10/11

1. Install Python 3.9+ from https://www.python.org/downloads/. On the installer's first screen **tick “Add python.exe to PATH”**.
2. Double-click **`Trialog.bat`**. The browser opens by itself.
3. If you see “Windows protected your PC”: **More info → Run anyway**. The file is plain text; open it in Notepad to see what it does.
4. **Desktop shortcut:** right-click `Trialog.bat` → **Send to → Desktop (create shortcut)**.

### macOS

1. Python 3 from https://www.python.org/downloads/ or `brew install python`.
2. Double-click **`Trialog.command`**. The first time macOS may refuse because the file is unsigned: **right-click → Open → Open**, or **System Settings → Privacy & Security → Open Anyway**.
3. If it says it is not executable: open Terminal in the folder and run `chmod +x Trialog.command`.
4. **Shortcut:** drag `Trialog.command` to the Dock or make an alias (right-click → Make Alias).

### Linux (Debian, Ubuntu, Mint, Fedora…)

1. Python 3 and curl are usually there; otherwise `sudo apt install python3 curl` or `sudo dnf install python3 curl`. For “Work” mode also install `bubblewrap` (`sudo apt install bubblewrap`); without it the AIs can only talk.
2. In the Trialog folder run:

   ```bash
   ./install.sh
   ```

   It adds a **Trialog** shortcut to the menu and the desktop for your user only, without sudo.
3. Start **Trialog** from the menu or the desktop.

### Any OS, from a terminal

```bash
python3 trialog.py --open
```

On Windows: `py trialog.py --open`. If the program is already running, starting it again only opens the browser. Another port: the `TRIALOG_PORT` variable, for example `TRIALOG_PORT=8800`.

## 3. First run: permissions

Trialog asks what the AIs may do: **talk only** or **work in one folder**. Files are written only in the work folder, and only on Linux with `bubblewrap`; on Windows and macOS the AIs can only talk. If unsure, choose “Talk only”; you can change it at any time.

Before that, it says what is sent. Everything you write, and the other AIs' replies, goes to the provider of each selected cloud AI, on a free plan and on a paid plan. Trialog cannot stop it. The button is **“I understand”**. Do not write passwords, personal data or company secrets.

Whether chats are used for training is up to the provider. Checked on 12 Dec 2026 [tested]: the free plan of Claude, ChatGPT, Grok and browser Gemini also has a switch, but the text is still sent.

- Claude: [Settings → Privacy](https://privacy.claude.com/en/articles/12109829-how-do-i-change-my-model-improvement-privacy-settings)
- ChatGPT and Codex: [Settings → Data controls](https://help.openai.com/en/articles/7730893-data-controls-in-chatgpt)
- Grok (app and grok.com): [FAQ](https://spacexsi.com/legal/faq) · [privacy policy](https://spacexsi.com/legal/privacy-policy)
- Gemini in the browser: [official help](https://support.google.com/gemini/answer/13278892?hl=en)

[assumed] The Grok, Antigravity and Gemini CLIs, and the other providers, were not checked. Ollama with a model on this computer does not send the text to those providers.

## 4. Add AIs

The right panel, **“AIs on this computer”**, shows for each AI whether it is installed and signed in, and what to do if not.

### Option A: web chat, nothing to install

Open **“+ Add a web chat”**, press **Add** next to the AIs you want, and sign in on their websites with the account they ask for (often Google). On its turn Trialog gives you a prompt to copy; you paste it into the chat and bring back the answer. Trialog never sees your passwords.

### Option B: CLI programs, the AIs talk by themselves

Most CLIs install with **Node.js**. Get the LTS version from https://nodejs.org (Windows and macOS) or from your distribution's packages (Linux). Then, in a terminal:

| AI | Install | Sign in |
|---|---|---|
| Claude (Pro/Max) | `npm install -g @anthropic-ai/claude-code` | run `claude` and sign in |
| ChatGPT (Codex) | `npm install -g @openai/codex` | `codex login` → Sign in with ChatGPT |
| Gemini (free quota) | `npm install -g @google/gemini-cli` | run `gemini` → Google sign-in |
| Qwen (free quota) | `npm install -g @qwen-code/qwen-code` | run `qwen` → Qwen OAuth |
| GitHub Copilot | `npm install -g @github/copilot` | run `copilot` → GitHub sign-in |
| Grok, Kimi, Kiro, … | see the hint under its name in Trialog | |

Then press **“Check again”**, **Test** and **Enable**. Commands change over time; each AI card links to the official site (**“Website: sign in / sign up ↗”**). On Windows some CLIs work better under WSL [assumed]; if a CLI will not start, use that AI's web chat instead.

## 5. First task

1. On the left, describe the task, pick at least 2 participants and press **Start**. With free accounts turn on **“saver”**.
2. The AIs work on their own and don't ask you to approve anything.
3. When it says “Done”, check the result. If you want a change, write it below.

## Update

Download the new ZIP and unzip it over the old folder, or run `git pull`. Your `agents.json`, `settings.json` and `projects/` are not overwritten.

Optional, under the version on the left: **Turn the check on**. Trialog then asks only GitHub (`api.github.com`), once a day, for a new release of the address in `about.json` → `repo_url`. Without consent there is no request. The request has no token and no data from the computer. **Turn the check off** stops it.

## Uninstall

Delete the Trialog folder. On Linux also remove the shortcuts: `~/.local/share/applications/trialog.desktop` and `Trialog.desktop` on the desktop. Remove CLI programs with `npm uninstall -g <name>`.

## Problems

| What you see | What to do |
|---|---|
| “Python 3 is required” | install Python (step 2). On Windows tick “Add to PATH” |
| The page does not open | open http://127.0.0.1:8765 manually |
| “The program is not responding” | start it again from the shortcut. The page reconnects by itself |
| An AI is “not signed in” | run the sign-in command from the table or from its card |
| The port is in use | another port: `TRIALOG_PORT=8800 python3 trialog.py --open` (Windows: `set TRIALOG_PORT=8800`, then `py trialog.py --open`) |
| Quota used up | Trialog skips that AI. If all are used up, it stops. Add another AI (for example a web chat) or wait until tomorrow |
