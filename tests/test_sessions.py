# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent sessions: astro-session, the pane launcher and the pane header."""
import base64
import importlib.machinery
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


session = load('astro_session', ROOT / 'bin/astro-session')
launcher = load('astro_sessions', ROOT / 'config/astro_sessions.py')
bar = load('astro_title_bar_sessions', ROOT / 'config/window_title_bar.py')


class SessionProgramTests(unittest.TestCase):
    def test_new_names_follow_the_directory_and_skip_taken_ones(self):
        home = str(Path.home())
        self.assertEqual(session.new_name(home, set()), 'home-1')
        self.assertEqual(session.new_name('/srv/My Project{x}', {'My-Project-x-1'}), 'My-Project-x-2')
        self.assertEqual(session.new_name('/', set()), 'session-1')

    def test_user_variables_are_base64_and_empty_unsets(self):
        out = io.StringIO()
        out.isatty = lambda: True
        with patch.object(session.sys, 'stdout', out):
            session.set_user_var('astro_session', 'apoikia-1')
            session.set_user_var('astro_agent', None)
        encoded = base64.b64encode(b'apoikia-1').decode()
        self.assertEqual(out.getvalue(), f'\x1b]1337;SetUserVar=astro_session={encoded}\x07'
                                         '\x1b]1337;SetUserVar=astro_agent\x07')

    def test_no_terminal_no_escape_codes(self):
        out = io.StringIO()
        with patch.object(session.sys, 'stdout', out):
            session.set_user_var('astro_session', 'x')
        self.assertEqual(out.getvalue(), '')

    def test_foreground_agent_comes_from_the_session_tty(self):
        # This process stands in for the session shell; its tty (if any) has a
        # foreground group, otherwise the shell itself is used.
        agent, cwd = session.foreground(os.getpid())
        self.assertIsNone(agent)
        self.assertTrue(cwd)
        self.assertEqual(session.foreground(None), (None, None))
        self.assertEqual(session.foreground(2 ** 30), (None, None))

    def test_attach_takes_over_and_reports_the_running_agent(self):
        listed = [{'name': 'web-1', 'shell_pid': 42}]
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, 'foreground_info', return_value=(4242, 'claude', 'claude', '~')) as fg_info, \
                patch.object(session, 'claude_session_title', return_value=None), \
                patch.object(session, 'shpool', return_value='/bin/shpool'), \
                patch.object(session, 'set_user_var') as user_var, \
                patch.object(session.os, 'execv') as execv:
            session.command_attach('web-1')
        fg_info.assert_called_once_with(42)
        user_var.assert_any_call('astro_session', 'web-1')
        user_var.assert_any_call('astro_agent', 'claude')
        user_var.assert_any_call('astro_host', session.socket.gethostname())
        execv.assert_called_once_with('/bin/shpool', ['/bin/shpool', 'attach', '--force', '--', 'web-1'])

    def test_titles_drop_control_characters(self):
        out = io.StringIO()
        out.isatty = lambda: True
        with patch.object(session.sys, 'stdout', out):
            session.set_title('~/web\x07\x1b]2;x')
            session.set_title(None)
        self.assertEqual(out.getvalue(), '\x1b]2;~/web]2;x\x07')

    def test_attach_to_a_missing_session_fails_clearly(self):
        with patch.object(session, 'sessions', return_value=[]), self.assertRaises(SystemExit) as raised:
            session.command_attach('gone')
        self.assertIn('gone', str(raised.exception.code))

    def test_new_starts_in_the_given_directory_or_falls_back(self):
        with tempfile.TemporaryDirectory() as folder:
            for given, expected in [(folder, folder), ('/does/not/exist', os.getcwd())]:
                with self.subTest(given=given), patch.object(session, 'sessions', return_value=[]), \
                        patch.object(session, 'attach') as attach:
                    session.command_new(given)
                name, agent, extra = attach.call_args.args
                self.assertEqual(extra, ['--dir', expected])
                self.assertIsNone(agent)

    def test_missing_shpool_names_the_install_command(self):
        with patch.object(session.shutil, 'which', return_value=None), \
                patch.object(session.Path, 'home', return_value=Path('/nonexistent')), \
                self.assertRaises(SystemExit) as raised:
            session.shpool()
        self.assertIn('cargo install shpool', str(raised.exception.code))

    def test_inotify_limit_error_suggests_sysctl_fix(self):
        err = 'Error: building watcher\n\nCaused by:\n    0: create notify watcher\n    1: Too many open files (os error 24)\n'
        fake = subprocess.CompletedProcess(['shpool', 'list', '--json'], 1, '', err)
        with patch.object(session, 'shpool', return_value='/bin/shpool'), \
                patch.object(session.subprocess, 'run', return_value=fake), \
                self.assertRaises(SystemExit) as raised:
            session.sessions()
        self.assertIn('fs.inotify.max_user_instances = 2048', str(raised.exception.code))

    def test_claude_session_title_reads_regular_file_and_skips_symlinks(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            sdir = home / '.claude' / 'sessions'
            sdir.mkdir(parents=True)
            (sdir / '123.json').write_text(json.dumps({'name': 'EURO\x1b MAIN'}))
            target = home / 'secret.json'
            target.write_text(json.dumps({'name': 'LEAK'}))
            os.symlink(target, sdir / '456.json')
            with patch.object(session.Path, 'home', return_value=home):
                self.assertEqual(session.claude_session_title(123), 'EURO MAIN')
                self.assertIsNone(session.claude_session_title(456))
                self.assertIsNone(session.claude_session_title(789))

    def test_agy_session_title_reads_annotation_for_open_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'antigravity-cli'
            (root / 'presence').mkdir(parents=True)
            (root / 'annotations').mkdir()
            sid = '11111111-1111-1111-1111-111111111111'
            (root / 'annotations' / f'{sid}.pbtxt').write_text('title: "SYSOPS"\n')
            with (root / 'presence' / f'{sid}.lock').open('w'):
                self.assertEqual(session.agy_session_title(os.getpid()), 'SYSOPS')

    def test_session_display_name_prefers_real_titles_over_generated_ids(self):
        with patch.object(session, 'claude_session_title', return_value='EURO MAIN'), \
                patch.object(session, 'agy_session_title', return_value='SYSOPS'):
            self.assertEqual(session.session_display_name('home-0bd9', 1, 'claude', '~', 'claude', 10), 'EURO MAIN')
            self.assertEqual(session.session_display_name('work', 1, 'claude', '~', 'claude', 10), 'work · EURO MAIN')
            self.assertEqual(session.session_display_name('EURO MAIN', 1, 'claude', '~', 'claude', 10), 'EURO MAIN')
            self.assertEqual(session.session_display_name('home-db92', 1, 'agy', '~', 'agy', 11), 'SYSOPS')
            self.assertEqual(session.session_display_name('deploy', 1, None, '~', 'bash', 12), 'deploy')
            self.assertEqual(session.session_display_name('home-a439', 1, None, '~', 'htop', 13), 'htop')
            self.assertEqual(session.session_display_name('home-b4d5', 1, None, '~', 'bash', 14), '~')
            self.assertEqual(session.session_display_name('home-12ab', 1, None, '~/github/astro', 'bash', 15), 'astro')

    def test_format_row_uses_display_name_and_truncates(self):
        row = ('home-0bd9', 'attached', 'claude', '~', '25.12. 04:00', 'Europolis Asset-Qualitätsangleichung')
        rendered = session.format_row(1, row, width=20)
        self.assertIn('Europolis Asset-Qua…', rendered)
        self.assertNotIn('home-0bd9', rendered)
        # Backwards compatible with 5-tuple rows.
        self.assertIn('web-1', session.format_row(2, ('web-1', 'detached', '', '~', '25.12. 04:00'), width=20))

    def test_attach_matches_display_name_and_rejects_ambiguity(self):
        listed = [
            {'name': 'home-0bd9', 'shell_pid': 10},
            {'name': 'home-1234', 'shell_pid': 20},
        ]
        displays = {
            'home-0bd9': ('SYSOPS', 'agy', '~'),
            'home-1234': ('DEVOPS', 'agy', '~'),
        }
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, '_display_for_session', side_effect=lambda s: displays[s['name']]), \
                patch.object(session, 'attach') as attach:
            session.command_attach('sysops')
        attach.assert_called_once_with('home-0bd9', 'agy', ['--force'], 'SYSOPS', label=None, agent_title=None, host=None)
        displays['home-1234'] = ('SYSOPS', 'agy', '~')
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, '_display_for_session', side_effect=lambda s: displays[s['name']]), \
                self.assertRaises(SystemExit) as raised:
            session.command_attach('SYSOPS')
        self.assertIn('home-0bd9', str(raised.exception.code))
        self.assertIn('home-1234', str(raised.exception.code))

    def test_sessions_invalid_json_rows_none_timestamp_and_negative_prune_hours(self):
        bad = subprocess.CompletedProcess(['shpool', 'list', '--json'], 0, 'not-json', '')
        with patch.object(session, 'shpool', return_value='/bin/shpool'), \
                patch.object(session.subprocess, 'run', return_value=bad), \
                self.assertRaises(SystemExit) as raised:
            session.sessions()
        self.assertIn('shpool', str(raised.exception.code))
        listed = [{'name': 's1', 'status': 'Attached', 'started_at_unix_ms': None, 'shell_pid': None}]
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, '_display_for_session', return_value=('a\tb\nc', 'claude', '~')):
            rows = session.rows()
        self.assertEqual(rows[0][0], 's1')
        out = io.StringIO()
        with patch.object(session, 'rows', return_value=[('s1', 'attached', 'claude', '~', '01.01. 01:00', 'a\tb\nc')]), \
                patch.object(session.sys, 'stdout', out):
            session.command_list(tsv=True)
        self.assertEqual(len(out.getvalue().strip().split('\t')), 6)
        with patch.object(session.sys, 'argv', ['astro-session', 'prune', '--hours', '-1']), \
                self.assertRaises(SystemExit) as raised:
            session.main()
        self.assertEqual(raised.exception.code, 2)

    def test_is_generated_name_keeps_custom_names_and_hides_placeholders(self):
        for generated, cwd in [('home-0bd9', None), ('home-2107', None), ('home-1', None),
                               ('astro-12ab', None), ('session-1', None), ('astro-1', '~/github/astro')]:
            with self.subTest(generated=generated, cwd=cwd):
                self.assertTrue(session.is_generated_name(generated, cwd))
                self.assertTrue(bar._is_generated_session(generated, cwd))
        for custom in ('vm-140', 'sprint-2', 'europolis-2026', 'my-cafe', 'app-beef', 'deploy'):
            with self.subTest(custom=custom):
                self.assertFalse(session.is_generated_name(custom, '~'))
                self.assertFalse(bar._is_generated_session(custom, '~'))

    def test_command_kill_resolves_display_name_and_reports_errors(self):
        listed = [{'name': 'home-0bd9', 'shell_pid': 10}]
        out = io.StringIO()
        ok = subprocess.CompletedProcess(['shpool', 'kill', '--', 'home-0bd9'], 0, '', '')
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, '_display_for_session', return_value=('SYSOPS', 'agy', '~')), \
                patch.object(session, 'shpool', return_value='/bin/shpool'), \
                patch.object(session.subprocess, 'run', return_value=ok) as run, \
                patch.object(session.sys, 'stdout', out):
            session.command_kill('sysops')
        run.assert_called_once_with(['/bin/shpool', 'kill', '--', 'home-0bd9'], capture_output=True, text=True, check=False)
        self.assertEqual(out.getvalue().strip(), 'home-0bd9')

        bad = subprocess.CompletedProcess(['shpool', 'kill'], 1, '', 'boom')
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, '_display_for_session', return_value=('SYSOPS', 'agy', '~')), \
                patch.object(session, 'shpool', return_value='/bin/shpool'), \
                patch.object(session.subprocess, 'run', return_value=bad), \
                self.assertRaises(SystemExit) as raised:
            session.command_kill('home-0bd9')
        self.assertIn('boom', str(raised.exception.code))

    def test_format_row_aligns_unicode_and_shows_idle_duration(self):
        cjk = session.format_row(1, ('s1', 'detached', 'claude', '~', '25.12. 04:00', '日本語'), width=10, idle_hint='6h', status_width=12)
        ascii_row = session.format_row(2, ('s2', 'attached', 'claude', '~', '25.12. 04:00', 'abc'), width=10, status_width=12)
        self.assertEqual(
            session._META.display_width(cjk[:cjk.index('claude')]),
            session._META.display_width(ascii_row[:ascii_row.index('claude')]),
        )
        self.assertIn('· 6h', cjk)
        now = 100 * 3600_000
        with patch.object(session, 'has_children', return_value=False):
            self.assertEqual(session._idle_hint({'status': 'Disconnected', 'last_disconnected_at_unix_ms': now - 6 * 3600_000, 'shell_pid': 1}, now), '6h')
            self.assertEqual(session._idle_hint({'status': 'Disconnected', 'last_disconnected_at_unix_ms': now - 50 * 3600_000, 'shell_pid': 1}, now), '2d')
            self.assertEqual(session._idle_hint({'status': 'Attached', 'last_disconnected_at_unix_ms': now - 6 * 3600_000, 'shell_pid': 1}, now), '')
        with patch.object(session, 'has_children', return_value=True):
            self.assertEqual(session._idle_hint({'status': 'Disconnected', 'last_disconnected_at_unix_ms': now - 6 * 3600_000, 'shell_pid': 1}, now), '')

    def test_pick_supports_filter_named_new_and_kill_confirmation(self):
        raw_a = {'name': 's-a', 'status': 'Attached', 'shell_pid': 1}
        raw_b = {'name': 's-b', 'status': 'Disconnected', 'shell_pid': 2}
        entries = [
            (('s-a', 'attached', 'claude', '~', '25.12. 04:00', 'Alpha'), raw_a),
            (('s-b', 'detached', '', '~', '25.12. 05:00', 'Beta'), raw_b),
        ]
        # Filter -> clear -> kill attached (declined) -> kill detached (no prompt) -> quit
        with patch.object(session, '_rows_with_raw', side_effect=[entries, entries[:1]]), \
                patch.object(session, 'has_children', return_value=False), \
                patch.object(session, '_kill_session', return_value=(True, '')) as kill, \
                patch('builtins.input', side_effect=['/beta', '/', 'd 1', 'n', 'd 2', 'q']), \
                patch.object(session.sys, 'stdout', io.StringIO()):
            session.command_pick()
        kill.assert_called_once_with('s-b')

        with patch.object(session, '_rows_with_raw', return_value=entries), \
                patch.object(session, 'has_children', return_value=False), \
                patch.object(session, 'command_new') as new_cmd, \
                patch('builtins.input', side_effect=['n MyWork']), \
                patch.object(session.sys, 'stdout', io.StringIO()):
            session.command_pick()
        new_cmd.assert_called_once_with(None, 'MyWork')

    def test_labels_filters_sorting_pick_rename_and_prune_timer(self):
        with tempfile.TemporaryDirectory() as folder:
            state_dir = Path(folder) / 'state'
            unit_dir = Path(folder) / 'systemd'
            with patch.dict(os.environ, {'XDG_STATE_HOME': str(state_dir)}):
                listed = [{'name': 'home-0bd9', 'shell_pid': 10}]
                with patch.object(session, 'sessions', return_value=listed), \
                        patch.object(session, '_display_for_session', return_value=('home-0bd9', None, '~')), \
                        patch.object(session.sys, 'stdout', io.StringIO()):
                    session.command_label('home-0bd9', 'Release Desk')
                self.assertEqual(session._META.read_session_labels(), {'home-0bd9': 'Release Desk'})
                self.assertEqual(
                    session.session_display_name('home-0bd9', 1, None, '~', 'bash', 10, labels={'home-0bd9': 'Release Desk'}),
                    'Release Desk',
                )
                self.assertEqual(
                    session.session_display_name('home-0bd9', 1, 'claude', '~', 'claude', 10,
                                                 labels={'home-0bd9': 'Release Desk'}, agent_title='CORE'),
                    'Release Desk · CORE',
                )
                entries = [
                    (('s-free', 'detached', '', '~', '01.01. 01:00', 'free'), {'name': 's-free', 'status': 'Disconnected', 'shell_pid': 1, 'last_disconnected_at_unix_ms': 1000}),
                    (('s-agent', 'detached', 'claude', '~', '01.01. 02:00', 'agent'), {'name': 's-agent', 'status': 'Disconnected', 'shell_pid': 2, 'last_disconnected_at_unix_ms': 2000}),
                    (('s-live', 'attached', '', '~', '01.01. 03:00', 'live'), {'name': 's-live', 'status': 'Attached', 'shell_pid': 3, 'last_disconnected_at_unix_ms': 500}),
                ]
                with patch.object(session, 'has_children', return_value=False):
                    self.assertEqual([r[0][0] for r in session._filter_list_entries(entries, agents_only=True)], ['s-agent'])
                    self.assertEqual([r[0][0] for r in session._filter_list_entries(entries, detached_only=True)], ['s-free', 's-agent'])
                    self.assertEqual([r[0][0] for r in session._filter_list_entries(entries, idle_hours=2, now_ms=10 * 3600_000)], ['s-free', 's-agent'])
                    self.assertEqual([r[0][0] for r in session._filter_list_entries(entries, sort_by='activity')], ['s-live', 's-agent', 's-free'])
                with patch.object(session, '_rows_with_raw', side_effect=[entries, entries]), \
                        patch.object(session, 'has_children', return_value=False), \
                        patch('builtins.input', side_effect=['r 1 Main', 'q']), \
                        patch.object(session.sys, 'stdout', io.StringIO()):
                    session.command_pick()
                self.assertEqual(session._META.read_session_labels()['s-free'], 'Main')

            with patch.object(session.sys, 'stdout', io.StringIO()):
                session.command_install_prune_timer(hours=8, systemd_dir=str(unit_dir))
            service = (unit_dir / 'astro-session-prune.service').read_text()
            timer = (unit_dir / 'astro-session-prune.timer').read_text()
            self.assertIn('CPUWeight=idle', service)
            self.assertIn('prune --hours 8', service)
            self.assertIn('OnCalendar=hourly', timer)
            with patch.object(session.sys, 'stdout', io.StringIO()):
                session.command_install_prune_timer(remove=True, systemd_dir=str(unit_dir))
            self.assertFalse((unit_dir / 'astro-session-prune.service').exists())
            self.assertFalse((unit_dir / 'astro-session-prune.timer').exists())


