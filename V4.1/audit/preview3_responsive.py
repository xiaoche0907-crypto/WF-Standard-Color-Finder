# -*- coding: utf-8 -*-
"""Preview 3 响应式回归：1280x720 / 1366x768 / 1920x1040 / 850x480 四档取图。"""
import os
import sys

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
os.environ['WF_MATCH_ENGINE'] = 'v2'
SRC = r'E:\标准色查找器\new-chat\标准色助手\源码'
V4 = r'E:\标准色查找器\new-chat\标准色助手\V4.0'
sys.path.insert(0, SRC)
sys.path.insert(0, V4)

from PySide6 import QtWidgets, QtCore
import app_qt_v2 as A

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)))
SIZES = [(1280, 720), (1366, 768), (1920, 1040), (850, 480)]


def run():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    win = A.MainWindow()
    win.show()
    issues = []
    for (w, h) in SIZES:
        win.resize(w, h)
        app.processEvents()
        QtCore.QThread.msleep(300)
        app.processEvents()
        win.grab().save(os.path.join(OUT, f'p3_resp_{w}x{h}.png'))
        # 关键控件不得被截断或挤出窗口
        for name, wid in (('search_btn', win.search_btn),
                          ('settings_btn', win.left_opts_toggle)):
            g = wid.geometry()
            tl = wid.mapTo(win, QtCore.QPoint(0, 0))
            if tl.y() + g.height() > win.height() - 1 or tl.x() + g.width() > win.width() - 1:
                issues.append(f'{w}x{h}:{name} out of window')
            if g.width() < wid.minimumSizeHint().width():
                issues.append(f'{w}x{h}:{name} squeezed')
        win.toggle_left_options(True)
        app.processEvents()
        QtCore.QThread.msleep(250)
        app.processEvents()
        pop = win._settings_pop
        pop.grab().save(os.path.join(OUT, f'p3_resp_pop_{w}x{h}.png'))
        if pop.height() > win.height():
            issues.append(f'{w}x{h}:popover taller than window')
        win.toggle_left_options(False)
        app.processEvents()
    print('issues:', issues or 'none')
    print('shots:', [f'p3_resp_{w}x{h}.png' for w, h in SIZES])
    app.quit()


if __name__ == '__main__':
    run()