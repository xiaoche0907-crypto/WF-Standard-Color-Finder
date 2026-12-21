# -*- coding: utf-8 -*-
"""调试：标准色号单元格的实际字体与列宽。"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, '源码')
sys.path.insert(0, SRC)
os.chdir(SRC)

from PySide6 import QtCore, QtGui, QtWidgets
QtCore.QSettings.setDefaultFormat(QtCore.QSettings.IniFormat)
QtCore.QSettings.setPath(QtCore.QSettings.IniFormat, QtCore.QSettings.UserScope,
                         os.path.join(HERE, '_tmp_settings'))
import app_qt as base  # noqa: E402
import app_qt_v2 as m  # noqa: E402

app = QtWidgets.QApplication(sys.argv[:1])
app.setStyleSheet(base.QSS + m.V2_QSS)
win = m.MainWindow()
win.check_download_status = lambda *a, **k: None
win.on_update_clicked = lambda *a, **k: None
win.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
win.resize(1366, 768)
win.show()
with open(os.path.join(HERE, '验收色单.txt'), 'r', encoding='utf-8') as f:
    win.editor.setPlainText(f.read())
for _ in range(40):
    app.processEvents()
    time.sleep(0.02)
win.do_search()
for _ in range(400):
    app.processEvents()
    th = win._search_thread
    if th is not None and not th.isRunning() and win.rows:
        break
    time.sleep(0.05)
for _ in range(30):
    app.processEvents()
    time.sleep(0.02)

print('column 4 width =', win.table.columnWidth(4))
for r in win.rows[:4]:
    lab = r.widgets['code']
    f = lab.font()
    print('txt=%r size=%.1f px=%s bold=%s needW=%s labelW=%s adv=%s sizeHint=%s' % (
        lab.text(), lab.font().pointSizeF(), f.pixelSize(), f.bold(),
        lab.property('needW'), lab.width(),
        QtGui.QFontMetrics(f).horizontalAdvance(lab.text()),
        lab.sizeHint().width()))
    print('   css:', lab.styleSheet())
win._really_quit = True
win.close()
