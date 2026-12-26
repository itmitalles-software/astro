# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]


class TitleBarReloadTests(unittest.TestCase):
    def test_reload_invalidates_the_native_renderer_and_redraws_existing_tabs(self):
        path=ROOT/'config/reload_pane_controls.py'
        self.assertTrue(path.exists(),'native cached title-bar renderer needs an explicit reload helper')
        spec=importlib.util.spec_from_file_location('astro_reload_controls',path)
        assert spec is not None and spec.loader is not None
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        tabs=[SimpleNamespace(update_window_title_bars=Mock()) for _ in range(3)]
        boss=SimpleNamespace(os_window_map={1:SimpleNamespace(tabs=tabs[:2]),2:SimpleNamespace(tabs=tabs[2:])})
        with patch.object(module,'clear_caches') as clear:
            module.reload_controls(boss)
        clear.assert_called_once()
        for tab in tabs:tab.update_window_title_bars.assert_called_once()

    def test_reload_restores_native_title_bar_hooks_and_relayouts(self):
        from kitty import tabs as kitty_tabs
        from kitty import window as kitty_window
        from kitty import window_title_bar as kitty_wtb

        path=ROOT/'config/reload_pane_controls.py'
        spec=importlib.util.spec_from_file_location('astro_reload_controls_restore',path)
        assert spec is not None and spec.loader is not None
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        orig_set=kitty_window.Window.set_geometry
        orig_layout=kitty_wtb.WindowTitleBarScreen.layout
        orig_render=kitty_wtb.WindowTitleBarScreen.render
        orig_ptr=kitty_tabs.TabManager._pointer_in_title_bar_of
        tab=SimpleNamespace(relayout=Mock(),update_window_title_bars=Mock())
        boss=SimpleNamespace(os_window_map={1:SimpleNamespace(tabs=[tab])})
        events=[]
        tab.relayout.side_effect=lambda: events.append('relayout')
        tab.update_window_title_bars.side_effect=lambda: events.append('update')
        try:
            kitty_window.Window._astro_orig_set_geometry=orig_set
            kitty_window.Window.set_geometry=lambda *a,**k: None
            kitty_wtb.WindowTitleBarScreen._astro_orig_layout=orig_layout
            kitty_wtb.WindowTitleBarScreen.layout=lambda *a,**k: None
            kitty_wtb.WindowTitleBarScreen._astro_orig_render=orig_render
            kitty_wtb.WindowTitleBarScreen.render=lambda *a,**k: None
            kitty_tabs.TabManager._astro_orig_pointer_in_title_bar_of=orig_ptr
            kitty_tabs.TabManager._pointer_in_title_bar_of=lambda *a,**k: False
            with patch.object(module,'clear_caches') as clear:
                module.reload_controls(boss)
            clear.assert_called_once()
            self.assertIs(kitty_window.Window.set_geometry,orig_set)
            self.assertIs(kitty_wtb.WindowTitleBarScreen.layout,orig_layout)
            self.assertIs(kitty_wtb.WindowTitleBarScreen.render,orig_render)
            self.assertIs(kitty_tabs.TabManager._pointer_in_title_bar_of,orig_ptr)
            self.assertFalse(hasattr(kitty_window.Window,'_astro_orig_set_geometry'))
            self.assertEqual(events,['relayout','update'])
        finally:
            kitty_window.Window.set_geometry=orig_set
            kitty_wtb.WindowTitleBarScreen.layout=orig_layout
            kitty_wtb.WindowTitleBarScreen.render=orig_render
            kitty_tabs.TabManager._pointer_in_title_bar_of=orig_ptr
            for cls,attr in (
                (kitty_window.Window,'_astro_orig_set_geometry'),
                (kitty_wtb.WindowTitleBarScreen,'_astro_orig_layout'),
                (kitty_wtb.WindowTitleBarScreen,'_astro_orig_render'),
                (kitty_tabs.TabManager,'_astro_orig_pointer_in_title_bar_of'),
            ):
                if hasattr(cls,attr):delattr(cls,attr)

    def test_reload_shortcut_and_installer_include_the_helper(self):
        config=(ROOT/'config/kitty.conf').read_text()
        self.assertIn('map ctrl+shift+f5 combine : load_config_file : kitten reload_pane_controls.py',config)
        self.assertIn('reload_pane_controls.py',(ROOT/'install.sh').read_text())


if __name__=='__main__':
    unittest.main()
