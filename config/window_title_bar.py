# SPDX-License-Identifier: GPL-3.0-or-later
"""Astro: per-pane controls for kitty 0.49.2.

Install as window_title_bar.py with `watcher window_title_bar.py`,
`window_title_template "{custom}"`, and `window_title_bar_min_windows 1`.
Drawing and watcher entry points are native. The title mouse handler and
Window._title_bar_screen are internal APIs; verify clicks after kitty upgrades.
"""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from types import MethodType
from typing import Any

from kitty import fast_data_types as fdt


def _load_sibling(filename: str, module_name: str) -> Any:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load sibling module {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_META = _load_sibling("astro_meta.py", "astro_meta")

_STATE_ATTR = "_kitty_pane_buttons_state_v1"
_BUTTON_RIGHT_MARGIN_CELLS = 1
_BAD_TITLE_CHARS = _META.BAD_TITLE_CHARS
_PROMPT_MARKER = re.compile(r"\x1b\]133;([AC])([^\x1b\x07]*)(?:\x1b\\|\x07)")
# Pane groups cycle none -> 1 -> ... -> 4 -> none; Gruvbox bright colors
# reserved for functional pane grouping, independent of the neutral agent titles.
_GROUP_COLORS = ("211;134;155", "184;187;38", "131;165;152", "251;73;52")
# Agent CLIs by foreground process name: badge glyph, name and color (None
# keeps the title color). Agent names inherit the terminal's neutral title color.
_AGENTS = _META.AGENTS
_AGENT_CACHE_SECONDS = 2.0
# Foreground processes of a pane attached to a persistent session (astro-session).
_SESSION_CLIENTS = ("shpool", "ssh", "astro-shell")
# Marks the session name in the title: the shell keeps running when the pane closes.
_SESSION_GLYPH = "\u21bb"
_UUID = _META.UUID_RE
_LEADING_SYMBOLS = re.compile(r"^[^\w~/.]+")
_ATTENTION_COLOR = "251;73;52"
_HOVER_POLL_SECONDS = 0.12
_WORKSPACE_MAX_PANES = 32
_WORKSPACE_MAX_BYTES = 262144
_SAFE_SESSION_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_SHPOOL_CACHE: dict[str, Any] = {}
_REPORTED_FAILURES: set[str] = set()


def _language() -> str:
    # pane_controls_lang ("de" or "en") overrides the system locale.
    from kitty.constants import config_dir

    return _META.language(config_dir)


_LANGUAGE = _language()
_TOOLTIPS = {
    "add_right": {"de": "Rechts · Shift: Spalte", "en": "Right · Shift: column"},
    "add_below": {"de": "Unten · Shift: Zeile", "en": "Below · Shift: row"},
    "group": {"de": "Gruppe {group} · Klick: nächste", "en": "Group {group} · click: next"},
    "equal_width": {"de": "Gruppe: gleich breit", "en": "Group: equal widths"},
    "equal_height": {"de": "Gruppe: gleich hoch", "en": "Group: equal heights"},
    "copy": {"de": "Auswahl kopieren", "en": "Copy selection"},
    "copy_command": {"de": "Befehl + Ausgabe kopieren", "en": "Copy command + output"},
    "shortcuts": {"de": "Tastenkürzel", "en": "Shortcuts"},
    "zoom": {"de": "Vergrößern", "en": "Zoom"},
    "restore": {"de": "Verkleinern", "en": "Restore"},
    "close": {"de": "Schließen", "en": "Close"},
    "expand": {"de": "Mehr Buttons", "en": "More buttons"},
    "collapse": {"de": "Einklappen", "en": "Fold buttons"},
}
_MESSAGES = {
    "no_command": {
        "de": "Noch kein Shell-Befehl erkannt. Bitte einen Befehl mit aktiver Kitty-Shell-Integration ausführen.",
        "en": "No shell command detected yet. Run a command with kitty shell integration active.",
    },
    "equalize_unavailable": {
        "de": "Gleiche Größen sind in dieser Aufteilung ohne Änderung anderer Bereiche oder Unterschreitung einer Terminalzelle nicht möglich. Aufteilung unverändert.",
        "en": "Cannot equalize these panes in this split layout while preserving other panes and at least one terminal cell. Layout unchanged.",
    },
    "shortcuts_title": {"de": "Tastenkürzel · Esc schließen", "en": "Keyboard shortcuts · Esc closes"},
    "no_attention": {"de": "Kein Pane wartet auf Eingabe", "en": "No pane needs attention"},
    "workspace_saved": {"de": "Workspace gespeichert ({count} Panes)", "en": "Workspace saved ({count} panes)"},
    "workspace_restored": {"de": "Workspace wiederhergestellt ({count} Panes)", "en": "Workspace restored ({count} panes)"},
    "workspace_missing": {"de": "Kein gespeicherter Workspace gefunden", "en": "No saved workspace found"},
    "workspace_invalid": {"de": "Gespeicherter Workspace ungültig", "en": "Saved workspace is invalid"},
    "workspace_not_splits": {"de": "Nur im Splits-Layout speicherbar", "en": "Only available in splits layout"},
}


def _message(key: str) -> str:
    return _MESSAGES[key][_LANGUAGE]


def _report_failure(error: Exception) -> None:
    message = f"Astro pane controls unavailable: {error}"
    if message not in _REPORTED_FAILURES:
        _REPORTED_FAILURES.add(message)
        print(message, file=sys.stderr)


def _install(boss: Any) -> dict[str, Any]:
    for name in ("handle_window_title_bar_mouse", "set_active_window", "combine"):
        if not callable(getattr(boss, name, None)):
            raise RuntimeError(f"kitty API {name} is missing")
    for name in ("wcswidth", "truncate_point_for_length", "get_options"):
        if not callable(getattr(fdt, name, None)):
            raise RuntimeError(f"kitty API {name} is missing")

    state = getattr(boss, _STATE_ATTR, None)
    if state is None:
        state = {"original": boss.handle_window_title_bar_mouse, "pressed": {}}
        setattr(boss, _STATE_ATTR, state)
    # Window id -> group number; kept on the boss so reloads keep groups.
    state.setdefault("groups", {})
    # Panes whose folded controls are open, the last drawn controls per pane,
    # and the (window id, control) under the pointer.
    state.setdefault("expanded", set())
    state.setdefault("cells", {})
    state.setdefault("hover", None)
    state.setdefault("uploading", set())
    state.setdefault("notice", None)
    # runpy loads the watcher and renderer separately, and reloads the renderer.
    # Always reuse the saved native handler; never wrap an earlier wrapper.
    current = boss.handle_window_title_bar_mouse
    if getattr(current, "__func__", None) is not _handle_title_bar_mouse:
        boss.handle_window_title_bar_mouse = MethodType(_handle_title_bar_mouse, boss)
        # Kitty reports no pointer motion over title bars to Python, so hints
        # poll the pointer while a kitty window has focus. Restart the timer
        # with this module's code after a reload.
        _stop_hover_timer(boss)
        # The boss outlives renderer modules: never retain an old native backend.
        pointer = state.pop("pointer", None)
        try:
            close = getattr(pointer, "close", None)
            if callable(close):
                close()
        except Exception as error:
            _report_failure(error)
        finally:
            state["timer"] = fdt.add_timer(_poll_hover, _HOVER_POLL_SECONDS, True)
    return state


_INSTALLED_FOR: list[Any] = []


def _ensure_installed(boss: Any) -> dict[str, Any]:
    # runpy gives the watcher and the renderer separate module globals, so each
    # copy installs once; both copies run identical code.
    if not _INSTALLED_FOR or _INSTALLED_FOR[0] is not boss:
        _install(boss)
        _INSTALLED_FOR[:] = [boss]
    return getattr(boss, _STATE_ATTR)


def on_load(boss: Any, data: dict[str, Any]) -> None:
    _ensure_installed(boss)


def _available_columns(bar: Any) -> int:
    columns = int(bar.screen.columns)
    if not hasattr(bar, "geometry") or not getattr(bar, "cell_width", 0):
        raise RuntimeError("kitty title-bar geometry API is missing")
    columns = min(columns, max(0, int((bar.geometry.right - bar.geometry.left) / bar.cell_width)))
    return columns


def _group_sgr(group: int | None) -> str:
    return _color_sgr(_GROUP_COLORS[group - 1]) if group else "\x1b[22;39m"


def _color_sgr(color: str | None, bold: bool = False) -> str:
    weight = "1" if bold else "22"
    return f"\x1b[{weight};38;2;{color}m" if color else f"\x1b[{weight};39m"


_UNSET = object()


def _sanitize_dir_prefix(cwd: str) -> str:
    return _META.sanitize_dir_prefix(cwd)


def _is_generated_session(session: str, cwd: str | None = None) -> bool:
    """True for auto-generated shpool placeholder IDs such as home-0bd9 or home-1."""
    return _META.is_generated_session(session, cwd)


def _read_proc_bytes(path: str, limit: int = 65536) -> bytes | None:
    """Read a /proc file via os.open so unit-test mocks on builtins.open are untouched."""
    import os

    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        chunks = []
        remaining = limit
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 16384))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)
    except OSError:
        return None
    finally:
        os.close(fd)


