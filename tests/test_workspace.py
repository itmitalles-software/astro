# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kitty.layout.splits import Pair

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('astro_title_bar_ws', ROOT / 'config/window_title_bar.py')
assert spec is not None and spec.loader is not None
bar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bar)


class AttentionJumpTests(unittest.TestCase):
    def _window(self, wid, *, attention=False, activity=False, active=False):
        return SimpleNamespace(id=wid, needs_attention=attention,
                               has_activity_since_last_focus=activity, is_active=active)

    def test_prioritizes_attention_over_activity_and_switches_tabs(self):
        w1 = self._window(1, active=True)
        w2 = self._window(2, activity=True)
        w3 = self._window(3, attention=True)
        w4 = self._window(4, attention=True)
        t1 = SimpleNamespace(windows=SimpleNamespace(iter_all_layoutable_groups=lambda: [SimpleNamespace(windows=[w1, w2])]))
        t2 = SimpleNamespace(windows=SimpleNamespace(iter_all_layoutable_groups=lambda: [SimpleNamespace(windows=[w3, w4])]))
        manager = SimpleNamespace(tabs=[t1, t2], active_tab=t1)
        boss = SimpleNamespace(os_window_map={1: manager}, set_active_tab=Mock(), set_active_window=Mock())

        self.assertIs(bar._focus_next_attention(boss, w1), w3)
        boss.set_active_tab.assert_called_once_with(t2)
        boss.set_active_window.assert_called_once_with(w3, switch_os_window_if_needed=True)

        boss.set_active_tab.reset_mock()
        boss.set_active_window.reset_mock()
        manager.active_tab = t2
        self.assertIs(bar._focus_next_attention(boss, w3), w4)
        boss.set_active_tab.assert_not_called()
        boss.set_active_window.assert_called_once_with(w4, switch_os_window_if_needed=True)

    def test_falls_back_to_activity_and_shows_notice_when_none_waiting(self):
        w1 = self._window(1, active=True)
        w2 = self._window(2, activity=True)
        tab = SimpleNamespace(windows=SimpleNamespace(iter_all_layoutable_groups=lambda: [SimpleNamespace(windows=[w1, w2])]))
        manager = SimpleNamespace(tabs=[tab], active_tab=tab)
        boss = SimpleNamespace(os_window_map={1: manager}, set_active_tab=Mock(), set_active_window=Mock())
        self.assertIs(bar._focus_next_attention(boss, w1), w2)

        w2.has_activity_since_last_focus = False
        with patch.object(bar, '_show_notice') as notice:
            self.assertIsNone(bar._focus_next_attention(boss, w1))
        notice.assert_called_once()


