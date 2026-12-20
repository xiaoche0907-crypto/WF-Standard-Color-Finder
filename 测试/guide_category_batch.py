# -*- coding: utf-8 -*-
"""生成使用说明用的真实界面截图：按品类批量查询（牛仔）。"""
import os
import sys
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets, QtCore, QtGui
import app_qt_v2 as a
import core

app = QtWidgets.QApplication([])
app.setStyleSheet(a.base.QSS + a.V2_QSS)
f = app.font()
f.setFamily('Microsoft YaHei UI')
f.setPointSize(9)
app.setFont(f)
w = a.MainWindow()
w.resize(1843, 949)
w.show()
w.editor.setPlainText('\n'.join([
    '大身:千汇纺织-F3317-特深蓝(WF011)',
    '大身:千汇纺织-F3317-黑面黑底(WF001)',
    '大身:千汇纺织-F3317H-2-黑面黑底(WF001)',
    '大身:嘉涵袋布-110*76-白色(WF001)',
    '大身:千汇纺织-F3317-复古蓝(WF011)',
]))
w.test_only_chk.setChecked(False)
w.use_shared = False
idx = w.cat_combo.findData('10-牛仔')
if idx >= 0:
    w.cat_combo.setCurrentIndex(idx)
reqs = core.parse_requests(w.editor.toPlainText())
w.do_search(reqs=reqs)
limit = time.time() + 30
while time.time() < limit:
    app.processEvents()
    if w.rows and not (w._search_thread and w._search_thread.isRunning()):
        break
    time.sleep(0.1)
w.set_all(True)
app.processEvents()
out = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\guide_category_batch.png'
w.grab().save(out)
print('rows=', len(w.rows), 'matched=', sum(1 for r in w.rows if r.current), 'out=', out)
print('category=', w.cat_combo.currentText())
