# SPDX-License-Identifier: AGPL-3.0-or-later
"""Линковете за поверителност се четат в двете теми и са еднакви навсякъде. Без мрежа."""
import re
from pathlib import Path
import unittest

BASE = Path(__file__).resolve().parent.parent
DOCS = ("README.md", "README.bg.md", "docs/INSTALL.md", "docs/INSTALL.bg.md")


def luminance(color):
    if len(color) == 4:
        color = "#" + "".join(c * 2 for c in color[1:])
    rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class PrivacyLinksTests(unittest.TestCase):
    def setUp(self):
        self.ui = (BASE / "ui.html").read_text(encoding="utf-8")
        self.window = self.ui.split('<div id="privacy"', 1)[1].split('id="privok"', 1)[0]

    def test_links_readable_in_light_and_dark(self):
        self.assertRegex(self.ui, r"a,a:visited\{color:var\(--link\)\}")
        themes = [dict(re.findall(r"--(\w+):(#[0-9a-f]{3,6})", t)) for t in re.findall(r":root\{([^}]*)\}", self.ui)]
        self.assertEqual(len(themes), 2)
        for theme in themes:
            for background in ("panel", "bg"):
                self.assertGreaterEqual(contrast(theme["link"], theme[background]), 4.5)

    def test_same_links_in_window_and_docs(self):
        links = set(re.findall(r'href="(https://[^"]+)"', self.window))
        self.assertGreaterEqual(len(links), 5)
        for name in DOCS:
            text = (BASE / name).read_text(encoding="utf-8")
            for link in links:
                self.assertIn(link, text, name)

    def test_window_says_text_is_sent_on_every_plan(self):
        self.assertIn("Важи и за безплатен, и за платен план", self.window)
        self.assertIn("няма проверка тук", self.window)


if __name__ == "__main__":
    unittest.main()
