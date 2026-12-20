"""诊断：命中测试左下操作区（查找按钮/查询设置）被哪个控件挡住。"""
import os, sys
os.environ.setdefault('WF_DIAG', '1')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '源码'))

from PySide6 import QtWidgets, QtCore
import app_qt_v2 as A


def chain(w):
    out = []
    while w is not None:
        out.append(f'{type(w).__name__}({w.objectName() or "-"})')
        w = w.parentWidget()
    return ' < '.join(out)


def run():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    win = A.MainWindow()
    win.resize(1600, 1000)
    win.show()
    win.showMaximized()

    def probe():
        btn = win.left_opts_toggle
        gp = btn.mapToGlobal(QtCore.QPoint(btn.width() // 2, btn.height() // 2))
        sb = win.search_btn
        gs = sb.mapToGlobal(QtCore.QPoint(sb.width() // 2, sb.height() // 2))
        print('btn geom(global):', gp.x(), gp.y(), 'search:', gs.x(), gs.y())
        for (x, y, tag) in ((gp.x(), gp.y(), 'settings'), (gs.x(), gs.y(), 'search')):
            w = QtWidgets.QApplication.widgetAt(x, y)
            print(tag, '->', chain(w) if w else 'None')
        print('visible?', win.isVisible(), win.windowHandle().devicePixelRatio())
        app.quit()

    QtCore.QTimer.singleShot(3500, probe)
    app.exec()


if __name__ == '__main__':
    run()