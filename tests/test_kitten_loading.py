# SPDX-License-Identifier: GPL-3.0-or-later
"""Load every bound kitten the way kitty does.

kitty exec()s custom kittens without defining __file__, unlike the import
machinery the other tests use, so module level code has to cope with that.
"""
from pathlib import Path
import re
import unittest

from kittens.runner import import_kitten_main_module

CONFIG = Path(__file__).resolve().parents[1] / 'config'


def bound_kittens() -> set[str]:
    binding = re.compile(r'^\s*(?:mouse_)?map\s.*?\bkitten\s+(\S+\.py)\b', re.M)
    return {name for conf in CONFIG.glob('*.conf') for name in binding.findall(conf.read_text())}


class KittenLoadingTests(unittest.TestCase):
    def test_bindings_are_found(self):
        self.assertLessEqual({'astro_clipboard.py', 'astro_remote.py', 'window_title_bar.py'}, bound_kittens())

    def test_every_bound_kitten_loads_in_kitty(self):
        for name in sorted(bound_kittens()):
            with self.subTest(kitten=name):
                loaded = import_kitten_main_module(str(CONFIG), name)
                self.assertTrue(callable(loaded['start']))
                self.assertTrue(callable(loaded['end']))


if __name__ == '__main__':
    unittest.main()
