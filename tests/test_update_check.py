# SPDX-License-Identifier: AGPL-3.0-or-later
"""Проверка за нова версия само със съгласие, един GET на ден. Фалшив отговор, без мрежа."""
import io
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from tests import test_queue_stop as fixture

API = "https://api.github.com/repos/team/trialog/releases/latest"
DAY, NEXT = "2026-12-12", "2026-12-13"


class UpdateCheckTests(unittest.TestCase):
    route = fixture.QueueTests.route

    def setUp(self):
        fixture.QueueTests.setUp(self)
        self.calls, self.answer = [], {"tag_name": "v9.0", "html_url": "https://evil.example/x"}
        self.m.VERSION = "2.1"
        self.repo("https://github.com/team/trialog")
        # Никой тест не стига до истинската мрежа.
        net = patch("socket.create_connection", side_effect=AssertionError("мрежа в тест"))
        net.start()
        self.addCleanup(net.stop)

    def repo(self, url):
        Path(self.m.BASE, "about.json").write_text(json.dumps({"repo_url": url}), encoding="utf-8")

    def fetch(self, url):
        self.calls.append(url)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def check(self, day=DAY):
        return self.m.consider_update(day, self.fetch)

    def enable(self, on=True):
        self.route("/api/update-check", enabled=on)

    def test_no_request_without_explicit_consent(self):
        self.assertFalse(self.check()["enabled"])
        for bad in ("true", 1, None):
            with self.assertRaises(ValueError):
                self.route("/api/update-check", enabled=bad)
            Path(self.m.SETTINGS_FILE).write_text(json.dumps({"update_check": bad}), encoding="utf-8")
            self.assertFalse(self.check()["enabled"])
        self.assertEqual(self.calls, [])

    def test_one_request_per_day_and_off_switch(self):
        self.enable()
        first = self.check()
        self.assertEqual(first, {"enabled": True, "line": "Има по-нова версия v9.0.",
                                 "url": "https://github.com/team/trialog/releases/tag/v9.0"})
        self.assertEqual(self.check(), first)
        self.assertEqual(self.calls, [API])
        self.enable(False)
        self.assertEqual(self.check(NEXT), {"enabled": False, "line": "", "url": ""})
        self.enable()
        self.check()                                   # включване в същия ден не прави втора заявка
        self.assertEqual(self.calls, [API])
        self.check(NEXT)
        self.assertEqual(self.calls, [API, API])

    def test_failed_request_is_not_repeated_same_day(self):
        self.enable()
        self.answer = OSError("няма мрежа")
        self.assertIn("не получи разбираем отговор", self.check()["line"])
        self.check()
        self.assertEqual(len(self.calls), 1)

    def test_unwritable_state_means_no_request(self):
        self.enable()
        with patch.object(self.m, "atomic_write", side_effect=OSError("само за четене")):
            for _ in range(3):
                self.assertIn("не може да се запише", self.check()["line"])
        self.assertEqual(self.calls, [])

    def test_updating_trialog_clears_the_line_without_request(self):
        self.enable()
        self.check()
        self.m.VERSION = "9.0"
        self.assertEqual(self.check(), {"enabled": True, "line": "Няма по-нова версия.", "url": ""})
        self.assertEqual(len(self.calls), 1)

    def test_unparsable_local_version_does_not_break_the_screen(self):
        self.enable()
        self.m.VERSION = "2.2-beta"
        self.assertEqual(self.check(), {"enabled": True, "line": "Номерът на тази версия не може да се сравни.",
                                        "url": ""})

    def test_version_comparison_and_untrusted_tags(self):
        self.enable()
        cases = {"2.1": "Няма", "v2.1.0": "Няма", "2.0.9": "Няма", "2.10": "Има", "v2.1.1": "Има",
                 "nightly": "разбираем", "9" * 5000: "разбираем", "9.0\n": "разбираем",
                 "v9<script>": "разбираем", None: "разбираем", 9: "разбираем"}
        for i, (tag, want) in enumerate(cases.items()):
            with self.subTest(tag=str(tag)[:20]):
                self.answer = {"tag_name": tag}
                self.assertIn(want, self.check(f"ден {i}")["line"])

    def test_only_plain_github_repo_address(self):
        self.enable()
        for url in ("", "http://github.com/a/b", "https://github.com.evil.example/a/b", "https://u@github.com/a/b",
                    "https://github.com/a/b?x=1", "https://github.com/../b", None):
            with self.subTest(url=url):
                self.repo(url)
                self.assertIn("чака адрес", self.check()["line"])
        self.assertEqual(self.calls, [])

    def test_request_carries_no_personal_data_and_refuses_redirect(self):
        seen = []

        class Opener:
            def open(_, req, timeout):
                seen.append((req, timeout))
                return io.BytesIO(b'{"tag_name": "v9.0"}')
        with patch.object(self.m.urllib.request, "build_opener", lambda h: seen.append(h) or Opener()):
            self.assertEqual(self.m.fetch_github_release(API), {"tag_name": "v9.0"})
            self.assertIsNone(self.m.fetch_github_release("https://evil.example/repos/a/b/releases/latest"))
        handler, (req, timeout) = seen                  # точно една заявка
        self.assertEqual((req.get_method(), req.full_url, req.data, timeout), ("GET", API, None, 3))
        self.assertEqual(dict(req.header_items()),
                         {"Accept": "application/vnd.github+json", "User-agent": "Trialog"})
        self.assertIsNone(handler().redirect_request(req, None, 302, "", {}, "https://evil.example/"))

    def test_interface_has_switch_and_translations(self):
        ui = (fixture.ROOT / "ui.html").read_text(encoding="utf-8")
        for label in ("Включи проверката", "Изключи проверката", "Няма по-нова версия.",
                      "Проверката за версия не получи разбираем отговор.",
                      "Номерът на тази версия не може да се сравни.",
                      "Проверката за версия не тръгна: папката state/ не може да се запише."):
            self.assertRegex(ui, '"' + re.escape(label) + r'"\s*:\s*"[A-Z]')
        self.assertIn('id="upd"', ui)


if __name__ == "__main__":
    unittest.main()
