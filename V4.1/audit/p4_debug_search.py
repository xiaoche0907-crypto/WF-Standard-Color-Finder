# -*- coding: utf-8 -*-
"""排查：Preview 4 改动后 do_search 是否还能启动线程。"""
import os
import sys
import time
import traceback

ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
os.environ.setdefault('WF_MATCH_ENGINE', 'v2')
os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')

from PySide6 import QtWidgets
import app_qt_v2
import review

app = QtWidgets.QApplication([])
base = app_qt_v2.base
base.force_light(app)
app.setStyleSheet(base.QSS + app_qt_v2.V2_QSS)
review.record_results = lambda *a, **k: 0
win = app_qt_v2.MainWindow()
win.resize(1280, 800)
win.show()
for _ in range(30):
    app.processEvents()
    time.sleep(0.03)

win.editor.setPlainText('雾霾蓝-["大身:众合优品纺织-ZH1047-NZ0888/(雾霾蓝)"]')
print('confirm_chk', win.confirm_chk.isChecked(), 'stale', win._results_stale,
      'busy', win._search_in_progress, 'thread', win._search_thread)
try:
    win.do_search()
except Exception:
    traceback.print_exc()
print('after do_search thread', win._search_thread,
      'running', bool(win._search_thread and win._search_thread.isRunning()))
for _ in range(60):
    app.processEvents()
    time.sleep(0.1)
    if win.rows:
        break
print('rows', len(win.rows), 'status', win.status.text())
print('engine hidden', win.engine_chip.isHidden(), 'mode', app_qt_v2.current_ui_mode())