class LauncherTests(unittest.TestCase):
    def host(self, content):
        with tempfile.TemporaryDirectory() as folder:
            if content is not None:
                Path(folder, launcher.HOST_FILE).write_text(content)
            with patch('kitty.constants.config_dir', folder):
                return launcher.session_host()

    def test_host_file_names_the_ssh_destination_or_this_machine(self):
        import socket
        self.assertIsNone(self.host(None))
        self.assertIsNone(self.host('\n# comment\n'))
        self.assertIsNone(self.host(socket.gethostname() + '\n'))
        self.assertEqual(self.host('# sessions live on box\nbox.example\n'), 'box.example')

    def test_local_and_remote_commands(self):
        with patch.object(launcher, 'local_program', return_value='/home/u/.local/bin/astro-session'):
            self.assertEqual(launcher.session_command('new', None, '/home/u/x y'),
                             ['/home/u/.local/bin/astro-session', 'new', '--dir', '/home/u/x y'])
            self.assertEqual(launcher.session_command('pick', None, '/tmp'),
                             ['/home/u/.local/bin/astro-session', 'pick'])
        self.assertEqual(launcher.session_command('new', 'base', '/home/u/x y'),
                         ['ssh', '-t', '--', 'base', '"$HOME"/.local/bin/astro-session new --dir \'/home/u/x y\''])
        self.assertEqual(launcher.session_command('new', 'base', '/home/u/x y', name='my-work'),
                         ['ssh', '-t', '--', 'base', '"$HOME"/.local/bin/astro-session new --dir \'/home/u/x y\' --name my-work'])
        self.assertEqual(launcher.session_command('pick', 'base', None, name='ignored'),
                         ['ssh', '-t', '--', 'base', '"$HOME"/.local/bin/astro-session pick'])

    def test_kitten_opens_a_pane_next_to_the_active_one(self):
        tab = object()
        window = SimpleNamespace(cwd_of_child='/home/u/project', tabref=lambda: tab)
        boss = SimpleNamespace(window_id_map={3: window}, active_window=None, show_error=MagicMock())
        with patch.object(launcher, 'session_host', return_value='base'), \
                patch('kitty.launch.launch') as launch:
            launcher.handle_result(['astro_sessions.py', 'new'], None, 3, boss)
        _, opts, args = launch.call_args.args
        self.assertEqual(args, ['ssh', '-t', '--', 'base', '"$HOME"/.local/bin/astro-session new --dir /home/u/project'])
        self.assertEqual(opts.type, 'window')
        self.assertIs(launch.call_args.kwargs['target_tab'], tab)
        launcher.handle_result(['astro_sessions.py', 'bogus'], None, 3, boss)
        boss.show_error.assert_called_once()


