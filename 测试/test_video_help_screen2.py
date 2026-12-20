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
end = time.time() + 4
while time.time() < end:
    app.processEvents(); time.sleep(0.05)
img = ImageGrab.grab()
img.save(r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\v3827_help_screen2.png')
dlg.grab().save(r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\v3827_help_grab2.png')
print(img.size, dlg.pos().x(), dlg.pos().y(), dlg._player.position())