def _proc_stat_fields(pid: int) -> list[str] | None:
    raw = _read_proc_bytes(f"/proc/{pid}/stat", 4096)
    if not raw:
        return None
    try:
        return raw.decode("utf-8", errors="replace").rsplit(")", 1)[1].split()
    except IndexError:
        return None


def _is_shpool_daemon(pid: int) -> bool:
    comm = _read_proc_bytes(f"/proc/{pid}/comm", 256)
    if comm is None or comm.strip() != b"shpool":
        return False
    cmdline = _read_proc_bytes(f"/proc/{pid}/cmdline", 4096)
    return cmdline is not None and b"daemon" in cmdline.split(b"\0")


def _find_shpool_daemon_pids(cache: dict[str, Any]) -> list[int]:
    import os
    import time

    cached = cache.get("_shpool_daemons")
    if isinstance(cached, list) and cached:
        alive = [pid for pid in cached if _is_shpool_daemon(pid)]
        if alive:
            cache["_shpool_daemons"] = alive
            return alive
    now = time.monotonic()
    if now - cache.get("_shpool_daemon_miss_at", -10.0) < 5.0:
        return []
    uid = os.getuid()
    found: list[int] = []
    try:
        with os.scandir("/proc") as entries:
            for entry in entries:
                if not entry.name.isdigit():
                    continue
                try:
                    if os.lstat(entry.path).st_uid != uid:
                        continue
                except OSError:
                    continue
                pid = int(entry.name)
                if _is_shpool_daemon(pid):
                    found.append(pid)
    except OSError:
        pass
    if found:
        cache["_shpool_daemons"] = found
        cache.pop("_shpool_daemon_miss_at", None)
    else:
        cache["_shpool_daemons"] = []
        cache["_shpool_daemon_miss_at"] = now
    return found


def _local_shpool_shell_pid(session: str, state: dict[str, Any] | None = None) -> int | None:
    """Resolve the shell PID of a local shpool session without spawning subprocesses."""
    import os
    import time

    if not session:
        return None
    cache = state if state is not None else _SHPOOL_CACHE
    shells = cache.setdefault("_shpool_shells", {})
    cached = shells.get(session)
    if cached is not None:
        spid, starttime = cached
        fields = _proc_stat_fields(spid)
        if fields is not None and len(fields) > 19 and fields[19] == starttime:
            return spid
    misses = cache.setdefault("_shpool_misses", {})
    now = time.monotonic()
    if now - misses.get(session, -10.0) < 1.0:
        return None
    daemon_pids = _find_shpool_daemon_pids(cache)
    if not daemon_pids:
        misses[session] = now
        return None
    new_shells: dict[str, tuple[int, str]] = {}
    for dpid in daemon_pids:
        child_pids: set[int] = set()
        try:
            with os.scandir(f"/proc/{dpid}/task") as tasks:
                for task in tasks:
                    raw_children = _read_proc_bytes(f"{task.path}/children", 16384)
                    if not raw_children:
                        continue
                    for token in raw_children.split():
                        if token.isdigit():
                            child_pids.add(int(token))
        except OSError:
            continue
        for spid in child_pids:
            env = _read_proc_bytes(f"/proc/{spid}/environ", 131072)
            if not env:
                continue
            sname = ""
            for item in env.split(b"\0"):
                if item.startswith(b"SHPOOL_SESSION_NAME="):
                    sname = item.split(b"=", 1)[1].decode("utf-8", errors="replace")
                    break
            if not sname:
                continue
            fields = _proc_stat_fields(spid)
            if fields is not None and len(fields) > 19:
                new_shells[sname] = (spid, fields[19])
    cache["_shpool_shells"] = new_shells
    hit = new_shells.get(session)
    if hit is not None:
        misses.pop(session, None)
        return hit[0]
    if len(misses) > 64:
        misses.clear()
    misses[session] = now
    return None


def _session_foreground_pid(session: str, state: dict[str, Any] | None = None) -> int | None:
    shell_pid = _local_shpool_shell_pid(session, state)
    if shell_pid is None:
        return None
    fields = _proc_stat_fields(shell_pid)
    if fields is None or len(fields) <= 5:
        return None
    try:
        tpgid = int(fields[5])
    except ValueError:
        return None
    return tpgid if tpgid > 0 else shell_pid


def _foreground_pid(window: Any, state: dict[str, Any] | None = None) -> int | None:
    import os

    try:
        pgrp = os.tcgetpgrp(window.child.child_fd)
    except (OSError, TypeError, AttributeError):
        return None
    session = _session_name(window)
    if not session:
        return pgrp
    raw_comm = _read_proc_bytes(f"/proc/{pgrp}/comm", 256)
    comm = raw_comm.decode("utf-8", errors="replace").strip() if raw_comm is not None else ""
    if comm in ("shpool", "astro-shell"):
        return _session_foreground_pid(session, state)
    if comm == "ssh":
        return None
    return pgrp


