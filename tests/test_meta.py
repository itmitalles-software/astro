# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('astro_meta', ROOT / 'config/astro_meta.py')
assert spec is not None and spec.loader is not None
meta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(meta)


class MetaTests(unittest.TestCase):
    def test_language_override_and_locale_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = Path(folder)
            with patch.dict(os.environ, {'LC_ALL': 'de_DE.UTF-8', 'LANG': 'en_US.UTF-8'}, clear=False):
                self.assertEqual(meta.language(cfg), 'de')
                (cfg / 'pane_controls_lang').write_text('en\n')
                self.assertEqual(meta.language(cfg), 'en')
                (cfg / 'pane_controls_lang').write_text('fr\n')
                self.assertEqual(meta.language(cfg), 'de')
                (cfg / 'pane_controls_lang').write_text('de\n')
            with patch.dict(os.environ, {'LC_ALL': 'en_US.UTF-8'}, clear=False):
                self.assertEqual(meta.language(cfg), 'de')
            (cfg / 'pane_controls_lang').unlink()
            env = {k: v for k, v in os.environ.items() if k not in ('LC_ALL', 'LC_MESSAGES', 'LANG')}
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(meta.language(cfg), 'en')

    def test_clean_title_and_generated_session_detection(self):
        self.assertEqual(meta.clean_title('  hi\x1b\x07there  '), 'hithere')
        self.assertIsNone(meta.clean_title('\x00\x1f'))
        self.assertIsNone(meta.clean_title(42))
        self.assertTrue(meta.is_generated_session('home-0bd9'))
        self.assertTrue(meta.is_generated_session('astro-1', '~/github/astro'))
        self.assertFalse(meta.is_generated_session('vm-140', '~'))
        self.assertFalse(meta.is_generated_session(''))

    def test_read_regular_file_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            real = root / 'real.txt'
            real.write_text('hello')
            link = root / 'link.txt'
            link.symlink_to(real)
            fifo = root / 'pipe'
            os.mkfifo(fifo)
            loaded = meta.read_regular_file(real, 100)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded[1], 'hello')
            self.assertIsNone(meta.read_regular_file(link, 100))
            self.assertIsNone(meta.read_regular_file(fifo, 100))
            self.assertIsNone(meta.read_regular_file(root / 'missing', 100))

    def test_claude_and_agy_readers_handle_bad_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sdir = root / '.claude' / 'sessions'
            sdir.mkdir(parents=True)
            (sdir / '1.json').write_text(json.dumps({'name': 'Main\x1b', 'nameSource': 'user'}))
            (sdir / '2.json').write_text('not-json')
            (sdir / '3.json').write_text('[1,2]')
            self.assertEqual(meta.claude_session_title(1, home=root), ('Main', 'user'))
            self.assertEqual(meta.claude_session_title(2, home=root), (None, None))
            self.assertEqual(meta.claude_session_title(3, home=root), (None, None))

            ann = root / 'a.pbtxt'
            ann.write_text('title: "Größe"\n')
            parsed = meta.read_agy_annotation(ann)
            self.assertIsNotNone(parsed)
            assert parsed is not None
            self.assertEqual(parsed[1], 'Größe')
            ann.write_text('title: "broken')
            parsed_broken = meta.read_agy_annotation(ann)
            self.assertIsNotNone(parsed_broken)
            assert parsed_broken is not None
            self.assertIsNone(parsed_broken[1])
            ann.write_text('title: "\\x"\n')
            self.assertIsNone(meta.read_agy_annotation(ann))
            ann.write_text('other: "x"\n')
            parsed_empty = meta.read_agy_annotation(ann)
            self.assertIsNotNone(parsed_empty)
            assert parsed_empty is not None
            self.assertIsNone(parsed_empty[1])

    def test_display_width_and_truncate_display(self):
        self.assertEqual(meta.display_width('abc'), 3)
        self.assertEqual(meta.display_width('ÄÖÜ'), 3)
        self.assertEqual(meta.display_width('日本語'), 6)
        self.assertEqual(meta.display_width('e\u0301'), 1)
        self.assertEqual(meta.truncate_display('hello', 5), 'hello')
        self.assertEqual(meta.truncate_display('hello world', 6), 'hello…')
        self.assertEqual(meta.truncate_display('日本語abc', 5), '日本…')
        self.assertEqual(meta.truncate_display('日本語abc', 4), '日…')
        self.assertEqual(meta.truncate_display('hello', 1), '…')
        self.assertEqual(meta.truncate_display('hello', 0), '')


if __name__ == '__main__':
    unittest.main()
