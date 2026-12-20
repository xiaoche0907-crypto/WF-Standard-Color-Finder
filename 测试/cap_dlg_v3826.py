# -*- coding: utf-8 -*-
import os, sys
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets
import app_qt_v2 as a, core
base = a.base

app = QtWidgets.QApplication([])
app.setStyleSheet(a.base.QSS + a.V2_QSS)
w = a.MainWindow(); w.resize(1843, 949); w.show(); app.processEvents()
LINES = [
    '大身:宏兴布行-HX6002-79# 薄荷绿',
    '大身:宏兴布行-HX6002-82# 奶黄',
    '大身:宏兴布行-HX6002-84# 荧光玫粉',
    '大身:宏兴布行-HX6002-78# 紫红色',
]
w.editor.setPlainText('\n'.join(LINES)); app.processEvents()
reqs = core.parse_requests(w.editor.toPlainText())
dlg = base.ParseConfirmDialog(reqs, w)
dlg.show(); app.processEvents()
dlg.grab().save(r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\dlg_confirm_v3826.png')
print(dlg.size().width(), dlg.size().height())
