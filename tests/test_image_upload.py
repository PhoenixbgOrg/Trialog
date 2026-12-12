# SPDX-License-Identifier: AGPL-3.0-or-later
"""Слой за качване на снимки: тип по съдържание, без метаданни, доставка към ИИ."""
import importlib.util
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
import zlib

PID = "20261212-120000-abcd"


def png_chunk(typ, data):
    return struct.pack(">I", len(data)) + typ + data + struct.pack(">I", zlib.crc32(typ + data))


def make_png(with_meta=True):
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    body = png_chunk(b"IHDR", ihdr)
    if with_meta:
        body += png_chunk(b"eXIf", b"MM\x00*GPSLatitude=12.34") + png_chunk(b"tEXt", b"Author\x00Somebody")
    body += png_chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + png_chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


def make_jpg():
    seg = lambda mk, data: b"\xff" + bytes([mk]) + struct.pack(">H", len(data) + 2) + data
    return (b"\xff\xd8" + seg(0xE0, b"JFIF\x00\x01\x01") + seg(0xE1, b"Exif\x00\x00GPS 12.34N")
            + seg(0xFE, b"comment secret") + seg(0xDB, b"\x00" * 65) + b"\xff\xda\x00\x02DATA\xff\xd9")


def make_webp():
    def ch(typ, data):
        return typ + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) & 1 else b"")
    vp8x = bytes([0x0C | 0x10, 0, 0, 0]) + b"\x00" * 6          # флагове EXIF+XMP+alpha
    body = ch(b"VP8X", vp8x) + ch(b"VP8L", b"\x2f\x00\x00\x00\x00") + ch(b"EXIF", b"GPS 12.34") + ch(b"XMP ", b"<x/>")
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body


class ImageUploadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / "trialog.py", self.root / "trialog.py")
        spec = importlib.util.spec_from_file_location("upload_trialog", self.root / "trialog.py")
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m._JAIL['why'] = 'изключено в теста'   # тук се проверява самото пускане; заключването е в test_jail.py
        self.m.PROJECTS = str(self.root / "projects")
        (self.root / "projects").mkdir(exist_ok=True)

    def test_svg_html_and_fake_extension_are_rejected(self):
        for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"<!doctype html><script>x</script>",
                    b"GIF89a....", b""):
            with self.assertRaises(ValueError):
                self.m.save_image(PID, bad)
        self.assertFalse((self.root / "projects" / f"{PID}.img").exists())

    def test_size_limit(self):
        self.m.IMG_MAX = 100
        with self.assertRaises(ValueError):
            self.m.save_image(PID, make_png() + b"\x00" * 200)

    def test_png_metadata_removed(self):
        name = self.m.save_image(PID, make_png())
        self.assertRegex(name, r"^[0-9a-f]{16}\.png$")
        b = Path(self.m.image_path(PID, name)).read_bytes()
        self.assertNotIn(b"GPS", b)
        self.assertNotIn(b"Somebody", b)
        self.assertTrue(b.endswith(png_chunk(b"IEND", b"")))
        self.assertEqual(self.m.sniff_image(b), "png")

    def test_jpeg_exif_and_comment_removed(self):
        b = Path(self.m.image_path(PID, self.m.save_image(PID, make_jpg()))).read_bytes()
        self.assertNotIn(b"GPS", b)
        self.assertNotIn(b"secret", b)
        self.assertIn(b"JFIF", b)
        self.assertTrue(b.endswith(b"DATA\xff\xd9"))

    def test_webp_exif_xmp_removed_and_header_fixed(self):
        b = Path(self.m.image_path(PID, self.m.save_image(PID, make_webp()))).read_bytes()
        self.assertNotIn(b"GPS", b)
        self.assertNotIn(b"XMP ", b)
        self.assertEqual(struct.unpack("<I", b[4:8])[0], len(b) - 8)
        self.assertEqual(b[20] & 0x0C, 0)                       # флаговете EXIF/XMP са свалени
        self.assertEqual(b[20] & 0x10, 0x10)                    # alpha остава

    def test_truncated_file_rejected(self):
        with self.assertRaises(ValueError):
            self.m.save_image(PID, make_png()[:30])

    def test_image_path_rejects_traversal(self):
        for bad in ("../x.png", "a.svg", "0123456789abcdef.png/../../x", ""):
            with self.assertRaises(ValueError):
                self.m.image_path(PID, bad)

    def test_fresh_images_go_to_each_agent_once(self):
        name = self.m.save_image(PID, make_png())
        p = {"id": PID, "messages": [
            {"who": "Claude", "text": "стар ход"},
            {"who": "Собственик", "text": "виж", "images": [name]},
            {"who": "Grok", "text": "видях"}]}
        self.assertEqual([Path(x).name for x in self.m.fresh_images(p, "Claude")], [name])
        self.assertEqual(self.m.fresh_images(p, "Grok"), [])

    def test_fake_agent_receives_uploaded_file(self):
        name = self.m.save_image(PID, make_png())
        fake = self.root / "fake.py"
        fake.write_text("import sys,json\nprint(json.dumps(sys.argv[1:]))\n")
        agent = {"argv": [sys.executable, str(fake)], "timeout": 3, "image_args": ["--image={image_file}"]}
        p = {"id": PID, "messages": [{"who": "Собственик", "text": "", "images": [name]}]}
        out, err = self.m.call_agent("fake", agent, "Обсъди", image_paths=self.m.fresh_images(p, "Fake"))
        self.assertIsNone(err)
        self.assertEqual(json.loads(out), ["--image=" + self.m.image_path(PID, name)])


if __name__ == "__main__":
    unittest.main()
