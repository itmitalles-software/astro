# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


meta = _load('astro_meta_proc_test', 'config/astro_meta.py')
proc = _load('astro_proc_test', 'config/astro_proc.py')


class ProcTests(unittest.TestCase):
    def test_codex_title_resolves_from_uuid_and_remote_user_var_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            codex_dir = home / '.codex'
            codex_dir.mkdir()
            sid = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
            (codex_dir / 'session_index.jsonl').write_text(
                json.dumps({'id': sid, 'thread_name': 'Refactor Split Layout'}) + '\n'
            )
            window = SimpleNamespace(id=7, cwd_of_child=str(home / 'repo'), user_vars={})
            state = {}
            with patch('os.path.expanduser', return_value=str(home)):
                agent, shown = proc.agent_title(
                    window,
                    f'⠋ {sid}',
                    state,
                    meta=meta,
                    detect=lambda w, s: 'codex',
                    fg_pid_fn=lambda w, s: 1234,
                    agy_title_fn=lambda *a, **k: None,
                    claude_title_fn=lambda *a, **k: (None, None),
                    session_name=lambda w: '',
                )
            self.assertEqual((agent, shown), ('codex', 'Refactor Split Layout'))

            remote_win = SimpleNamespace(
                id=8, cwd_of_child='/home/u',
                user_vars={'astro_session': 'home-0bd9', 'astro_title': 'Remote\x1b Title'},
            )
            agent_r, shown_r = proc.agent_title(
                remote_win,
                'Claude Code',
                {},
                meta=meta,
                detect=lambda w, s: 'claude',
                fg_pid_fn=lambda w, s: None,
                agy_title_fn=lambda *a, **k: None,
                claude_title_fn=lambda *a, **k: (None, None),
                session_name=lambda w: 'home-0bd9',
            )
            self.assertEqual((agent_r, shown_r), ('claude', 'Remote Title'))


if __name__ == '__main__':
    unittest.main()
