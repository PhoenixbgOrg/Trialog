# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fail closed before CLI startup; no providers, desktop or personal files."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('security_trialog', ROOT / 'trialog.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m._JAIL['why'] = 'изключено в теста'   # тук се проверява самото пускане; заключването е в test_jail.py


class FullAccessSecurityTests(unittest.TestCase):
    def test_full_level_cannot_be_chosen(self):
        with patch.object(m, 'atomic_write') as write:
            with self.assertRaises(ValueError):
                m.save_settings({'level': 'full'})
            write.assert_not_called()

    def test_saved_full_level_becomes_work_folder_only(self):
        with patch.object(m, 'read_json', return_value={'level': 'full', 'work_root': None}):
            s = m.settings()
        self.assertEqual((s['level'], s['work_root']), ('folder', m.DEFAULT_ROOT))

    def test_full_argv_is_never_used(self):
        self.assertNotIn('full_argv', (ROOT / 'trialog.py').read_text(encoding='utf-8'))

    def test_example_has_no_full_access_commands(self):
        examples = json.loads((ROOT / 'agents.example.json').read_text())
        for adapter in examples.values():
            if isinstance(adapter, dict):
                self.assertNotIn('full_argv', adapter)

    def test_cli_receives_sanitized_environment_on_both_launch_paths(self):
        desktop = {key: 'must-not-inherit' for key in (
            'DISPLAY', 'WAYLAND_DISPLAY', 'MIR_SOCKET', 'XAUTHORITY',
            'DBUS_SESSION_BUS_ADDRESS', 'DBUS_STARTER_ADDRESS',
            'DBUS_STARTER_BUS_TYPE', 'XDG_RUNTIME_DIR', 'SESSION_MANAGER')}
        # A mocked CLI permits checking Windows launch arguments on Linux.
        with tempfile.TemporaryDirectory(prefix='trialog-security-', dir='/tmp') as tmp:
            for platform in ('linux', 'win32', 'darwin'):
                proc = Mock(returncode=0)
                proc.communicate.return_value = ('ok', '')
                with self.subTest(platform=platform), \
                        patch.dict(os.environ, {**desktop, 'BROWSER': 'firefox'}), \
                        patch.object(m.sys, 'platform', platform), \
                        patch.object(m, 'WORKDIR', tmp), \
                        patch.object(m.shutil, 'which', return_value=sys.executable), \
                        patch.object(m, 'kill_proc'), \
                        patch.object(m.subprocess, 'CREATE_NEW_PROCESS_GROUP', 512, create=True), \
                        patch.object(m.subprocess, 'Popen', return_value=proc) as launch:
                    self.assertEqual(m.call_agent('fake', {'argv': [sys.executable]}, 'hello'), ('ok', None))
                    env = launch.call_args.kwargs['env']
                    self.assertTrue(set(desktop).isdisjoint(env))
                    self.assertEqual(env['BROWSER'], 'false')
                    self.assertEqual(os.environ['DISPLAY'], 'must-not-inherit')
                    self.assertEqual(os.environ['BROWSER'], 'firefox')


if __name__ == '__main__':
    unittest.main()
