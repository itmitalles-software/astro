# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('astro_doctor', str(ROOT / 'bin/astro-doctor'))
spec = importlib.util.spec_from_loader('astro_doctor', loader)
assert spec is not None
doctor = importlib.util.module_from_spec(spec)
loader.exec_module(doctor)


class DoctorTests(unittest.TestCase):
    def test_kitty_version_and_api_checks(self):
        self.assertEqual(doctor._check_kitty_version(None, 'en')['status'], 'fail')
        with patch.object(doctor, '_run', return_value=subprocess.CompletedProcess(['kitty'], 0, 'kitty 0.49.2 created\n', '')):
            self.assertEqual(doctor._check_kitty_version('/bin/kitty', 'en')['status'], 'ok')
        with patch.object(doctor, '_run', return_value=subprocess.CompletedProcess(['kitty'], 0, 'kitty 0.48.0\n', '')):
            self.assertEqual(doctor._check_kitty_version('/bin/kitty', 'en')['status'], 'warn')
        self.assertEqual(doctor._check_kitty_apis(None, 'en')['status'], 'warn')
        with patch.object(doctor, '_run', return_value=subprocess.CompletedProcess(['kitty'], 0, '', '')):
            self.assertEqual(doctor._check_kitty_apis('/bin/kitty', 'en')['status'], 'ok')
        with patch.object(doctor, '_run', return_value=subprocess.CompletedProcess(['kitty'], 1, 'Boss.set_active_tab', '')):
            failed = doctor._check_kitty_apis('/bin/kitty', 'en')
            self.assertEqual(failed['status'], 'fail')
            self.assertIn('Boss.set_active_tab', str(failed['detail']))
        with patch.object(doctor, '_run', return_value=None):
            self.assertEqual(doctor._check_kitty_apis('/bin/kitty', 'en')['status'], 'fail')

    def test_installed_files_check_reports_missing_stale_and_synced(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / 'src'
            cfg = root / 'cfg'
            bin_dir = root / 'bin'
            data = root / 'data'
            font = data / 'fonts/astro-pane-controls/AstroPaneControls.ttf'
            for directory in (src / 'config', src / 'bin', cfg, bin_dir, font.parent):
                directory.mkdir(parents=True, exist_ok=True)
            for name in doctor.CONFIG_FILES:
                (src / 'config' / name).write_text('v1')
                (cfg / name).write_text('v1')
            for name in doctor.BIN_FILES:
                (src / 'bin' / name).write_text('#!/bin/sh\n')
                (src / 'bin' / name).chmod(0o755)
                (bin_dir / name).write_text('#!/bin/sh\n')
                (bin_dir / name).chmod(0o755)
            font.write_bytes(b'font')
            self.assertEqual(doctor._check_installed_files(cfg, bin_dir, data, src, 'en')['status'], 'ok')
            (cfg / 'astro_meta.py').write_text('old')
            stale = doctor._check_installed_files(cfg, bin_dir, data, src, 'en')
            self.assertEqual(stale['status'], 'warn')
            self.assertIn('astro_meta.py', str(stale['detail']))
            (bin_dir / 'astro-doctor').unlink()
            missing = doctor._check_installed_files(cfg, bin_dir, data, src, 'en')
            self.assertEqual(missing['status'], 'fail')
            self.assertIn('astro-doctor', str(missing['detail']))

    def test_bashrc_hook_path_clipboard_and_shpool_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rc = root / '.bashrc'
            self.assertEqual(doctor._check_bashrc_hook(rc, 'en')['status'], 'warn')
            rc.write_text('# plain\n')
            self.assertEqual(doctor._check_bashrc_hook(rc, 'en')['status'], 'warn')
            rc.write_text(f'{doctor.HOOK_BEGIN}\n{doctor.HOOK_END}\n')
            self.assertEqual(doctor._check_bashrc_hook(rc, 'en')['status'], 'ok')
            rc.write_text(f'{doctor.HOOK_BEGIN}\n')
            self.assertEqual(doctor._check_bashrc_hook(rc, 'en')['status'], 'fail')

            cfg = root / 'cfg'
            cfg.mkdir()
            with patch.object(doctor.shutil, 'which', return_value=None), \
                    patch.object(doctor.Path, 'home', return_value=root):
                self.assertEqual(doctor._check_shpool(cfg, 'en')['status'], 'warn')
                self.assertEqual(doctor._check_clipboard_tools('en')['status'], 'warn')

            def fake_which(name):
                return f'/usr/bin/{name}' if name in ('shpool', 'systemctl', 'infocmp') else None

            def fake_run(cmd, **kw):
                if cmd[0].endswith('shpool'):
                    return subprocess.CompletedProcess(cmd, 0, '{"sessions": []}', '')
                if cmd[0] == 'systemctl':
                    return subprocess.CompletedProcess(cmd, 0, 'stop\n', '')
                return subprocess.CompletedProcess(cmd, 0, '', '')

            with patch.object(doctor.shutil, 'which', side_effect=fake_which), \
                    patch.object(doctor.os, 'access', return_value=True), \
                    patch.object(doctor, '_run', side_effect=fake_run):
                res = doctor._check_shpool(cfg, 'en')
                self.assertEqual(res['status'], 'warn')
                self.assertIn('OOMPolicy=stop', str(res['detail']))

            old_ms = int((doctor.time.time() - 8 * 3600) * 1000)
            many_idle = json.dumps({'sessions': [
                {'name': f's-{i}', 'status': 'Disconnected', 'last_disconnected_at_unix_ms': old_ms, 'shell_pid': os.getpid()}
                for i in range(10)
            ]})
            fake_task = root / 'task0'
            fake_task.mkdir()
            (fake_task / 'children').write_text('')

            def fake_run_idle(cmd, **kw):
                if cmd[0].endswith('shpool'):
                    return subprocess.CompletedProcess(cmd, 0, many_idle, '')
                if cmd[0] == 'systemctl':
                    return subprocess.CompletedProcess(cmd, 0, 'continue\n', '')
                return subprocess.CompletedProcess(cmd, 0, '', '')

            real_iterdir = doctor.Path.iterdir

            def fake_iterdir(self):
                if str(self).endswith('/task'):
                    return iter([fake_task])
                return real_iterdir(self)

            with patch.object(doctor.shutil, 'which', side_effect=fake_which), \
                    patch.object(doctor.os, 'access', return_value=True), \
                    patch.object(doctor, '_run', side_effect=fake_run_idle), \
                    patch.object(doctor.Path, 'iterdir', fake_iterdir):
                res_idle = doctor._check_shpool(cfg, 'en')
                self.assertEqual(res_idle['status'], 'warn')
                self.assertIn('10 idle detached sessions', str(res_idle['detail']))
                self.assertIn('astro-session prune', str(res_idle['fix']))

    def test_main_json_and_format_report(self):
        fake_checks = [
            {'id': 'kitty_version', 'status': 'ok', 'detail': 'kitty 0.49.2', 'fix': None},
            {'id': 'installed_files', 'status': 'warn', 'detail': 'stale', 'fix': './install.sh'},
        ]
        out = io.StringIO()
        with patch.object(doctor, 'collect_checks', return_value=fake_checks), patch.object(doctor.sys, 'stdout', out):
            code = doctor.main(['--json'])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload['ok'])
        self.assertEqual(len(payload['checks']), 2)

        plain = doctor.format_report(fake_checks, use_color=False)
        self.assertIn('[OK  ] kitty_version', plain)
        self.assertIn('(fix: ./install.sh)', plain)
        self.assertNotIn('\x1b[', plain)
        colored = doctor.format_report(fake_checks, use_color=True)
        self.assertIn('\x1b[32m', colored)

        fail_checks = [{'id': 'kitty_apis', 'status': 'fail', 'detail': 'missing', 'fix': None}]
        with patch.object(doctor, 'collect_checks', return_value=fail_checks), patch.object(doctor.sys, 'stdout', io.StringIO()):
            self.assertEqual(doctor.main(['--json']), 1)


if __name__ == '__main__':
    unittest.main()
