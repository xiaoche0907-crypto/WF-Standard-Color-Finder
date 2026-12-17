# -*- coding: utf-8 -*-
"""离屏 UI 自测：真实调用 MainWindow.do_copy，验收复制按钮和文件落盘。"""
import os
import sys
import tempfile
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)

from PySide6 import QtWidgets
import app_qt_v2 as a
import core

app = QtWidgets.QApplication([])
w = a.MainWindow()
w.editor.setPlainText('宏兴纺织-HX6002-49#')
w.test_only_chk.setChecked(True)
w.use_shared = False
w.dest_edit.setText(tempfile.mkdtemp(prefix='wf_ui_copy_'))

a.base.dlg_info = lambda *args, **kwargs: print('INFO:', args[1] if len(args) > 1 else '', args[2] if len(args) > 2 else '')
a.base.dlg_error = lambda *args, **kwargs: print('ERROR:', args)
a.base.dlg_confirm = lambda *args, **kwargs: True

reqs = core.parse_requests(w.editor.toPlainText())
w.do_search(reqs=reqs)
limit = time.time() + 25
while time.time() < limit:
    app.processEvents()
    if w.rows and not (w._search_thread and w._search_thread.isRunning()):
        break
    time.sleep(0.1)
print('rows=', len(w.rows), 'matched=', sum(1 for r in w.rows if r.current))
if not w.rows:
    print('FAIL no rows')
    sys.exit(2)
w.set_all(True)
print('selected=', sum(1 for r in w.rows if r.checked),
      'copyable=', sum(1 for r in w.rows if r.checked and w._row_copyable(r)),
      'button=', w.copy_btn.text())
w.do_copy()
limit = time.time() + 60
while time.time() < limit:
    app.processEvents()
    th = getattr(w, '_copy_thread', None)
    if th is None:
        break
    if not th.isRunning():
        break
    time.sleep(0.1)
files = [f for f in os.listdir(w.dest_edit.text()) if f.lower().endswith(('.jpg', '.png', '.jpeg'))]
print('status=', w.status.text())
print('dest=', w.dest_edit.text())
print('files=', files)
if not files:
    print('FAIL no image copied')
    sys.exit(3)
print('PASS')