def _agent_title(window: Any, title: str, state: dict[str, Any], _detected: Any = _UNSET) -> tuple[str | None, str]:
    """Return the agent CLI running in the pane and its cleaned-up title."""
    import os
    import time

    cache = state.setdefault("agents", {})
    now = time.monotonic()
    cached = cache.get(window.id)
    if cached is not None and cached[1] == title and now - cached[0] < _AGENT_CACHE_SECONDS:
        return cached[2], cached[3]
    agent = _detect_agent(window, state) if _detected is _UNSET else _detected
    fg_pid = _foreground_pid(window, state) if agent in ("agy", "claude", "codex") else None
    agy_title = None
    claude_title = None
    claude_source = None
    if agent == "agy":
        agy_title = _agy_session_title(window) if fg_pid is None else _agy_session_title(window, pid=fg_pid)
    elif agent == "claude" and fg_pid is not None:
        claude_title, claude_source = _claude_session_title(window, pid=fg_pid)
    explicit_title = agy_title or (claude_title if claude_source in ("user", "auto") else None)
    shown = explicit_title or title
    if agent is not None:
        # Drop spinners and status glyphs that agents put in front of OSC titles.
        if explicit_title is None:
            shown = _LEADING_SYMBOLS.sub("", shown).strip()
        defaults = {"claude": ("claude", "claude code"), "codex": ("codex",),
                    "hermes": ("hermes", "hermes agent"), "agy": ("agy",)}
        if shown.lower() in defaults[agent]:
            shown = ""
        if agent == "claude" and not shown and claude_title:
            shown = claude_title
        if agent == "codex" and (not shown or _UUID.fullmatch(shown)):
            # Codex titles itself with a session id; the directory says more.
            cwd = ""
            if fg_pid is not None and _session_name(window):
                try:
                    cwd = os.readlink(f"/proc/{fg_pid}/cwd")
                except OSError:
                    cwd = ""
            if not cwd:
                cwd = window.cwd_of_child or ""
            shown = "~" if cwd == os.path.expanduser("~") else os.path.basename(cwd.rstrip("/"))
    cache[window.id] = (now, title, agent, shown)
    return agent, shown


def _detect_agent(window: Any, state: dict[str, Any] | None = None) -> str | None:
    import os

    try:
        pgrp = os.tcgetpgrp(window.child.child_fd)
        with open(f"/proc/{pgrp}/comm") as f:
            name = f.read().strip()
    except (OSError, TypeError, AttributeError):
        return None
    if name in _SESSION_CLIENTS and (session := _session_name(window)):
        if name in ("shpool", "astro-shell"):
            fg_pid = _session_foreground_pid(session, state)
            if fg_pid is not None:
                raw_comm = _read_proc_bytes(f"/proc/{fg_pid}/comm", 256)
                fg_name = raw_comm.decode("utf-8", errors="replace").strip() if raw_comm is not None else ""
                return fg_name if fg_name in _AGENTS else None
        # A persistent session (astro-session): its shell reports the agent.
        name = getattr(window, "user_vars", {}).get("astro_agent", "")
    return name if name in _AGENTS else None


def _session_name(window: Any) -> str:
    """Return the persistent session (astro-session) shown in this pane, if any."""
    return _BAD_TITLE_CHARS.sub("", str(getattr(window, "user_vars", {}).get("astro_session", "")))


def _read_claude_session(path: str) -> tuple[tuple[int, int, int], str | None, str | None] | None:
    return _META.read_claude_session(path)


def _claude_session_title(window: Any, pid: int | None = None) -> tuple[str | None, str | None]:
    """Read Claude Code's session name and source from ~/.claude/sessions/<pid>.json."""
    import os
    import stat

    try:
        if pid is None:
            pid = _foreground_pid(window)
        if pid is None:
            return None, None
        path = os.path.join(os.path.expanduser("~"), ".claude", "sessions", f"{pid}.json")
        cached = getattr(window, "_astro_claude_cache", None)
        if cached is not None and cached[0] == pid and cached[1] == path:
            try:
                st = os.lstat(path)
                if stat.S_ISREG(st.st_mode) and (st.st_ino, st.st_mtime_ns, st.st_size) == cached[2]:
                    return cached[3], cached[4]
            except OSError:
                pass
        parsed = _read_claude_session(path)
        if parsed is None:
            return None, None
        stat_key, title, source = parsed
        try:
            window._astro_claude_cache = (pid, path, stat_key, title, source)
        except AttributeError:
            pass
        return title, source
    except (OSError, ValueError, TypeError, AttributeError):
        return None, None


def _read_agy_annotation(path: str) -> tuple[tuple[int, int, int], str | None] | None:
    return _META.read_agy_annotation(path)


def _agy_session_title(window: Any, pid: int | None = None) -> str | None:
    """Read only the title annotation for this process's held session lock.

    agy keeps /rename in a protobuf-text annotation without updating OSC titles.
    The open presence lock identifies the pane's session even when several
    agy processes share a working directory. Never guess from recent files.
    """
    import os
    import stat

    try:
        pgrp = pid if pid is not None else _foreground_pid(window)
        if pgrp is None:
            return None
        cached = getattr(window, "_astro_agy_cache", None)
        if cached is not None and cached[0] == pgrp:
            try:
                if os.readlink(cached[1]) == cached[2]:
                    st = os.lstat(cached[3])
                    if stat.S_ISREG(st.st_mode) and (st.st_ino, st.st_mtime_ns, st.st_size) == cached[4]:
                        return cached[5]
            except OSError:
                pass
        found = _META.find_agy_annotation(pgrp)
        if found is not None:
            fd_path, lock, path, stat_key, title = found
            try:
                window._astro_agy_cache = (pgrp, fd_path, lock, path, stat_key, title)
            except AttributeError:
                pass
            return title
    except (OSError, ValueError, TypeError, AttributeError):
        pass  # Missing or changing annotations must never break pane controls.
    return None


def _scan_agents(boss: Any, state: dict[str, Any]) -> set[int]:
    """Return visible panes whose agent changed since their title was drawn.

    Agents rename their process after start and often keep the title, so
    title changes alone miss them.
    """
    cache = state.setdefault("agents", {})
    changed = set()
    for manager in boss.os_window_map.values():
        tab = manager.active_tab
        if tab is None:
            continue
        for group in tab.windows.iter_all_layoutable_groups(only_visible=True):
            for window in group.windows:
                cached = cache.get(window.id)
                if cached is None:
                    continue
                agent = _detect_agent(window, state)
                if cached[2] != agent or _session_name(window) != state.get("sessions", {}).get(window.id, ""):
                    # The session name arrives as a user variable after the first draw.
                    del cache[window.id]
                    changed.add(window.id)
                elif agent in ("agy", "claude", "codex"):
                    # /rename or cwd changes do not always update the terminal title.
                    del cache[window.id]
                    if _agent_title(window, cached[1], state, _detected=agent)[1] != cached[3]:
                        changed.add(window.id)
    return changed


def _styled(segments: list[tuple[str, str]], columns: int) -> tuple[str, int]:
    """Join (text, sgr) segments, truncated to `columns` cells with an ellipsis."""
    if columns <= 0:
        return "", 0
    plain = "".join(text for text, _ in segments)
    plain_width = fdt.wcswidth(plain)
    if plain_width <= columns:
        parts = []
        for text, sgr in segments:
            if text:
                parts.extend((sgr, text, "\x1b[22;23;39m"))
        return "".join(parts), plain_width
    if columns == 1:
        return "\x1b[22;2;39m\u2026\x1b[22;23;39m", 1
    keep = fdt.truncate_point_for_length(plain, columns - 1)
    parts, used = [], 0
    for text, sgr in segments:
        piece = text[:max(0, keep - used)]
        used += len(text)
        if piece:
            parts.extend((sgr, piece, "\x1b[22;23;39m"))
    parts.extend(("\x1b[22;2;39m\u2026", "\x1b[22;23;39m"))
    return "".join(parts), fdt.wcswidth(plain[:keep]) + 1


