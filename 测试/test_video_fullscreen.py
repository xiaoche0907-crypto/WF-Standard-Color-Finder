# -*- coding: utf-8 -*-
import os, sys, time
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets, QtCore
import app_qt_v2 as a
from PIL import ImageGrab

app = QtWidgets.QApplication([])
app.setStyleSheet(a.base.QSS + a.V2_QSS)
w = a.MainWindow(); w.resize(1843, 949); w.show(); app.processEvents()
w.show_video_help()
dlg = w._video_help_dlg
dlg.setWindowFlag(QtCore.Qt.WindowStaysOnTopHint, True)
dlg.show(); dlg.raise_(); dlg.activateWindow()
end = time.time() + 2
while time.time() < end:
    app.processEvents(); time.sleep(0.05)
dlg._toggle_fullscreen()
end = time.time() + 2
while time.time() < end:
    app.processEvents(); time.sleep(0.05)
ImageGrab.grab().save(r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\v3827_help_fullscreen.png')
dlg._toggle_fullscreen()
print('fs', dlg._is_fullscreen, 'video', dlg._video.size().width(), dlg._video.size().height())
