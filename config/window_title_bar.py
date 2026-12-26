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
_PROC = _load_sibling("astro_proc.py", "astro_proc")
_LAYOUT = _load_sibling("astro_layout.py", "astro_layout")

_STATE_ATTR = "_kitty_pane_buttons_state_v1"
_TITLE_BAR_ROWS = 2
_BUTTON_RIGHT_MARGIN_CELLS = 1
_BAD_TITLE_CHARS = _META.BAD_TITLE_CHARS
_PROMPT_MARKER = re.compile(r"\x1b\]133;([AC])([^\x1b\x07]*)(?:\x1b\\|\x07)")
# Pane groups cycle none -> 1 -> ... -> 4 -> none; Gruvbox bright colors
# reserved for functional pane grouping, independent of the neutral agent titles.
_GROUP_COLORS = ("211;134;155", "184;187;38", "131;165;152", "251;73;52")
_AGENTS = _META.AGENTS
_AGENT_CACHE_SECONDS = _PROC.AGENT_CACHE_SECONDS
_SESSION_CLIENTS = _PROC.SESSION_CLIENTS
_SESSION_GLYPH = "\u21bb"
_UUID = _META.UUID_RE
_ATTENTION_COLOR = "251;73;52"
_HOVER_POLL_SECONDS = 0.12
_SHPOOL_CACHE: dict[str, Any] = {}
_REPORTED_FAILURES: set[str] = set()
_UNSET = _PROC._UNSET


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
    "copy_command": {"de": "Befehl + Ausgabe · Shift: nur Ausgabe", "en": "Command + output · Shift: output only"},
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
    "no_output": {
        "de": "Der letzte Befehl hat keine Ausgabe erzeugt.",
        "en": "The last command produced no output.",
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
    "workspace_exported": {"de": "Exportiert: {path}", "en": "Exported: {path}"},
}


def _message(key: str) -> str:
    return _MESSAGES[key][_LANGUAGE]


def _report_failure(error: Exception) -> None:
    message = f"Astro pane controls unavailable: {error}"
    if message not in _REPORTED_FAILURES:
        _REPORTED_FAILURES.add(message)
        print(message, file=sys.stderr)


def _unpack_cell(entry: tuple[Any, ...]) -> tuple[str, int, int, str, int]:
    if len(entry) >= 5:
        return entry[0], entry[1], entry[2], entry[3], int(entry[4])
    return entry[0], entry[1], entry[2], entry[3], 0


def _available_rows(bar: Any) -> int:
    return max(1, int(getattr(bar.screen, "lines", 1) or 1))


def _render_two_row_screen(screen: Any, plan: dict[str, Any]) -> None:
    screen.cursor.x = 0
    screen.cursor.y = 0
    screen.erase_in_display(2, False)
    chunks: list[str] = []
    if plan.get("scale") == 2:
        title_segments = plan.get("title_segments", ())
        if title_segments:
            chunks.append("\x1b[1;1H")
            for text, sgr in title_segments:
                safe = _BAD_TITLE_CHARS.sub("", text)
                if safe:
                    chunks.append(f"{sgr}\x1b]66;s=2;{safe}\x1b\\\x1b[22;23;39m")
    else:
        for row_idx, line in enumerate(plan.get("lines", ())[:_TITLE_BAR_ROWS]):
            safe = _BAD_TITLE_CHARS.sub("", line)
            if safe:
                chunks.append(f"\x1b[{row_idx + 1};1H\x1b[22;3;39m{safe}\x1b[22;23;39m")
    group = plan.get("group")
    for entry in plan.get("cells", ()):
        action, start, _end, label, row_idx = _unpack_cell(entry)
        if row_idx < 0 or row_idx >= _TITLE_BAR_ROWS:
            continue
        sgr = _group_sgr(group) if action == "group" else "\x1b[22;39m"
        chunks.append(f"\x1b[{row_idx + 1};{start + 1}H{sgr}{label}\x1b[22;23;39m")
    if not chunks:
        return
    raw = "".join(chunks).encode("utf-8")
    buf = screen.test_create_write_buffer()
    if len(raw) > len(buf):
        return
    screen.test_commit_write_buffer(raw, buf)
    screen.test_parse_written_data()