def _show_notice(boss: Any, window_id: int | None, text: str, seconds: float = 2.5) -> None:
    """Show a short-lived italic status message in a pane's title bar."""
    import time

    state = getattr(boss, _STATE_ATTR, None)
    if state is None:
        return
    if window_id is None:
        active = getattr(boss, "active_window", None)
        window_id = active.id if active is not None else None
    if window_id is None:
        return
    state["notice"] = (window_id, text, time.monotonic() + seconds)
    _refresh_title_bars(boss, {window_id})


def _tooltip(action: str, is_zoomed: bool, group: int | None) -> str:
    if action == "zoom" and is_zoomed:
        action = "restore"
    text = _TOOLTIPS[action][_LANGUAGE]
    return text.format(group=group or "–")


def _button_cells(bar: Any, is_zoomed: bool = False, title_width: int = 0,
                  expanded: bool = False) -> list[tuple[str, int, int, str]]:
    columns = _available_columns(bar)
    if columns < 1:
        return []
    # One outline family, identical canvas and stroke width for every control.
    # Codepoints and paths are defined in build_pane_icons.py.
    labels = [("add_right", "\ue906\ue900 "), ("add_below", "\ue906\ue901 "),
              ("group", "\ue90a "),
              ("equal_width", "\ue90b "), ("equal_height", "\ue90c "), ("copy", "\ue902 "),
              ("copy_command", "\ue907 "), ("shortcuts", "\ue908 "),
              ("zoom", ("\ue905" if is_zoomed else "\ue903") + " "), ("close", "\ue904 ")]
    right_margin = _BUTTON_RIGHT_MARGIN_CELLS if columns >= 6 else 0
    separator = " "

    def total_width() -> int:
        return sum(fdt.wcswidth(label) for _, label in labels) + len(separator) * (len(labels) - 1)

    # Fold everything except close behind a toggle when the title would be cut.
    keep = 0
    if total_width() + 1 + title_width > columns - right_margin:
        if expanded:
            labels.insert(0, ("collapse", "\ue90e "))
            keep = 1
        else:
            labels = [("expand", "\ue90d "), labels[-1]]
    if total_width() > columns - right_margin:
        separator = ""
    if total_width() > columns - right_margin:
        labels = [(action, label.rstrip()) for action, label in labels]
    while len(labels) > keep and total_width() > columns - right_margin:
        # Preserve the toggle and the rightmost controls in narrow panes.
        labels.pop(keep)
    cursor = columns - right_margin - total_width()
    cells = []
    for action, label in labels:
        end = cursor + fdt.wcswidth(label)
        cells.append((action, cursor, end, label))
        cursor = end + len(separator)
    return cells


def draw_window_title(data: Any) -> str:
    title = _BAD_TITLE_CHARS.sub("", str(data.title))
    try:
        boss = fdt.get_boss()
        state = _ensure_installed(boss)
        window = boss.window_id_map.get(data.window_id)
        if window is None:
            return title
        bar = getattr(window, "_title_bar_screen", None)
        if bar is None:
            raise RuntimeError("kitty per-window title-bar screen API is missing")
        tab = window.tabref()
        group = state["groups"].get(window.id)
        is_zoomed = tab is not None and tab.current_layout.name == "stack"
        agent, title = _agent_title(window, title, state)
        markers: list[tuple[str, str]] = []
        if window.id in state.get("uploading", ()):
            markers.append(("\u2191 ", "\x1b[22;2;39m"))
        if data.needs_attention:
            # The bell: an agent waits for input or finished its turn.
            markers.append(("\u25cf ", _color_sgr(_ATTENTION_COLOR, bold=True)))
        elif data.has_activity_since_last_focus and not data.is_active:
            markers.append(("\u2022 ", "\x1b[2m"))
        segments: list[tuple[str, str]] = []
        if group:
            # Name the group in the title too, so it stays visible in narrow panes.
            segments.append((f"\u25cf{group} ", _group_sgr(group)))
        session = state.setdefault("sessions", {})[window.id] = _session_name(window)
        if session:
            if _is_generated_session(session, getattr(window, "cwd_of_child", None)) or (title and session.lower() == title.lower()):
                segments.append((_SESSION_GLYPH + (" " if (agent is not None or title) else ""), "\x1b[22;2;39m"))
            else:
                segments.append((f"{_SESSION_GLYPH} {session}", "\x1b[22;2;39m"))
                if agent is not None or title:
                    segments.append((" \u00b7 ", "\x1b[2m"))
        if agent is not None:
            glyph, name, color = _AGENTS[agent]
            segments.append((f"{glyph} {name}", _color_sgr(color, bold=True)))
        if agent is not None and title:
            segments.append((" \u00b7 ", "\x1b[2m"))
        if title:
            segments.append((title, "\x1b[22;39m"))
        segments = markers + segments
        cells = _button_cells(bar, is_zoomed, sum(fdt.wcswidth(text) for text, _ in segments),
                              window.id in state["expanded"])
        state["cells"][window.id] = cells
        if not cells:
            return _styled(segments, _available_columns(bar))[0]
        hover = state["hover"]
        hovered = hover[1] if hover is not None and hover[0] == window.id else None
        active_notice = None
        notice = state.get("notice")
        if notice is not None and notice[0] == window.id:
            import time

            if time.monotonic() < notice[2]:
                active_notice = notice[1]
            else:
                state["notice"] = None
        if hovered is not None:
            # Kitty has no tooltips; describe the hovered control in the title.
            segments = [(_tooltip(hovered, is_zoomed, group), "\x1b[22;3;39m")]
        elif active_notice is not None:
            segments = [(active_notice, "\x1b[22;3;39m")]
        title, width = _styled(segments, max(0, cells[0][1] - 1))
        parts = [title, " " * (cells[0][1] - width)]
        cursor = cells[0][1]
        for action, start, end, label in cells:
            parts.append(" " * (start - cursor))
            # Controls inherit the title's foreground; the group button its color.
            parts.extend((_group_sgr(group) if action == "group" else "\x1b[22;39m", label))
            cursor = end
        parts.append("\x1b[22;39m")
        parts.append(" " * (_available_columns(bar) - cursor))
        return "".join(parts)
    except Exception as error:
        _report_failure(error)
        try:
            getattr(fdt.get_boss(), _STATE_ATTR)["cells"][data.window_id] = []
        except Exception:
            pass
        return f"Controls unavailable | {title}"


def _hit_test(window: Any, x: float, y: float) -> str | None:
    bar = getattr(window, "_title_bar_screen", None)
    if bar is None:
        return None
    # The custom drawing function is evaluated even when its result is not used.
    # Only consume clicks when the selected template displays these controls.
    options = fdt.get_options()
    template = options.window_title_template
    tab = window.tabref()
    if tab is not None and tab.active_window is window:
        active = options.active_window_title_template
        if active and active != "none":
            template = active
    if "{custom}" not in template:
        return None
    return _control_at(window, bar, x, y)


