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
                patch.object(session, 'foreground', return_value=('claude', '~')), \
                patch.object(session, 'shpool', return_value='/bin/shpool'), \
                patch.object(session, 'set_user_var') as user_var, \
                patch.object(session.os, 'execv') as execv:
            session.command_attach('web-1')
        user_var.assert_any_call('astro_session', 'web-1')
        user_var.assert_any_call('astro_agent', 'claude')
        execv.assert_called_once_with('/bin/shpool', ['/bin/shpool', 'attach', '--force', 'web-1'])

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
                         ['ssh', '-t', 'base', '"$HOME"/.local/bin/astro-session new --dir \'/home/u/x y\''])
        self.assertEqual(launcher.session_command('pick', 'base', None),
                         ['ssh', '-t', 'base', '"$HOME"/.local/bin/astro-session pick'])

    def test_kitten_opens_a_pane_next_to_the_active_one(self):
        tab = object()
        window = SimpleNamespace(cwd_of_child='/home/u/project', tabref=lambda: tab)
        boss = SimpleNamespace(window_id_map={3: window}, active_window=None, show_error=MagicMock())
        with patch.object(launcher, 'session_host', return_value='base'), \
                patch('kitty.launch.launch') as launch:
            launcher.handle_result(['astro_sessions.py', 'new'], None, 3, boss)
        _, opts, args = launch.call_args.args
        self.assertEqual(args, ['ssh', '-t', 'base', '"$HOME"/.local/bin/astro-session new --dir /home/u/project'])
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
        self.assertEqual(out, '\x1b]1337;SetUserVar=astro_agent\x07'
                              f'\x1b]1337;SetUserVar=astro_agent={encoded}\x07after\n')

    def test_only_the_first_command_after_a_prompt_counts(self):
        out = self.run_hook('claude() { :; }; eval "$PROMPT_COMMAND"; echo first; claude')
        self.assertEqual(out, '\x1b]1337;SetUserVar=astro_agent\x07first\n')

    def test_ordinary_panes_and_other_terminals_get_no_hook(self):
        for extra in ({'SHPOOL_SESSION_NAME': ''}, {'TERM': 'xterm-256color'}):
            with self.subTest(extra=extra):
                self.assertEqual(self.run_hook('declare -F _astro_session_prompt || echo none', **extra), 'none\n')

    def test_an_existing_debug_trap_is_left_alone(self):
        env = dict(os.environ, TERM='xterm-kitty', SHPOOL_SESSION_NAME='web-1')
        result = subprocess.run(['/bin/bash', '--noprofile', '--norc', '-ic',
                                 'trap "true" DEBUG; source "$1"; eval "$PROMPT_COMMAND"; trap -p DEBUG',
                                 'astro-hook-test', str(ROOT / 'config/astro.bash')],
                                env=env, capture_output=True, timeout=5)
        self.assertTrue(result.stdout.decode().endswith("trap -- 'true' DEBUG\n"), result.stdout)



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
            env = dict(os.environ, PATH=f'{root}/bin:{os.environ["PATH"]}', KITTY_CONFIG_DIRECTORY=str(root / 'kitty'),
                       HOME=str(root), LANG='en_US.UTF-8')
            env.pop('ASTRO_SESSIONS', None)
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
        # First connection lasts 6 s and drops, the second attempt fails, the third works.
        script = 'case $n in 1) sleep 6; exit 255 ;; 2) exit 255 ;; *) exit 0 ;; esac\n'
        result, calls = self.run_shell(script)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(calls), 3)
        name = calls[0].rsplit("--name '", 1)[1].rstrip("'")
        self.assertEqual(calls[1:], [f'"$HOME"/.local/bin/astro-session attach \'{name}\''] * 2)
        self.assertIn('reconnecting', result.stdout)

    def test_session_exit_status_closes_the_pane(self):
        result, calls = self.run_shell('exit 3\n')
        self.assertEqual(result.returncode, 3)
        self.assertNotIn('PLAIN-SHELL', result.stdout)


if __name__ == '__main__':
    unittest.main()
