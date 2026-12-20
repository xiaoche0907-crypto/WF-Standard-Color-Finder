import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '源码'))
from PySide6 import QtCore, QtWidgets
import app_qt_v2 as m
from PIL import ImageGrab

app = QtWidgets.QApplication(sys.argv)
m.base.force_light(app)
m.base.install_translator(app)
app.setStyleSheet(m.base.QSS + m.V2_QSS)
dlg = m.VideoHelpDialog(None)
dlg.show()
dlg.raise_()
dlg.activateWindow()
QtCore.QTimer.singleShot(4500, dlg._toggle_fullscreen)
QtCore.QTimer.singleShot(6500, lambda: ImageGrab.grab().save(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'v3827_fullscreen_canvas.png')))
QtCore.QTimer.singleShot(9000, app.quit)
app.exec()