def _control_at(window: Any, bar: Any, x: float, y: float) -> str | None:
    geometry = bar.geometry
    if not (geometry.left <= x < geometry.right and geometry.top <= y < geometry.bottom):
        return None
    cell = int((x - geometry.left) // bar.cell_width)
    # Hit-test exactly what was drawn last; the layout depends on the title.
    cells = getattr(fdt.get_boss(), _STATE_ATTR)["cells"].get(window.id, [])
    for action, start, end, _ in cells:
        if start <= cell < end:
            return action
    return None


def _pointer_target(boss: Any, state: dict[str, Any]) -> tuple[int, str | None] | None:
    """Return (window id, control or None) for the title bar under the pointer.

    Raises _NoPointer when the pointer position is unavailable.
    """
    if state.get("pointer") is False:
        raise _NoPointer
    os_window_id = fdt.current_focused_os_window_id()
    manager = boss.os_window_map.get(os_window_id) if os_window_id else None
    tab = manager.active_tab if manager is not None else None
    if tab is None:
        return None
    try:
        pointer = state.get("pointer")
        if pointer is None:
            pointer = state["pointer"] = _X11Pointer()
        # Raises on native Wayland, where kitty has no X11 window.
        position = pointer.query(fdt.x11_window_id(os_window_id))
    except Exception as error:
        # No X11 pointer: no hints, but agents still scan and nothing folds.
        _report_failure(error)
        state["pointer"] = False
        if state.get("timer") is not None:
            _stop_hover_timer(boss)
            state["timer"] = fdt.add_timer(_poll_hover, _AGENT_CACHE_SECONDS, True)
        raise _NoPointer from error
    size = fdt.get_os_window_size(os_window_id)
    if position is None or not size or not size["width"]:
        return None
    # Title-bar geometry is in framebuffer pixels, the pointer in X11 pixels.
    scale = size["framebuffer_width"] / size["width"]
    x, y = position[0] * scale, position[1] * scale
    for group in tab.windows.iter_all_layoutable_groups(only_visible=True):
        for window in group.windows:
            bar = getattr(window, "_title_bar_screen", None)
            if bar is None:
                continue
            g = bar.geometry
            if g.left <= x < g.right and g.top <= y < g.bottom:
                return window.id, _control_at(window, bar, x, y)
    return None


class _NoPointer(Exception):
    pass


class _X11Pointer:
    """Checked XCB queries: a stale XID must never invoke Xlib's fatal handler."""

    def __init__(self) -> None:
        import ctypes

        self._ctypes = ctypes
        # Layouts from xcb/xproto.h; XIDs and cookies are always 32-bit.
        class Cookie(ctypes.Structure):
            _fields_ = [("sequence", ctypes.c_uint)]

        class Reply(ctypes.Structure):
            _fields_ = [("response_type", ctypes.c_uint8), ("same_screen", ctypes.c_uint8),
                        ("sequence", ctypes.c_uint16), ("length", ctypes.c_uint32),
                        ("root", ctypes.c_uint32), ("child", ctypes.c_uint32),
                        ("root_x", ctypes.c_int16), ("root_y", ctypes.c_int16),
                        ("win_x", ctypes.c_int16), ("win_y", ctypes.c_int16),
                        ("mask", ctypes.c_uint16), ("pad0", ctypes.c_uint8 * 2)]

        lib = ctypes.CDLL("libxcb.so.1")
        lib.xcb_connect.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]
        lib.xcb_connect.restype = ctypes.c_void_p
        lib.xcb_connection_has_error.argtypes = [ctypes.c_void_p]
        lib.xcb_connection_has_error.restype = ctypes.c_int
        lib.xcb_disconnect.argtypes = [ctypes.c_void_p]
        lib.xcb_disconnect.restype = None
        lib.xcb_query_pointer.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.xcb_query_pointer.restype = Cookie
        lib.xcb_query_pointer_reply.argtypes = [ctypes.c_void_p, Cookie, ctypes.POINTER(ctypes.c_void_p)]
        lib.xcb_query_pointer_reply.restype = ctypes.POINTER(Reply)
        self._lib = lib
        self._free = ctypes.CDLL(None).free
        self._free.argtypes = [ctypes.c_void_p]
        self._free.restype = None
        self._connection = lib.xcb_connect(None, None)
        if not self._connection or lib.xcb_connection_has_error(self._connection):
            self.close()
            raise RuntimeError("Cannot open the X11 display for button hints")

    def query(self, xid: int) -> tuple[int, int] | None:
        if not xid or not self._connection:
            return None
        if self._lib.xcb_connection_has_error(self._connection):
            self.close()
            raise RuntimeError("X11 pointer connection lost")
        c = self._ctypes
        error = c.c_void_p()
        cookie = self._lib.xcb_query_pointer(self._connection, xid)
        reply = self._lib.xcb_query_pointer_reply(self._connection, cookie, c.byref(error))
        try:
            if error.value or not reply or not reply.contents.same_screen:
                return None
            return reply.contents.win_x, reply.contents.win_y
        finally:
            self._free(reply)
            self._free(error)

    def close(self) -> None:
        connection = getattr(self, '_connection', None)
        if connection:
            self._connection = None
            self._lib.xcb_disconnect(connection)

    def __del__(self) -> None:
        self.close()


def _poll_hover(timer_id: int | None = None) -> None:
    # Never stop the timer on errors: a failed tick is reported once and the
    # next tick tries again.
    try:
        boss = fdt.get_boss()
        state = getattr(boss, _STATE_ATTR, None)
        if state is None:
            return
        import time

        changed = set()
        now = time.monotonic()
        notice = state.get("notice")
        if notice is not None and now >= notice[2]:
            state["notice"] = None
            changed.add(notice[0])
        if now - state.get("agent_scan", 0.0) >= _AGENT_CACHE_SECONDS:
            state["agent_scan"] = now
            _prune_closed(boss, state)
            changed |= _scan_agents(boss, state)
        try:
            target = _pointer_target(boss, state)
        except _NoPointer:
            # Unknown pointer: keep hints off and leave unfolded panes open.
            _refresh_title_bars(boss, changed)
            return
        old = state["hover"]
        if target == old and not changed:
            return
        state["hover"] = target
        if target != old:
            changed |= {w for w in (old and old[0], target and target[0]) if w}
        # Opening is deliberate: keep controls open until the collapse button
        # is clicked. Pointer drift changes hints, never the expanded state.
        _refresh_title_bars(boss, changed)
    except Exception as error:
        _report_failure(error)


def _prune_closed(boss: Any, state: dict[str, Any]) -> None:
    """Forget per-pane state of closed panes; window ids are never reused."""
    alive = boss.window_id_map
    for key in ("agents", "cells", "groups", "sessions"):
        entries = state.get(key, {})
        for window_id in [w for w in entries if w not in alive]:
            del entries[window_id]
    state["expanded"] &= set(alive)
    if "uploading" in state:
        state["uploading"] &= set(alive)
    notice = state.get("notice")
    if notice is not None and notice[0] not in alive:
        state["notice"] = None


def _refresh_title_bars(boss: Any, window_ids: set[int]) -> None:
    tabs = {}
    for window_id in window_ids:
        window = boss.window_id_map.get(window_id)
        tab = window.tabref() if window is not None else None
        if tab is not None:
            tabs[id(tab)] = tab
    for tab in tabs.values():
        tab.update_window_title_bars()


