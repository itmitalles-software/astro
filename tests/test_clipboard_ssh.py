# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'config' / f'{name}.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pane(*cmdline):
    return types.SimpleNamespace(
        child=types.SimpleNamespace(foreground_processes=[{'cmdline': list(cmdline)}]),
        send_key=MagicMock(), mouse_handle_click=MagicMock(), paste_with_actions=MagicMock(),
    )


class SshCommandTests(unittest.TestCase):
    def test_upload_connects_like_the_running_client(self):
        module = load('astro_clipboard')
        for cmdline, expected in [
            (['ssh', 'base'], ['--', 'base']),
            (['ssh', '-t', 'base', 'tmux', 'attach'], ['--', 'base']),
            (['ssh', '-p', '2222', '-i', 'key', 'me@host'], ['-p', '2222', '-i', 'key', '--', 'me@host']),
            (['ssh', '-p2222', '-L', '1:a:2', '-v', 'host', 'ls', '-l'], ['-p', '2222', '--', 'host']),
            (['ssh', '-4Atp', '22', 'host'], ['-4', '-p', '22', '--', 'host']),
            (['ssh', '-J', 'a,b', '-lroot', '--', 'host'], ['-J', 'a,b', '-l', 'root', '--', 'host']),
        ]:
            self.assertEqual(module.ssh_connection_args(cmdline), expected, cmdline)

    def test_clients_without_a_destination_have_no_upload(self):
        module = load('astro_clipboard')
        for cmdline in (['ssh'], ['ssh', '-N'], ['ssh', '-p'], ['ssh', '--']):
            self.assertIsNone(module.ssh_upload_command(cmdline), cmdline)

    def test_upload_options_win_over_the_ssh_config(self):
        module = load('astro_clipboard')
        command = module.ssh_upload_command(['/usr/bin/ssh', '-o', 'RequestTTY=yes', 'host'])
        self.assertEqual(command[0], '/usr/bin/ssh')
        self.assertLess(command.index('RequestTTY=no'), command.index('RequestTTY=yes'))
        for option in ('BatchMode=yes', 'ClearAllForwardings=yes', 'PermitLocalCommand=no', 'RemoteCommand=none'):
            self.assertLess(command.index(option), command.index('--'))
        self.assertTrue(command[-1].startswith('sh -c '))

    def test_upload_image_kills_pg_cleans_up_rejects_control_chars_and_stale_ssh(self):
        import signal
        module = load('astro_clipboard')
        callbacks = []
        removed = []

        def fake_add_timer(fn, interval, repeat):
            callbacks.append(fn)
            return 77

        def fake_remove_timer(tid):
            removed.append(tid)

        # 1. Timeout kills process group and removes timer + local file.
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / 'shot.png'
            img.write_bytes(b'\x89PNG')
            proc = MagicMock(pid=54321)
            proc.poll.return_value = None
            proc.wait.return_value = -signal.SIGKILL
            boss = MagicMock(window_id_map={})
            with patch('kitty.fast_data_types.add_timer', side_effect=fake_add_timer), \
                    patch('kitty.fast_data_types.remove_timer', side_effect=fake_remove_timer), \
                    patch.object(module.subprocess, 'Popen', return_value=proc), \
                    patch.object(module.os, 'killpg') as killpg, \
                    patch.object(module, 'UPLOAD_TIMEOUT_SECONDS', -1):
                module.upload_image(boss, 1, str(img), ['ssh', 'host'])
                callbacks.pop()(77)
            killpg.assert_called_once_with(54321, signal.SIGKILL)
            self.assertEqual(removed, [77])
            self.assertFalse(img.exists())
            boss.show_error.assert_called_once()

        # 2. Control characters and unsupported extensions in remote path are rejected.
        self.assertFalse(module._is_safe_remote_path('/tmp/a\x1b[31mb.png'))
        self.assertFalse(module._is_safe_remote_path('/tmp/a\nb.png'))
        self.assertFalse(module._is_safe_remote_path('/tmp/a.txt'))
        self.assertTrue(module._is_safe_remote_path('/home/u/.cache/astro/clipboard/screenshot-abc.png'))
        self.assertTrue(module._is_safe_remote_path('/home/u/.cache/astro/clipboard/screenshot-abc.jpg'))
        self.assertTrue(module._is_safe_remote_path('/home/u/.cache/astro/clipboard/screenshot-abc.webp'))
        self.assertTrue(module._is_safe_remote_path('/home/u/.cache/astro/clipboard/file-abc.pdf'))
        self.assertFalse(module._is_safe_remote_path('/home/u/.cache/astro/clipboard/file-abc.bad!'))

        # 3. Finished upload refuses to paste if SSH exited or changed, and clears uploading state.
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / 'shot.jpg'
            img.write_bytes(b'\xff\xd8\xff')
            removed.clear()

            def fake_popen(cmd, stdin, stdout, stderr, start_new_session):
                stdout.write(b'/home/u/.cache/astro/clipboard/screenshot-1.jpg\n')
                stdout.flush()
                p = MagicMock(pid=111)
                p.poll.return_value = 0
                return p

            tab = MagicMock()
            window = pane('bash')
            window.tabref = lambda: tab
            state = {'uploading': set()}
            boss = MagicMock(window_id_map={1: window}, _kitty_pane_buttons_state_v1=state)
            with patch('kitty.fast_data_types.add_timer', side_effect=fake_add_timer), \
                    patch('kitty.fast_data_types.remove_timer', side_effect=fake_remove_timer), \
                    patch.object(module.subprocess, 'Popen', side_effect=fake_popen):
                module.upload_image(boss, 1, str(img), ['ssh', 'host'], ssh_cmdline=['ssh', 'host'])
                self.assertIn(1, state['uploading'])
                callbacks.pop()(77)
            self.assertNotIn(1, state['uploading'])
            self.assertEqual(tab.update_window_title_bars.call_count, 2)
            self.assertEqual(removed, [77])
            self.assertFalse(img.exists())
            window.paste_with_actions.assert_not_called()
            boss.show_error.assert_called_once()

    def test_is_german_works_without_astro_meta_module(self):
        module = load('astro_clipboard')
        with tempfile.TemporaryDirectory() as cfg:
            Path(cfg, 'pane_controls_lang').write_text('de\n')
            with patch.object(module, '_META', None), patch('kitty.constants.config_dir', cfg), \
                    patch.dict(os.environ, LC_ALL='en_US.UTF-8'):
                self.assertTrue(module._is_german())

    def test_file_ref_upload_never_deletes_local_file(self):
        module = load('astro_clipboard')
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'notes.log'
            source.write_text('hello log')
            window = pane('ssh', 'base')
            boss = MagicMock(window_id_map={42: window})
            with patch.object(module, 'upload_image') as upload:
                module.handle_result(['astro_clipboard.py', 'ssh-upload'], f'file:{source}', 42, boss)
            self.assertTrue(source.exists())
            self.assertFalse(upload.call_args.kwargs['unlink_local'])
            self.assertIn('file-', upload.call_args.args[3][-1])

            local_window = pane('bash')
            boss.window_id_map = {42: local_window}
            module.handle_result([], f'file:{source}', 42, boss)
            local_window.paste_with_actions.assert_called_once()
            self.assertTrue(source.exists())

    def test_report_upload_failure_honors_pane_controls_lang(self):
        module = load('astro_clipboard')
        with tempfile.TemporaryDirectory() as cfg:
            Path(cfg, 'pane_controls_lang').write_text('en\n')
            boss = MagicMock()
            with patch('kitty.constants.config_dir', cfg), patch.dict(os.environ, LC_ALL='de_DE.UTF-8'):
                module.report_upload_failure(boss, 'boom')
            boss.show_error.assert_called_once_with('Image not pasted', 'Upload over SSH failed: boom')
            Path(cfg, 'pane_controls_lang').write_text('de\n')
            boss.reset_mock()
            with patch('kitty.constants.config_dir', cfg), patch.dict(os.environ, LC_ALL='en_US.UTF-8'):
                module.report_upload_failure(boss, 'boom')
            boss.show_error.assert_called_once_with('Bild nicht eingefügt', 'Upload über SSH fehlgeschlagen: boom')