class PaneHeaderTests(unittest.TestCase):
    def window(self, comm, **user_vars):
        return SimpleNamespace(id=1, child=SimpleNamespace(child_fd=5), user_vars=user_vars, _comm=comm)

    def detect(self, window):
        def fake_open(path, *args, **kwargs):
            return io.StringIO(window._comm + '\n')
        with patch('os.tcgetpgrp', return_value=99), patch('builtins.open', fake_open):
            return bar._detect_agent(window)

    def test_session_panes_take_the_agent_from_the_shell(self):
        self.assertEqual(self.detect(self.window('ssh', astro_session='web-1', astro_agent='claude')), 'claude')
        self.assertEqual(self.detect(self.window('shpool', astro_session='web-1', astro_agent='codex')), 'codex')
        self.assertIsNone(self.detect(self.window('shpool', astro_session='web-1')))
        self.assertIsNone(self.detect(self.window('ssh', astro_session='web-1', astro_agent='rm')))

    def test_other_panes_ignore_stray_user_variables(self):
        self.assertIsNone(self.detect(self.window('ssh', astro_agent='claude')))
        self.assertIsNone(self.detect(self.window('bash', astro_session='x', astro_agent='claude')))
        self.assertEqual(self.detect(self.window('claude')), 'claude')

    def test_session_name_strips_control_characters(self):
        self.assertEqual(bar._session_name(SimpleNamespace(user_vars={'astro_session': 'a\x1b[31mb'})), 'a[31mb')
        self.assertEqual(bar._session_name(SimpleNamespace()), '')

    def host(self, comm, cmdline=(), fg=None, processes=(), **user_vars):
        """Resolve the host for a pane whose foreground command is COMM; FG is a local session's."""
        window = self.window(comm, **user_vars)
        window.child.foreground_processes = [{'cmdline': list(item)} for item in processes]
        table = {99: (comm, cmdline)}
        if fg is not None:
            table[4242] = fg

        def read(path, limit=0):
            _, _, pid, field = path.split('/')
            name, arguments = table[int(pid)]
            return name.encode() + b'\n' if field == 'comm' else b''.join(a.encode() + b'\0' for a in arguments)

        with patch('os.tcgetpgrp', return_value=99), patch('socket.gethostname', return_value='nuc.example.org'), \
                patch.object(bar, '_read_proc_bytes', side_effect=read), \
                patch.object(bar, '_session_foreground_pid', return_value=4242 if fg else None):
            return bar._pane_host(window, {})

    def test_host_is_the_machine_the_pane_works_on(self):
        remote = {'astro_session': 'web-1', 'astro_host': 'base'}
        client = ('ssh', '-t', '-o', 'ConnectTimeout=5', 'base', 'astro-session new')
        for expected, shown in [
            ('nuc', self.host('bash')),
            ('nuc', self.host('bash', **remote)),  # stale report of an ended session
            ('ai-worker', self.host('ssh', ('ssh', '-A', 'tim@ai-worker.example.org'))),
            ('10.0.0.2', self.host('ssh', ('ssh', '-p22', 'root@10.0.0.2', 'uptime'))),
            ('nuc', self.host('ssh', ('ssh', '-V'))),
            ('nuc', self.host('shpool', fg=('claude', ('claude',)), astro_session='web-1', astro_host='old')),
            ('ai-worker', self.host('shpool', fg=('ssh', ('ssh', 'ai-worker')), astro_session='web-1', astro_host='nuc')),
            ('base', self.host('astro-shell', processes=[('/bin/sh', 'astro-shell'), client], **remote)),
            ('base', self.host('astro-shell', processes=[('/bin/sh', 'astro-shell'), client], astro_session='web-1')),
            ('ai-worker', self.host('astro-shell', processes=[client], astro_session='web-1', astro_host='tim@ai-worker')),
            ('base', self.host('ssh', client, astro_session='web-1')),
        ]:
            self.assertEqual(shown, expected)
        self.assertNotIn('\x1b', self.host('astro-shell', astro_session='web-1', astro_host='a\x1b[31mb'))

    def test_host_change_refreshes_the_title(self):
        window = self.window('shpool', astro_session='web-1')
        tab = SimpleNamespace(windows=SimpleNamespace(
            iter_all_layoutable_groups=lambda **kw: [SimpleNamespace(windows=[window])]))
        boss = SimpleNamespace(os_window_map={1: SimpleNamespace(active_tab=tab)})
        state = {'sessions': {1: 'web-1'}, 'hosts': {1: 'base'}, 'agents': {1: (0, '~', None, '~')}}
        with patch.object(bar, '_detect_agent', return_value=None), patch.object(bar, '_pane_host', return_value='base') as host:
            self.assertEqual(bar._scan_agents(boss, state), set())
            host.return_value = 'ai-worker'
            self.assertEqual(bar._scan_agents(boss, state), {1})

    def test_shell_titles_do_not_repeat_the_host(self):
        for title, host, expected in [('base: ~/x', 'base', '~/x'), ('tim@base.lan: ~', 'base', '~'), ('nuc: ~', 'base', 'nuc: ~'),
                                      ('fix: base', 'base', 'fix: base'), ('base', 'base', 'base'), ('~', 'base', '~')]:
            self.assertEqual(bar._META.without_host_prefix(title, host), expected)

    def test_generated_session_names_are_hidden_in_title_bar(self):
        self.assertTrue(bar._is_generated_session('home-0bd9'))
        self.assertTrue(bar._is_generated_session('home-1'))
        self.assertFalse(bar._is_generated_session('deploy'))
        self.assertFalse(bar._is_generated_session(''))

        def render(session_name, agent, title):
            tab = SimpleNamespace(current_layout=SimpleNamespace(name='splits'))
            title_bar = SimpleNamespace(screen=SimpleNamespace(columns=120),
                                        geometry=SimpleNamespace(left=0, right=960), cell_width=8)
            window = SimpleNamespace(id=1, tabref=lambda: tab, _title_bar_screen=title_bar,
                                     user_vars={'astro_session': session_name} if session_name else {})
            state = {'groups': {}, 'expanded': set(), 'cells': {}, 'hover': None}
            boss = SimpleNamespace(**{bar._STATE_ATTR: state}, window_id_map={1: window})
            data = SimpleNamespace(window_id=1, title=title, needs_attention=False,
                                   has_activity_since_last_focus=False, is_active=True)
            with patch.object(bar.fdt, 'get_boss', return_value=boss), \
                    patch.object(bar, '_ensure_installed', return_value=state), \
                    patch.object(bar, '_pane_host', return_value='base'), \
                    patch.object(bar, '_agent_title', return_value=(agent, title)):
                raw = bar.draw_window_title(data)
            import re
            return re.sub(r'\x1b\[[0-9;]*m', '', raw).strip()

        claude_gen = render('home-0bd9', 'claude', 'EURO MAIN')
        self.assertTrue(claude_gen.startswith('base · ↻ ✻ Claude · EURO MAIN'), claude_gen)
        self.assertNotIn('home-0bd9', claude_gen)
        bash_gen = render('home-b4d5', None, '~')
        self.assertTrue(bash_gen.startswith('base · ↻ ~'), bash_gen)
        self.assertNotIn('home-b4d5', bash_gen)
        custom = render('deploy', None, '~')
        self.assertTrue(custom.startswith('base · ↻ deploy · ~'), custom)
        dup = render('MONTU', 'claude', 'MONTU')
        self.assertTrue(dup.startswith('base · ↻ ✻ Claude · MONTU'), dup)
        self.assertEqual(dup.count('MONTU'), 1)

    def test_local_shpool_session_resolves_foreground_agent_and_claude_title(self):
        import json
        window = SimpleNamespace(id=1, child=SimpleNamespace(child_fd=5),
                                 user_vars={'astro_session': 'home-0bd9', 'astro_agent': 'claude'})

        def fake_open(path, *args, **kwargs):
            return io.StringIO('shpool\n')

        with patch('os.tcgetpgrp', return_value=99), patch('builtins.open', fake_open), \
                patch.object(bar, '_session_foreground_pid', return_value=4242), \
                patch.object(bar, '_read_proc_bytes', return_value=b'bash\n'):
            self.assertIsNone(bar._detect_agent(window, {}))

        with patch('os.tcgetpgrp', return_value=99), patch('builtins.open', fake_open), \
                patch.object(bar, '_session_foreground_pid', return_value=4242), \
                patch.object(bar, '_read_proc_bytes', return_value=b'claude\n'):
            self.assertEqual(bar._detect_agent(window, {}), 'claude')

        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            sdir = home / '.claude' / 'sessions'
            sdir.mkdir(parents=True)
            sfile = sdir / '4242.json'
            sfile.write_text(json.dumps({'name': 'EURO MAIN', 'nameSource': 'user'}))
            tab = SimpleNamespace(windows=SimpleNamespace(
                iter_all_layoutable_groups=lambda **kw: [SimpleNamespace(windows=[window])]))
            boss = SimpleNamespace(os_window_map={1: SimpleNamespace(active_tab=tab)})
            state = {'sessions': {1: 'home-0bd9'}}
            with patch('os.path.expanduser', return_value=str(home)), \
                    patch.object(bar, '_detect_agent', return_value='claude'), \
                    patch.object(bar, '_foreground_pid', return_value=4242):
                self.assertEqual(bar._agent_title(window, '✳ Old', state), ('claude', 'EURO MAIN'))
                sfile.write_text(json.dumps({'name': 'IRIS', 'nameSource': 'auto'}))
                self.assertEqual(bar._scan_agents(boss, state), {1})
                self.assertEqual(state['agents'][1][3], 'IRIS')
                sfile.write_text(json.dumps({'name': 'base-zesty-meteor', 'nameSource': 'derived'}))
                self.assertEqual(bar._agent_title(window, 'Claude Code', {}), ('claude', 'base-zesty-meteor'))
                self.assertEqual(bar._agent_title(window, '✳ Custom', {}), ('claude', 'Custom'))


