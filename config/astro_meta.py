# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared metadata, language, session-title, and display-width helpers for Astro."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
import tempfile
import unicodedata

# Agent CLIs by foreground process name: badge glyph, label, and optional RGB color.
AGENTS: dict[str, tuple[str, str, str | None]] = {
    "claude": ("\u273b", "Claude", None),
    "codex": ("\u203a_", "Codex", None),
    "hermes": ("\u2624", "Hermes", None),
    "agy": ("\u203a_", "agy", None),
}
SHELL_COMMS = ("bash", "sh", "zsh", "fish", "dash", "login")
BAD_TITLE_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")
UUID_RE = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
LABEL_MAX_CHARS = 48
LABELS_MAX_BYTES = 65536
CODEX_INDEX_MAX_BYTES = 4 * 1024 * 1024
_MIXED_HEX4_SESSION = re.compile(r"^[A-Za-z0-9_.-]+-(?=.*[0-9])(?=.*[a-f])[0-9a-f]{4}$")
_NUMERIC_OR_HEX4_SESSION = re.compile(r"^([A-Za-z0-9_.-]+)-(?:[0-9a-f]{4}|[1-9][0-9]?)$")
_AGY_TITLE_RE = re.compile(r'^\s*title\s*:\s*("(?:[^"\\]|\\.)*")', re.M)


def config_directory() -> Path:
    return Path(
        os.environ.get("KITTY_CONFIG_DIRECTORY")
        or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kitty"
    )


def language(config_dir: str | Path | None = None) -> str:
    """Follow Astro's pane_controls_lang override, then the system locale."""
    directory = Path(config_dir) if config_dir is not None else config_directory()
    try:
        chosen = (directory / "pane_controls_lang").read_text(encoding="utf-8", errors="replace").strip().lower()
        if chosen in ("de", "en"):
            return chosen
    except OSError:
        pass
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if value := os.environ.get(name):
            return "de" if value.lower().startswith("de") else "en"
    return "en"