def _install_title_bar_hooks() -> None:
    import weakref
    from kitty import tabs as kitty_tabs
    from kitty import types as kitty_types
    from kitty import window as kitty_window
    from kitty import window_title_bar as kitty_wtb

    window_cls = kitty_window.Window
    bar_cls = kitty_wtb.WindowTitleBarScreen
    tab_mgr_cls = kitty_tabs.TabManager

    if not hasattr(window_cls, "_astro_orig_set_geometry"):
        window_cls._astro_orig_set_geometry = window_cls.set_geometry
    if not hasattr(bar_cls, "_astro_orig_layout"):
        bar_cls._astro_orig_layout = bar_cls.layout
    if not hasattr(bar_cls, "_astro_orig_render"):
        bar_cls._astro_orig_render = bar_cls.render
    if not hasattr(tab_mgr_cls, "_astro_orig_pointer_in_title_bar_of"):
        tab_mgr_cls._astro_orig_pointer_in_title_bar_of = tab_mgr_cls._pointer_in_title_bar_of

    orig_set_geometry = window_cls._astro_orig_set_geometry
    orig_render = bar_cls._astro_orig_render
    orig_pointer_in_tb = tab_mgr_cls._astro_orig_pointer_in_title_bar_of

    def _patched_layout(self: Any, geometry: Any) -> None:
        ncells = max(4, (geometry.right - geometry.left) // self.cell_width)
        nrows = max(1, int(getattr(geometry, "ynum", 1) or 1))
        self.screen.resize(nrows, ncells)
        self.geometry = geometry

    def _patched_set_geometry(self: Any, new_geometry: Any) -> None:
        if self.destroyed:
            return
        if not (self.show_title_bar and new_geometry.ynum > _TITLE_BAR_ROWS):
            orig_set_geometry(self, new_geometry)
            return
        opts = fdt.get_options()
        render_ynum = new_geometry.ynum - _TITLE_BAR_ROWS
        cell_width, cell_height = fdt.cell_size_for_window(self.os_window_id)
        tb_height = _TITLE_BAR_ROWS * cell_height
        if opts.window_title_bar == "top":
            render_top = new_geometry.top + tb_height
            render_bottom = new_geometry.bottom
            tb_top = new_geometry.top
            tb_bottom = render_top
        else:
            render_top = new_geometry.top
            render_bottom = new_geometry.bottom - tb_height
            tb_top = render_bottom
            tb_bottom = new_geometry.bottom
        if self.needs_layout or new_geometry.xnum != self.screen.columns or render_ynum != self.screen.lines:
            self.screen.resize(max(0, render_ynum), max(0, new_geometry.xnum))
            self.needs_layout = False
            kitty_window.call_watchers(
                weakref.ref(self), "on_resize",
                {"old_geometry": self.geometry, "new_geometry": new_geometry},
            )
        current_pty_size = (
            self.screen.lines,
            self.screen.columns,
            max(0, new_geometry.right - new_geometry.left),
            max(0, render_bottom - render_top),
        )
        update_ime_position = False
        if current_pty_size != self.last_reported_pty_size:
            if self._pause_resize_notifications_to_child is None:
                update_ime_position = self.resize_child(current_pty_size)
            else:
                self._pause_resize_notifications_to_child = current_pty_size
        else:
            fdt.mark_os_window_dirty(self.os_window_id)
        self.geometry = g = new_geometry
        fdt.set_window_render_data(
            self.os_window_id, self.tab_id, self.id, self.screen,
            g.left, render_top, g.right, render_bottom,
            g.spaces.left, g.spaces.top, g.spaces.right, g.spaces.bottom,
            g.compensatory.left, g.compensatory.top, g.compensatory.right, g.compensatory.bottom,
        )
        self.update_effective_padding()
        if self._title_bar_screen is None:
            self._title_bar_screen = bar_cls(self.os_window_id, cell_width, cell_height)
        tb_geom = kitty_types.WindowGeometry(
            left=g.left, top=tb_top, right=g.right, bottom=tb_bottom,
            xnum=0, ynum=_TITLE_BAR_ROWS,
        )
        self._title_bar_screen.layout(tb_geom)
        fdt.set_window_title_bar_render_data(
            self.os_window_id, self.tab_id, self.id, self._title_bar_screen.screen,
            tb_geom.left, tb_geom.top, tb_geom.right, tb_geom.bottom,
        )
        if update_ime_position:
            fdt.update_ime_position_for_window(self.id, True)

    def _patched_pointer_in_title_bar_of(self: Any, win: Any, y: float) -> bool:
        if not win.show_title_bar:
            return False
        bar = getattr(win, "_title_bar_screen", None)
        geom = getattr(bar, "geometry", None) if bar is not None else None
        if geom is not None:
            return geom.top <= y < geom.bottom
        return orig_pointer_in_tb(self, win, y)

    def _patched_render(self: Any, data: Any, progress_percent: str = "") -> Any:
        result = orig_render(self, data, progress_percent)
        if getattr(self.screen, "lines", 1) >= 2:
            try:
                boss = fdt.get_boss()
                state = getattr(boss, _STATE_ATTR, None)
                plan = state.get("render_plans", {}).pop(data.window_id, None) if state is not None else None
                if plan is not None:
                    _render_two_row_screen(self.screen, plan)
            except Exception as error:
                _report_failure(error)
        return result

    bar_cls.layout = _patched_layout
    window_cls.set_geometry = _patched_set_geometry
    tab_mgr_cls._pointer_in_title_bar_of = _patched_pointer_in_title_bar_of
    bar_cls.render = _patched_render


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
    state.setdefault("groups", {})
    state.setdefault("expanded", set())
    state.setdefault("cells", {})
    state.setdefault("render_plans", {})
    state.setdefault("hover", None)
    state.setdefault("uploading", set())
    state.setdefault("notice", None)
    _install_title_bar_hooks()
    current = boss.handle_window_title_bar_mouse
    if getattr(current, "__func__", None) is not _handle_title_bar_mouse:
        boss.handle_window_title_bar_mouse = MethodType(_handle_title_bar_mouse, boss)
        _stop_hover_timer(boss)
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


def _sanitize_dir_prefix(cwd: str) -> str:
    return _META.sanitize_dir_prefix(cwd)


def _is_generated_session(session: str, cwd: str | None = None) -> bool:
    return _META.is_generated_session(session, cwd)


def _session_name(window: Any) -> str:
    return _BAD_TITLE_CHARS.sub("", str(getattr(window, "user_vars", {}).get("astro_session", "")))


def _read_proc_bytes(path: str, limit: int = 65536) -> bytes | None:
    return _PROC.read_proc_bytes(path, limit)


def _proc_stat_fields(pid: int) -> list[str] | None:
    return _PROC.proc_stat_fields(pid, read_bytes=_read_proc_bytes)


def _is_shpool_daemon(pid: int) -> bool:
    return _PROC.is_shpool_daemon(pid, read_bytes=_read_proc_bytes)


def _find_shpool_daemon_pids(cache: dict[str, Any]) -> list[int]:
    return _PROC.find_shpool_daemon_pids(cache, read_bytes=_read_proc_bytes)


def _local_shpool_shell_pid(session: str, state: dict[str, Any] | None = None) -> int | None:
    return _PROC.local_shpool_shell_pid(
        session, state, _SHPOOL_CACHE,
        read_bytes=_read_proc_bytes,
        find_daemons=_find_shpool_daemon_pids,
    )


def _session_foreground_pid(session: str, state: dict[str, Any] | None = None) -> int | None:
    return _PROC.session_foreground_pid(
        session, state,
        local_shell_pid=_local_shpool_shell_pid,
        read_bytes=_read_proc_bytes,
    )


def _foreground_pid(window: Any, state: dict[str, Any] | None = None) -> int | None:
    return _PROC.foreground_pid(
        window, state,
        session_name=_session_name,
        session_fg_pid=_session_foreground_pid,
        read_bytes=_read_proc_bytes,
    )


def _read_claude_session(path: str) -> tuple[tuple[int, int, int], str | None, str | None] | None:
    return _META.read_claude_session(path)


def _claude_session_title(window: Any, pid: int | None = None) -> tuple[str | None, str | None]:
    return _PROC.claude_session_title(window, pid, fg_pid=_foreground_pid, read_claude=_read_claude_session)


def _read_agy_annotation(path: str) -> tuple[tuple[int, int, int], str | None] | None:
    return _META.read_agy_annotation(path)


def _agy_session_title(window: Any, pid: int | None = None) -> str | None:
    return _PROC.agy_session_title(window, pid, fg_pid=_foreground_pid, meta=_META)


def _detect_agent(window: Any, state: dict[str, Any] | None = None) -> str | None:
    return _PROC.detect_agent(
        window, state,
        agents=_AGENTS,
        session_name=_session_name,
        session_fg_pid=_session_foreground_pid,
        read_bytes=_read_proc_bytes,
    )


def _agent_title(window: Any, title: str, state: dict[str, Any], _detected: Any = _UNSET) -> tuple[str | None, str]:
    return _PROC.agent_title(
        window, title, state,
        detected=_detected,
        meta=_META,
        detect=_detect_agent,
        fg_pid_fn=_foreground_pid,
        agy_title_fn=_agy_session_title,
        claude_title_fn=_claude_session_title,
        session_name=_session_name,
    )


def _scan_agents(boss: Any, state: dict[str, Any]) -> set[int]:
    return _PROC.scan_agents(
        boss, state,
        detect=_detect_agent,
        agent_title_fn=_agent_title,
        session_name=_session_name,
    )


def _truncate_segments(segments: list[tuple[str, str]], columns: int) -> tuple[list[tuple[str, str]], int]:
    """Truncate (text, sgr) segments to `columns` cells with a dim ellipsis."""
    if columns <= 0:
        return [], 0
    plain = "".join(text for text, _ in segments)
    plain_width = fdt.wcswidth(plain)
    if plain_width <= columns:
        return [(text, sgr) for text, sgr in segments if text], plain_width
    if columns == 1:
        return [("\u2026", "\x1b[22;2;39m")], 1
    keep = fdt.truncate_point_for_length(plain, columns - 1)
    result: list[tuple[str, str]] = []
    used = 0
    for text, sgr in segments:
        piece = text[:max(0, keep - used)]
        used += len(text)
        if piece:
            result.append((piece, sgr))
    result.append(("\u2026", "\x1b[22;2;39m"))
    return result, fdt.wcswidth(plain[:keep]) + 1


def _styled(segments: list[tuple[str, str]], columns: int) -> tuple[str, int]:
    """Join (text, sgr) segments, truncated to `columns` cells with an ellipsis."""
    kept, width = _truncate_segments(segments, columns)
    parts = []
    for text, sgr in kept:
        parts.extend((sgr, text, "\x1b[22;23;39m"))
    return "".join(parts), width


def _wrap_plain_lines(text: str, columns: int, max_lines: int = 2) -> list[str]:
    """Wrap plain tooltip/notice text across up to `max_lines` rows at 1x scale."""
    clean = _BAD_TITLE_CHARS.sub("", str(text)).strip()
    if not clean or columns <= 0 or max_lines <= 0:
        return []
    lines: list[str] = []
    remaining = clean
    for idx in range(max_lines):
        if not remaining:
            break
        if fdt.wcswidth(remaining) <= columns:
            lines.append(remaining)
            break
        if idx == max_lines - 1:
            if columns == 1:
                lines.append("\u2026")
            else:
                keep = fdt.truncate_point_for_length(remaining, columns - 1)
                lines.append(remaining[:keep].rstrip() + "\u2026")
            break
        cut = fdt.truncate_point_for_length(remaining, columns)
        if cut <= 0:
            cut = 1
        space = remaining.rfind(" ", 0, cut + 1)
        if space > 0:
            lines.append(remaining[:space].rstrip())
            remaining = remaining[space:].lstrip()
        else:
            lines.append(remaining[:cut])
            remaining = remaining[cut:].lstrip()
    return lines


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
                  expanded: bool = False) -> list[tuple[Any, ...]]:
    columns = _available_columns(bar)
    if columns < 1:
        return []
    right_margin = _BUTTON_RIGHT_MARGIN_CELLS if columns >= 6 else 0
    separator = " "

    if _available_rows(bar) < 2:
        labels = [("add_right", "\ue906\ue900 "), ("add_below", "\ue906\ue901 "),
                  ("group", "\ue90a "),
                  ("equal_width", "\ue90b "), ("equal_height", "\ue90c "), ("copy", "\ue902 "),
                  ("copy_command", "\ue907 "), ("shortcuts", "\ue908 "),
                  ("zoom", ("\ue905" if is_zoomed else "\ue903") + " "), ("close", "\ue904 ")]

        def total_width() -> int:
            return sum(fdt.wcswidth(label) for _, label in labels) + len(separator) * (len(labels) - 1)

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
            labels.pop(keep)
        cursor = columns - right_margin - total_width()
        cells: list[tuple[Any, ...]] = []
        for action, label in labels:
            end = cursor + fdt.wcswidth(label)
            cells.append((action, cursor, end, label))
            cursor = end + len(separator)
        return cells

    row0 = [("add_right", "\ue906\ue900 "), ("add_below", "\ue906\ue901 "),
            ("group", "\ue90a "), ("equal_width", "\ue90b "), ("equal_height", "\ue90c ")]
    row1 = [("copy", "\ue902 "), ("copy_command", "\ue907 "), ("shortcuts", "\ue908 "),
            ("zoom", ("\ue905" if is_zoomed else "\ue903") + " "), ("close", "\ue904 ")]

    def row_width(items: list[tuple[str, str]]) -> int:
        if not items:
            return 0
        return sum(fdt.wcswidth(label) for _, label in items) + len(separator) * (len(items) - 1)

    def max_width() -> int:
        return max(row_width(row0), row_width(row1))

    limit = columns - right_margin
    if max_width() + 1 + title_width > limit:
        if expanded:
            row1.insert(0, ("collapse", "\ue90e "))
        else:
            row0 = [("expand", "\ue90d ")]
            row1 = [("close", "\ue904 ")]
    if max_width() > limit:
        separator = ""
    if max_width() > limit:
        row0 = [(action, label.rstrip()) for action, label in row0]
        row1 = [(action, label.rstrip()) for action, label in row1]
    while row0 and row_width(row0) > limit:
        row0.pop(0)
    while row1 and row_width(row1) > limit:
        if expanded and len(row1) > 2:
            row1.pop(1)
        elif len(row1) > 1:
            row1.pop(0)
        else:
            break
    cells = []
    for row_idx, items in ((0, row0), (1, row1)):
        if not items:
            continue
        cursor = max(0, limit - row_width(items))
        for action, label in items:
            end = cursor + fdt.wcswidth(label)
            cells.append((action, cursor, end, label, row_idx))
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
            markers.append(("\u25cf ", _color_sgr(_ATTENTION_COLOR, bold=True)))
        elif data.has_activity_since_last_focus and not data.is_active:
            markers.append(("\u2022 ", "\x1b[2m"))
        segments: list[tuple[str, str]] = []
        if group:
            segments.append((f"\u25cf{group} ", _group_sgr(group)))
        session = state.setdefault("sessions", {})[window.id] = _session_name(window)
        if session:
            label = _META.read_session_labels_cached(state).get(session, "")
            if not label:
                label = _BAD_TITLE_CHARS.sub("", str(getattr(window, "user_vars", {}).get("astro_label", ""))).strip()
            if label:
                if title and label.lower() == title.lower():
                    segments.append((_SESSION_GLYPH + " ", "\x1b[22;2;39m"))
                else:
                    segments.append((f"{_SESSION_GLYPH} {label}", "\x1b[22;2;39m"))
                    if agent is not None or title:
                        segments.append((" \u00b7 ", "\x1b[2m"))
            elif _is_generated_session(session, getattr(window, "cwd_of_child", None)) or (title and session.lower() == title.lower()):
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
        cols = _available_columns(bar)
        rows = _available_rows(bar)
        title_scale = 2 if rows >= 2 else 1
        title_width = sum(fdt.wcswidth(text) for text, _ in segments) * title_scale
        cells = _button_cells(bar, is_zoomed, title_width, window.id in state["expanded"])
        state["cells"][window.id] = cells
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
        if rows >= 2:
            menu_left = min((_unpack_cell(entry)[1] for entry in cells), default=cols)
            title_budget = max(0, menu_left - 1) if cells else cols
            plans = state.setdefault("render_plans", {})
            if hovered is not None:
                plans[window.id] = {
                    "scale": 1,
                    "lines": _wrap_plain_lines(_tooltip(hovered, is_zoomed, group), title_budget, _TITLE_BAR_ROWS),
                    "cells": cells,
                    "group": group,
                }
            elif active_notice is not None:
                plans[window.id] = {
                    "scale": 1,
                    "lines": _wrap_plain_lines(active_notice, title_budget, _TITLE_BAR_ROWS),
                    "cells": cells,
                    "group": group,
                }
            else:
                trunc_segs, _ = _truncate_segments(segments, title_budget // 2)
                plans[window.id] = {
                    "scale": 2,
                    "title_segments": trunc_segs,
                    "cells": cells,
                    "group": group,
                }
        else:
            state.get("render_plans", {}).pop(window.id, None)
        row0_cells = [entry for entry in cells if _unpack_cell(entry)[4] == 0]
        if not row0_cells:
            if hovered is not None:
                segments = [(_tooltip(hovered, is_zoomed, group), "\x1b[22;3;39m")]
            elif active_notice is not None:
                segments = [(active_notice, "\x1b[22;3;39m")]
            return _styled(segments, cols)[0]
        if hovered is not None:
            segments = [(_tooltip(hovered, is_zoomed, group), "\x1b[22;3;39m")]
        elif active_notice is not None:
            segments = [(active_notice, "\x1b[22;3;39m")]
        first_start = _unpack_cell(row0_cells[0])[1]
        title, width = _styled(segments, max(0, first_start - 1))
        parts = [title, " " * (first_start - width)]
        cursor = first_start
        for entry in row0_cells:
            action, start, end, label, _row = _unpack_cell(entry)
            parts.append(" " * (start - cursor))
            parts.extend((_group_sgr(group) if action == "group" else "\x1b[22;39m", label))
            cursor = end
        parts.append("\x1b[22;39m")
        parts.append(" " * (cols - cursor))
        return "".join(parts)
    except Exception as error:
        _report_failure(error)
        try:
            getattr(fdt.get_boss(), _STATE_ATTR)["cells"][data.window_id] = []
            getattr(fdt.get_boss(), _STATE_ATTR).get("render_plans", {}).pop(data.window_id, None)
        except Exception:
            pass
        return f"Controls unavailable | {title}"


def _hit_test(window: Any, x: float, y: float) -> str | None:
    bar = getattr(window, "_title_bar_screen", None)
    if bar is None:
        return None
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
    nrows = _available_rows(bar)
    row_height = (geometry.bottom - geometry.top) / nrows
    row = int((y - geometry.top) // row_height) if row_height > 0 else 0
    row = max(0, min(nrows - 1, row))
    cells = getattr(fdt.get_boss(), _STATE_ATTR)["cells"].get(window.id, [])
    for entry in cells:
        action, start, end, _label, cell_row = _unpack_cell(entry)
        if cell_row == row and start <= cell < end:
            return action
    return None


def _pointer_target(boss: Any, state: dict[str, Any]) -> tuple[int, str | None] | None:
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
        position = pointer.query(fdt.x11_window_id(os_window_id))
    except Exception as error:
        _report_failure(error)
        state["pointer"] = False
        if state.get("timer") is not None:
            _stop_hover_timer(boss)
            state["timer"] = fdt.add_timer(_poll_hover, _AGENT_CACHE_SECONDS, True)
        raise _NoPointer from error
    size = fdt.get_os_window_size(os_window_id)
    if position is None or not size or not size["width"]:
        return None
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
        connection = getattr(self, "_connection", None)
        if connection:
            self._connection = None
            self._lib.xcb_disconnect(connection)

    def __del__(self) -> None:
        self.close()


def _poll_hover(timer_id: int | None = None) -> None:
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
            _refresh_title_bars(boss, changed)
            return
        old = state["hover"]
        if target == old and not changed:
            return
        state["hover"] = target
        if target != old:
            changed |= {w for w in (old and old[0], target and target[0]) if w}
        _refresh_title_bars(boss, changed)
    except Exception as error:
        _report_failure(error)


def _prune_closed(boss: Any, state: dict[str, Any]) -> None:
    alive = boss.window_id_map
    for key in ("agents", "cells", "groups", "sessions", "render_plans"):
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
        _copy_command(window, output_only=bool(modifiers & fdt.GLFW_MOD_SHIFT))
        return
    elif action == "copy_output":
        _copy_command(window, output_only=True)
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
    elif action == "save_all_workspace":
        _save_workspace(boss, window, all_tabs=True)
        return
    elif action == "restore_workspace":
        _restore_workspace(boss, window)
        return
    elif action == "export_workspace":
        _export_workspace(boss, window)
        return
    elif action == "zoom":
        command = "toggle_layout stack"
    elif action == "close":
        command = "close_window_with_confirmation ignore-shell"
    else:
        return
    boss.combine(command, window_for_dispatch=window, dispatch_type="MouseEvent", raise_error=True)


def _splits_tab(window: Any) -> Any:
    return _LAYOUT.splits_tab(window)


def _launch_full_span(boss: Any, window: Any, horizontal: bool) -> None:
    _LAYOUT.launch_full_span(boss, window, horizontal, get_splits_tab=_splits_tab)


def _cycle_group(boss: Any, window: Any) -> None:
    groups = getattr(boss, _STATE_ATTR)["groups"]
    for window_id in [w for w in groups if w not in boss.window_id_map]:
        del groups[window_id]
    group = groups.pop(window.id, 0) + 1
    if group <= len(_GROUP_COLORS):
        groups[window.id] = group
    tab = window.tabref()
    if tab is not None:
        tab.update_window_title_bars()


def _equalize_group(boss: Any, window: Any, horizontal: bool) -> None:
    _LAYOUT.equalize_group(
        boss, window, horizontal,
        state_attr=_STATE_ATTR,
        unavailable_message=_message("equalize_unavailable"),
        get_splits_tab=_splits_tab,
    )


def _copy_command(window: Any, output_only: bool = False) -> None:
    from kitty.clipboard import set_clipboard_string
    from kitty.window import CommandOutput

    cmdline = window.last_cmd_cmdline
    if not cmdline:
        raise RuntimeError(_message("no_command"))
    text = window.as_text(as_ansi=True)
    markers = [m[1] for m in _PROMPT_MARKER.finditer(text) if not m[2]]
    if len(markers) < 2:
        text = window.as_text(as_ansi=True, add_history=True)
        markers = [m[1] for m in _PROMPT_MARKER.finditer(text) if not m[2]]
    has_output = len(markers) < 2 or markers[-1] == "C" or markers[-2:] == ["C", "A"]
    output = window.cmd_output(CommandOutput.last_run, as_ansi=False, add_wrap_markers=False) if has_output else ""
    if output_only:
        if not output:
            raise RuntimeError(_message("no_output"))
        set_clipboard_string(output)
        return
    set_clipboard_string(cmdline + "\n" + output)


def _show_shortcuts(boss: Any, window: Any) -> None:
    import json
    from functools import partial

    from kittens.command_palette.main import collect_keys_data, handle_result as palette_handle_result
    from kitty.config import common_opts_as_dict
    from kitty.constants import config_dir, kitten_exe
    from kitty.tabs import SpecialWindow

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
    palette.actions_on_close.append(partial(boss.on_kitten_finish, window.id, palette_handle_result))

    def restore_focus(closed_window: Any) -> None:
        if window.id in boss.window_id_map:
            boss.set_active_window(window, switch_os_window_if_needed=True)

    palette.actions_on_removal.append(restore_focus)


def _focus_next_attention(boss: Any, window: Any) -> Any:
    return _LAYOUT.focus_next_attention(
        boss, window,
        show_notice=_show_notice,
        no_attention_message=_message("no_attention"),
    )


def _workspace_path(name: str = "default") -> Any:
    return _LAYOUT.workspace_path(name)


def _serialized_leaf_ids(node: Any) -> list[int]:
    return _LAYOUT.serialized_leaf_ids(node)


def _save_workspace(boss: Any, window: Any, name: str = "default", all_tabs: bool = False) -> Any:
    return _LAYOUT.save_workspace(
        boss, window,
        state_attr=_STATE_ATTR,
        show_notice=_show_notice,
        message_fn=_message,
        session_name_fn=_session_name,
        name=name,
        all_tabs=all_tabs,
    )


def _restore_workspace(boss: Any, window: Any, name: str = "default") -> Any:
    return _LAYOUT.restore_workspace(
        boss, window,
        state_attr=_STATE_ATTR,
        meta=_META,
        ensure_installed=_ensure_installed,
        load_sibling=_load_sibling,
        group_colors=_GROUP_COLORS,
        show_notice=_show_notice,
        message_fn=_message,
        name=name,
    )


def _export_workspace(boss: Any, window: Any, name: str | None = None) -> Any:
    return _LAYOUT.export_workspace(
        boss, window,
        state_attr=_STATE_ATTR,
        meta=_META,
        show_notice=_show_notice,
        message_fn=_message,
        session_name_fn=_session_name,
        name=name,
    )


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
            state["pressed"].pop(os_window_id, None)
            if hit is not None:
                state["pressed"][os_window_id] = (window_id, hit, modifiers)
                boss.set_active_window(window, switch_os_window_if_needed=True)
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
    original(os_window_id, window_id, x, y, button, modifiers, action)


def main(args: list[str]) -> None:
    return None


from kittens.tui.handler import result_handler  # noqa: E402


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
        elif action in ("save_workspace", "save_all_workspace", "restore_workspace", "export_workspace") and len(args) >= 3:
            boss.set_active_window(window, switch_os_window_if_needed=True)
            if action == "save_workspace":
                _save_workspace(boss, window, name=args[2])
            elif action == "save_all_workspace":
                _save_workspace(boss, window, name=args[2], all_tabs=True)
            elif action == "restore_workspace":
                _restore_workspace(boss, window, name=args[2])
            else:
                _export_workspace(boss, window, name=args[2])
        elif action in ("add_right", "add_below", "group", "equal_width", "equal_height",
                        "copy", "copy_command", "copy_output", "shortcuts", "next_attention",
                        "save_workspace", "save_all_workspace", "restore_workspace", "export_workspace",
                        "zoom", "close", "expand", "collapse"):
            _activate(boss, window, action)
    except Exception as error:
        _report_failure(error)
        boss.show_error("Astro pane controls", str(error))
