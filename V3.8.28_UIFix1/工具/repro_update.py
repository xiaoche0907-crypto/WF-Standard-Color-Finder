# -*- coding: utf-8 -*-
"""复现「检查更新」闪退：装载真实 MainWindow，自动点击检查更新按钮，
把对话框自动关掉，并记录任何从 Qt 槽里逃出来的异常。

用法：
    python repro_update.py [--timeout 25] [--src <源码目录>]
"""
import argparse
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default=os.path.join(ROOT, '源码'))
    ap.add_argument('--timeout', type=int, default=25)
    ap.add_argument('--manifest', default='', help='用这份清单替代默认更新源，测“有新版”分支')
    ap.add_argument('--no-exit', action='store_true', help='不执行真正的安装器启动')
    args = ap.parse_args()

    sys.path.insert(0, args.src)
    os.chdir(args.src)

    from PySide6 import QtCore, QtWidgets

    def hook(tp, val, tb):
        print('[EXCEPTHOOK]', tp.__name__, val, flush=True)
        traceback.print_exception(tp, val, tb)
        sys.stdout.flush()

    sys.excepthook = hook

    import app_qt_v2 as m

    if args.manifest:
        man = os.path.abspath(args.manifest)
        m.updater.load_config = lambda: {'manifest': man, 'path': man}
        print('[repro] manifest override ->', man, flush=True)
    if args.no_exit:
        calls = []
        m.updater.launch_installer = lambda p: calls.append(p) or p
        print('[repro] launch_installer stubbed', flush=True)

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    m.base.force_light(app)
    app.setStyleSheet(m.base.QSS + m.V2_QSS)
    w = m.MainWindow()
    w.show()
    print('[repro] window shown, APP_VERSION =', m.APP_VERSION, flush=True)

    seen = []

    def close_dialogs():
        for t in QtWidgets.QApplication.topLevelWidgets():
            if not t.isVisible():
                continue
            if isinstance(t, (QtWidgets.QMessageBox, QtWidgets.QInputDialog, QtWidgets.QProgressDialog)):
                title = t.windowTitle()
                text = ''
                if isinstance(t, QtWidgets.QMessageBox):
                    text = t.text()
                print(f'[DLG] {type(t).__name__} title={title!r} text={text!r}', flush=True)
                seen.append(title)
                t.reject()

    def click():
        print('[repro] click update_btn', flush=True)
        try:
            w.update_btn.click()
        except Exception:
            traceback.print_exc()

    tm = QtCore.QTimer()
    tm.timeout.connect(close_dialogs)
    tm.start(400)

    QtCore.QTimer.singleShot(1200, click)
    QtCore.QTimer.singleShot(4000, lambda: (print('[repro] click again', flush=True), w.update_btn.click()))
    QtCore.QTimer.singleShot(args.timeout * 1000, app.quit)
    app.exec()
    print('[repro] survived, dialogs seen =', seen, flush=True)


if __name__ == '__main__':
    main()