def clean_title(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return BAD_TITLE_CHARS.sub("", value).strip() or None


# ssh options that take a value, either attached (-p22) or as the next argument.
_SSH_OPTION = re.compile(r"-[^BbcDEeFIiJLlmOoPpQRSWw]*(?:[BbcDEeFIiJLlmOoPpQRSWw](.*))?", re.S)
_IP_ADDRESS = re.compile(r"[0-9.]+|[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*(?:%.*)?")


def ssh_destination(cmdline: list[str]) -> str | None:
    """Return the destination argument of an ssh client command line."""
    arguments = iter(cmdline[1:])
    for argument in arguments:
        if argument == "--":
            return next(arguments, None) or None
        if not argument.startswith("-") or argument == "-":
            return argument or None
        option = _SSH_OPTION.fullmatch(argument)
        if option is not None and option.group(1) == "":
            next(arguments, None)
    return None


def host_label(destination: object) -> str:
    """Shorten an ssh destination or hostname to the name shown in pane titles."""
    host = BAD_TITLE_CHARS.sub("", destination).strip() if isinstance(destination, str) else ""
    if host.startswith("ssh://"):
        host = host[6:].split("/", 1)[0]
        host = re.sub(r":\d+$", "", host)
    host = host.rsplit("@", 1)[-1].strip("[]")
    if not _IP_ADDRESS.fullmatch(host):
        host = host.split(".", 1)[0]
    return truncate_display(host, 24)


def without_host_prefix(title: str, host: str) -> str:
    """Drop the "host: " or "user@host: " that shells put before the directory."""
    prefix, separator, rest = title.partition(":")
    if separator and host and host_label(prefix).lower() == host.lower() and " " not in prefix:
        return rest.strip()
    return title


def sanitize_dir_prefix(cwd: str) -> str:
    name = os.path.basename(cwd.rstrip("/"))
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-.")[:24]


def is_generated_session(name: str, cwd: str | None = None) -> bool:
    """True for auto-generated shpool placeholder IDs such as home-0bd9 or home-1."""
    if not name:
        return False
    if _MIXED_HEX4_SESSION.fullmatch(name):
        return True
    match = _NUMERIC_OR_HEX4_SESSION.fullmatch(name)
    if not match:
        return False
    prefix = match.group(1)
    if prefix in ("home", "session"):
        return True
    return bool(cwd and prefix == sanitize_dir_prefix(cwd))


def read_regular_file(path: str | Path, limit: int) -> tuple[tuple[int, int, int], str] | None:
    """Read a regular file without following symlinks or blocking on FIFOs."""
    try:
        fd = os.open(os.fspath(path), os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        with os.fdopen(fd, encoding="utf-8", errors="replace") as handle:
            st = os.fstat(handle.fileno())
            if not stat.S_ISREG(st.st_mode):
                return None
            return (st.st_ino, st.st_mtime_ns, st.st_size), handle.read(limit)
    except OSError:
        return None


def read_claude_session(path: str | Path) -> tuple[tuple[int, int, int], str | None, str | None] | None:
    loaded = read_regular_file(path, 65536)
    if loaded is None:
        return None
    stat_key, raw = loaded
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    title = clean_title(data.get("name"))
    raw_source = data.get("nameSource")
    source = raw_source if isinstance(raw_source, str) else None
    return stat_key, title, source


def claude_session_title(pid: int, home: str | Path | None = None) -> tuple[str | None, str | None]:
    """Read Claude Code's session name and source from ~/.claude/sessions/<pid>.json."""
    root = Path(home) if home is not None else Path.home()
    parsed = read_claude_session(root / ".claude" / "sessions" / f"{pid}.json")
    if parsed is None:
        return None, None
    return parsed[1], parsed[2]


def read_agy_annotation(path: str | Path) -> tuple[tuple[int, int, int], str | None] | None:
    loaded = read_regular_file(path, 16384)
    if loaded is None:
        return None
    stat_key, annotation = loaded
    match = _AGY_TITLE_RE.search(annotation)
    if not match:
        return stat_key, None
    try:
        title = clean_title(json.loads(match[1]))
    except ValueError:
        return None
    return stat_key, title


def find_agy_annotation(pid: int) -> tuple[str, str, str, tuple[int, int, int], str] | None:
    """Find the title annotation matching an agy process's open presence lock."""
    try:
        with os.scandir(f"/proc/{pid}/fd") as descriptors:
            for entry in descriptors:
                try:
                    lock = os.readlink(entry.path)
                except OSError:
                    continue
                if not lock.startswith("/") or not lock.endswith(".lock"):
                    continue
                directory, filename = os.path.split(lock)
                root, directory = os.path.split(directory)
                session_id, suffix = os.path.splitext(filename)
                if (directory != "presence" or suffix != ".lock"
                        or not UUID_RE.fullmatch(session_id)
                        or os.path.basename(root) != "antigravity-cli"):
                    continue
                path = os.path.join(root, "annotations", session_id + ".pbtxt")
                parsed = read_agy_annotation(path)
                if parsed is None:
                    continue
                stat_key, title = parsed
                if title is not None:
                    return entry.path, lock, path, stat_key, title
    except OSError:
        return None
    return None


def agy_session_title(pid: int) -> str | None:
    found = find_agy_annotation(pid)
    return found[4] if found is not None else None


def _char_width(ch: str) -> int:
    if unicodedata.combining(ch) or unicodedata.category(ch) in ("Mn", "Me", "Cf", "Cc"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: str) -> int:
    """Terminal cell width estimate using standard-library Unicode tables."""
    return sum(_char_width(ch) for ch in text)


def truncate_display(text: str, max_width: int, ellipsis: str = "\u2026") -> str:
    """Truncate text to at most max_width terminal cells, appending ellipsis if cut."""
    if display_width(text) <= max_width:
        return text
    if max_width <= 0:
        return ""
    ell_width = display_width(ellipsis)
    if max_width <= ell_width:
        return ellipsis if max_width == ell_width else ""
    budget = max_width - ell_width
    out: list[str] = []
    used = 0
    for ch in text:
        width = _char_width(ch)
        if used + width > budget:
            break
        out.append(ch)
        used += width
    return "".join(out) + ellipsis


def session_labels_path() -> Path:
    state_home = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return state_home / "astro" / "session-labels.json"


def _clean_label(value: object) -> str | None:
    cleaned = clean_title(value)
    if not cleaned:
        return None
    return cleaned[:LABEL_MAX_CHARS].strip() or None


def read_session_labels(path: Path | None = None) -> dict[str, str]:
    target = path if path is not None else session_labels_path()
    loaded = read_regular_file(target, LABELS_MAX_BYTES)
    if loaded is None:
        return {}
    try:
        data = json.loads(loaded[1])
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    result: dict[str, str] = {}
    for key, value in data.items():
        if isinstance(key, str) and key:
            cleaned = _clean_label(value)
            if cleaned:
                result[key] = cleaned
    return result


def read_session_labels_cached(cache: dict, path: Path | None = None) -> dict[str, str]:
    target = path if path is not None else session_labels_path()
    key_path = str(target)
    try:
        st = os.lstat(target)
    except OSError:
        cache["_session_labels"] = (key_path, None, {})
        return {}
    if not stat.S_ISREG(st.st_mode):
        return {}
    stat_key = (st.st_ino, st.st_mtime_ns, st.st_size)
    cached = cache.get("_session_labels")
    if cached is not None and cached[0] == key_path and cached[1] == stat_key:
        return cached[2]
    labels = read_session_labels(target)
    cache["_session_labels"] = (key_path, stat_key, labels)
    return labels


def write_session_labels(labels: dict[str, str], path: Path | None = None) -> None:
    target = path if path is not None else session_labels_path()
    sanitized = {
        k: cleaned
        for k, v in sorted(labels.items())
        if isinstance(k, str) and k and (cleaned := _clean_label(v))
    }
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    target.parent.chmod(0o700)
    payload = json.dumps(sanitized, ensure_ascii=False, indent=2) + "\n"
    temporary = None
    try:
        fd, temporary = tempfile.mkstemp(prefix=".session-labels-", dir=target.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        temporary = None
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def set_session_label(session_id: str, label: str | None, path: Path | None = None) -> str | None:
    labels = read_session_labels(path)
    cleaned = _clean_label(label)
    if cleaned is None:
        if session_id in labels:
            del labels[session_id]
            write_session_labels(labels, path)
        return None
    labels[session_id] = cleaned
    write_session_labels(labels, path)
    return cleaned


def prune_session_labels(live_ids: set[str], path: Path | None = None) -> None:
    target = path if path is not None else session_labels_path()
    if not target.is_file():
        return
    labels = read_session_labels(target)
    kept = {k: v for k, v in labels.items() if k in live_ids}
    if kept != labels:
        write_session_labels(kept, target)


def read_codex_index(path: Path, cache: dict | None = None) -> dict[str, str]:
    """Read Codex's session_index.jsonl into a lowercase UUID -> thread_name map."""
    try:
        st = os.lstat(path)
    except OSError:
        return {}
    if not stat.S_ISREG(st.st_mode):
        return {}
    stat_key = (st.st_ino, st.st_mtime_ns, st.st_size)
    path_str = str(path)
    if cache is not None:
        cached = cache.get("_codex_index")
        if cached is not None and cached[0] == path_str and cached[1] == stat_key:
            return cached[2]
    loaded = read_regular_file(path, CODEX_INDEX_MAX_BYTES)
    if loaded is None:
        return {}
    mapping: dict[str, str] = {}
    for line in loaded[1].splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        sid = item.get("id")
        if not isinstance(sid, str) or not UUID_RE.fullmatch(sid):
            continue
        title = clean_title(item.get("thread_name"))
        if title:
            mapping[sid.lower()] = title
    if cache is not None:
        cache["_codex_index"] = (path_str, stat_key, mapping)
    return mapping


def find_codex_session_id(pid: int) -> str | None:
    """Find the active Codex session UUID from an open .codex/sessions/*.jsonl fd."""
    try:
        with os.scandir(f"/proc/{pid}/fd") as descriptors:
            for entry in descriptors:
                try:
                    target = os.readlink(entry.path)
                except OSError:
                    continue
                if "/.codex/sessions/" not in target or not target.endswith(".jsonl"):
                    continue
                match = UUID_RE.search(os.path.basename(target))
                if match:
                    return match.group(0).lower()
    except OSError:
        return None
    return None


def codex_session_title(
    pid: int | None = None,
    title_uuid: str | None = None,
    home: str | Path | None = None,
    cache: dict | None = None,
) -> str | None:
    """Resolve a Codex session's thread_name by exact UUID, never guessing from recents."""
    sid: str | None = None
    if title_uuid and UUID_RE.fullmatch(title_uuid):
        sid = title_uuid.lower()
    elif pid is not None:
        sid = find_codex_session_id(pid)
    if not sid:
        return None
    root = Path(home) if home is not None else Path.home()
    return read_codex_index(root / ".codex" / "session_index.jsonl", cache=cache).get(sid)
