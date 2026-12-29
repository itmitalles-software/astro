# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('astro_title_bar', Path(__file__).resolve().parents[1] / 'config/window_title_bar.py')
assert spec is not None and spec.loader is not None
bar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bar)


class StickyControlsTests(unittest.TestCase):
    def test_pointer_leaving_or_entering_other_pane_keeps_controls_expanded(self):
        for old, target in [((1, 'copy'), None), ((1, 'copy'), (2, 'close')), (None, None)]:
            with self.subTest(old=old, target=target):
                state = {'expanded': {1}, 'hover': old, 'agent_scan': float('inf')}
                boss = SimpleNamespace(**{bar._STATE_ATTR: state})
                with patch.object(bar.fdt, 'get_boss', return_value=boss), patch.object(bar, '_pointer_target', return_value=target), patch.object(bar, '_refresh_title_bars'):
                    bar._poll_hover()
                self.assertEqual(state['expanded'], {1})
                self.assertEqual(state['hover'], target)

    def test_explicit_toggle_still_closes_and_opens_controls(self):
        state = {'expanded': {1}}
        boss = SimpleNamespace(**{bar._STATE_ATTR: state}, set_active_window=lambda *a, **k: None)
        window = SimpleNamespace(id=1)
        with patch.object(bar, '_refresh_title_bars'):
            bar._activate(boss, window, 'collapse')
            self.assertEqual(state['expanded'], set())
            bar._activate(boss, window, 'expand')
            self.assertEqual(state['expanded'], {1})


