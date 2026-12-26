# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh cached pane controls without restarting Kitty or its child processes."""
from kittens.tui.handler import result_handler
from kitty.window_title_bar import clear_caches


def main(args):
    return None


def _restore_native_title_bar():
    """Undo two-row title-bar patches if an already running session loaded them."""
    from kitty import tabs as kitty_tabs
    from kitty import window as kitty_window
    from kitty import window_title_bar as kitty_wtb

    restored = False
    for cls, attr, orig_attr in (
        (kitty_window.Window, "set_geometry", "_astro_orig_set_geometry"),
        (kitty_wtb.WindowTitleBarScreen, "layout", "_astro_orig_layout"),
        (kitty_wtb.WindowTitleBarScreen, "render", "_astro_orig_render"),
        (kitty_tabs.TabManager, "_pointer_in_title_bar_of", "_astro_orig_pointer_in_title_bar_of"),
    ):
        if hasattr(cls, orig_attr):
            setattr(cls, attr, getattr(cls, orig_attr))
            delattr(cls, orig_attr)
            restored = True
    return restored


def reload_controls(boss):
    # Kitty 0.49.2's regular config reload leaves this renderer cache intact.
    restored = _restore_native_title_bar()
    clear_caches()
    for manager in boss.os_window_map.values():
        for tab in manager.tabs:
            if restored:
                relayout = getattr(tab, "relayout", None)
                if callable(relayout):
                    relayout()
            tab.update_window_title_bars()


@result_handler(no_ui=True)
def handle_result(args, answer, target_window_id, boss):
    reload_controls(boss)
