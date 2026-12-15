# -*- coding: utf-8 -*-
"""中文色名回归：HX9006-固色黑 不能被显示成标准色号「固色黑」。"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
from PySide6 import QtWidgets, QtCore  # noqa: E402
import app_qt_v2 as a  # noqa: E402

SAMPLE = '\n'.join([
    '固色黑-["大身: 宏兴布行-宏兴布行-HX9006-固色黑(WF018)/(固色黑)"]',
    '固色黑-["大身: 宏兴布行-宏兴布行-HX9005-固色黑(WF019)/(固色黑)"]',
    '定做花灰色-["大身: 宏兴布行-宏兴布行-HX6002-定做花灰色(WF074)/(定做花灰色)"]',
])

app = QtWidgets.QApplication([])
a.base.force_light(app)
app.setStyleSheet(a.base.QSS + a.V2_QSS)
w = a.MainWindow()
w.resize(1316, 882)
w.show()
w.editor.setPlainText(SAMPLE)
w.do_search()
tries = {'n': 0}


def check():
    tries['n'] += 1
    if w._search_thread and w._search_thread.isRunning():
        if tries['n'] < 40:
            QtCore.QTimer.singleShot(300, check)
        else:
            raise SystemExit('search timeout')
        return
    app.processEvents()
    assert len(w.rows) == 3, len(w.rows)
    want = ['HX9006', 'HX9005', 'HX6002']
    for i, row in enumerate(w.rows):
        assert row.req.std_code in ('固色黑', '定做花灰色'), row.req.std_code
        assert a.std_label_for(row.req) == want[i], a.std_label_for(row.req)
    assert w._row_unmarked(w.rows[0]) and w._row_unmarked(w.rows[1])
    assert w.rows[0].current.get('pic_color') == '固色黑'
    print('PASS chinese-color display=HX9006/HX9005/HX6002, search-color=固色黑, unmarked=2')
    app.quit()


QtCore.QTimer.singleShot(1000, check)
app.exec()