class SessionShellHookTests(unittest.TestCase):
    def run_hook(self, script, **extra):
        env = dict(os.environ, TERM='xterm-kitty', SHPOOL_SESSION_NAME='web-1',
                   KITTY_CONFIG_DIRECTORY=str(ROOT / 'config'))
        env.pop('KITTY_WINDOW_ID', None)
        env.update(extra)
        result = subprocess.run(['/bin/bash', '--noprofile', '--norc', '-ic',
                                 'source "$1"; ' + script, 'astro-hook-test', str(ROOT / 'config/astro.bash')],
                                env=env, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.decode()

    def test_prompt_clears_and_agent_start_is_reported(self):
        out = self.run_hook('claude() { :; }; eval "$PROMPT_COMMAND"; claude; echo after')
        encoded = base64.b64encode(b'claude').decode()
        self.assertEqual(out, '\x1b]1337;SetUserVar=astro_agent\x07\x1b]1337;SetUserVar=astro_title\x07'
                              f'\x1b]1337;SetUserVar=astro_agent={encoded}\x07after\n')

    def test_hermes_hybrid_reports_hermes(self):
        out = self.run_hook('hermes-hybrid() { :; }; eval "$PROMPT_COMMAND"; hermes-hybrid')
        encoded = base64.b64encode(b'hermes').decode()
        self.assertEqual(out, '\x1b]1337;SetUserVar=astro_agent\x07\x1b]1337;SetUserVar=astro_title\x07'
                              f'\x1b]1337;SetUserVar=astro_agent={encoded}\x07')

    def test_kitty_shell_integration_runs_before_astro_session_hook(self):
        with tempfile.TemporaryDirectory() as folder:
            kitty = Path(folder) / 'kitty'
            script = kitty / 'shell-integration/bash/kitty.bash'
            script.parent.mkdir(parents=True)
            script.write_text(
                '_ksi_prompt_command() { :; }\n'
                'PROMPT_COMMAND+=(_ksi_prompt_command)\n'
                'declare -A _ksi_prompt\n'
                '_ksi_prompt[sourced]=y\n'
            )
            rc = Path(folder) / 'rc.bash'
            rc.write_text(
                f'source "{ROOT / "config/astro.bash"}"\n'
                'claude() { :; }\n'
                'for cmd in "${PROMPT_COMMAND[@]}"; do eval "$cmd"; done\n'
                'claude\n'
                'exit 0\n'
            )
            env = {k: v for k, v in os.environ.items() if not k.startswith(('KITTY_', 'ASTRO_', 'SHPOOL_'))}
            env.update(TERM='xterm-kitty', SHPOOL_SESSION_NAME='home-0bd9', KITTY_INSTALLATION_DIR=str(kitty),
                       KITTY_CONFIG_DIRECTORY=str(ROOT / 'config'))
            result = subprocess.run(['/bin/bash', '--noprofile', '--rcfile', str(rc), '-i'],
                                    env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            encoded = base64.b64encode(b'claude').decode()
            self.assertIn(f'\x1b]1337;SetUserVar=astro_agent={encoded}\x07', result.stdout.decode())

    def test_ssh_reports_its_destination_until_the_next_prompt(self):
        def var(value):
            return f'\x1b]1337;SetUserVar=astro_host={base64.b64encode(value.encode()).decode()}\x07'
        for command, destination in (('ssh -A ai-worker', 'ai-worker'), ('ssh -vp 22 -lroot -i key tim@10.0.0.2 uptime', 'tim@10.0.0.2'),
                                     ('TERM=xterm ssh -p2222 -- host', 'host')):
            with self.subTest(command=command):
                out = self.run_hook(f'HOSTNAME=base; ssh() {{ :; }}; eval "$PROMPT_COMMAND"; {command}; eval "$PROMPT_COMMAND"')
                self.assertEqual(out.count('astro_host'), 2, repr(out))
                self.assertLess(out.index(var(destination)), out.index(var('base')))
        for command in ('ssh "$target"', 'ssh -V', 'ssh-add -l', 'echo ssh host'):
            with self.subTest(command=command):
                out = self.run_hook(f'ssh() {{ :; }}; ssh-add() {{ :; }}; eval "$PROMPT_COMMAND"; {command}; eval "$PROMPT_COMMAND"')
                self.assertNotIn('astro_host', out)

    def test_only_the_first_command_after_a_prompt_counts(self):
        out = self.run_hook('claude() { :; }; eval "$PROMPT_COMMAND"; echo first; claude')
        self.assertEqual(out, '\x1b]1337;SetUserVar=astro_agent\x07\x1b]1337;SetUserVar=astro_title\x07first\n')

    def test_ordinary_panes_and_other_terminals_get_no_hook(self):
        for extra in ({'SHPOOL_SESSION_NAME': ''}, {'TERM': 'xterm-256color'}):
            with self.subTest(extra=extra):
                self.assertEqual(self.run_hook('declare -F _astro_session_prompt || echo none', **extra), 'none\n')

    def test_an_existing_debug_trap_is_left_alone(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('ASTRO_') and k != 'KITTY_WINDOW_ID'}
        env.update(TERM='xterm-kitty', SHPOOL_SESSION_NAME='web-1')
        result = subprocess.run(['/bin/bash', '--noprofile', '--norc', '-ic',
                                 'trap "true" DEBUG; source "$1"; eval "$PROMPT_COMMAND"; trap -p DEBUG',
                                 'astro-hook-test', str(ROOT / 'config/astro.bash')],
                                env=env, capture_output=True, timeout=5)
        self.assertTrue(result.stdout.decode().endswith("trap -- 'true' DEBUG\n"), result.stdout)

    def test_session_hook_is_idempotent_preserves_status_and_handles_wrappers(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stub = root / 'claude'
            stub.write_text('#!/bin/sh\nexit 0\n')
            stub.chmod(0o755)
            rc = root / 'rc.bash'
            rc.write_text(
                f'source "{ROOT / "config/astro.bash"}"\n'
                f'source "{ROOT / "config/astro.bash"}"\n'
                'after_hook() { printf "RC=%s\\n" "$?"; }\n'
                'PROMPT_COMMAND+=(after_hook)\n'
                'printf "PC_LEN=%s\\n" "${#PROMPT_COMMAND[@]}"\n'
                'claude() { :; }\n'
            )
            env = {k: v for k, v in os.environ.items() if not k.startswith(('ASTRO_', 'KITTY_', 'SHPOOL_'))}
            env.update(TERM='xterm-kitty', SHPOOL_SESSION_NAME='web-1', ASTRO_SHELL_INTEGRATION='off',
                       KITTY_CONFIG_DIRECTORY=str(ROOT / 'config'),
                       PATH=f'{folder}{os.pathsep}{os.environ["PATH"]}')
            result = subprocess.run(
                ['/bin/bash', '--noprofile', '--rcfile', str(rc), '-i'],
                input='(exit 7)\nFOO=1 claude\ncommand -v claude >/dev/null\nexec claude\n',
                env=env, capture_output=True, text=True, timeout=5,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        encoded = base64.b64encode(b'claude').decode()
        self.assertIn('PC_LEN=2\n', result.stdout)
        self.assertIn('RC=7\n', result.stdout)
        self.assertEqual(result.stdout.count(f'\x1b]1337;SetUserVar=astro_agent={encoded}\x07'), 2, repr(result.stdout))



class SessionByDefaultTests(unittest.TestCase):
    def test_named_new_attaches_when_the_session_exists(self):
        listed = [{'name': 'web-ab12', 'shell_pid': 1}]
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, 'command_attach', side_effect=SystemExit(0)) as attach_existing, \
                patch.object(session, 'attach') as attach_new:
            with self.assertRaises(SystemExit):
                session.command_new('/tmp', 'web-ab12')
        attach_existing.assert_called_once_with('web-ab12')
        attach_new.assert_not_called()
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, 'attach') as attach_new:
            session.command_new('/tmp', 'other {x}')
        self.assertEqual(attach_new.call_args.args[0], 'other-x')

    def test_prune_only_takes_long_detached_sessions_idle_at_the_prompt(self):
        hour = 3600_000
        now = 100 * hour
        listed = [
            {'name': 'idle', 'status': 'Disconnected', 'last_disconnected_at_unix_ms': now - 7 * hour, 'shell_pid': 1},
            {'name': 'agent', 'status': 'Disconnected', 'last_disconnected_at_unix_ms': now - 7 * hour, 'shell_pid': 2},
            {'name': 'recent', 'status': 'Disconnected', 'last_disconnected_at_unix_ms': now - hour, 'shell_pid': 3},
            {'name': 'open', 'status': 'Attached', 'last_disconnected_at_unix_ms': now - 9 * hour, 'shell_pid': 4},
            {'name': 'never', 'status': 'Disconnected', 'started_at_unix_ms': now - 8 * hour, 'shell_pid': 5},
        ]
        with patch.object(session, 'sessions', return_value=listed), \
                patch.object(session, 'has_children', side_effect=lambda pid: pid == 2):
            self.assertEqual(session.idle_sessions(6, now), ['idle', 'never'])
        self.assertTrue(session.has_children(None))
        self.assertTrue(session.has_children(os.getpid()) in (True, False))


class AstroShellTests(unittest.TestCase):
    def run_shell(self, ssh_script=None, host='box.example', extra=None, stdin='echo PLAIN-SHELL\n'):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'kitty').mkdir()
            if host is not None:
                (root / 'kitty/astro_session_host').write_text(f'# sessions\n{host}\n')
            (root / 'bin').mkdir()
            log = root / 'ssh.log'
            if ssh_script is not None:
                ssh = root / 'bin/ssh'
                ssh.write_text('#!/bin/sh\n'
                               f'n=$(($(cat "{root}/count" 2>/dev/null || echo 0) + 1)); echo $n > "{root}/count"\n'
                               f'for a; do last=$a; done; echo "$last" >> "{log}"\n' + ssh_script)
                ssh.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if not k.startswith('ASTRO_') and k not in ('LC_ALL', 'LC_MESSAGES')}
            env.update(PATH=f'{root}/bin:{os.environ["PATH"]}', KITTY_CONFIG_DIRECTORY=str(root / 'kitty'),
                       HOME=str(root), LANG='en_US.UTF-8')
            env.update(extra or {})
            result = subprocess.run(['/bin/sh', str(ROOT / 'bin/astro-shell')], input=stdin, env=env,
                                    capture_output=True, text=True, timeout=30, cwd=folder)
            calls = log.read_text().splitlines() if log.exists() else []
            return result, calls

    def test_opt_out_and_missing_shpool_give_the_plain_login_shell(self):
        for extra, host in (({'ASTRO_SESSIONS': 'off'}, 'box.example'), ({}, None)):
            with self.subTest(extra=extra, host=host):
                result, calls = self.run_shell(host=host, extra=extra)
                self.assertIn('PLAIN-SHELL', result.stdout)
                self.assertEqual(calls, [])

    def test_unreachable_host_falls_back_to_a_local_shell(self):
        result, calls = self.run_shell('exit 255\n')
        self.assertIn('box.example unreachable', result.stdout + result.stderr)
        self.assertIn('PLAIN-SHELL', result.stdout)
        self.assertEqual(len(calls), 1)
        self.assertRegex(calls[0], r"astro-session new --dir '.*' --name '[A-Za-z0-9_.-]+-[0-9a-f]+'$")

    def test_dropped_connection_reattaches_the_same_session(self):
        # First connection lasts 8 s and drops, the second attempt fails, the third works.
        script = 'case $n in 1) sleep 8; exit 255 ;; 2) exit 255 ;; *) exit 0 ;; esac\n'
        result, calls = self.run_shell(script)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(calls), 3)
        name = calls[0].rsplit("--name '", 1)[1].rstrip("'")
        self.assertEqual(calls[1:], [f'"$HOME"/.local/bin/astro-session attach -- \'{name}\''] * 2)
        self.assertIn('reconnecting', result.stdout)

    def test_connect_timeout_falls_back_to_plain_shell_instead_of_looping(self):
        result, calls = self.run_shell('sleep 5; exit 255\n')
        self.assertEqual(len(calls), 1)
        self.assertIn('box.example unreachable', result.stdout + result.stderr)
        self.assertIn('PLAIN-SHELL', result.stdout)

    def test_non_ascii_directory_sanitizes_name_without_leading_dash(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            umlaut = root / 'Öffentlich'
            umlaut.mkdir()
            (root / 'kitty').mkdir()
            (root / 'kitty/astro_session_host').write_text('box.example\n')
            (root / 'bin').mkdir()
            log = root / 'ssh.log'
            ssh = root / 'bin/ssh'
            ssh.write_text(f'#!/bin/sh\nfor a; do last=$a; done; echo "$last" >> "{log}"\nexit 0\n')
            ssh.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if not k.startswith('ASTRO_') and k not in ('LC_ALL', 'LC_MESSAGES')}
            env.update(PATH=f'{root}/bin:{os.environ["PATH"]}', KITTY_CONFIG_DIRECTORY=str(root / 'kitty'),
                       HOME=str(root), LANG='en_US.UTF-8')
            result = subprocess.run(['/bin/sh', str(ROOT / 'bin/astro-shell')], env=env,
                                    capture_output=True, text=True, timeout=10, cwd=umlaut)
            self.assertEqual(result.returncode, 0, result.stderr)
            call = log.read_text().strip()
            name = call.rsplit("--name '", 1)[1].rstrip("'")
            self.assertFalse(name.startswith('-'), repr(name))
            self.assertRegex(name, r'^ffentlich-[0-9a-f]+$')

    def test_session_exit_status_closes_the_pane(self):
        result, calls = self.run_shell('exit 3\n')
        self.assertEqual(result.returncode, 3)
        self.assertNotIn('PLAIN-SHELL', result.stdout)


if __name__ == '__main__':
    unittest.main()
