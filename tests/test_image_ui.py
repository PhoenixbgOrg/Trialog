# SPDX-License-Identifier: AGPL-3.0-or-later
"""Интерфейс за снимки: бутон, Ctrl+V, влачене, показване и превод BG/EN."""
import json
from pathlib import Path
import re
import unittest

UI = (Path(__file__).resolve().parents[1] / "ui.html").read_text(encoding="utf-8")


class ImageUiTests(unittest.TestCase):
    def test_three_ways_to_add(self):
        self.assertIn('id="imgbtn"', UI)
        self.assertIn('accept="image/png,image/jpeg,image/webp"', UI)
        self.assertIn("addEventListener('paste'", UI)
        self.assertIn("addEventListener('drop'", UI)

    def test_upload_uses_token_and_say_sends_images(self):
        self.assertRegex(UI, r"fetch\('/api/image\?pid='[^;]*'X-Trialog-Token':TOKEN")
        self.assertIn("post('/api/say',{id:pid,text:t,images:imgs})", UI)

    def test_messages_show_images(self):
        self.assertIn("for(const n of m.images||[])", UI)

    def test_new_texts_have_english(self):
        i18n = json.loads(re.search(r"const I18N=(\{.*?\});", UI, re.S).group(1))
        for bg in ("📎 Снимка", "Махни снимката", "До 8 снимки на реплика.", "Само png, jpg или webp.",
                   "Снимката е над 5 MB.", "Снимката не е приета",
                   "Добави снимка (png, jpg, webp до 5 MB). Може и с Ctrl+V или влачене."):
            self.assertIn(bg, i18n)


if __name__ == "__main__":
    unittest.main()
