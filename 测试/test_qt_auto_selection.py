# -*- coding: utf-8 -*-
"""真实 Qt 自动勾选行为测试（offscreen，不访问网络/共享盘）。

只验证 app_qt_v2.MainWindow._make_row 的勾选逻辑，不启动完整搜索。
"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))

from PySide6 import QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402


def rec(rid, color='黑色', code='HX6002', fabric='宏兴布行-HX6002-3(WF002)'):
    return {
        'rid': rid, 'src': 'dd', 'is_std': True, 'code': code, 'seq': '3',
        'std_code': '3', 'color': color, 'colors': [color], 'fabric': fabric,
        'fabric_name': fabric, 'brand': '宏兴布行', 'vendor': '宏兴布行',
        'cat': '2', 'fname': '', 'folder': '', 'sheet': '测试表 · 全品类',
    }


def req():
    r = app_qt_v2.core.Request('黑色', '宏兴布行-HX6002-3(WF002)',
                               '黑色-["大身:宏兴布行-HX6002-3(WF002)/(黑色)"]',
                               '黑色-["大身:宏兴布行-HX6002-3(WF002)/(黑色)"]')
    r.code = 'HX6002'
    r.seq = '3'
    r.std_code = '3'
    r.brand = '宏兴布行'
    r.vendor = '宏兴布行'
    return r


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = app_qt_v2.MainWindow()
    win.check_download_status = lambda *a, **k: None

    cases = [
        ('one_candidate_100', [(100.0, rec('one'))], True),
        ('multi_top_160', [(160.0, rec('high')), (120.0, rec('low'))], True),
        ('multi_top_120', [(120.0, rec('a')), (110.0, rec('b'))], False),
        ('empty', [], False),
    ]
    got = []
    for name, cands, expected in cases:
        row = app_qt_v2.ResultRow(len(win.rows), {'req': req(), 'cands': cands}, win)
        win.rows.append(row)
        win._make_row(len(win.rows) - 1, row)
        checked = row.widgets['chk'].isChecked()
        got.append((name, checked, expected))
        assert checked == expected, (name, checked, expected)
    print('qt_auto_ok', got)
    win.close()
    app.quit()


if __name__ == '__main__':
    main()
