# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class ClipboardTests(unittest.TestCase):
    def test_png_is_saved_privately_without_changing_clipboard(self):
        spec = importlib.util.spec_from_file_location('astro_clipboard', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.origin is not None and spec.loader is not None
        self.assertTrue(Path(spec.origin).exists(), 'image paste kitten is missing')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        png = b'\x89PNG\r\n\x1a\n' + b'test clipboard image'
        calls = []

        def run(args, limit, timeout):
            calls.append(args)
            return b'image/png\ntext/plain\n' if '--list-types' in args else png

        with tempfile.TemporaryDirectory() as cache, patch.dict(os.environ, XDG_CACHE_HOME=cache, WAYLAND_DISPLAY='wayland-0'), patch.object(module, 'read_bounded', side_effect=run):
            result = module.clipboard_image()
            self.assertEqual(Path(result).read_bytes(), png)
            self.assertEqual(Path(result).stat().st_mode & 0o777, 0o600)
            self.assertEqual(Path(result).parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(len(calls), 2)
            self.assertTrue(all(args[0] == 'wl-paste' for args in calls))

    def test_text_empty_invalid_and_failed_clipboards_do_not_create_files(self):
        spec = importlib.util.spec_from_file_location('astro_clipboard', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for types, data, error in [(b'text/plain\n', b'', None), (b'image/png\n', b'', None), (b'image/png\n', b'not png', None), (b'', b'', FileNotFoundError()), (b'', b'', subprocess.TimeoutExpired('wl-paste', 2))]:
            with self.subTest(types=types, data=data, error=error), tempfile.TemporaryDirectory() as cache:
                responses = [types, data]
                with patch.dict(os.environ, XDG_CACHE_HOME=cache, WAYLAND_DISPLAY='wayland-0'), patch.object(module, 'read_bounded', side_effect=error or responses):
                    self.assertEqual(module.clipboard_image(), '')
                    self.assertEqual(list(Path(cache).iterdir()), [])

    def test_result_pastes_quoted_path_to_original_window_only(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        import shlex
        spec = importlib.util.spec_from_file_location('astro_clipboard', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        window = Mock(child=SimpleNamespace(foreground_processes=[]))
        boss = SimpleNamespace(window_id_map={42: window})
        path = "/home/example/cache dir/it's a screenshot.png"
        module.handle_result([], path, 42, boss)
        window.paste_with_actions.assert_called_once_with(shlex.quote(path) + ' ')
        module.handle_result([], path, 999, boss)
        with patch('kitty.clipboard.get_clipboard_string', return_value='plain text\n'):
            module.handle_result([], '', 42, boss)
        self.assertEqual(window.paste_with_actions.call_args.args, ('plain text\n',))

    def test_screenshot_cache_prunes_stale_and_excess_files_while_keeping_recent_ones(self):
        import time
        spec = importlib.util.spec_from_file_location('astro_clipboard', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        png = b'\x89PNG\r\n\x1a\n' + b'test clipboard image'
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / 'astro' / 'clipboard'
            cache_dir.mkdir(parents=True, mode=0o700)
            now = time.time()
            stale = cache_dir / 'screenshot-stale.png'
            stale.write_bytes(png)
            os.utime(stale, (now - 8 * 86400, now - 8 * 86400))
            for i in range(52):
                item = cache_dir / f'screenshot-{i:03d}.png'
                item.write_bytes(png)
                os.utime(item, (now - 3600 + i, now - 3600 + i))
            unrelated = cache_dir / 'notes.txt'
            unrelated.write_text('keep')
            with patch.dict(os.environ, XDG_CACHE_HOME=tmp, WAYLAND_DISPLAY='wayland-0'), patch.object(
                module, 'read_bounded', side_effect=[b'image/png\n', png]
            ):
                saved = Path(module.clipboard_image())
            self.assertTrue(saved.exists())
            self.assertFalse(stale.exists(), 'screenshots older than 7 days must be pruned')
            remaining = sorted(p.name for p in cache_dir.glob('screenshot-*.png'))
            self.assertEqual(len(remaining), module.MAX_SAVED_IMAGES)
            self.assertNotIn('screenshot-000.png', remaining)
            self.assertNotIn('screenshot-001.png', remaining)
            self.assertIn('screenshot-051.png', remaining)
            self.assertTrue(unrelated.exists())

    def test_wayland_missing_wl_paste_falls_back_to_xclip_on_xwayland(self):
        spec = importlib.util.spec_from_file_location('astro_clipboard_xwayland', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        png = b'\x89PNG\r\n\x1a\n' + b'xwayland png'
        calls = []

        def fake_read(args, limit, timeout):
            calls.append(args)
            if args[0] == 'wl-paste':
                raise FileNotFoundError('wl-paste missing')
            return b'image/png\n' if 'TARGETS' in args else png

        with tempfile.TemporaryDirectory() as cache, \
                patch.dict(os.environ, XDG_CACHE_HOME=cache, WAYLAND_DISPLAY='wayland-0', DISPLAY=':0'), \
                patch.object(module, 'read_bounded', side_effect=fake_read):
            saved = Path(module.clipboard_image())
            self.assertEqual(saved.read_bytes(), png)
        self.assertEqual(calls[0][0], 'wl-paste')
        self.assertEqual(calls[1][0], 'xclip')
        self.assertEqual(calls[2][0], 'xclip')

    def test_ssh_upload_handle_result_reports_error_instead_of_text_fallback(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        spec = importlib.util.spec_from_file_location('astro_clipboard_ssh_err', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        window = Mock(child=SimpleNamespace(foreground_processes=[]))
        boss = SimpleNamespace(window_id_map={42: window}, show_error=Mock())
        with patch('kitty.clipboard.get_clipboard_string', return_value='secret text'):
            module.handle_result(['astro_clipboard.py', 'ssh-upload'], '', 42, boss)
        boss.show_error.assert_called_once()
        window.paste_with_actions.assert_not_called()

    def test_jpeg_and_webp_magic_validation_and_png_preference(self):
        spec = importlib.util.spec_from_file_location('astro_clipboard_multi', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        jpeg = b'\xff\xd8\xff\xe0' + b'jpeg-body'
        webp = b'RIFF\x10\x00\x00\x00WEBP' + b'vp8-body'
        png = b'\x89PNG\r\n\x1a\n' + b'png-body'
        cases = [
            (b'image/jpeg\n', jpeg, '.jpg', jpeg),
            (b'image/webp\n', webp, '.webp', webp),
            (b'image/jpeg\nimage/png\n', png, '.png', png),
            (b'image/jpeg\n', b'not-jpeg', None, None),
            (b'image/webp\n', b'RIFF0000AVI ', None, None),
        ]
        for types, data, suffix, expected in cases:
            with self.subTest(types=types, suffix=suffix), tempfile.TemporaryDirectory() as cache, \
                    patch.dict(os.environ, XDG_CACHE_HOME=cache, WAYLAND_DISPLAY='wayland-0'), \
                    patch.object(module, 'read_bounded', side_effect=[types, data]):
                result = module.clipboard_image()
                if suffix is None:
                    self.assertEqual(result, '')
                    self.assertEqual(list(Path(cache).iterdir()), [])
                else:
                    saved = Path(result)
                    self.assertEqual(saved.suffix, suffix)
                    self.assertEqual(saved.read_bytes(), expected)

    def test_prune_handles_mixed_png_jpg_webp_files(self):
        import time
        spec = importlib.util.spec_from_file_location('astro_clipboard_prune', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / 'astro' / 'clipboard'
            cache_dir.mkdir(parents=True, mode=0o700)
            now = time.time()
            for i in range(52):
                ext = ('.png', '.jpg', '.webp')[i % 3]
                item = cache_dir / f'screenshot-{i:03d}{ext}'
                item.write_bytes(b'x')
                os.utime(item, (now - 3600 + i, now - 3600 + i))
            module._prune_clipboard_cache(cache_dir)
            remaining = sorted(p.name for p in cache_dir.iterdir())
            self.assertEqual(len(remaining), module.MAX_SAVED_IMAGES)
            self.assertNotIn('screenshot-000.png', remaining)
            self.assertNotIn('screenshot-001.jpg', remaining)
            self.assertIn('screenshot-002.webp', remaining)

    def test_single_file_uri_parsing_and_clipboard_payload(self):
        spec = importlib.util.spec_from_file_location('astro_clipboard_uri', ROOT / 'config/astro_clipboard.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as folder:
            real = Path(folder) / 'report file.pdf'
            real.write_bytes(b'%PDF-1.7')
            link = Path(folder) / 'sym.pdf'
            link.symlink_to(real)
            self.assertEqual(module.parse_single_file_uri(f'file://{str(real).replace(" ", "%20")}\r\n'.encode()), str(real.resolve()))
            self.assertEqual(module.parse_single_file_uri(f'file://localhost{str(real).replace(" ", "%20")}\n'.encode()), str(real.resolve()))
            self.assertEqual(module.parse_single_file_uri(b'https://example.com/a.pdf\n'), '')
            self.assertEqual(module.parse_single_file_uri(f'file://{real}\nfile://{real}\n'.encode()), '')
            self.assertEqual(module.parse_single_file_uri(f'file://{link}\n'.encode()), '')
            self.assertEqual(module.parse_single_file_uri(f'file://{folder}\n'.encode()), '')
            with patch.dict(os.environ, WAYLAND_DISPLAY='wayland-0'), \
                    patch.object(module, 'clipboard_image', return_value=''), \
                    patch.object(module, 'read_bounded', side_effect=[b'text/uri-list\n', f'file://{real}\n'.encode()]):
                self.assertEqual(module.clipboard_payload(), f'file:{real.resolve()}')


if __name__ == '__main__':
    unittest.main()
