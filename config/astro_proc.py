# SPDX-License-Identifier: GPL-3.0-or-later
"""Process, shpool, and agent CLI metadata resolution for Astro pane titles."""
from __future__ import annotations

import os
import re
import socket
import stat
import time
from typing import Any, Callable

SESSION_CLIENTS = ("shpool", "ssh", "astro-shell")
AGENT_CACHE_SECONDS = 2.0
_LEADING_SYMBOLS = re.compile(r"^[^\w~/.]+")
_UNSET = object()


def read_proc_bytes(path: str, limit: int = 65536) -> bytes | None:
    """Read a /proc file via os.open so unit-test mocks on builtins.open are untouched."""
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


def proc_stat_fields(pid: int, *, read_bytes: Callable[..., bytes | None] = read_proc_bytes) -> list[str] | None:
    raw = read_bytes(f"/proc/{pid}/stat", 4096)
    if not raw:
        return None
    try:
        return raw.decode("utf-8", errors="replace").rsplit(")", 1)[1].split()
    except IndexError:
        return None


def is_shpool_daemon(pid: int, *, read_bytes: Callable[..., bytes | None] = read_proc_bytes) -> bool:
    comm = read_bytes(f"/proc/{pid}/comm", 256)
    if comm is None or comm.strip() != b"shpool":
        return False
    cmdline = read_bytes(f"/proc/{pid}/cmdline", 4096)
    return cmdline is not None and b"daemon" in cmdline.split(b"\0")


def find_shpool_daemon_pids(
    cache: dict[str, Any],
    *,
    read_bytes: Callable[..., bytes | None] = read_proc_bytes,
) -> list[int]:
    cached = cache.get("_shpool_daemons")
    if isinstance(cached, list) and cached:
        alive = [pid for pid in cached if is_shpool_daemon(pid, read_bytes=read_bytes)]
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
                if is_shpool_daemon(pid, read_bytes=read_bytes):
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


def local_shpool_shell_pid(
    session: str,
    state: dict[str, Any] | None,
    default_cache: dict[str, Any],
    *,
    read_bytes: Callable[..., bytes | None] = read_proc_bytes,
    find_daemons: Callable[[dict[str, Any]], list[int]] | None = None,
) -> int | None:
    """Resolve the shell PID of a local shpool session without spawning subprocesses."""
    if not session:
        return None
    cache = state if state is not None else default_cache
    shells = cache.setdefault("_shpool_shells", {})
    cached = shells.get(session)
    if cached is not None:
        spid, starttime = cached
        fields = proc_stat_fields(spid, read_bytes=read_bytes)
        if fields is not None and len(fields) > 19 and fields[19] == starttime:
            return spid
    misses = cache.setdefault("_shpool_misses", {})
    now = time.monotonic()
    if now - misses.get(session, -10.0) < 1.0:
        return None
    daemon_pids = find_daemons(cache) if find_daemons is not None else find_shpool_daemon_pids(cache, read_bytes=read_bytes)
    if not daemon_pids:
        misses[session] = now
        return None
    new_shells: dict[str, tuple[int, str]] = {}
    for dpid in daemon_pids:
        child_pids: set[int] = set()
        try:
            with os.scandir(f"/proc/{dpid}/task") as tasks:
                for task in tasks:
                    raw_children = read_bytes(f"{task.path}/children", 16384)
                    if not raw_children:
                        continue
                    for token in raw_children.split():
                        if token.isdigit():
                            child_pids.add(int(token))
        except OSError:
            continue
        for spid in child_pids:
            env = read_bytes(f"/proc/{spid}/environ", 131072)
            if not env:
                continue
            sname = ""
            for item in env.split(b"\0"):
                if item.startswith(b"SHPOOL_SESSION_NAME="):
                    sname = item.split(b"=", 1)[1].decode("utf-8", errors="replace")
                    break
            if not sname:
                continue
            fields = proc_stat_fields(spid, read_bytes=read_bytes)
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


def session_foreground_pid(
    session: str,
    state: dict[str, Any] | None,
    *,
    local_shell_pid: Callable[[str, dict[str, Any] | None], int | None],
    read_bytes: Callable[..., bytes | None] = read_proc_bytes,
) -> int | None:
    shell_pid = local_shell_pid(session, state)
    if shell_pid is None:
        return None
    fields = proc_stat_fields(shell_pid, read_bytes=read_bytes)
    if fields is None or len(fields) <= 5:
        return None
    try:
        tpgid = int(fields[5])
    except ValueError:
        return None
    return tpgid if tpgid > 0 else shell_pid


