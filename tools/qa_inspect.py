# SPDX-License-Identifier: GPL-3.0-or-later
"""Private smoke-test kitten; never installed into the owner's configuration."""
from kittens.tui.handler import result_handler


def main(args):
    return None


@result_handler(no_ui=True)
def handle_result(args, answer, target_window_id, boss):
    import json
    import os
    from pathlib import Path
    import runpy
    from kitty import fast_data_types as fdt

    if os.environ.get('ASTRO_QA_ISOLATED') != '1':
        raise RuntimeError('This probe is only for the private smoke-test instance')
    window=boss.window_id_map[target_window_id]
    if '--seed-pointer' in args:
        from types import SimpleNamespace
        state=getattr(boss,'_kitty_pane_buttons_state_v1')
        previous=state.pop('pointer',None)
        if callable(getattr(previous,'close',None)):previous.close()
        seeded=SimpleNamespace(closed=False,query=lambda xid: None)
        seeded.close=lambda: setattr(seeded,'closed',True)
        boss._astro_qa_seeded_pointer=state['pointer']=seeded
        return json.dumps({'pointer_seeded':True})
    if '--verify-pointer-release' in args:
        seeded=boss._astro_qa_seeded_pointer
        state=getattr(boss,'_kitty_pane_buttons_state_v1')
        return json.dumps({'pointer_released':seeded.closed and state.get('pointer') is not seeded})
    if '--probe-pointer' in args:
        module=runpy.run_path(str(Path(os.environ['KITTY_CONFIG_DIRECTORY'])/'window_title_bar.py'))
        pointer=module['_X11Pointer']()
        try:
            valid=pointer.query(fdt.x11_window_id(window.os_window_id))
            invalid=pointer.query(0xffffffff)
            return json.dumps({'valid_pointer':valid is not None,'invalid_pointer':invalid})
        finally:
            if hasattr(pointer,'close'):pointer.close()
    tab=window.tabref()
    state=getattr(boss,'_kitty_pane_buttons_state_v1')
    state['expanded'].add(window.id)
    tab.update_window_title_bars()
    bar=window._title_bar_screen
    size=fdt.get_os_window_size(window.os_window_id)
    scale=size['framebuffer_width']/size['width']
    nrows=max(1,int(getattr(bar.screen,'lines',1) or 1))
    row_height=(bar.geometry.bottom-bar.geometry.top)/nrows
    controls={}
    for entry in state['cells'].get(window.id,[]):
        name,start,end=entry[0],entry[1],entry[2]
        row=int(entry[4]) if len(entry)>=5 else 0
        controls[name]={'x':(bar.geometry.left+(start+end)*bar.cell_width/2)/scale,
                        'y':(bar.geometry.top+(row+0.5)*row_height)/scale,
                        'row':row}
    windows=[{'id':w.id,'pid':w.child.pid,'cwd':w.cwd_of_child,
              'left':w.geometry.left,'top':w.geometry.top,
              'right':w.geometry.right,'bottom':w.geometry.bottom}
             for w in tab.windows]
    pairs_root=getattr(tab.current_layout,'pairs_root',None)
    return json.dumps({'root':pairs_root.serialize() if pairs_root is not None else None,
                       'buttons':controls,'windows':windows,'source':window.id,
                       'title_bar_rows':nrows,'layout':tab.current_layout.name})
