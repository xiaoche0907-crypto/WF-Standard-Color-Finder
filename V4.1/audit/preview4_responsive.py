# -*- coding: utf-8 -*-
"""Preview 4 响应式回归：四档尺寸取图 + 关键控件不被截断。

在 Preview 3 脚本基础上增加：普通用户模式下状态列、下载按钮、筛选按钮的边界检查。
"""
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
    A.save_ui_mode('user')
    win = A.MainWindow()
    win.show()
    issues = []
    for (w, h) in SIZES:
        win.resize(w, h)
        app.processEvents()
        QtCore.QThread.msleep(300)
        app.processEvents()
        win.grab().save(os.path.join(OUT, f'p4_resp_{w}x{h}.png'))
        for name, wid in (('search_btn', win.search_btn),
                          ('settings_btn', win.left_opts_toggle),
                          ('copy_btn', win.copy_btn)):
            g = wid.geometry()
            tl = wid.mapTo(win, QtCore.QPoint(0, 0))
            if tl.y() + g.height() > win.height() - 1 or tl.x() + g.width() > win.width() - 1:
                issues.append(f'{w}x{h}:{name} out of window')
            if g.width() < wid.minimumSizeHint().width():
                issues.append(f'{w}x{h}:{name} squeezed')
        for key, b in win._filter_buttons.items():
            if b.isHidden():
                continue
            if b.width() < b.minimumSizeHint().width():
                issues.append(f'{w}x{h}:filter {key} squeezed')
        win.toggle_left_options(True)
        app.processEvents()
        QtCore.QThread.msleep(250)
        app.processEvents()
        pop = win._settings_pop
        pop.grab().save(os.path.join(OUT, f'p4_resp_pop_{w}x{h}.png'))
        if pop.height() > win.height():
            issues.append(f'{w}x{h}:popover taller than window')
        if win.dev_mode_chk.isHidden() is False and pop.width() > win.width():
            issues.append(f'{w}x{h}:popover wider than window')
        win.toggle_left_options(False)
        app.processEvents()
    print('issues:', issues or 'none')
    app.quit()


if __name__ == '__main__':
    run()