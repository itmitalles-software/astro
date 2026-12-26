# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh cached pane controls without restarting Kitty or its child processes."""
from kittens.tui.handler import result_handler
from kitty.window_title_bar import clear_caches, load_custom_window_title_bar_module


def main(args):
    return None


def reload_controls(boss):
    # Kitty 0.49.2's regular config reload leaves this renderer cache intact.
    clear_caches()
    try:
        module = load_custom_window_title_bar_module()
        ensure = module.get("_ensure_installed") if isinstance(module, dict) else getattr(module, "_ensure_installed", None)
        if callable(ensure):
            ensure(boss)
    except Exception:
        pass
    for manager in boss.os_window_map.values():
        for tab in manager.tabs:
            relayout = getattr(tab, "relayout", None)
            if callable(relayout):
                relayout()
            tab.update_window_title_bars()


@result_handler(no_ui=True)
def handle_result(args, answer, target_window_id, boss):
    reload_controls(boss)
