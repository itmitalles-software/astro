#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Split-layout actions, named/multi-tab workspaces, and Kitty session export."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
from typing import Any, Callable

WORKSPACE_MAX_PANES = 32
WORKSPACE_MAX_BYTES = 262144
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
SAFE_SESSION_NAME = SAFE_NAME_RE


def _load_meta() -> Any:
    # __file__ is missing when kitty exec()s a kitten.
    path = Path(_load_meta.__code__.co_filename).resolve().with_name("astro_meta.py")
    spec = importlib.util.spec_from_file_location("astro_meta", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def splits_tab(window: Any) -> Any:
    tab = window.tabref()
    if tab is None:
        return None
    if tab.current_layout.name == "stack":
        tab.last_used_layout()
    if tab.current_layout.name != "splits":
        tab.goto_layout("splits", raise_exception=True)
    return tab


def launch_full_span(
    boss: Any,
    window: Any,
    horizontal: bool,
    *,
    get_splits_tab: Callable[[Any], Any] = splits_tab,
) -> None:
    """Append one full-height column or full-width row around the old layout."""
    from kitty.launch import launch, parse_launch_args
    from kitty.layout.splits import Pair

    tab = get_splits_tab(window)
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


def equalize_group(
    boss: Any,
    window: Any,
    horizontal: bool,
    *,
    state_attr: str,
    unavailable_message: str,
    get_splits_tab: Callable[[Any], Any] = splits_tab,
) -> None:
    """Give every pane in the clicked pane's group the same width or height."""
    from kitty.layout.base import lgd
    from kitty.layout.splits import Pair

    tab = get_splits_tab(window)
    if tab is None:
        return
    root = tab.current_layout.pairs_root
    groups = getattr(boss, state_attr)["groups"]
    wanted = groups.get(window.id)
    panes = {group.id: group for group in tab.windows.iter_all_layoutable_groups()}
    members = {
        group.id for group in panes.values()
        if wanted is None or any(groups.get(w.id) == wanted for w in group.windows)
    }
    if len(members) < 2:
        return
    tab.current_layout._set_dimensions(tab.windows)
    cell = lgd.cell_width if horizontal else lgd.cell_height
    if cell <= 0 or any(group.geometry is None for group in panes.values()):
        raise RuntimeError(unavailable_message)
    sides = ("left", "right") if horizontal else ("top", "bottom")
    border_mult = 0 if lgd.draw_minimal_borders else 1
    decorations = {
        wid: sum(group.decoration(side, border_mult=border_mult) for side in sides)
        for wid, group in panes.items()
    }
    current_cells = {
        wid: (
            (group.geometry.right - group.geometry.left) if horizontal
            else (group.geometry.bottom - group.geometry.top)
        ) // cell
        for wid, group in panes.items()
    }

    def extent(pair: Any, first: bool) -> int:
        edges = pair.first_extent if first else pair.second_extent
        return (edges.right - edges.left) if horizontal else (edges.bottom - edges.top)

    def size(pair: Any) -> int:
        return pair.width if horizontal else pair.height

    bounds: dict[Any, tuple[int, int]] = {}

    def measure(node: Any, cells: int, rounding: int) -> tuple[int, int] | None:
        if node is None:
            return 0, 0
        if not isinstance(node, Pair):
            if node not in current_cells or node not in decorations:
                return None
            count = cells if node in members else current_cells[node]
            if count < 1:
                return None
            extra = rounding if node in members else 0
            span = (
                decorations[node] + count * cell,
                decorations[node] + (count + extra + 1) * cell - 1,
            )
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
            changes.append((node, (first + bw + 0.5) / target))
        plan(node.one, first, changes)
        plan(node.two, target - first - 2 * bw, changes)

    target = size(root)
    preferred = sum(current_cells[wid] for wid in members) / len(members)
    candidates = sorted(range(1, target // cell + 1), key=lambda count: abs(count - preferred))
    for rounding in (0, 1):
        for cells in candidates:
            bounds.clear()
            span = measure(root, cells, rounding)
            if span is None or not span[0] <= target <= span[1]:
                continue
            changes: list[tuple[Any, float]] = []
            plan(root, target, changes)
            for node, bias in changes:
                node.bias = bias
            if changes:
                tab.relayout()
            return
    raise RuntimeError(unavailable_message)


def focus_next_attention(
    boss: Any,
    window: Any,
    *,
    show_notice: Callable[[Any, int | None, str], None],
    no_attention_message: str,
) -> Any:
    """Focus the next pane awaiting input, or else with unseen activity."""
    entries: list[tuple[Any, Any, Any]] = []
    for manager in boss.os_window_map.values():
        for tab in manager.tabs:
            for group in tab.windows.iter_all_layoutable_groups():
                for candidate in group.windows:
                    entries.append((manager, tab, candidate))
    if not entries:
        show_notice(boss, window.id, no_attention_message)
        return None
    current_index = next((i for i, (_, _, c) in enumerate(entries) if c.id == window.id), -1)
    ordered = entries[current_index + 1:] + entries[:max(0, current_index)]
    target = next((item for item in ordered if getattr(item[2], "needs_attention", False)), None)
    if target is None:
        target = next(
            (
                item for item in ordered
                if getattr(item[2], "has_activity_since_last_focus", False)
                and not getattr(item[2], "is_active", False)
            ),
            None,
        )
    if target is None:
        show_notice(boss, window.id, no_attention_message)
        return None
    manager, tab, win = target
    if getattr(manager, "active_tab", None) is not tab and callable(getattr(boss, "set_active_tab", None)):
        boss.set_active_tab(tab)
    boss.set_active_window(win, switch_os_window_if_needed=True)
    return win


def _cache_root() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "astro"


def _normalize_workspace_name(name: str | None) -> str:
    candidate = (name or "default").strip() or "default"
    if candidate in (".", "..") or not SAFE_NAME_RE.fullmatch(candidate):
        raise ValueError(f"Invalid workspace name: {candidate!r}")
    return candidate


def workspace_path(name: str = "default") -> Path:
    normalized = _normalize_workspace_name(name)
    root = _cache_root()
    if normalized == "default":
        return root / "workspace.json"
    return root / "workspaces" / f"{normalized}.json"


def list_workspaces() -> list[str]:
    names: list[str] = []
    if (_cache_root() / "workspace.json").is_file():
        names.append("default")
    ws_dir = _cache_root() / "workspaces"
    if ws_dir.is_dir():
        for entry in sorted(ws_dir.iterdir()):
            if entry.is_file() and entry.suffix == ".json" and SAFE_NAME_RE.fullmatch(entry.stem):
                if entry.stem != "default":
                    names.append(entry.stem)
    return names


def serialized_leaf_ids(node: Any, max_panes: int = WORKSPACE_MAX_PANES) -> list[int]:
    """Return leaf group IDs from Pair.serialize(), rejecting invalid structures."""
    leaves: list[int] = []

    def walk(item: Any) -> None:
        if len(leaves) > max_panes:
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


def _atomic_write_private(path: Path, payload: str, prefix: str = ".workspace-") -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    temporary = None
    try:
        fd, temporary = tempfile.mkstemp(prefix=prefix, dir=path.parent)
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


def _serialize_tab(
    tab: Any,
    state: dict[str, Any],
    session_name_fn: Callable[[Any], str],
    max_panes: int = WORKSPACE_MAX_PANES,
) -> dict[str, Any] | None:
    tree = tab.current_layout.pairs_root.serialize()
    leaf_ids = serialized_leaf_ids(tree, max_panes=max_panes)
    if not 1 <= len(leaf_ids) <= max_panes or len(leaf_ids) != len(set(leaf_ids)):
        return None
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
            "session": sessions_map.get(win.id) or session_name_fn(win),
            "cwd": getattr(win, "cwd_of_child", None) or "",
            "group": groups_map.get(win.id),
        }
    return {"tree": tree, "panes": panes}


def _extract_tabs(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        raise ValueError("invalid workspace root")
    version = data.get("version")
    if version == 1:
        raw_tabs = [{"tree": data.get("tree"), "panes": data.get("panes")}]
    elif version == 2:
        raw_tabs = data.get("tabs")
        if not isinstance(raw_tabs, list) or not raw_tabs:
            raise ValueError("missing tabs list")
    else:
        raise ValueError("unsupported workspace version")
    total = 0
    tabs: list[dict[str, Any]] = []
    for entry in raw_tabs:
        if not isinstance(entry, dict) or not isinstance(entry.get("panes"), dict):
            raise ValueError("invalid tab entry")
        leaf_ids = serialized_leaf_ids(entry.get("tree"))
        if not 1 <= len(leaf_ids) <= WORKSPACE_MAX_PANES or len(leaf_ids) != len(set(leaf_ids)):
            raise ValueError("invalid pane count")
        total += len(leaf_ids)
        if total > WORKSPACE_MAX_PANES:
            raise ValueError("too many panes across tabs")
        tabs.append({"tree": entry["tree"], "panes": entry["panes"], "leaf_ids": leaf_ids})
    return tabs


def save_workspace(
    boss: Any,
    window: Any,
    *,
    state_attr: str,
    show_notice: Callable[[Any, int | None, str], None],
    message_fn: Callable[[str], str],
    session_name_fn: Callable[[Any], str],
    name: str = "default",
    all_tabs: bool = False,
) -> Path | None:
    try:
        path = workspace_path(name)
    except ValueError:
        show_notice(boss, window.id, message_fn("workspace_invalid"))
        return None
    state = getattr(boss, state_attr, {})
    if all_tabs:
        manager = None
        for candidate in boss.os_window_map.values():
            if any(tab is window.tabref() for tab in getattr(candidate, "tabs", ())):
                manager = candidate
                break
        if manager is None:
            show_notice(boss, window.id, message_fn("workspace_not_splits"))
            return None
        tabs_data = []
        total_panes = 0
        for tab in manager.tabs:
            if getattr(getattr(tab, "current_layout", None), "name", None) != "splits":
                continue
            remaining = WORKSPACE_MAX_PANES - total_panes
            if remaining < 1:
                show_notice(boss, window.id, message_fn("workspace_invalid"))
                return None
            serialized = _serialize_tab(tab, state, session_name_fn, max_panes=remaining)
            if serialized is None:
                show_notice(boss, window.id, message_fn("workspace_invalid"))
                return None
            total_panes += len(serialized_leaf_ids(serialized["tree"]))
            tabs_data.append(serialized)
        if not tabs_data:
            show_notice(boss, window.id, message_fn("workspace_not_splits"))
            return None
        payload = json.dumps({"version": 2, "tabs": tabs_data}, indent=2) + "\n"
        _atomic_write_private(path, payload)
        show_notice(boss, window.id, message_fn("workspace_saved").format(count=total_panes))
        return path
    tab = window.tabref()
    if tab is None or tab.current_layout.name != "splits":
        show_notice(boss, window.id, message_fn("workspace_not_splits"))
        return None
    serialized = _serialize_tab(tab, state, session_name_fn)
    if serialized is None:
        show_notice(boss, window.id, message_fn("workspace_invalid"))
        return None
    leaf_count = len(serialized_leaf_ids(serialized["tree"]))
    payload = json.dumps({"version": 1, **serialized}, indent=2) + "\n"
    _atomic_write_private(path, payload)
    show_notice(boss, window.id, message_fn("workspace_saved").format(count=leaf_count))
    return path


def restore_workspace(
    boss: Any,
    window: Any,
    *,
    state_attr: str,
    meta: Any,
    ensure_installed: Callable[[Any], dict[str, Any]],
    load_sibling: Callable[[str, str], Any],
    group_colors: tuple[str, ...],
    show_notice: Callable[[Any, int | None, str], None],
    message_fn: Callable[[str], str],
    name: str = "default",
) -> Any:
    from kitty.launch import launch, parse_launch_args
    from kitty.layout.splits import Pair

    try:
        path = workspace_path(name)
    except ValueError:
        show_notice(boss, window.id, message_fn("workspace_invalid"))
        return None
    loaded = meta.read_regular_file(path, WORKSPACE_MAX_BYTES)
    if loaded is None:
        show_notice(boss, window.id, message_fn("workspace_missing"))
        return None
    try:
        data = json.loads(loaded[1])
        tabs_data = _extract_tabs(data)
    except (ValueError, TypeError):
        show_notice(boss, window.id, message_fn("workspace_invalid"))
        return None
    sessions_mod = load_sibling("astro_sessions.py", "astro_sessions")
    host = sessions_mod.session_host()
    state = getattr(boss, state_attr, None)
    if state is None:
        state = ensure_installed(boss)
    groups_map = state.setdefault("groups", {})
    last_tab = None
    first_overall_window = None
    total_panes = 0
    for tab_data in tabs_data:
        tree = tab_data["tree"]
        panes = tab_data["panes"]
        leaf_ids = tab_data["leaf_ids"]
        id_map: dict[int, int] = {}
        tab = None
        for index, old_id in enumerate(leaf_ids):
            info = panes.get(str(old_id))
            info = info if isinstance(info, dict) else {}
            raw_session = info.get("session")
            session_name = raw_session if isinstance(raw_session, str) and SAFE_SESSION_NAME.fullmatch(raw_session) else None
            raw_cwd = info.get("cwd")
            cwd = raw_cwd if isinstance(raw_cwd, str) and os.path.isabs(raw_cwd) else None
            launch_args = ["--type=tab" if index == 0 else "--type=window"]
            if host is None and cwd and os.path.isdir(cwd):
                launch_args.append(f"--cwd={cwd}")
            if session_name:
                valid_cwd = cwd if (host is not None or (cwd and os.path.isdir(cwd))) else None
                command = sessions_mod.session_command("new", host, valid_cwd, name=session_name)
                launch_args.extend(["--", *command])
            spec = parse_launch_args(launch_args)
            added = launch(boss, spec.opts, spec.args, target_tab=tab)
            if added is None:
                raise RuntimeError("Could not launch workspace pane")
            if index == 0:
                if first_overall_window is None:
                    first_overall_window = added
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
            if isinstance(grp, int) and not isinstance(grp, bool) and 1 <= grp <= len(group_colors):
                groups_map[added.id] = grp
        root = Pair()
        root.unserialize(tree, id_map.__getitem__)
        tab.current_layout.pairs_root = root
        tab.relayout()
        tab.update_window_title_bars()
        last_tab = tab
        total_panes += len(leaf_ids)
    if first_overall_window is not None:
        show_notice(boss, first_overall_window.id, message_fn("workspace_restored").format(count=total_panes))
    return last_tab


def _clean_path_arg(value: object) -> str | None:
    if not isinstance(value, str) or not value or not os.path.isabs(value):
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 or 0x80 <= ord(ch) <= 0x9F for ch in value):
        return None
    return value


def _format_launch(tag: str, info: dict[str, Any], location: str | None = None, bias_pct: float | None = None) -> list[str]:
    lines: list[str] = []
    session = info.get("session")
    if isinstance(session, str) and SAFE_SESSION_NAME.fullmatch(session):
        lines.append(f"# session: {session}")
    parts = ["launch"]
    if location is not None:
        parts.append(f"--location={location}")
    if bias_pct is not None:
        parts.append(f"--bias={bias_pct:g}")
    cwd = _clean_path_arg(info.get("cwd"))
    if cwd:
        safe_cwd = shlex.quote(cwd) if any(ch.isspace() or ch in "'\"$`\\" for ch in cwd) else cwd
        parts.append(f"--cwd={safe_cwd}")
    parts.extend(["--var", f"cell={tag}"])
    lines.append(" ".join(parts))
    return lines


def export_kitty_session(data: dict[str, Any]) -> str:
    """Convert a version 1 or 2 Astro workspace JSON dict into Kitty session syntax."""
    tabs_data = _extract_tabs(data)
    lines = ["# Exported by Astro (astro_layout.py)"]
    for tab_index, tab in enumerate(tabs_data):
        if tab_index > 0:
            lines.append("")
            lines.append("new_tab")
        lines.append("layout splits:split_axis=auto;proportional=yes;equalize_on_window_close=yes")
        panes = tab["panes"]
        leaf_ids = tab["leaf_ids"]
        tags = {lid: f"p{idx}" for idx, lid in enumerate(leaf_ids, 1)}

        def first_leaf(node: Any) -> int | None:
            if isinstance(node, int) and not isinstance(node, bool):
                return node
            if isinstance(node, dict):
                if "one" in node and node["one"] is not None:
                    found = first_leaf(node["one"])
                    if found is not None:
                        return found
                if "two" in node and node["two"] is not None:
                    return first_leaf(node["two"])
            return None

        def pane_info(lid: int) -> dict[str, Any]:
            raw = panes.get(str(lid))
            return raw if isinstance(raw, dict) else {}

        root = tab["tree"]
        root_first = first_leaf(root)
        if root_first is None:
            continue
        lines.extend(_format_launch(tags[root_first], pane_info(root_first)))

        def emit_splits(node: Any) -> None:
            if not isinstance(node, dict):
                return
            one = node.get("one")
            two = node.get("two")
            if one is not None and two is not None:
                left = first_leaf(one)
                right = first_leaf(two)
                if left is not None and right is not None:
                    horizontal = node.get("horizontal", True)
                    location = "vsplit" if horizontal else "hsplit"
                    raw_bias = node.get("bias", 0.5)
                    try:
                        pair_bias = max(0.05, min(0.95, float(raw_bias)))
                    except (TypeError, ValueError):
                        pair_bias = 0.5
                    # Kitty's launch --bias sets the fraction of the newly created pane (two).
                    bias_pct = round((1.0 - pair_bias) * 100.0, 3)
                    lines.append(f"focus_matching_window var:cell={tags[left]}")
                    lines.extend(_format_launch(tags[right], pane_info(right), location=location, bias_pct=bias_pct))
                emit_splits(one)
                emit_splits(two)
            elif one is not None:
                emit_splits(one)
            elif two is not None:
                emit_splits(two)

        emit_splits(root)
        lines.append(f"focus_matching_window var:cell={tags[root_first]}")
    return "\n".join(lines) + "\n"


def export_workspace(
    boss: Any,
    window: Any,
    *,
    state_attr: str,
    meta: Any,
    show_notice: Callable[[Any, int | None, str], None],
    message_fn: Callable[[str], str],
    session_name_fn: Callable[[Any], str],
    name: str | None = None,
) -> Path | None:
    if name:
        try:
            source_path = workspace_path(name)
        except ValueError:
            show_notice(boss, window.id, message_fn("workspace_invalid"))
            return None
        loaded = meta.read_regular_file(source_path, WORKSPACE_MAX_BYTES)
        if loaded is None:
            show_notice(boss, window.id, message_fn("workspace_missing"))
            return None
        try:
            data = json.loads(loaded[1])
            text = export_kitty_session(data)
        except (ValueError, TypeError):
            show_notice(boss, window.id, message_fn("workspace_invalid"))
            return None
    else:
        tab = window.tabref()
        if tab is None or tab.current_layout.name != "splits":
            show_notice(boss, window.id, message_fn("workspace_not_splits"))
            return None
        serialized = _serialize_tab(tab, getattr(boss, state_attr, {}), session_name_fn)
        if serialized is None:
            show_notice(boss, window.id, message_fn("workspace_invalid"))
            return None
        text = export_kitty_session({"version": 1, **serialized})
    output = _cache_root() / "exported-session.conf"
    _atomic_write_private(output, text, prefix=".export-")
    show_notice(boss, window.id, message_fn("workspace_exported").format(path=str(output)))
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="astro_layout.py", description="Inspect and export saved Astro workspaces.")
    parser.add_argument("--list", action="store_true", help="list saved workspace names")
    parser.add_argument("--export", nargs="?", const="default", metavar="NAME", help="print Kitty session config for NAME")
    args = parser.parse_args(argv)
    if args.list:
        for ws_name in list_workspaces():
            print(ws_name)
        return 0
    if args.export is not None:
        meta = _load_meta()
        try:
            path = workspace_path(args.export)
        except ValueError as error:
            print(f"astro_layout: {error}", file=sys.stderr)
            return 1
        loaded = meta.read_regular_file(path, WORKSPACE_MAX_BYTES)
        if loaded is None:
            print(f"astro_layout: workspace not found: {args.export}", file=sys.stderr)
            return 1
        try:
            data = json.loads(loaded[1])
            sys.stdout.write(export_kitty_session(data))
        except (ValueError, TypeError) as error:
            print(f"astro_layout: invalid workspace {args.export}: {error}", file=sys.stderr)
            return 1
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
