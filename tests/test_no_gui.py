# SPDX-License-Identifier: AGPL-3.0-or-later
"""ИИ-тата не получават достъп до графичния екран (без DISPLAY/WAYLAND/DBUS; BROWSER=false)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import trialog  # noqa: E402


class NoGuiEnv(unittest.TestCase):
    def test_gui_vars_removed(self):
        old = dict(os.environ)
        try:
            os.environ.update(DISPLAY=":0", WAYLAND_DISPLAY="wayland-0", DBUS_SESSION_BUS_ADDRESS="unix:path=/x",
                              XAUTHORITY="/x", HOME=old.get("HOME", "/tmp"))
            env = trialog.agent_env()
            for k in trialog.GUI_ENV:
                self.assertNotIn(k, env)
            self.assertEqual(env["BROWSER"], "false")
            self.assertEqual(env["HOME"], os.environ["HOME"])   # останалото се пази
        finally:
            os.environ.clear(); os.environ.update(old)


if __name__ == "__main__":
    unittest.main()
