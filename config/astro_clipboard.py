# SPDX-License-Identifier: GPL-3.0-or-later
"""Paste clipboard screenshots as private files without changing the clipboard.

In a pane running an ssh client the file is uploaded over a second connection
with the same options, so the pasted path exists where the remote program runs.
"""
import importlib.util
import os
from pathlib import Path
import re
import select
import shlex
import signal
import subprocess
import tempfile
import time
from urllib.parse import unquote, urlsplit

from kittens.tui.handler import result_handler

MAX_IMAGE_BYTES = 64 * 1024 * 1024
MAX_SAVED_IMAGES = 50
MAX_IMAGE_AGE_SECONDS = 7 * 86400
UPLOAD_TIMEOUT_SECONDS = 30
UPLOAD_POLL_SECONDS = 0.05
UPLOAD_PREFIXES = ('screenshot', 'file')
SAFE_FILE_SUFFIX = re.compile(r'^\.[A-Za-z0-9]{1,10}$')

IMAGE_FORMATS = (
    ('image/png', '.png', lambda data: data.startswith(b'\x89PNG\r\n\x1a\n')),
    ('image/jpeg', '.jpg', lambda data: data.startswith(b'\xff\xd8\xff')),
    ('image/webp', '.webp', lambda data: len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP'),
)
IMAGE_SUFFIXES = tuple(suffix for _, suffix, _ in IMAGE_FORMATS)

# Options that decide where and how ssh connects. Everything else, such as
# port forwards, must not be repeated by the upload connection.
SSH_CONNECTION_OPTIONS = frozenset('BbcFiJlmoPpS')
SSH_VALUE_OPTIONS = SSH_CONNECTION_OPTIONS | frozenset('DEeILOQRWw')
SSH_CONNECTION_FLAGS = frozenset('46')
# ssh keeps the first value of an option, so these win over the user's config.
SSH_UPLOAD_OPTIONS = ('-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5', '-o', 'ClearAllForwardings=yes',
                      '-o', 'PermitLocalCommand=no', '-o', 'RemoteCommand=none', '-o', 'RequestTTY=no')


def _load_meta():
    # kitty exec()s a kitten without defining __file__; the code object still
    # carries the path of this file.
    path = Path(_load_meta.__code__.co_filename).resolve().with_name('astro_meta.py')
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location('astro_meta', path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_META = _load_meta()


def remote_save_script(suffix: str = '.png', prefix: str = 'screenshot') -> str:
    """POSIX sh: same private directory and limits as the local cache."""
    if prefix not in UPLOAD_PREFIXES:
        raise ValueError(f'Unsupported upload prefix: {prefix}')
    if prefix == 'screenshot':
        if suffix not in IMAGE_SUFFIXES:
            raise ValueError(f'Unsupported image suffix: {suffix}')
        safe_suffix = suffix
    else:
        safe_suffix = suffix.lower() if SAFE_FILE_SUFFIX.fullmatch(suffix) else '.bin'
    parts = [f'-name "screenshot-*{ext}"' for ext in IMAGE_SUFFIXES] + ['-name "file-*"']
    name_expr = ' -o '.join(parts)
    return (
        'umask 077; dir="${XDG_CACHE_HOME:-$HOME/.cache}/astro/clipboard"; mkdir -p "$dir" || exit; chmod 700 "$dir" || exit; '
        f'file=$(mktemp "$dir/{prefix}-XXXXXXXXXX") || exit; '
        f'if ! cat >"$file" || ! mv "$file" "$file{safe_suffix}"; then rm -f "$file"; exit 1; fi; '
        f'saved() {{ find "$dir" -maxdepth 1 -type f \\( {name_expr} \\) "$@"; }}; '
        f'saved -mtime +{MAX_IMAGE_AGE_SECONDS // 86400} -exec rm -f {{}} +; '
        f'saved -exec ls -1t -- {{}} + | tail -n +{MAX_SAVED_IMAGES + 1} | '
        'while IFS= read -r old; do rm -f "$old"; done; '
        f'printf "%s\\n" "$file{safe_suffix}"'
    )


# Backwards-compatible constant for PNG uploads.
REMOTE_SAVE_SCRIPT = remote_save_script('.png')


def _prune_clipboard_cache(cache: Path, keep: Path | None = None) -> None:
    """Keep up to MAX_SAVED_IMAGES recent regular screenshot/file uploads for 7 days."""
    import stat

    cutoff_ns = (time.time() - MAX_IMAGE_AGE_SECONDS) * 1_000_000_000
    entries: list[tuple[int, str, Path]] = []
    try:
        with os.scandir(cache) as it:
            for entry in it:
                is_shot = entry.name.startswith('screenshot-') and entry.name.endswith(IMAGE_SUFFIXES)
                is_file = entry.name.startswith('file-')
                if not (is_shot or is_file):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode):
                    entries.append((st.st_mtime_ns, entry.name, Path(entry.path)))
    except OSError:
        return
    entries.sort(reverse=True)
    for index, (mtime_ns, _, path) in enumerate(entries):
        if keep is not None and path == keep:
            continue
        if index >= MAX_SAVED_IMAGES or mtime_ns < cutoff_ns:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def read_bounded(command: list[str], limit: int, timeout: float) -> bytes:
    """Bound clipboard output while reading, not after buffering the whole image."""
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    assert process.stdout is not None
    deadline = time.monotonic() + timeout
    data = bytearray()
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([process.stdout], [], [], remaining)[0]:
                raise subprocess.TimeoutExpired(command, timeout)
            chunk = os.read(process.stdout.fileno(), min(65536, limit - len(data) + 1))
            if not chunk:
                status = process.wait(timeout=max(0, deadline - time.monotonic()))
                if status:
                    raise subprocess.CalledProcessError(status, command)
                return bytes(data)
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError('Clipboard output exceeds the size limit')
    finally:
        process.stdout.close()
        try:
            # start_new_session makes this PID the private process-group ID.
            # Its descendants may retain stdout after the leader has exited.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        finally:
            process.wait(timeout=1)


def clipboard_image() -> str:
    """Return a saved PNG/JPEG/WebP path, or an empty string for native text fallback."""
    backends = []
    if os.environ.get('WAYLAND_DISPLAY'):
        backends.append((['wl-paste', '--list-types'],
                         lambda mime: ['wl-paste', '--no-newline', '--type', mime]))
        if os.environ.get('DISPLAY'):
            backends.append((['xclip', '-selection', 'clipboard', '-out', '-target', 'TARGETS'],
                             lambda mime: ['xclip', '-selection', 'clipboard', '-out', '-target', mime]))
    else:
        backends.append((['xclip', '-selection', 'clipboard', '-out', '-target', 'TARGETS'],
                         lambda mime: ['xclip', '-selection', 'clipboard', '-out', '-target', mime]))
    saved = None
    try:
        types = None
        image_cmd_for = None
        for index, (types_cmd, candidate_builder) in enumerate(backends):
            try:
                types = read_bounded(types_cmd, 64 * 1024, 2)
                image_cmd_for = candidate_builder
                break
            except FileNotFoundError:
                if index + 1 == len(backends):
                    raise
        assert types is not None and image_cmd_for is not None
        available = set(types.splitlines())
        selected = next(
            ((mime, suffix, valid) for mime, suffix, valid in IMAGE_FORMATS if mime.encode('ascii') in available),
            None,
        )
        if selected is None:
            return ''
        mime, suffix, is_valid = selected
        data = read_bounded(image_cmd_for(mime), MAX_IMAGE_BYTES, 5)
        if not is_valid(data):
            return ''
        cache = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'astro' / 'clipboard'
        cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        cache.chmod(0o700)
        # Unique files must survive subsequent copies and the kitten process.
        with tempfile.NamedTemporaryFile(prefix='screenshot-', suffix=suffix, dir=cache, delete=False) as image:
            saved = Path(image.name)
            image.write(data)
        # Closing/flushing the file must succeed before handing its path to a CLI.
        resolved = str(saved.resolve())
        _prune_clipboard_cache(cache, keep=saved)
        return resolved
    except (OSError, ValueError, subprocess.SubprocessError):
        if saved is not None:
            try:
                saved.unlink(missing_ok=True)
            except OSError:
                pass
        return ''


def ssh_connection_args(cmdline: list[str]) -> list[str] | None:
    """Return the options and destination of an ssh client command line."""
    connection: list[str] = []
    arguments = iter(cmdline[1:])
    for argument in arguments:
        if argument == '--':
            argument = next(arguments, '')
        elif argument.startswith('-') and len(argument) > 1:
            letters = argument[1:]
            for index, letter in enumerate(letters):
                if letter in SSH_VALUE_OPTIONS:
                    value = letters[index + 1:] or next(arguments, None)
                    if value is None:
                        return None
                    if letter in SSH_CONNECTION_OPTIONS:
                        connection += [f'-{letter}', value]
                    break
                if letter in SSH_CONNECTION_FLAGS:
                    connection.append(f'-{letter}')
            continue
        return connection + ['--', argument] if argument else None
    return None


def parse_single_file_uri(raw: bytes) -> str:
    """Return a validated regular local file path from a single-entry text/uri-list."""
    import stat

    lines = [
        line.strip()
        for line in raw.decode('utf-8', errors='replace').splitlines()
        if line.strip() and not line.lstrip().startswith('#')
    ]
    if len(lines) != 1:
        return ''
    parsed = urlsplit(lines[0])
    if parsed.scheme != 'file' or parsed.netloc not in ('', 'localhost'):
        return ''
    path_str = unquote(parsed.path)
    if not path_str.startswith('/') or '\x00' in path_str:
        return ''
    try:
        st = os.lstat(path_str)
    except OSError:
        return ''
    if not stat.S_ISREG(st.st_mode) or st.st_size <= 0 or st.st_size > MAX_IMAGE_BYTES:
        return ''
    return str(Path(path_str).resolve())


def clipboard_payload() -> str:
    """Return a saved screenshot path, 'file:<path>' for a single copied file, or ''."""
    image = clipboard_image()
    if image:
        return image
    backends = []
    if os.environ.get('WAYLAND_DISPLAY'):
        backends.append((['wl-paste', '--list-types'],
                         ['wl-paste', '--no-newline', '--type', 'text/uri-list']))
        if os.environ.get('DISPLAY'):
            backends.append((['xclip', '-selection', 'clipboard', '-out', '-target', 'TARGETS'],
                             ['xclip', '-selection', 'clipboard', '-out', '-target', 'text/uri-list']))
    else:
        backends.append((['xclip', '-selection', 'clipboard', '-out', '-target', 'TARGETS'],
                         ['xclip', '-selection', 'clipboard', '-out', '-target', 'text/uri-list']))
    try:
        for index, (types_cmd, uri_cmd) in enumerate(backends):
            try:
                types = read_bounded(types_cmd, 64 * 1024, 2)
                if b'text/uri-list' not in types.splitlines():
                    return ''
                raw = read_bounded(uri_cmd, 64 * 1024, 2)
                path = parse_single_file_uri(raw)
                return f'file:{path}' if path else ''
            except FileNotFoundError:
                if index + 1 == len(backends):
                    return ''
    except (OSError, ValueError, subprocess.SubprocessError):
        return ''
    return ''


def ssh_upload_command(cmdline: list[str], suffix: str = '.png', prefix: str = 'screenshot') -> list[str] | None:
    """Build the command that stores stdin next to the remote program."""
    connection = ssh_connection_args(cmdline)
    if connection is None:
        return None
    script = remote_save_script(suffix, prefix=prefix)
    return [cmdline[0], *SSH_UPLOAD_OPTIONS, *connection, 'sh -c ' + shlex.quote(script)]


def window_ssh_cmdline(window) -> list[str] | None:
    """Return the command line of the ssh client running in the pane, if any."""
    for process in window.child.foreground_processes:
        cmdline = process.get('cmdline') or []
        if cmdline and Path(cmdline[0]).name == 'ssh':
            return list(cmdline)
    return None


def _is_german() -> bool:
    config_dir = None
    try:
        from kitty.constants import config_dir as kitty_config_dir

        config_dir = kitty_config_dir
    except Exception:
        pass
    if _META is not None:
        return _META.language(config_dir) == 'de'
    if config_dir is not None:
        try:
            chosen = (Path(config_dir) / 'pane_controls_lang').read_text().strip().lower()
            if chosen in ('de', 'en'):
                return chosen == 'de'
        except Exception:
            pass
    locale = os.environ.get('LC_ALL') or os.environ.get('LC_MESSAGES') or os.environ.get('LANG', '')
    return locale.lower().startswith('de')


def _is_safe_remote_path(remote: str) -> bool:
    if not remote.startswith('/'):
        return False
    if any(ord(ch) < 32 or ord(ch) == 127 or 0x80 <= ord(ch) <= 0x9F for ch in remote):
        return False
    name = os.path.basename(remote)
    if name.startswith('screenshot-'):
        return name.endswith(IMAGE_SUFFIXES)
    if name.startswith('file-'):
        suffix = Path(name).suffix.lower()
        return bool(SAFE_FILE_SUFFIX.fullmatch(suffix))
    return False


def _set_uploading(boss, window_id: int, active: bool) -> None:
    try:
        state = getattr(boss, '_kitty_pane_buttons_state_v1', None)
        if not isinstance(state, dict):
            return
        uploading = state.setdefault('uploading', set())
        if active:
            uploading.add(window_id)
        else:
            uploading.discard(window_id)
        window = boss.window_id_map.get(window_id)
        tab = window.tabref() if window is not None and callable(getattr(window, 'tabref', None)) else None
        if tab is not None and callable(getattr(tab, 'update_window_title_bars', None)):
            tab.update_window_title_bars()
    except Exception:
        pass


def report_upload_failure(boss, detail: str) -> None:
    german = _is_german()
    title = 'Bild nicht eingefügt' if german else 'Image not pasted'
    text = 'Upload über SSH fehlgeschlagen' if german else 'Upload over SSH failed'
    boss.show_error(title, f'{text}: {detail}' if detail else text)


def upload_image(boss, window_id: int, image_path: str, command: list[str],
                 ssh_cmdline: list[str] | None = None, unlink_local: bool = True) -> None:
    """Upload without blocking kitty, then paste the remote path."""
    from kitty.fast_data_types import add_timer, remove_timer

    local = Path(image_path)
    output = tempfile.TemporaryFile()
    errors = tempfile.TemporaryFile()
    try:
        with local.open('rb') as image:
            process = subprocess.Popen(command, stdin=image, stdout=output, stderr=errors, start_new_session=True)
    except OSError as error:
        output.close()
        errors.close()
        if unlink_local:
            local.unlink(missing_ok=True)
        report_upload_failure(boss, str(error))
        return
    _set_uploading(boss, window_id, True)
    deadline = time.monotonic() + UPLOAD_TIMEOUT_SECONDS

    def poll(timer_id: int) -> None:
        status = process.poll()
        if status is None and time.monotonic() < deadline:
            return
        try:
            if status is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    status = process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    status = -signal.SIGKILL
            output.seek(0)
            errors.seek(0)
            lines = output.read(4096).decode(errors='replace').strip().splitlines()
            detail = errors.read(4096).decode(errors='replace').strip()
        finally:
            remove_timer(timer_id)
            output.close()
            errors.close()
            if unlink_local:
                local.unlink(missing_ok=True)
            _set_uploading(boss, window_id, False)
        remote = lines[-1] if lines else ''
        if status != 0 or not _is_safe_remote_path(remote):
            report_upload_failure(boss, detail.splitlines()[-1] if detail else f'exit {status}')
            return
        window = boss.window_id_map.get(window_id)
        if window is None:
            return
        if ssh_cmdline is not None and window_ssh_cmdline(window) != ssh_cmdline:
            reason = 'SSH-Sitzung vor Upload-Ende beendet' if _is_german() else 'SSH session ended before upload finished'
            report_upload_failure(boss, reason)
            return
        window.paste_with_actions(shlex.quote(remote) + ' ')

    add_timer(poll, UPLOAD_POLL_SECONDS, True)


def main(args: list[str]) -> str:
    return clipboard_payload()


@result_handler()
def handle_result(args, image_path, target_window_id, boss):
    window = boss.window_id_map.get(target_window_id)
    if window is None:
        return
    if image_path:
        is_file_ref = image_path.startswith('file:')
        actual_path = image_path[5:] if is_file_ref else image_path
        ssh_cmdline = window_ssh_cmdline(window)
        if ssh_cmdline is None:
            window.paste_with_actions(shlex.quote(actual_path) + ' ')
            return
        raw_suffix = Path(actual_path).suffix.lower()
        if is_file_ref:
            suffix = raw_suffix if SAFE_FILE_SUFFIX.fullmatch(raw_suffix) else '.bin'
            command = ssh_upload_command(ssh_cmdline, suffix=suffix, prefix='file')
        else:
            suffix = raw_suffix if raw_suffix in IMAGE_SUFFIXES else '.png'
            command = ssh_upload_command(ssh_cmdline, suffix=suffix, prefix='screenshot')
        if command is None:
            if not is_file_ref:
                Path(actual_path).unlink(missing_ok=True)
            report_upload_failure(boss, ' '.join(ssh_cmdline))
            return
        upload_image(boss, target_window_id, actual_path, command, ssh_cmdline=ssh_cmdline, unlink_local=not is_file_ref)
    elif args and 'ssh-upload' in args[1:]:
        reason = 'Zwischenablage-Bild nicht verfügbar' if _is_german() else 'clipboard image unavailable'
        report_upload_failure(boss, reason)
    else:
        # Target the clicked pane, not whichever pane is now active.
        from kitty.clipboard import get_clipboard_string
        text = get_clipboard_string()
        if text:
            window.paste_with_actions(text)
