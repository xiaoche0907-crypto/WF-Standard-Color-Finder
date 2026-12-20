# -*- coding: utf-8 -*-
"""Preview 4 · DPI 代理测试（QT_SCALE_FACTOR）。

本机系统缩放未改（改系统 DPI 需要注销，不能自动化），因此用 Qt 的
QT_SCALE_FACTOR 做代理：它和系统 DPI 缩放走同一条 Qt 逻辑像素→设备像素换算路径，
能验证「布局不写死物理像素、放大后不裁切」。

用法：QT_SCALE_FACTOR=1.25 python preview4_dpi.py 1.25
输出：p4u_dpi_<factor>.png 与 stdout 的 JSON。
"""
import json
import os
import sys
import time
import traceback

ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
os.environ.setdefault('WF_MATCH_ENGINE', 'v2')
os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')

from PySide6 import QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402

OUT = os.path.join(ROOT, 'V4.1', 'audit')
TEXT = '\n'.join([
    '深咖啡色-["大身:盛氏布行-SD2548-10支精棉高品质卫衣-120-A(WF023)/(深咖啡色)"]',
    '雾霾蓝-["大身:众合优品纺织-ZH1047-NZ0888/(雾霾蓝)"]',
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '卡其色-["大身:宏兴布行-HX9006-固色卡其/(卡其色)"]',
    '黑色-["大身:左右时尚-18287-1/(黑色)"]',
])


def pump(app, sec=0.3):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.03)


def main():
    factor = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('QT_SCALE_FACTOR', '1')
    app = QtWidgets.QApplication([])
    app_qt_v2.base.force_light(app)
    app.setStyleSheet(app_qt_v2.base.QSS + app_qt_v2.V2_QSS)
    review.record_results = lambda *a, **k: 0
    app_qt_v2.save_ui_mode('user')

    win = app_qt_v2.MainWindow()
    win.resize(1440, 860)
    win.show()
    pump(app, 0.9)
    win.editor.setPlainText(TEXT)
    win.do_search()
    for _ in range(1200):
        app.processEvents()
        time.sleep(0.03)
        th = getattr(win, '_search_thread', None)
        if th is not None and not th.isRunning() and win.rows:
            break
    pump(app, 0.8)

    titles = []
    for lab in win.findChildren(QtWidgets.QLabel):
        if lab.objectName() == 'panelTitle' and lab.isVisible():
            p = lab.mapTo(win, lab.rect().topLeft())
            titles.append([lab.text(), p.x(), p.y(), lab.width(), lab.height()])

    keys = {}
    for name in ('search_btn', 'copy_btn', 'editor', 'table'):
        wd = getattr(win, name)
        p = wd.mapTo(win, wd.rect().topLeft())
        keys[name] = [p.x(), p.y(), wd.width(), wd.height()]

    shot = win.grab()
    path = os.path.join(OUT, f'p4u_dpi_{factor}.png')
    shot.save(path)

    top_spread = None
    if len(titles) >= 2:
        top_spread = max(t[2] for t in titles) - min(t[2] for t in titles)

    print(json.dumps({
        'factor': factor,
        'dpr': win.devicePixelRatioF(),
        'window_logical': [win.width(), win.height()],
        'grab_px': [shot.width(), shot.height()],
        'panel_titles': titles,
        'title_top_spread': top_spread,
        'row_h': win.table.rowHeight(0) if win.table.rowCount() else None,
        'key_widgets': keys,
        'table_hscroll': win.table.horizontalScrollBar().isVisible(),
    }, ensure_ascii=False))
    win.close()
    app.quit()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)