def foreground_pid(
    window: Any,
    state: dict[str, Any] | None,
    *,
    session_name: Callable[[Any], str],
    session_fg_pid: Callable[[str, dict[str, Any] | None], int | None],
    read_bytes: Callable[..., bytes | None] = read_proc_bytes,
) -> int | None:
    try:
        pgrp = os.tcgetpgrp(window.child.child_fd)
    except (OSError, TypeError, AttributeError):
        return None
    session = session_name(window)
    if not session:
        return pgrp
    raw_comm = read_bytes(f"/proc/{pgrp}/comm", 256)
    comm = raw_comm.decode("utf-8", errors="replace").strip() if raw_comm is not None else ""
    if comm in ("shpool", "astro-shell"):
        return session_fg_pid(session, state)
    if comm == "ssh":
        return None
    return pgrp


def detect_agent(
    window: Any,
    state: dict[str, Any] | None,
    *,
    agents: dict[str, Any],
    session_name: Callable[[Any], str],
    session_fg_pid: Callable[[str, dict[str, Any] | None], int | None],
    read_bytes: Callable[..., bytes | None] = read_proc_bytes,
) -> str | None:
    try:
        pgrp = os.tcgetpgrp(window.child.child_fd)
        with open(f"/proc/{pgrp}/comm") as handle:
            name = handle.read().strip()
    except (OSError, TypeError, AttributeError):
        return None
    if name in SESSION_CLIENTS and (session := session_name(window)):
        if name in ("shpool", "astro-shell"):
            fg_pid = session_fg_pid(session, state)
            if fg_pid is not None:
                raw_comm = read_bytes(f"/proc/{fg_pid}/comm", 256)
                fg_name = raw_comm.decode("utf-8", errors="replace").strip() if raw_comm is not None else ""
                return fg_name if fg_name in agents else None
        # A persistent session (astro-session): its shell reports the agent.
        name = getattr(window, "user_vars", {}).get("astro_agent", "")
    return name if name in agents else None


def _process(pid: int, read_bytes: Callable[..., bytes | None]) -> tuple[str, list[str]]:
    comm = (read_bytes(f"/proc/{pid}/comm", 256) or b"").decode("utf-8", errors="replace").strip()
    raw = read_bytes(f"/proc/{pid}/cmdline", 65536) if comm == "ssh" else None
    return comm, [item.decode("utf-8", errors="replace") for item in (raw or b"").rstrip(b"\0").split(b"\0")]


def pane_host(
    window: Any,
    state: dict[str, Any] | None,
    *,
    meta: Any,
    session_name: Callable[[Any], str],
    session_fg_pid: Callable[[str, dict[str, Any] | None], int | None],
    read_bytes: Callable[..., bytes | None] = read_proc_bytes,
) -> str:
    """Name the machine the pane works on: this one, or where its ssh leads."""
    local = meta.host_label(socket.gethostname())
    try:
        pgrp = os.tcgetpgrp(window.child.child_fd)
    except (OSError, TypeError, AttributeError):
        return local
    comm, cmdline = _process(pgrp, read_bytes)
    if comm not in SESSION_CLIENTS:
        return local
    destination = meta.ssh_destination(cmdline) if comm == "ssh" else None
    if session := session_name(window):
        fg_pid = session_fg_pid(session, state) if comm != "ssh" else None
        if fg_pid is not None:
            comm, cmdline = _process(fg_pid, read_bytes)
            return meta.host_label(meta.ssh_destination(cmdline)) or local if comm == "ssh" else local
        # The session runs on another machine, which reports its name. Without
        # a report, name the destination of the pane's ssh client.
        reported = meta.host_label(getattr(window, "user_vars", {}).get("astro_host", ""))
        if reported:
            return reported
        if destination is None:
            for process in getattr(window.child, "foreground_processes", ()):
                arguments = process.get("cmdline") or [""]
                if os.path.basename(arguments[0]) == "ssh":
                    destination = meta.ssh_destination(arguments)
                    break
    return meta.host_label(destination) or local


def claude_session_title(
    window: Any,
    pid: int | None,
    *,
    fg_pid: Callable[[Any], int | None],
    read_claude: Callable[[str], tuple[tuple[int, int, int], str | None, str | None] | None],
) -> tuple[str | None, str | None]:
    """Read Claude Code's session name and source from ~/.claude/sessions/<pid>.json."""
    try:
        if pid is None:
            pid = fg_pid(window)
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
        parsed = read_claude(path)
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