class WorkspacePersistenceTests(unittest.TestCase):
    def test_serialized_leaf_ids_validation(self):
        self.assertEqual(bar._serialized_leaf_ids({'one': 5}), [5])
        self.assertEqual(bar._serialized_leaf_ids({'one': {'horizontal': False, 'one': 1, 'two': 2}, 'two': 3}), [1, 2, 3])
        with self.assertRaises(ValueError):
            bar._serialized_leaf_ids({'one': True})
        with self.assertRaises(ValueError):
            bar._serialized_leaf_ids('bad')

    def test_save_and_restore_workspace_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / 'cache'
            cwd_a = Path(folder) / 'proj-a'
            cwd_b = Path(folder) / 'proj-b'
            cwd_a.mkdir()
            cwd_b.mkdir()
            root = Pair(True)
            root.one = 10
            root.two = 20
            root.bias = 0.35
            w1 = SimpleNamespace(id=10, cwd_of_child=str(cwd_a), user_vars={'astro_session': 'sess-a'})
            w2 = SimpleNamespace(id=20, cwd_of_child=str(cwd_b), user_vars={'astro_session': 'bad;name'})
            g1 = SimpleNamespace(id=10, active_window=w1, windows=[w1])
            g2 = SimpleNamespace(id=20, active_window=w2, windows=[w2])
            layout = SimpleNamespace(name='splits', pairs_root=root)
            tab = SimpleNamespace(current_layout=layout, windows=SimpleNamespace(iter_all_layoutable_groups=lambda: [g1, g2]))
            w1.tabref = lambda: tab
            state = {'groups': {10: 2, 20: 4}, 'sessions': {10: 'sess-a'}}
            boss = SimpleNamespace(**{bar._STATE_ATTR: state}, window_id_map={10: w1, 20: w2})

            with patch.dict(os.environ, {'XDG_CACHE_HOME': str(cache)}), patch.object(bar, '_show_notice') as notice:
                bar._save_workspace(boss, w1)
            saved = cache / 'astro' / 'workspace.json'
            self.assertTrue(saved.is_file())
            self.assertEqual(saved.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
            data = json.loads(saved.read_text())
            self.assertEqual(data['version'], 1)
            self.assertEqual(data['panes']['10']['group'], 2)
            notice.assert_called_once()

            launched_specs = []
            restored_layout = SimpleNamespace(name='splits', pairs_root=Pair(True))
            new_groups = {}
            restored_tab = SimpleNamespace(
                current_layout=restored_layout,
                goto_layout=Mock(),
                relayout=Mock(),
                update_window_title_bars=Mock(),
                windows=SimpleNamespace(group_for_window=lambda w: new_groups[w.id]),
            )
            counter = {'n': 100}

            def fake_launch(b, opts, args, target_tab=None):
                counter['n'] += 1
                wid = counter['n']
                launched_specs.append((opts.type, opts.cwd, args))
                nw = SimpleNamespace(id=wid, tabref=lambda: restored_tab)
                new_groups[wid] = SimpleNamespace(id=wid + 1000)
                return nw

            fake_sessions = SimpleNamespace(
                session_host=lambda: None,
                session_command=lambda action, host, directory, name=None: ['astro-session', action, '--dir', directory or '', '--name', name or ''],
            )
            with patch.dict(os.environ, {'XDG_CACHE_HOME': str(cache)}), \
                    patch.object(bar, '_load_sibling', return_value=fake_sessions), \
                    patch('kitty.launch.launch', side_effect=fake_launch), \
                    patch.object(bar, '_show_notice') as notice:
                bar._restore_workspace(boss, w1)

            self.assertEqual(launched_specs[0][0], 'tab')
            self.assertEqual(launched_specs[1][0], 'window')
            self.assertIn('sess-a', launched_specs[0][2])
            self.assertEqual(launched_specs[1][2], [])  # unsafe session name skipped
            self.assertEqual(restored_layout.pairs_root.one, 1101)
            self.assertEqual(restored_layout.pairs_root.two, 1102)
            self.assertAlmostEqual(restored_layout.pairs_root.bias, 0.35)
            self.assertEqual(state['groups'][101], 2)
            self.assertEqual(state['groups'][102], 4)
            restored_tab.relayout.assert_called_once()
            restored_tab.update_window_title_bars.assert_called_once()
            notice.assert_called_once()

    def test_save_non_splits_and_restore_invalid_files(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            tab = SimpleNamespace(current_layout=SimpleNamespace(name='grid'))
            w = SimpleNamespace(id=1, tabref=lambda: tab)
            boss = SimpleNamespace(**{bar._STATE_ATTR: {'groups': {}}}, window_id_map={1: w})
            with patch.dict(os.environ, {'XDG_CACHE_HOME': str(cache)}), patch.object(bar, '_show_notice') as notice:
                bar._save_workspace(boss, w)
                self.assertIn('splits', notice.call_args.args[2].lower())
                notice.reset_mock()
                bar._restore_workspace(boss, w)
                self.assertTrue(notice.called)
                ws = cache / 'astro' / 'workspace.json'
                ws.parent.mkdir(parents=True, exist_ok=True)
                for bad in (
                    '{bad',
                    json.dumps({'version': 2, 'tree': {'one': 1}, 'panes': {}}),
                    json.dumps({'version': 1, 'tree': {'one': 1, 'two': 1}, 'panes': {}}),
                ):
                    ws.write_text(bad)
                    notice.reset_mock()
                    self.assertIsNone(bar._restore_workspace(boss, w))
                    notice.assert_called_once()

    def test_named_multitab_workspace_and_kitty_session_export(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            cwd_a = Path(folder) / 'proj one'
            cwd_b = Path(folder) / 'proj-b'
            cwd_a.mkdir()
            cwd_b.mkdir()
            r1 = Pair(True); r1.one = 1; r1.two = 2; r1.bias = 0.85
            r2 = Pair(False); r2.one = 3; r2.two = 4; r2.bias = 0.5
            w1 = SimpleNamespace(id=1, cwd_of_child=str(cwd_a), user_vars={'astro_session': 'alpha'})
            w2 = SimpleNamespace(id=2, cwd_of_child=str(cwd_b), user_vars={})
            w3 = SimpleNamespace(id=3, cwd_of_child=str(cwd_b), user_vars={})
            w4 = SimpleNamespace(id=4, cwd_of_child=str(cwd_a), user_vars={})
            g1, g2 = SimpleNamespace(id=1, active_window=w1, windows=[w1]), SimpleNamespace(id=2, active_window=w2, windows=[w2])
            g3, g4 = SimpleNamespace(id=3, active_window=w3, windows=[w3]), SimpleNamespace(id=4, active_window=w4, windows=[w4])
            t1 = SimpleNamespace(current_layout=SimpleNamespace(name='splits', pairs_root=r1), windows=SimpleNamespace(iter_all_layoutable_groups=lambda: [g1, g2]))
            t2 = SimpleNamespace(current_layout=SimpleNamespace(name='splits', pairs_root=r2), windows=SimpleNamespace(iter_all_layoutable_groups=lambda: [g3, g4]))
            w1.tabref = lambda: t1
            manager = SimpleNamespace(tabs=[t1, t2])
            boss = SimpleNamespace(**{bar._STATE_ATTR: {'groups': {1: 1}, 'sessions': {1: 'alpha'}}}, os_window_map={1: manager}, window_id_map={1: w1})

            with patch.dict(os.environ, {'XDG_CACHE_HOME': str(cache)}), patch.object(bar, '_show_notice'):
                saved_path = bar._save_workspace(boss, w1, name='ops', all_tabs=True)
                self.assertIsNotNone(saved_path)
                self.assertEqual(bar._LAYOUT.list_workspaces(), ['ops'])
                data = json.loads(saved_path.read_text())
                self.assertEqual(data['version'], 2)
                self.assertEqual(len(data['tabs']), 2)
                exported = bar._LAYOUT.export_kitty_session(data)
                self.assertIn('new_tab', exported)
                self.assertIn('# session: alpha', exported)
                self.assertIn("--bias=15", exported)
                self.assertIn("--location=hsplit --bias=50", exported)
                self.assertIn(f"--cwd='{cwd_a}'", exported)
                out_file = bar._export_workspace(boss, w1, name='ops')
                self.assertIsNotNone(out_file)
                self.assertEqual(out_file.read_text(), exported)


if __name__ == '__main__':
    unittest.main()