class RemoteSaveTests(unittest.TestCase):
    def save(self, home, data, suffix='.png'):
        env = {'HOME': home, 'PATH': os.environ['PATH']}
        script = load('astro_clipboard').remote_save_script(suffix)
        return subprocess.run(['sh', '-c', script], input=data, env=env,
                              capture_output=True, check=True).stdout.decode().strip()

    def test_image_is_stored_privately_and_reported(self):
        with tempfile.TemporaryDirectory() as home:
            cache = Path(home) / '.cache/astro/clipboard'
            cache.mkdir(parents=True)
            cache.chmod(0o755)
            for suffix, payload in (('.png', b'\x89PNG data'), ('.jpg', b'\xff\xd8\xffdata'), ('.webp', b'RIFFdataWEBP')):
                path = Path(self.save(home, payload, suffix))
                self.assertEqual(path.parent, cache)
                self.assertEqual(path.suffix, suffix)
                self.assertEqual(path.read_bytes(), payload)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)

    def test_only_old_or_excess_regular_files_are_pruned(self):
        with tempfile.TemporaryDirectory() as home:
            cache = Path(home) / '.cache/astro/clipboard'
            cache.mkdir(parents=True)
            archive = Path(home) / 'archive.png'
            archive.touch()
            linked = cache / 'screenshot-linked.png'
            linked.symlink_to(archive)
            os.utime(linked, (1, 1), follow_symlinks=False)
            aged = cache / 'screenshot-aged.jpg'
            aged.touch()
            os.utime(aged, (1, 1))
            for index in range(55):
                ext = ('.png', '.jpg', '.webp')[index % 3]
                (cache / f'screenshot-{index:02}{ext}').touch()
            self.save(home, b'new', '.webp')
            self.assertTrue(linked.is_symlink())
            self.assertFalse(aged.exists())
            regular = [path for path in cache.iterdir() if not path.is_symlink()]
            self.assertEqual(len(regular), 50)


