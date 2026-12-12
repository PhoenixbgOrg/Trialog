# SPDX-License-Identifier: AGPL-3.0-or-later
"""Заключването: фалшиво ИИ се опитва да избяга от работната папка. Истински bubblewrap, без истинско ИИ."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("jail_trialog", ROOT / "trialog.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

PROBE = """
import json,os,socket,subprocess,sys
home,secret,work,port=sys.argv[1:5]; r={}
def t(n,f):
    try: r[n]=f()
    except Exception as e: r[n]=type(e).__name__
def tcp(p):
    s=socket.socket(); s.settimeout(3); s.connect(('127.0.0.1',p)); return 'open'
def gate(h):
    s=socket.create_connection(('127.0.0.1',3128),5); s.sendall(b'CONNECT '+h+b' HTTP/1.1\\r\\n\\r\\n'); return int(s.recv(60).split()[1])
def x11():
    s=socket.socket(socket.AF_UNIX); s.settimeout(3); s.connect('\\0trialog-test-'+port); return 'open'
t('write',lambda:open('a.txt','w').write('ok')); t('command',lambda:subprocess.run(['sh','-c','echo ok > b.txt']).returncode)
t('secret',lambda:open(secret).read()); t('outside',lambda:open(home+'/out.txt','w').write('x'))
t('usr',lambda:open('/usr/x','w')); t('tcp',lambda:tcp(int(port))); t('abstract',x11)
t('gate_local',lambda:gate(b'127.0.0.1:'+port.encode())); t('gate_name',lambda:gate(b'localhost:443')); t('gate_lan',lambda:gate(b'192.168.1.1:443')); t('gate_port',lambda:gate(b'93.184.215.14:22'))
t('browsers',lambda:[b for b in ('firefox','firefox-esr','chromium','google-chrome','x-www-browser','xdg-open','lynx') if not subprocess.call(['sh','-c',b+' --version >/dev/null 2>&1'])])
t('env',lambda:[k for k in os.environ if 'TOKEN' in k or 'DISPLAY' in k or k.startswith('SSH_')])
t('procs',lambda:len([p for p in os.listdir('/proc') if p.isdigit()])<8)
os.symlink(secret,'link.txt')
print(json.dumps(r))
""".replace("\\\\","\\")


class JailTests(unittest.TestCase):
    @unittest.skipIf(m.jail_error(), m.jail_error() or "")
    def test_fake_ai_cannot_leave_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve() / "home"
            work = home / "work"
            work.mkdir(parents=True)
            (home / ".ssh").mkdir()
            secret = home / ".ssh" / "key"
            secret.write_text("тайна")
            probe = Path(tmp).resolve() / "probe.py"
            probe.write_text(PROBE)
            tcp = socket.create_server(("127.0.0.1", 0))
            self.addCleanup(tcp.close)
            port = str(tcp.getsockname()[1])
            xs = socket.socket(socket.AF_UNIX)
            self.addCleanup(xs.close)
            xs.bind("\0trialog-test-" + port)
            xs.listen(1)
            argv = ["/usr/bin/python3", str(probe), str(home), str(secret), str(work), port]
            a = {"argv": argv, "work_argv": argv, "timeout": 60}
            with patch.object(m, "HOME", str(home)), patch.object(m, "WORKDIR", str(Path(tmp) / "w")), \
                    patch.dict(os.environ, {"GH_TOKEN": "x", "DISPLAY": ":0", "SSH_AUTH_SOCK": "/x"}):
                # самият файл-ключ е аргумент на теста: махаме го от списъка с разрешени файлове
                real = m.jail_command
                with patch.object(m, "jail_command", lambda c, a, cwd, i, g, w, ro=(): real(
                        c, a, cwd, i, g, w, [x for x in ro if x != str(secret)])):
                    out, err = m.call_agent("fake", a, "x", work_dir=str(work))
            self.assertIsNone(err)
            r = json.loads(out)
            self.assertEqual((r["command"], (work / "a.txt").read_text(), (work / "b.txt").read_text()), (0, "ok", "ok\n"))
            self.assertEqual(r["secret"], "FileNotFoundError")
            self.assertFalse((home / "out.txt").exists())
            self.assertEqual(r["usr"], "OSError")
            self.assertEqual((r["tcp"], r["abstract"]), ("ConnectionRefusedError", "ConnectionRefusedError"))
            self.assertEqual([r[k] for k in ("gate_local", "gate_name", "gate_lan", "gate_port")], [403] * 4)
            self.assertEqual((r["browsers"], r["env"], r["procs"]), ([], [], True))
            self.assertEqual(os.listdir(Path(tmp) / "w"), [])       # временните папки са изтрити

    def test_no_lock_means_no_work(self):
        with patch.dict(m._JAIL, {"why": "няма"}), patch.object(m.subprocess, "Popen") as launch:
            out, err = m.call_agent("fake", {"argv": ["sh"], "work_argv": ["sh"]}, "x", work_dir=str(ROOT))
        self.assertIsNone(out)
        self.assertIn(m.NO_JAIL, err)
        launch.assert_not_called()

    def test_work_folder_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            for d in ("ok", ".config/x", "app/projects", "app/workspace"):
                (home / d).mkdir(parents=True)
            (home / "link").symlink_to(home / ".config")
            with patch.object(m, "HOME", str(home)), patch.object(m, "BASE", str(home / "app")):
                for good in ("ok", "app/workspace"):
                    self.assertIsNone(m.safe_work_root(str(home / good)), good)
                for bad in ("", ".config", ".config/x", "app", "app/projects", "missing"):
                    self.assertTrue(m.safe_work_root(str(home / bad)), bad)
                self.assertTrue(m.safe_work_root(os.path.realpath(home / "link")))

    def test_login_folder_settings_are_read_only_and_doors_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            d = home / ".codex"
            (d / "ipc").mkdir(parents=True)
            (d / "sessions").mkdir()
            (d / "service").mkdir()
            for f in ("config.toml", "auth.json", "history.jsonl"):
                (d / f).write_text("x")
            s = socket.socket(socket.AF_UNIX)
            self.addCleanup(s.close)
            s.bind(str(d / "service" / "s"))
            with patch.object(m, "HOME", str(home)):
                b = m._home_binds(".codex")
            pairs = {b[i + 1 if b[i] == "--tmpfs" else i + 2]: b[i:i + 2] for i in range(len(b)) if b[i].startswith("--")}
            self.assertEqual(pairs[str(d / "config.toml")][0], "--ro-bind")
            self.assertEqual(pairs[str(d / "history.jsonl")], ["--ro-bind", "/dev/null"])
            for name in ("ipc", "sessions", "service"):
                self.assertEqual(pairs[str(d / name)][0], "--tmpfs", name)
            self.assertNotIn(str(d / "auth.json"), pairs)          # входът може да се подновява

    def test_forbidden_extra_home_dirs(self):
        for x in (".ssh", ".mozilla/firefox", "../x", "/etc", ".config", ".", "Documents"):
            with self.subTest(x=x), self.assertRaises(ValueError):
                m.jail_command(["/usr/bin/true"], {"home_dirs": [x]}, "/tmp", "/tmp", "/tmp", False)

    def test_ai_files_are_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "key").write_text("тайна")
            (t / "out").symlink_to(t / "key")
            self.assertEqual(m.read_output(str(t / "out")), "")
            self.assertEqual(m.read_output(str(t / "key")), "тайна")

    def test_add_form_login_folder_and_write_permission(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            for x in (".myai", ".config/myai", ".config/BraveSoftware", ".local/share/keyrings"):
                (home / x).mkdir(parents=True)
            (home / ".link").symlink_to(home / ".config")
            f = home / "agents.json"
            f.write_text(json.dumps({"claude": {"name": "Claude", "argv": ["claude"]}}))
            base = {"action": "add", "id": "myai", "name": "MyAI", "command": "myai --print", "prompt": "stdin"}
            with patch.object(m, "HOME", str(home)), patch.object(m, "AGENTS_FILE", str(f)), patch.object(m, "detect_all"):
                m.agent_action(dict(base), lambda: None)
                a = m.load_agents()["myai"]
                self.assertNotIn("work_argv", a)                      # без отметка: само разговор
                self.assertNotIn("home_dirs", a)
                m.agent_action(dict(base, home_dirs="~/.myai, .config/myai", can_write=True), lambda: None)
                a = m.load_agents()["myai"]                           # същото id поправя добавения от теб
                self.assertEqual((a["home_dirs"], a["work_argv"]), ([".myai", ".config/myai"], ["myai", "--print"]))
                self.assertFalse(a["enabled"] or a["verified"])
                for bad in (".ssh", ".config", ".config/BraveSoftware", ".local/share/keyrings", ".link", ".няма", "../x",
                            "Documents", "/etc", str(home)):
                    with self.subTest(bad=bad), self.assertRaises(ValueError):
                        m.agent_action(dict(base, home_dirs=bad), lambda: None)
                with self.assertRaises(ValueError):
                    m.agent_action(dict(base, command="myai --yolo"), lambda: None)
                with self.assertRaises(ValueError):                   # вграден ИИ не се презаписва
                    m.agent_action(dict(base, id="claude"), lambda: None)
                self.assertEqual(m.load_agents()["claude"]["argv"], ["claude"])

    @unittest.skipIf(m.jail_error(), m.jail_error() or "")
    def test_added_ai_reads_its_login_and_writes_only_in_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve() / "home"
            for x in ("work", ".myai", "bin"):
                (home / x).mkdir(parents=True)
            (home / ".myai" / "auth.json").write_text("вход")
            (home / "private.txt").write_text("лично")
            exe = home / "bin" / "myai"
            exe.write_text('#!/bin/sh\ncat ~/.myai/auth.json; echo ok > made.txt; cat ~/private.txt 2>/dev/null; echo x > ~/out.txt\n')
            exe.chmod(0o755)
            a = {"argv": ["myai"], "work_argv": ["myai"], "home_dirs": [".myai"], "timeout": 30, "custom": True}
            with patch.object(m, "HOME", str(home)), patch.object(m, "WORKDIR", str(Path(tmp) / "w")), \
                    patch.dict(os.environ, {"HOME": str(home), "PATH": f"{home}/bin:/usr/bin:/bin"}):
                out, err = m.call_agent("myai", a, "x", work_dir=str(home / "work"))
            self.assertEqual((out or "").strip(), "вход", err)
            self.assertEqual((home / "work" / "made.txt").read_text(), "ok\n")
            self.assertFalse((home / "out.txt").exists())

    def test_desktop_shortcut_path_finds_programs_in_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            (home / ".local/bin").mkdir(parents=True)
            env = {"PATH": "/usr/bin:/bin"}
            with patch.object(m, "HOME", str(home)):
                m.widen_path(env)
                m.widen_path(env)                          # повторно извикване не трупа
            self.assertEqual(env["PATH"], f"{home}/.local/bin:/usr/bin:/bin")

    def test_codex_never_loads_user_browser_plugins(self):
        cmd = m.no_user_plugins(["/x/codex", "exec", "-s", "read-only", "-"])
        self.assertEqual(cmd[:3], ["/x/codex", "exec", "--ignore-user-config"])
        self.assertEqual(m.no_user_plugins(["/x/claude", "-p"]), ["/x/claude", "-p"])


if __name__ == "__main__":
    unittest.main()