def _stop_hover_timer(boss: Any) -> None:
    state = getattr(boss, _STATE_ATTR, None)
    if state is not None and state.get("timer") is not None:
        fdt.remove_timer(state.pop("timer"))


def _activate(boss: Any, window: Any, action: str, modifiers: int = 0) -> None:
    # Layout actions act on the active window, so focus the clicked pane first.
    boss.set_active_window(window, switch_os_window_if_needed=True)
    if action in ("add_right", "add_below"):
        if modifiers & fdt.GLFW_MOD_SHIFT:
            _launch_full_span(boss, window, horizontal=action == "add_right")
            return
        tab = _splits_tab(window)
        if tab is None:
            return
        location = "vsplit" if action == "add_right" else "hsplit"
        command = (
            f"launch --cwd=current --location={location} "
            f"--next-to=id:{window.id} --source-window=id:{window.id}"
        )
    elif action in ("expand", "collapse"):
        state = getattr(boss, _STATE_ATTR)
        if action == "expand":
            state["expanded"].add(window.id)
        else:
            state["expanded"].discard(window.id)
        _refresh_title_bars(boss, {window.id})
        return
    elif action == "group":
        _cycle_group(boss, window)
        return
    elif action in ("equal_width", "equal_height"):
        _equalize_group(boss, window, horizontal=action == "equal_width")
        return
    elif action == "copy":
        command = "copy_to_clipboard"
    elif action == "copy_command":
        _copy_command(window)
        return
    elif action == "shortcuts":
        _show_shortcuts(boss, window)
        return
    elif action == "next_attention":
        _focus_next_attention(boss, window)
        return
    elif action == "save_workspace":
        _save_workspace(boss, window)
        return
    elif action == "restore_workspace":
        _restore_workspace(boss, window)
        return
    elif action == "zoom":
        command = "toggle_layout stack"
    elif action == "close":
        # Native confirmation for running jobs; a plain shell closes directly.
        command = "close_window_with_confirmation ignore-shell"
    else:
        return
    boss.combine(command, window_for_dispatch=window, dispatch_type="MouseEvent", raise_error=True)


def _splits_tab(window: Any) -> Any:
    tab = window.tabref()
    if tab is None:
        return None
    if tab.current_layout.name == "stack":
        tab.last_used_layout()
    if tab.current_layout.name != "splits":
        tab.goto_layout("splits", raise_exception=True)
    return tab


def _launch_full_span(boss: Any, window: Any, horizontal: bool) -> None:
    """Append one full-height column or full-width row around the old layout.

    Preserve every old split and bias, rather than redistributing an intermediate
    local split. The new strip gets the clicked pane's proportional axis share.
    """
    from kitty.layout.splits import Pair
    from kitty.launch import launch, parse_launch_args

    tab = _splits_tab(window)
    if tab is None:
        return
    layout = tab.current_layout
    source_group = tab.windows.group_for_window(window)
    path = layout.pairs_root.find_window_in_tree(source_group.id) if source_group is not None else None
    if path is None:
        raise RuntimeError("Could not find the source pane in the split layout")
    share = 1.0
    for pair, is_first in path:
        if pair.horizontal == horizontal and pair.one is not None and pair.two is not None:
            share *= pair.bias if is_first else 1.0 - pair.bias
    previous = Pair()
    previous.unserialize(layout.pairs_root.serialize(), lambda group_id: group_id)
    location = "vsplit" if horizontal else "hsplit"
    spec = parse_launch_args([
        "--cwd=current", f"--location={location}", "--bias=50",
        f"--next-to=id:{window.id}", f"--source-window=id:{window.id}",
    ])
    added = launch(boss, spec.opts, spec.args, target_tab=tab)
    group = tab.windows.group_for_window(added) if added is not None else None
    if group is None:
        raise RuntimeError("Could not open the full-span terminal")
    root = Pair(horizontal)
    root.one, root.two = previous, group.id
    root.bias = 1.0 / (1.0 + max(0.05, min(1.0, share)))
    layout.pairs_root = root
    tab.relayout()


def _cycle_group(boss: Any, window: Any) -> None:
    groups = getattr(boss, _STATE_ATTR)["groups"]
    # Forget closed panes so their ids never leak into a later equalize.
    for window_id in [w for w in groups if w not in boss.window_id_map]:
        del groups[window_id]
    group = groups.pop(window.id, 0) + 1
    if group <= len(_GROUP_COLORS):
        groups[window.id] = group
    tab = window.tabref()
    if tab is not None:
        tab.update_window_title_bars()