class SplitControlsTests(unittest.TestCase):
    def test_codex_launcher_is_not_a_title_bar_control(self):
        title_bar=SimpleNamespace(screen=SimpleNamespace(columns=200),
                                  geometry=SimpleNamespace(left=0,right=1600),cell_width=8)
        actions=[item[0] for item in bar._button_cells(title_bar,expanded=True)]
        self.assertEqual(actions[:2],['add_right','add_below'])
        self.assertNotIn('codex_below',actions)
        self.assertNotIn('codex_below',bar._TOOLTIPS)

    def test_shift_is_captured_on_mouse_press(self):
        from unittest.mock import Mock
        state={'original':Mock(),'pressed':{}}
        window=SimpleNamespace(id=2)
        boss=SimpleNamespace(**{bar._STATE_ATTR:state},window_id_map={2:window},
                             set_active_window=Mock(),os_window_map={7:SimpleNamespace(recent_title_bar_mouse_events=[])})
        with patch.object(bar,'_hit_test',return_value='add_right'), patch.object(bar,'_activate') as activate:
            bar._handle_title_bar_mouse(boss,7,2,1,1,bar.fdt.GLFW_MOUSE_BUTTON_LEFT,
                                        bar.fdt.GLFW_MOD_SHIFT,bar.fdt.GLFW_PRESS)
            bar._handle_title_bar_mouse(boss,7,2,1,1,bar.fdt.GLFW_MOUSE_BUTTON_LEFT,
                                        0,bar.fdt.GLFW_RELEASE)
        activate.assert_called_once_with(boss,window,'add_right',bar.fdt.GLFW_MOD_SHIFT)

    def test_full_span_split_preserves_existing_tree_and_sizes(self):
        from unittest.mock import Mock
        from kitty.layout.splits import Pair
        self.assertTrue(hasattr(bar,'_launch_full_span'),'whole-row/column launcher is missing')
        for horizontal in (True,False):
            for single in (False,True):
                with self.subTest(horizontal=horizontal,single=single):
                    root=Pair(True)
                    if single:
                        root.one=2
                        fraction=1.0
                    else:
                        left=Pair(False); left.one=1; left.two=2; left.bias=.4
                        right=Pair(False); right.one=3; right.two=4; right.bias=.6
                        root.one=left; root.two=right; root.bias=.35
                        fraction=.35 if horizontal else .6
                    before=root.serialize()
                    layout=SimpleNamespace(name='splits',pairs_root=root)
                    tab=SimpleNamespace(current_layout=layout,relayout=Mock())
                    tab.windows=SimpleNamespace(group_for_window=lambda window:SimpleNamespace(id=window.id))
                    source=SimpleNamespace(id=2,tabref=lambda:tab)
                    added=SimpleNamespace(id=5)
                    def launch(*args,**kwargs):
                        pair=layout.pairs_root.pair_for_window(2)
                        pair.split_and_add(2,5,horizontal,True)
                        return added
                    with patch('kitty.launch.launch',side_effect=launch):
                        bar._launch_full_span(SimpleNamespace(),source,horizontal)
                    result=layout.pairs_root
                    self.assertEqual(result.horizontal,horizontal)
                    self.assertEqual(result.one.serialize(),before)
                    self.assertEqual(result.two,5)
                    self.assertAlmostEqual(result.bias,1/(1+fraction))
                    self.assertEqual(set(result.all_window_ids()),{2,5} if single else {1,2,3,4,5})
                    tab.relayout.assert_called_once()

    def test_regular_and_control_clicks_keep_the_local_split(self):
        import inspect
        from unittest.mock import Mock
        self.assertIn('modifiers',inspect.signature(bar._activate).parameters)
        for action,location in [('add_right','vsplit'),('add_below','hsplit')]:
            for modifiers in (0,bar.fdt.GLFW_MOD_CONTROL):
                boss=SimpleNamespace(set_active_window=Mock(),combine=Mock())
                tab=SimpleNamespace(current_layout=SimpleNamespace(name='splits'))
                window=SimpleNamespace(id=2,tabref=lambda:tab)
                bar._activate(boss,window,action,modifiers)
                boss.combine.assert_called_once_with(
                    f'launch --cwd=current --location={location} --next-to=id:2 --source-window=id:2',
                    window_for_dispatch=window,dispatch_type='MouseEvent',raise_error=True)

    def test_keyboard_kitten_entrypoint_dispatches_pane_actions_and_reports_errors(self):
        from unittest.mock import Mock
        window=SimpleNamespace(id=2)
        boss=SimpleNamespace(**{bar._STATE_ATTR:{'groups':{}}},window_id_map={2:window},show_error=Mock())
        self.assertTrue(getattr(bar.handle_result,'no_ui',False))
        with patch.object(bar,'_activate') as activate:
            bar.handle_result(['window_title_bar.py','full_right'],None,2,boss)
            bar.handle_result(['window_title_bar.py','full_below'],None,2,boss)
            bar.handle_result(['window_title_bar.py','group'],None,2,boss)
            bar.handle_result(['window_title_bar.py','equal_width'],None,2,boss)
            bar.handle_result(['window_title_bar.py','equal_height'],None,2,boss)
            bar.handle_result(['window_title_bar.py','copy_command'],None,2,boss)
            bar.handle_result(['window_title_bar.py','shortcuts'],None,2,boss)
            bar.handle_result(['window_title_bar.py','next_attention'],None,2,boss)
            bar.handle_result(['window_title_bar.py','save_workspace'],None,2,boss)
            bar.handle_result(['window_title_bar.py','restore_workspace'],None,2,boss)
        self.assertEqual(activate.call_args_list,[
            unittest.mock.call(boss,window,'add_right',bar.fdt.GLFW_MOD_SHIFT),
            unittest.mock.call(boss,window,'add_below',bar.fdt.GLFW_MOD_SHIFT),
            unittest.mock.call(boss,window,'group'),
            unittest.mock.call(boss,window,'equal_width'),
            unittest.mock.call(boss,window,'equal_height'),
            unittest.mock.call(boss,window,'copy_command'),
            unittest.mock.call(boss,window,'shortcuts'),
            unittest.mock.call(boss,window,'next_attention'),
            unittest.mock.call(boss,window,'save_workspace'),
            unittest.mock.call(boss,window,'restore_workspace'),
        ])
        with patch.object(bar,'_activate',side_effect=RuntimeError('equalize failed')),patch.object(bar,'_report_failure') as report:
            bar.handle_result(['window_title_bar.py','equal_width'],None,2,boss)
        report.assert_called_once()
        boss.show_error.assert_called_once_with('Astro pane controls','equalize failed')

    def test_markers_are_counted_before_folding_buttons(self):
        tab = SimpleNamespace(current_layout=SimpleNamespace(name='splits'))
        title_bar = SimpleNamespace(screen=SimpleNamespace(columns=40),
                                    geometry=SimpleNamespace(left=0, right=320), cell_width=8)
        window = SimpleNamespace(id=1, tabref=lambda: tab, _title_bar_screen=title_bar, user_vars={})
        state = {'groups': {}, 'expanded': set(), 'cells': {}, 'hover': None}
        boss = SimpleNamespace(**{bar._STATE_ATTR: state}, window_id_map={1: window})
        data = SimpleNamespace(window_id=1, title='x', needs_attention=True,
                               has_activity_since_last_focus=False, is_active=True)
        seen = []

        def spy_cells(b, zoomed, title_width, expanded):
            seen.append(title_width)
            return [('close', 38, 40, '\ue904 ')]

        with patch.object(bar.fdt, 'get_boss', return_value=boss), \
                patch.object(bar, '_ensure_installed', return_value=state), \
                patch.object(bar, '_agent_title', return_value=(None, 'abc')), \
                patch.object(bar, '_pane_host', return_value='nuc'), \
                patch.object(bar, '_button_cells', side_effect=spy_cells):
            bar.draw_window_title(data)
        self.assertEqual(seen, [11])  # '● ' (2) + 'nuc · ' (6) + 'abc' (3)

    def test_foreground_pid_returns_none_on_shpool_miss_and_misses_are_per_session(self):
        window = SimpleNamespace(id=1, child=SimpleNamespace(child_fd=5),
                                 user_vars={'astro_session': 'home-0bd9'})
        with patch('os.tcgetpgrp', return_value=99), \
                patch.object(bar, '_read_proc_bytes', return_value=b'shpool\n'), \
                patch.object(bar, '_session_foreground_pid', return_value=None):
            self.assertIsNone(bar._foreground_pid(window, {}))

        state = {}
        call_count = {'n': 0}

        def fake_scandir(path):
            from contextlib import nullcontext
            if path.endswith('/task'):
                return nullcontext([SimpleNamespace(path='/proc/100/task/100')])
            return nullcontext([])

        def fake_read(path, limit=65536):
            if path.endswith('/children'):
                return b'202\n' if call_count['n'] >= 1 else b''
            if path.endswith('/environ'):
                return b'SHPOOL_SESSION_NAME=sibling-1\0'
            if path.endswith('/stat'):
                return b'202 (bash) S ' + b'0 ' * 19 + b'999'
            return None

        with patch.object(bar, '_find_shpool_daemon_pids', return_value=[100]), \
                patch('os.scandir', side_effect=fake_scandir), \
                patch.object(bar, '_read_proc_bytes', side_effect=fake_read):
            self.assertIsNone(bar._local_shpool_shell_pid('missing-1', state))
            call_count['n'] = 1
            self.assertEqual(bar._local_shpool_shell_pid('sibling-1', state), 202)

    def test_x11_pointer_query_closes_and_raises_on_connection_error(self):
        from unittest.mock import Mock
        pointer = object.__new__(bar._X11Pointer)
        pointer._connection = object()
        pointer._lib = SimpleNamespace(xcb_connection_has_error=Mock(return_value=1))
        pointer.close = Mock()
        with self.assertRaisesRegex(RuntimeError, 'connection lost'):
            pointer.query(123)
        pointer.close.assert_called_once_with()

    def test_copy_command_handles_output_empty_output_history_and_missing_cmd(self):
        from unittest.mock import Mock
        from kitty.window import CommandOutput
        window = SimpleNamespace(last_cmd_cmdline='', as_text=Mock(), cmd_output=Mock())
        with self.assertRaises(RuntimeError):
            bar._copy_command(window)

        window.last_cmd_cmdline = 'ls'
        window.as_text.return_value = '\x1b]133;A\x07$ ls\n\x1b]133;C\x07file\n\x1b]133;A\x07'
        window.cmd_output.return_value = 'file\n'
        with patch('kitty.clipboard.set_clipboard_string') as set_clip:
            bar._copy_command(window)
        window.cmd_output.assert_called_once_with(CommandOutput.last_run, as_ansi=False, add_wrap_markers=False)
        set_clip.assert_called_once_with('ls\nfile\n')

        window.last_cmd_cmdline = 'true'
        window.cmd_output.reset_mock()
        window.as_text.return_value = '\x1b]133;A\x07$ true\n\x1b]133;A\x07'
        with patch('kitty.clipboard.set_clipboard_string') as set_clip:
            bar._copy_command(window)
        window.cmd_output.assert_not_called()
        set_clip.assert_called_once_with('true\n')

        window.as_text.reset_mock()
        window.last_cmd_cmdline = 'big'
        window.as_text.side_effect = ['only one\x1b]133;A\x07', '\x1b]133;C\x07out\n\x1b]133;A\x07']
        window.cmd_output.return_value = 'out\n'
        with patch('kitty.clipboard.set_clipboard_string') as set_clip:
            bar._copy_command(window)
        self.assertEqual(window.as_text.call_args_list[1].kwargs, {'as_ansi': True, 'add_history': True})
        set_clip.assert_called_once_with('big\nout\n')

    def test_styled_truncates_with_ellipsis(self):
        import re
        strip = lambda s: re.sub(r'\x1b\[[0-9;]*m', '', s)
        out, width = bar._styled([('abcdef', '\x1b[22;39m')], 6)
        self.assertEqual((strip(out), width), ('abcdef', 6))
        out, width = bar._styled([('abcdef', '\x1b[22;39m')], 4)
        self.assertEqual((strip(out), width), ('abc…', 4))
        self.assertIn('\x1b[22;2;39m…', out)
        out, width = bar._styled([('abcdef', '\x1b[22;39m')], 1)
        self.assertEqual((strip(out), width), ('…', 1))
        self.assertEqual(bar._styled([('abcdef', '\x1b[22;39m')], 0), ('', 0))

    def test_uploading_marker_notice_display_expiry_and_pruning(self):
        import re
        import time
        strip = lambda s: re.sub(r'\x1b\[[0-9;]*m', '', s)
        tab = SimpleNamespace(current_layout=SimpleNamespace(name='splits'))
        title_bar = SimpleNamespace(screen=SimpleNamespace(columns=80),
                                    geometry=SimpleNamespace(left=0, right=640), cell_width=8)
        window = SimpleNamespace(id=1, tabref=lambda: tab, _title_bar_screen=title_bar, user_vars={})
        state = {'groups': {}, 'expanded': set(), 'cells': {}, 'hover': None,
                 'uploading': {1}, 'notice': (1, 'Saved!', time.monotonic() + 10.0)}
        boss = SimpleNamespace(**{bar._STATE_ATTR: state}, window_id_map={1: window})
        data = SimpleNamespace(window_id=1, title='shell', needs_attention=False,
                               has_activity_since_last_focus=False, is_active=True)
        with patch.object(bar.fdt, 'get_boss', return_value=boss), \
                patch.object(bar, '_ensure_installed', return_value=state), \
                patch.object(bar._META, 'read_session_labels_cached', return_value={}), \
                patch.object(bar, '_pane_host', return_value='nuc'), \
                patch.object(bar, '_agent_title', return_value=(None, 'shell')):
            shown = strip(bar.draw_window_title(data))
            self.assertIn('Saved!', shown)
            state['notice'] = None
            uploading = strip(bar.draw_window_title(data))
            self.assertIn('↑ nuc · shell', uploading)
            state['hover'] = (1, 'close')
            state['notice'] = (1, 'Saved!', time.monotonic() + 10.0)
            hovered = strip(bar.draw_window_title(data))
            self.assertNotIn('Saved!', hovered)

        state['notice'] = (1, 'Old', time.monotonic() - 1.0)
        state['agent_scan'] = float('inf')
        state['hover'] = None
        with patch.object(bar.fdt, 'get_boss', return_value=boss), \
                patch.object(bar, '_pointer_target', return_value=None), \
                patch.object(bar, '_refresh_title_bars') as refresh:
            bar._poll_hover()
        self.assertIsNone(state['notice'])
        refresh.assert_called_once_with(boss, {1})

        boss.window_id_map = {}
        state['uploading'] = {1, 2}
        self.assertEqual(state['hosts'], {1: 'nuc'})
        state['notice'] = (1, 'Gone', time.monotonic() + 10.0)
        bar._prune_closed(boss, state)
        self.assertEqual(state['uploading'], set())
        self.assertEqual(state['hosts'], {})
        self.assertIsNone(state['notice'])

    def test_copy_output_only_and_shift_click_tooltip(self):
        from unittest.mock import Mock
        from kitty.window import CommandOutput
        window = SimpleNamespace(last_cmd_cmdline='echo hi', as_text=Mock(), cmd_output=Mock())
        window.as_text.return_value = '\x1b]133;A\x07$ echo hi\n\x1b]133;C\x07hi\n\x1b]133;A\x07'
        window.cmd_output.return_value = 'hi\n'
        with patch('kitty.clipboard.set_clipboard_string') as set_clip:
            bar._copy_command(window, output_only=True)
        set_clip.assert_called_once_with('hi\n')
        window.cmd_output.return_value = ''
        with self.assertRaises(RuntimeError):
            bar._copy_command(window, output_only=True)
        self.assertIn('Shift', bar._TOOLTIPS['copy_command']['en'])
        self.assertIn('Shift', bar._TOOLTIPS['copy_command']['de'])
        boss = SimpleNamespace(**{bar._STATE_ATTR: {'groups': {}}}, window_id_map={2: window}, set_active_window=Mock())
        with patch.object(bar, '_copy_command') as copy_cmd:
            bar._activate(boss, window, 'copy_command', bar.fdt.GLFW_MOD_SHIFT)
            bar._activate(boss, window, 'copy_output', 0)
        self.assertEqual(copy_cmd.call_args_list, [
            unittest.mock.call(window, output_only=True),
            unittest.mock.call(window, output_only=True),
        ])

    def test_session_label_overrides_generated_id_in_title_bar(self):
        import re
        tab = SimpleNamespace(current_layout=SimpleNamespace(name='splits'))
        title_bar = SimpleNamespace(screen=SimpleNamespace(columns=120),
                                    geometry=SimpleNamespace(left=0, right=960), cell_width=8)
        window = SimpleNamespace(id=1, tabref=lambda: tab, _title_bar_screen=title_bar,
                                 user_vars={'astro_session': 'home-0bd9'})
        state = {'groups': {}, 'expanded': set(), 'cells': {}, 'hover': None}
        boss = SimpleNamespace(**{bar._STATE_ATTR: state}, window_id_map={1: window})
        data = SimpleNamespace(window_id=1, title='~', needs_attention=False,
                               has_activity_since_last_focus=False, is_active=True)
        with patch.object(bar.fdt, 'get_boss', return_value=boss), \
                patch.object(bar, '_ensure_installed', return_value=state), \
                patch.object(bar._META, 'read_session_labels_cached', return_value={'home-0bd9': 'Main Ops'}), \
                patch.object(bar, '_pane_host', return_value='base'), \
                patch.object(bar, '_agent_title', return_value=(None, 'tim@base: ~')):
            rendered = re.sub(r'\x1b\[[0-9;]*m', '', bar.draw_window_title(data)).strip()
        self.assertTrue(rendered.startswith('base · ↻ Main Ops · ~'), rendered)
        self.assertNotIn('home-0bd9', rendered)

    def test_alt_space_zoom_binding_keeps_ctrl_shift_z(self):
        config = (Path(__file__).resolve().parents[1] / 'config/kitty.conf').read_text(encoding='utf-8')
        self.assertIn('map alt+space toggle_layout stack', config)
        self.assertIn('map ctrl+shift+z toggle_layout stack', config)


if __name__ == '__main__':
    unittest.main()
