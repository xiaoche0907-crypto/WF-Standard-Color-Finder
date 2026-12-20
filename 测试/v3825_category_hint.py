# -*- coding: utf-8 -*-
"""V3.8.25 真实界面截图：品类提示 + 自动解除只查测试表。"""
import os, sys, time
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets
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
w.setWindowOpacity(0.0)
w.show()
idx = w.cat_combo.findData('10-牛仔')
w.cat_combo.setCurrentIndex(idx)
w.editor.setPlainText('\n'.join([
    '大身:千汇纺织-F3317-特深蓝(WF011)',
    '大身:千汇纺织-F3317-黑面黑底(WF001)',
    '大身:千汇纺织-F3317H-2-黑面黑底(WF001)',
    '大身:嘉涵袋布-110*76-白色(WF001)',
    '大身:千汇纺织-F3317-复古蓝(WF011)',
]))
w.do_search(reqs=core.parse_requests(w.editor.toPlainText()))
limit = time.time() + 30
while time.time() < limit:
    app.processEvents()
    if w.rows and not (w._search_thread and w._search_thread.isRunning()):
        break
    time.sleep(0.1)
app.processEvents()
out = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\v3825_category_hint.png'
w.grab().save(out)
print(out, 'rows', len(w.rows), 'test_only', w.test_only_chk.isChecked(), 'hint', w.scope_hint.text())