def agy_session_title(
    window: Any,
    pid: int | None,
    *,
    fg_pid: Callable[[Any], int | None],
    meta: Any,
) -> str | None:
    """Read only the title annotation for this process's held session lock."""
    try:
        pgrp = pid if pid is not None else fg_pid(window)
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
        found = meta.find_agy_annotation(pgrp)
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


def agent_title(
    window: Any,
    title: str,
    state: dict[str, Any],
    *,
    detected: Any = _UNSET,
    meta: Any,
    detect: Callable[[Any, dict[str, Any]], str | None],
    fg_pid_fn: Callable[[Any, dict[str, Any]], int | None],
    agy_title_fn: Callable[..., str | None],
    claude_title_fn: Callable[..., tuple[str | None, str | None]],
    session_name: Callable[[Any], str],
) -> tuple[str | None, str]:
    """Return the agent CLI running in the pane and its cleaned-up title."""
    cache = state.setdefault("agents", {})
    now = time.monotonic()
    cached = cache.get(window.id)
    if cached is not None and cached[1] == title and now - cached[0] < AGENT_CACHE_SECONDS:
        return cached[2], cached[3]
    agent = detect(window, state) if detected is _UNSET else detected
    fg_pid = fg_pid_fn(window, state) if agent in ("agy", "claude", "codex") else None
    agy_title = None
    claude_title = None
    claude_source = None
    codex_title = None
    if agent == "agy":
        agy_title = agy_title_fn(window) if fg_pid is None else agy_title_fn(window, pid=fg_pid)
    elif agent == "claude" and fg_pid is not None:
        claude_title, claude_source = claude_title_fn(window, pid=fg_pid)
    elif agent == "codex":
        stripped = _LEADING_SYMBOLS.sub("", title).strip()
        codex_title = meta.codex_session_title(
            pid=fg_pid,
            title_uuid=stripped if meta.UUID_RE.fullmatch(stripped) else None,
            home=os.path.expanduser("~"),
            cache=state,
        )
    remote_title = meta.clean_title(getattr(window, "user_vars", {}).get("astro_title", "")) if fg_pid is None else None
    explicit_title = agy_title or codex_title or (claude_title if claude_source in ("user", "auto") else None) or remote_title
    shown = explicit_title or title
    if agent is not None:
        if explicit_title is None:
            shown = _LEADING_SYMBOLS.sub("", shown).strip()
        defaults = {
            "claude": ("claude", "claude code"),
            "codex": ("codex",),
            "hermes": ("hermes", "hermes agent"),
            "agy": ("agy",),
        }
        if shown.lower() in defaults[agent]:
            shown = ""
        if agent == "claude" and not shown and claude_title:
            shown = claude_title
        if agent == "codex" and (not shown or meta.UUID_RE.fullmatch(shown)):
            cwd = ""
            if fg_pid is not None and session_name(window):
                try:
                    cwd = os.readlink(f"/proc/{fg_pid}/cwd")
                except OSError:
                    cwd = ""
            if not cwd:
                cwd = window.cwd_of_child or ""
            shown = "~" if cwd == os.path.expanduser("~") else os.path.basename(cwd.rstrip("/"))
    cache[window.id] = (now, title, agent, shown)
    return agent, shown


def scan_agents(
    boss: Any,
    state: dict[str, Any],
    *,
    detect: Callable[[Any, dict[str, Any]], str | None],
    agent_title_fn: Callable[..., tuple[str | None, str]],
    session_name: Callable[[Any], str],
    host: Callable[[Any, dict[str, Any]], str] | None = None,
) -> set[int]:
    """Return visible panes whose agent, session, host, or title changed."""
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
                agent = detect(window, state)
                if cached[2] != agent or session_name(window) != state.get("sessions", {}).get(window.id, ""):
                    del cache[window.id]
                    changed.add(window.id)
                elif agent in ("agy", "claude", "codex"):
                    del cache[window.id]
                    if agent_title_fn(window, cached[1], state, _detected=agent)[1] != cached[3]:
                        changed.add(window.id)
                shown_host = state.get("hosts", {}).get(window.id)
                if host is not None and shown_host is not None and host(window, state) != shown_host:
                    changed.add(window.id)
    return changed
