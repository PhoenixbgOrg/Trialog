# SPDX-License-Identifier: AGPL-3.0-or-later
"""Transport contract only: sanitized uploads are supplied by the caller."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


class ImageDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copyfile(Path(__file__).resolve().parents[1] / 'trialog.py', self.root / 'trialog.py')
        spec = importlib.util.spec_from_file_location('image_trialog', self.root / 'trialog.py')
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m._JAIL['why'] = 'изключено в теста'   # тук се проверява самото пускане; заключването е в test_jail.py
        fake = self.root / 'fake.py'
        fake.write_text('import sys,json\nprint(json.dumps([sys.argv[1:],sys.stdin.read()]))\n')
        self.agent = {'argv': [sys.executable, str(fake)], 'timeout': 3}

    def invoke(self, **kw):
        out, err = self.m.call_agent('fake', self.agent, 'Обсъди', **kw)
        self.assertIsNone(err)
        return json.loads(out)

    def test_multiple_images_are_literal_arguments(self):
        self.agent['image_args'] = ['--image={image_file}']
        paths = [str(self.root / 'a b.png'), str(self.root / '$(touch bad).jpg')]
        argv, prompt = self.invoke(image_paths=paths)
        self.assertEqual(argv, ['--image=' + p for p in paths])
        self.assertEqual(prompt, 'Обсъди')
        self.assertFalse((self.root / 'bad').exists())

    def test_unsupported_cli_gets_basename_and_description_request(self):
        argv, prompt = self.invoke(image_paths=[str(self.root / 'photo.png')])
        self.assertEqual(argv, [])
        self.assertIn('Собственикът прати снимка photo.png', prompt)
        self.assertIn('помоли друг ИИ да я опише', prompt)
        self.assertNotIn(str(self.root), prompt)

    def test_no_images_preserves_text_only_call(self):
        self.assertEqual(self.invoke(), [[], 'Обсъди'])

    def test_image_flags_precede_option_separator_and_argument_prompt(self):
        self.agent.update(prompt='arg', image_args=['--image={image_file}'])
        self.agent['argv'].append('--')
        argv, stdin = self.invoke(image_paths=[str(self.root / 'p.png')])
        self.assertEqual(argv, ['--image=' + str(self.root / 'p.png'), '--', 'Обсъди'])
        self.assertEqual(stdin, '')

    def test_image_filename_is_not_a_prompt_template(self):
        path = str(self.root / '{prompt} photo.png')
        self.agent['image_args'] = ['--image={image_file}']
        for mode in ('arg', 'placeholder'):
            with self.subTest(mode=mode):
                self.agent['prompt'] = mode
                base = self.agent['argv'][:2]
                self.agent['argv'] = base + (['{prompt}'] if mode == 'placeholder' else [])
                argv, stdin = self.invoke(image_paths=[path])
                self.assertEqual(argv, ['--image=' + path, 'Обсъди'])
                self.assertEqual(stdin, '')
