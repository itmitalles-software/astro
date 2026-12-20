# SPDX-License-Identifier: GPL-3.0-or-later
"""astro.bash loads kitty's shell integration when kitty did not inject it."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASTRO = ROOT/'config/astro.bash'
# Stands in for kitty's own script: counts its runs and marks itself as loaded.
FAKE = ('_fake_loads=$(( ${_fake_loads:-0} + 1 ))\n'
        '_fake_value=$KITTY_SHELL_INTEGRATION\n'
        'unset KITTY_SHELL_INTEGRATION\n'
        'declare -A _ksi_prompt\n'
        '_ksi_prompt[sourced]=y\n')
REPORT = 'printf "%s|%s|%s" "${_fake_loads:-0}" "${_fake_value-}" "${KITTY_SHELL_INTEGRATION-}"'


class ShellIntegrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='astro-integration-')
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.home = self.folder/'home'
        self.home.mkdir()
        self.kitty = self.install(self.folder/'kitty')

    def install(self, kitty):
        script = kitty/'shell-integration/bash/kitty.bash'
        script.parent.mkdir(parents=True)
        script.write_text(FAKE)
        return kitty

    def environment(self, **extra):
        env = {name: value for name, value in os.environ.items()
               if not name.startswith(('KITTY_', 'ASTRO_', 'SHPOOL_'))}
        # The greeting is not under test; a greeted window skips it.
        env.update(HOME=str(self.home), TERM='xterm-kitty', KITTY_WINDOW_ID='42', ASTRO_GREETED_WINDOW='42',
                   KITTY_CONFIG_DIRECTORY=str(self.folder/'no-config'), KITTY_INSTALLATION_DIR=str(self.kitty))
        env.update(extra)
        return {name: value for name, value in env.items() if value is not None}

    def shell(self, before='', **extra):
        """Start an interactive shell as a terminal does: startup file, no command string."""
        startup = self.folder/'startup.bash'
        startup.write_text(f'{before}\nsource "{ASTRO}"\n{REPORT}\n')
        result = subprocess.run(['/bin/bash', '--noprofile', '--rcfile', str(startup), '-i'],
                                env=self.environment(**extra), stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        # A session shell also reports its agent to kitty at the first prompt.
        return result.stdout.decode().split('\x1b')[0]

    def test_shell_started_by_astro_shell_loads_the_integration_once(self):
        self.assertEqual(self.shell(), '1|enabled|')
        self.assertEqual(self.shell(before=f'source "{ASTRO}"'), '1|enabled|', 'a second source must not load it again')

    def test_configured_integration_options_are_kept(self):
        self.assertEqual(self.shell(KITTY_SHELL_INTEGRATION='no-cursor no-title'), '1|no-cursor no-title|')

    def test_session_shell_finds_astros_kitty_without_kitty_variables(self):
        self.install(self.home/'.local/kitty.app/lib/kitty')
        session = dict(KITTY_WINDOW_ID=None, KITTY_INSTALLATION_DIR=None, ASTRO_GREETED_WINDOW=None,
                       SHPOOL_SESSION_NAME='project-1a2b')
        self.assertEqual(self.shell(**session), '1|enabled|')
        self.assertEqual(self.shell(**dict(session, TERM='xterm-256color')), '0||',
                         'a session attached from another terminal stays plain')

    def test_shell_started_by_kitty_is_left_alone(self):
        # kitty's script sources the startup files while this variable exists.
        self.assertEqual(self.shell(before='kitty_bash_inject=1'), '0||')
        self.assertEqual(self.shell(before='declare -A _ksi_prompt; _ksi_prompt[sourced]=y'), '0||')

    def test_other_terminals_opt_out_and_missing_kitty_stay_plain(self):
        self.assertEqual(self.shell(KITTY_WINDOW_ID=None), '0||')
        self.assertEqual(self.shell(ASTRO_SHELL_INTEGRATION='off'), '0||')
        self.assertEqual(self.shell(KITTY_INSTALLATION_DIR=str(self.folder/'missing')), '0||')

    def test_command_shells_start_without_the_integration(self):
        result = subprocess.run(['/bin/bash', '--noprofile', '--norc', '-ic', f'source "{ASTRO}"; {REPORT}'],
                                env=self.environment(), stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(result.stdout.decode(), '0||')


if __name__ == '__main__':
    unittest.main()
