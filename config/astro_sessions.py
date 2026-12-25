# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a pane on a persistent session (astro-session + shpool).

`new` starts a session, `pick` lets you choose one to pick up. Sessions live on
the host named in astro_session_host next to kitty.conf (an ssh destination),
or on this machine when that file is missing, empty or names this machine. The
pane closes when you close it, the session keeps running.
"""
import os
import shlex
import shutil
import socket
from pathlib import Path

from kittens.tui.handler import result_handler

HOST_FILE = 'astro_session_host'
REMOTE_PROGRAM = '"$HOME"/.local/bin/astro-session'


def session_host() -> str | None:
    """Return the ssh destination that holds the sessions, None for this machine."""
    from kitty.constants import config_dir

    try:
        lines = Path(config_dir, HOST_FILE).read_text().splitlines()
    except OSError:
        return None
    host = next((line.strip() for line in lines if line.strip() and not line.lstrip().startswith('#')), '')
    names = {'', 'localhost', socket.gethostname(), socket.gethostname().split('.')[0]}
    return None if host in names else host


def local_program() -> str:
    return shutil.which('astro-session') or str(Path.home() / '.local/bin/astro-session')


def session_command(action: str, host: str | None, directory: str | None,
                    name: str | None = None) -> list[str]:
    arguments = [action]
    if action == 'new' and directory:
        # Both machines share the ~/github layout; elsewhere the session
        # starts in the remote home directory.
        arguments += ['--dir', directory]
    if action == 'new' and name:
        arguments += ['--name', name]
    if host is None:
        return [local_program(), *arguments]
    remote = ' '.join([REMOTE_PROGRAM, *map(shlex.quote, arguments)])
    return ['ssh', '-t', '--', host, remote]


def main(args: list[str]) -> None:
    pass


@result_handler(no_ui=True)
def handle_result(args, answer, target_window_id, boss):
    from kitty.launch import launch, parse_launch_args

    window = boss.window_id_map.get(target_window_id) or boss.active_window
    action = args[1] if len(args) > 1 else 'new'
    if action not in ('new', 'pick'):
        boss.show_error('Astro sessions', f'Unknown action: {action}')
        return
    host = session_host()
    directory = getattr(window, 'cwd_of_child', None) if window is not None else None
    command = session_command(action, host, directory if directory and os.path.isabs(directory) else None)
    spec = parse_launch_args(['--type=window', '--cwd=current', '--', *command])
    launch(boss, spec.opts, spec.args, target_tab=window.tabref() if window is not None else None)