def _equalize_group(boss: Any, window: Any, horizontal: bool) -> None:
    """Give every pane in the clicked pane's group the same width or height.

    Panes outside the group keep their current size along that axis. An
    ungrouped pane equalizes the whole tab along that axis only. Works on the
    biases of kitty.layout.splits.Pair, like `layout_action equalize`.
    """
    from kitty.layout.base import lgd
    from kitty.layout.splits import Pair

    tab = _splits_tab(window)
    if tab is None:
        return
    root = tab.current_layout.pairs_root
    groups = getattr(boss, _STATE_ATTR)["groups"]
    wanted = groups.get(window.id)
    panes = {group.id: group for group in tab.windows.iter_all_layoutable_groups()}
    members = {group.id for group in panes.values()
               if wanted is None or any(groups.get(w.id) == wanted for w in group.windows)}
    if len(members) < 2:
        return
    # lgd is shared by all OS windows, which can have different font grids.
    tab.current_layout._set_dimensions(tab.windows)
    cell = lgd.cell_width if horizontal else lgd.cell_height
    if cell <= 0 or any(group.geometry is None for group in panes.values()):
        raise RuntimeError(_message("equalize_unavailable"))
    sides = ("left", "right") if horizontal else ("top", "bottom")
    border_mult = 0 if lgd.draw_minimal_borders else 1
    decorations = {wid: sum(group.decoration(side, border_mult=border_mult) for side in sides)
                   for wid, group in panes.items()}
    current_cells = {wid: ((group.geometry.right - group.geometry.left) if horizontal else
                           (group.geometry.bottom - group.geometry.top)) // cell
                     for wid, group in panes.items()}

    def extent(pair: Any, first: bool) -> int:
        edges = pair.first_extent if first else pair.second_extent
        return (edges.right - edges.left) if horizontal else (edges.bottom - edges.top)

    def size(pair: Any) -> int:
        return pair.width if horizontal else pair.height

    bounds: dict[Any, tuple[int, int]] = {}

    def measure(node: Any, cells: int, rounding: int) -> tuple[int, int] | None:
        """Feasible pixel spans, preserving every outside pane's cell count."""
        if node is None:
            return 0, 0
        if not isinstance(node, Pair):
            if node not in current_cells or node not in decorations:
                return None
            count = cells if node in members else current_cells[node]
            if count < 1:
                return None
            extra = rounding if node in members else 0
            span = (decorations[node] + count * cell,
                    decorations[node] + (count + extra + 1) * cell - 1)
        elif node.one is None or node.two is None:
            span = measure(node.one if node.one is not None else node.two, cells, rounding)
        else:
            one = measure(node.one, cells, rounding)
            two = measure(node.two, cells, rounding)
            if one is None or two is None:
                return None
            if node.horizontal == horizontal:
                border = 2 * node.border_width
                span = one[0] + two[0] + border, one[1] + two[1] + border
            else:
                # Both branches share the same span: keep BOTH constraints,
                # including outsiders in an otherwise grouped subtree.
                span = max(one[0], two[0]), min(one[1], two[1])
        if span is None or span[0] > span[1]:
            return None
        bounds[node] = span
        return span

    def plan(node: Any, target: int, changes: list[tuple[Any, float]]) -> None:
        if not isinstance(node, Pair):
            return
        if node.one is None or node.two is None:
            plan(node.one if node.one is not None else node.two, target, changes)
            return
        if node.horizontal != horizontal:
            plan(node.one, target, changes)
            plan(node.two, target, changes)
            return
        bw = node.border_width
        one, two = bounds[node.one], bounds[node.two]
        lower = max(one[0], target - 2 * bw - two[1])
        upper = min(one[1], target - 2 * bw - two[0])
        first = min(upper, max(lower, extent(node, True)))
        if first != extent(node, True) or target != size(node):
            # Native layout_pair uses int(bias * size) - border pixels.
            changes.append((node, (first + bw + 0.5) / target))
        plan(node.one, first, changes)
        plan(node.two, target - first - 2 * bw, changes)

    target = size(root)
    preferred = sum(current_cells[wid] for wid in members) / len(members)
    candidates = sorted(range(1, target // cell + 1), key=lambda count: abs(count - preferred))
    # Prefer identical cell counts; permit one cell of unavoidable rounding.
    # Search is bounded by the current screen's cell count, not scrollback.
    for rounding in (0, 1):
        for cells in candidates:
            bounds.clear()
            span = measure(root, cells, rounding)
            if span is None or not span[0] <= target <= span[1]:
                continue
            changes: list[tuple[Any, float]] = []
            plan(root, target, changes)
            # Validate the entire tree before changing any live bias.
            for node, bias in changes:
                node.bias = bias
            if changes:
                tab.relayout()
            return
    raise RuntimeError(_message("equalize_unavailable"))


def _copy_command(window: Any) -> None:
    from kitty.clipboard import set_clipboard_string
    from kitty.window import CommandOutput

    cmdline = window.last_cmd_cmdline
    if not cmdline:
        raise RuntimeError(_message("no_command"))
    # Kitty 0.49.2 loses the output-start mark when a command prints nothing:
    # the next prompt replaces that line and even last_run returns older output.
    # Verify the latest prompt interval before reading the native output range.
    text = window.as_text(as_ansi=True)
    markers = [m[1] for m in _PROMPT_MARKER.finditer(text) if not m[2]]
    if len(markers) < 2:
        # The last prompt pair scrolled off screen; scan the history as well.
        text = window.as_text(as_ansi=True, add_history=True)
        markers = [m[1] for m in _PROMPT_MARKER.finditer(text) if not m[2]]
    # If the start has already left scrollback, retain Kitty's partial output.
    has_output = len(markers) < 2 or markers[-1] == "C" or markers[-2:] == ["C", "A"]
    output = window.cmd_output(CommandOutput.last_run, as_ansi=False, add_wrap_markers=False) if has_output else ""
    set_clipboard_string(cmdline + "\n" + output)


def _show_shortcuts(boss: Any, window: Any) -> None:
    import json
    from functools import partial

    from kittens.command_palette.main import collect_keys_data, handle_result
    from kitty.config import common_opts_as_dict
    from kitty.constants import config_dir, kitten_exe
    from kitty.tabs import SpecialWindow

    # A separate full-width tab keeps the native overview readable in a large
    # grid without resizing the terminal or sending input to its running job.
    options = fdt.get_options()
    data = collect_keys_data(options)
    modifiers = "+".join(name for flag, name in (
        (fdt.GLFW_MOD_CONTROL, "ctrl"), (fdt.GLFW_MOD_SHIFT, "shift"),
        (fdt.GLFW_MOD_ALT, "alt"), (fdt.GLFW_MOD_SUPER, "super"),
    ) if options.kitty_mod & flag)
    for categories in data["modes"].values():
        for entries in categories.values():
            for entry in entries:
                entry["key"] = entry["key"].replace("kitty_mod+", modifiers + "+" if modifiers else "")
    tab = boss._new_tab(SpecialWindow(
        [kitten_exe(), "command-palette"],
        stdin=json.dumps(data).encode("utf-8"),
        override_title=_message("shortcuts_title"),
        env={
            "KITTEN_RUNNING_AS_UI": "1",
            "KITTY_CONFIG_DIRECTORY": config_dir,
            "KITTY_COMMON_OPTS": json.dumps(common_opts_as_dict(options)),
            "KITTY_BASIC_COLORS": json.dumps(window.screen.color_profile.basic_colors()),
        },
    ), as_neighbor=True)
    if tab is None or tab.active_window is None:
        raise RuntimeError("Could not open keyboard shortcuts")
    palette = tab.active_window
    # Preserve native search/selection behavior, dispatching to the source pane.
    palette.actions_on_close.append(partial(boss.on_kitten_finish, window.id, handle_result))

    def restore_focus(closed_window: Any) -> None:
        if window.id in boss.window_id_map:
            boss.set_active_window(window, switch_os_window_if_needed=True)

    palette.actions_on_removal.append(restore_focus)


def _handle_title_bar_mouse(
    boss: Any, os_window_id: int, window_id: int, x: float, y: float,
    button: int, modifiers: int, action: int,
) -> None:
    state = getattr(boss, _STATE_ATTR)
    original = state["original"]
    if button != fdt.GLFW_MOUSE_BUTTON_LEFT or action not in (fdt.GLFW_PRESS, fdt.GLFW_RELEASE):
        original(os_window_id, window_id, x, y, button, modifiers, action)
        return
    window = boss.window_id_map.get(window_id)
    try:
        hit = _hit_test(window, x, y) if window is not None else None
        if action == fdt.GLFW_PRESS:
            # A fresh press cancels a previous press released outside a title bar.
            state["pressed"].pop(os_window_id, None)
            if hit is not None:
                state["pressed"][os_window_id] = (window_id, hit, modifiers)
                boss.set_active_window(window, switch_os_window_if_needed=True)
                # Keep button clicks out of native drag/double-click bookkeeping.
                manager = boss.os_window_map.get(os_window_id)
                if manager is not None:
                    manager.recent_title_bar_mouse_events.clear()
                return
        else:
            pressed = state["pressed"].pop(os_window_id, None)
            if pressed is not None:
                if pressed[:2] == (window_id, hit) and window is not None and hit is not None:
                    _activate(boss, window, hit, pressed[2] if len(pressed) > 2 else modifiers)
                return
    except Exception as error:
        _report_failure(error)
        state["pressed"].pop(os_window_id, None)
        boss.show_error("Astro pane controls", str(error))
        return
    # All ordinary title interactions retain kitty's native focus/drag/rename.
    original(os_window_id, window_id, x, y, button, modifiers, action)


def main(args: list[str]) -> None:
    return None


from kittens.tui.handler import result_handler  # noqa: E402


def _focus_next_attention(boss: Any, window: Any) -> Any:
    """Focus the next pane awaiting input, or else with unseen activity."""
    entries: list[tuple[Any, Any, Any]] = []
    for manager in boss.os_window_map.values():
        for tab in manager.tabs:
            for group in tab.windows.iter_all_layoutable_groups():
                for candidate in group.windows:
                    entries.append((manager, tab, candidate))
    if not entries:
        _show_notice(boss, window.id, _message("no_attention"))
        return None
    current_index = next((i for i, (_, _, c) in enumerate(entries) if c.id == window.id), -1)
    ordered = entries[current_index + 1:] + entries[:max(0, current_index)]
    target = next((item for item in ordered if getattr(item[2], "needs_attention", False)), None)
    if target is None:
        target = next(
            (item for item in ordered
             if getattr(item[2], "has_activity_since_last_focus", False) and not getattr(item[2], "is_active", False)),
            None,
        )
    if target is None:
        _show_notice(boss, window.id, _message("no_attention"))
        return None
    manager, tab, win = target
    if getattr(manager, "active_tab", None) is not tab and callable(getattr(boss, "set_active_tab", None)):
        boss.set_active_tab(tab)
    boss.set_active_window(win, switch_os_window_if_needed=True)
    return win


def _workspace_path() -> Any:
    from pathlib import Path

    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache / "astro" / "workspace.json"


def _serialized_leaf_ids(node: Any) -> list[int]:
    """Return leaf group IDs from Pair.serialize(), rejecting invalid structures."""
    leaves: list[int] = []

    def walk(item: Any) -> None:
        if len(leaves) > _WORKSPACE_MAX_PANES:
            raise ValueError("too many panes")
        if item is None:
            return
        if isinstance(item, int) and not isinstance(item, bool):
            leaves.append(item)
            return
        if not isinstance(item, dict):
            raise ValueError("invalid split node")
        if "one" in item:
            walk(item["one"])
        if "two" in item:
            walk(item["two"])

    walk(node)
    return leaves


def _save_workspace(boss: Any, window: Any) -> None:
    import json
    import tempfile

    tab = window.tabref()
    if tab is None or tab.current_layout.name != "splits":
        _show_notice(boss, window.id, _message("workspace_not_splits"))
        return
    tree = tab.current_layout.pairs_root.serialize()
    leaf_ids = _serialized_leaf_ids(tree)
    if not 1 <= len(leaf_ids) <= _WORKSPACE_MAX_PANES or len(leaf_ids) != len(set(leaf_ids)):
        _show_notice(boss, window.id, _message("workspace_invalid"))
        return
    state = getattr(boss, _STATE_ATTR, {})
    groups_map = state.get("groups", {})
    sessions_map = state.get("sessions", {})
    wanted = set(leaf_ids)
    panes: dict[str, dict[str, Any]] = {}
    for group in tab.windows.iter_all_layoutable_groups():
        if group.id not in wanted:
            continue
        win = getattr(group, "active_window", None) or (group.windows[0] if group.windows else None)
        if win is None:
            continue
        panes[str(group.id)] = {
            "session": sessions_map.get(win.id) or _session_name(win),
            "cwd": getattr(win, "cwd_of_child", None) or "",
            "group": groups_map.get(win.id),
        }
    path = _workspace_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    payload = json.dumps({"version": 1, "tree": tree, "panes": panes}, indent=2) + "\n"
    temporary = None
    try:
        fd, temporary = tempfile.mkstemp(prefix=".workspace-", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    _show_notice(boss, window.id, _message("workspace_saved").format(count=len(leaf_ids)))


def _restore_workspace(boss: Any, window: Any) -> Any:
    import json
    from kitty.launch import launch, parse_launch_args
    from kitty.layout.splits import Pair

    path = _workspace_path()
    loaded = _META.read_regular_file(path, _WORKSPACE_MAX_BYTES)
    if loaded is None:
        _show_notice(boss, window.id, _message("workspace_missing"))
        return None
    try:
        data = json.loads(loaded[1])
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("unsupported workspace version")
        tree = data.get("tree")
        panes = data.get("panes")
        if not isinstance(panes, dict):
            raise ValueError("missing panes map")
        leaf_ids = _serialized_leaf_ids(tree)
        if not 1 <= len(leaf_ids) <= _WORKSPACE_MAX_PANES or len(leaf_ids) != len(set(leaf_ids)):
            raise ValueError("invalid pane count")
    except (ValueError, TypeError):
        _show_notice(boss, window.id, _message("workspace_invalid"))
        return None
    sessions_mod = _load_sibling("astro_sessions.py", "astro_sessions")
    host = sessions_mod.session_host()
    state = getattr(boss, _STATE_ATTR, None)
    if state is None:
        state = _ensure_installed(boss)
    groups_map = state.setdefault("groups", {})
    id_map: dict[int, int] = {}
    tab = None
    first_window = None
    for index, old_id in enumerate(leaf_ids):
        info = panes.get(str(old_id))
        info = info if isinstance(info, dict) else {}
        raw_session = info.get("session")
        session_name = raw_session if isinstance(raw_session, str) and _SAFE_SESSION_NAME.fullmatch(raw_session) else None
        raw_cwd = info.get("cwd")
        cwd = raw_cwd if isinstance(raw_cwd, str) and os.path.isabs(raw_cwd) else None
        launch_args = ["--type=tab" if index == 0 else "--type=window"]
        if host is None and cwd and os.path.isdir(cwd):
            launch_args.append(f"--cwd={cwd}")
        if session_name:
            command = sessions_mod.session_command("new", host, cwd if (host is not None or (cwd and os.path.isdir(cwd))) else None, name=session_name)
            launch_args.extend(["--", *command])
        spec = parse_launch_args(launch_args)
        added = launch(boss, spec.opts, spec.args, target_tab=tab)
        if added is None:
            raise RuntimeError("Could not launch workspace pane")
        if index == 0:
            first_window = added
            tab = added.tabref()
            if tab is None:
                raise RuntimeError("Could not resolve restored workspace tab")
            if tab.current_layout.name != "splits":
                tab.goto_layout("splits", raise_exception=True)
        group = tab.windows.group_for_window(added)
        if group is None:
            raise RuntimeError("Could not locate restored workspace pane")
        id_map[old_id] = group.id
        grp = info.get("group")
        if isinstance(grp, int) and not isinstance(grp, bool) and 1 <= grp <= len(_GROUP_COLORS):
            groups_map[added.id] = grp
    root = Pair()
    root.unserialize(tree, id_map.__getitem__)
    tab.current_layout.pairs_root = root
    tab.relayout()
    tab.update_window_title_bars()
    if first_window is not None:
        _show_notice(boss, first_window.id, _message("workspace_restored").format(count=len(leaf_ids)))
    return tab


@result_handler(no_ui=True)
def handle_result(args: list[str], answer: Any, target_window_id: int, boss: Any) -> None:
    if getattr(boss, _STATE_ATTR, None) is None:
        _ensure_installed(boss)
    window = boss.window_id_map.get(target_window_id) or getattr(boss, "active_window", None)
    if window is None or len(args) < 2:
        return
    action = args[1]
    try:
        if action in ("full_right", "full_below"):
            _activate(boss, window, "add_right" if action == "full_right" else "add_below", fdt.GLFW_MOD_SHIFT)
        elif action in ("add_right", "add_below", "group", "equal_width", "equal_height",
                        "copy", "copy_command", "shortcuts", "next_attention",
                        "save_workspace", "restore_workspace", "zoom", "close", "expand", "collapse"):
            _activate(boss, window, action)
    except Exception as error:
        _report_failure(error)
        boss.show_error("Astro pane controls", str(error))