class GestureTests(unittest.TestCase):
    def setUp(self):
        self.module = load('astro_remote')
        self.boss = MagicMock()
        self.boss.clipboard.get_available_mime_types_for_paste.return_value = ['text/plain']

    def press(self, window, gesture):
        self.boss.window_id_map = {7: window}
        self.module.handle_result(['astro_remote.py', gesture], None, 7, self.boss)

    def test_links_open_only_inside_an_ssh_client(self):
        remote, local = pane('/usr/bin/ssh', 'base'), pane('claude')
        self.press(remote, 'open-link')
        self.press(local, 'open-link')
        remote.mouse_handle_click.assert_called_once_with('link')
        local.mouse_handle_click.assert_not_called()

    def test_ctrl_v_uploads_only_an_image_over_ssh(self):
        remote, local = pane('ssh', 'base'), pane('bash')
        self.press(remote, 'ctrl+v')
        remote.send_key.assert_called_once_with('ctrl+v')
        self.boss.clipboard.get_available_mime_types_for_paste.return_value = ['image/png']
        self.press(local, 'ctrl+v')
        local.send_key.assert_called_once_with('ctrl+v')
        self.boss.run_kitten_with_metadata.assert_not_called()
        remote.send_key.reset_mock()
        self.press(remote, 'ctrl+v')
        remote.send_key.assert_not_called()
        self.boss.run_kitten_with_metadata.assert_called_once_with('astro_clipboard.py', args=('ssh-upload',), window=remote)

    def test_ctrl_shift_v_stays_native_unless_uploading(self):
        self.press(pane('ssh', 'base'), 'ctrl+shift+v')
        self.press(pane('bash'), 'ctrl+shift+v')
        self.assertEqual(self.boss.paste_from_clipboard.call_count, 2)
        self.boss.clipboard.get_available_mime_types_for_paste.return_value = ['image/png']
        self.press(pane('ssh', 'base'), 'ctrl+shift+v')
        self.assertEqual(self.boss.paste_from_clipboard.call_count, 2)
        self.boss.run_kitten_with_metadata.assert_called_once()

    def test_clipboard_has_image_accepts_jpeg_and_webp(self):
        for mime, expected in (('image/png', True), ('image/jpeg', True), ('image/webp', True), ('text/plain', False)):
            self.boss.clipboard.get_available_mime_types_for_paste.return_value = [mime]
            self.assertEqual(self.module.clipboard_has_image(self.boss), expected)

    def test_clipboard_has_local_file_only_for_single_file_uri(self):
        self.boss.clipboard.get_available_mime_types_for_paste.return_value = ['text/uri-list']
        self.boss.clipboard.get_mime_data.return_value = b'file:///tmp/report.pdf\r\n'
        self.assertTrue(self.module.clipboard_has_local_file(self.boss))
        self.boss.clipboard.get_mime_data.return_value = b'https://example.com/a.pdf\n'
        self.assertFalse(self.module.clipboard_has_local_file(self.boss))
        self.boss.clipboard.get_mime_data.return_value = b'file:///tmp/a\nfile:///tmp/b\n'
        self.assertFalse(self.module.clipboard_has_local_file(self.boss))


if __name__ == '__main__':
    unittest.main()
