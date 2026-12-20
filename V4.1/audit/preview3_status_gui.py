# -*- coding: utf-8 -*-
"""连接状态四态 GUI 验证：已连接 / 离线缓存 / 缓存过期 / 未连接（插件做可选模块）。

用法：python V4.1\audit\preview3_status_gui.py <connected|cache|stale|offline>
"""
import json
import os
import sys
import tempfile
import time
import traceback

ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
os.environ.setdefault('WF_MATCH_ENGINE', 'v2')
os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')

mode = sys.argv[1] if len(sys.argv) > 1 else 'connected'

import plugin_index  # noqa: E402

bad = os.path.join(tempfile.gettempdir(), 'wf_bad_gui.json')
if mode in ('cache', 'stale', 'offline'):
    open(bad, 'w', encoding='utf-8').write('not json')
    os.environ['WF_PLUGIN_INDEX'] = bad
if mode == 'stale':
    os.environ['WF_PLUGIN_CACHE_TTL_HOURS'] = '0.001'
if mode == 'offline':
    plugin_index._candidate_paths = lambda: []
elif mode in ('cache', 'stale'):
    cache = plugin_index.cache_path()
    plugin_index._candidate_paths = lambda: [(bad, 'custom'), (cache, 'cache')]

from PySide6 import QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402

OUT = os.path.join(ROOT, 'V4.1', 'audit')
TEXT = '\n'.join([
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '雾霾蓝-["大身:众合优品纺织-ZH1047-NZ0888/(雾霾蓝)"]',
])


def pump(app, sec=0.25):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.03)


def wait_search(app, win, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_search_thread', None)
        if th is not None and not th.isRunning() and win.rows:
            pump(app, 0.4)
            return True
        time.sleep(0.05)
    return False


def main():
    app = QtWidgets.QApplication([])
    base = app_qt_v2.base
    base.force_light(app)
    app.setStyleSheet(base.QSS + app_qt_v2.V2_QSS)
    f = app.font()
    f.setFamily('Microsoft YaHei UI')
    f.setPointSize(9)
    app.setFont(f)
    review.record_results = lambda *a, **k: 0
    win = app_qt_v2.MainWindow()
    win.resize(1366, 768)
    win.show()
    pump(app, 0.6)

    out = {'mode': mode, 'state': plugin_index.meta().get('state'),
           'health': plugin_index.health_text(),
           'sample_enabled': win.sample_btn.isEnabled()}

    # 查询必须照常可用（插件是可选模块）
    win.editor.setPlainText(TEXT)
    win.do_search()
    out['search_ok'] = wait_search(app, win)
    out['status_bar'] = win.status.text()

    win.toggle_left_options(True)
    pump(app, 0.4)
    pop = win._settings_pop
    out['card_state'] = win.plugin_state_lbl.text()
    out['card_detail'] = win.plugin_detail_lbl.text()
    out['card_color'] = win.plugin_state_lbl.styleSheet()
    pop.grab().save(os.path.join(OUT, f'p3_state_{mode}.png'))
    win.toggle_left_options(False)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    win.close()
    app.quit()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)