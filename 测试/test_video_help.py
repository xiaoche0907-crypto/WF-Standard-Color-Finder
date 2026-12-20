# -*- coding: utf-8 -*-
import os, sys, time
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets
import app_qt_v2 as a

app = QtWidgets.QApplication([])
app.setStyleSheet(a.base.QSS + a.V2_QSS)
w = a.MainWindow(); w.resize(1843, 949); w.show(); app.processEvents()
w.show_video_help()
end = time.time() + 4
while time.time() < end:
    app.processEvents(); time.sleep(0.05)
dlg = w._video_help_dlg
print('dlg', dlg.size().width(), dlg.size().height(), 'video', bool(dlg.video_path), dlg.video_path, 'status', dlg._player.mediaStatus() if dlg._player else None)
dlg.grab().save(r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\v3827_help_dialog.png')
