# -*- coding: utf-8 -*-
"""HX6002 22 条色单 UI 回归：默认测试表优先 + 共享盘兜底，不允许再显示“测试表无此色”。"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
from PySide6 import QtWidgets, QtCore
import app_qt_v2 as a
from fabric_names import TEST_FABRIC_NAMES

LINES = [
    '宏兴纺织-HX6002-固色黑',
    '宏兴纺织-HX6002-26深灰',
    '宏兴纺织-HX6002-28婴儿粉',
    '宏兴纺织-HX6002-27棕色',
    '宏兴纺织-HX6002-14#深大红',
    '宏兴纺织-HX6002-17#深灰紫',
    '宏兴纺织-HX6002-22#浅杏',
    '宏兴纺织-HX6002-30#浅蓝',
    '宏兴纺织-HX6002-33#枣红',
    '宏兴纺织-HX6002-15#热粉',
    '宏兴纺织-HX6002-13#宝兰',
    '宏兴纺织-HX6002-12#绿色',
    '宏兴纺织-HX6002-6#雾兰',
    '宏兴纺织-HX6002-49#',
    '宏兴纺织-HX6002-50#',
    '宏兴纺织-HX6002-43#暗绿',
    '宏兴纺织-HX6002-38#荧粉',
    '大身：宏兴布行-HX6002-42',
    '大身：宏兴布行-HX6002-23',
    '大身：宏兴布行-HX6002-9',
    '大身：宏兴布行-HX6002-52',
    '大身：宏兴布行-HX6002-37',
]
SAMPLE = '\n'.join(LINES)

app = QtWidgets.QApplication([])
a.base.force_light(app)
app.setStyleSheet(a.base.QSS + a.V2_QSS)
w = a.MainWindow()
w.resize(1316, 882)
w.show()
assert not w.test_only_chk.isChecked(), '只查测试表默认应为关闭'
assert w.use_shared, '共享盘有缓存时应默认参与'
w.editor.setPlainText(SAMPLE)
w.do_search()
tries = {'n': 0}


def check():
    tries['n'] += 1
    if w._search_thread and w._search_thread.isRunning():
        if tries['n'] < 50:
            QtCore.QTimer.singleShot(300, check)
        else:
            raise SystemExit('search timeout')
        return
    app.processEvents()
    assert len(w.rows) == len(LINES), (len(w.rows), len(LINES))
    bad, missing = [], []
    for r in w.rows:
        rec = r.current
        text = r.widgets['sub'].text() if r.widgets else ''
        if not rec:
            missing.append(r.req.display)
        if '测试表无此色' in text or '测试表无（未查共享盘）' in text:
            bad.append(text)
        if rec:
            fn = a.core.record_fabric_name(rec)
            if fn and fn not in TEST_FABRIC_NAMES:
                bad.append('bad-fabric:' + fn)
    w.grab().save(str(ROOT / '测试' / 'v3821_hx6002.png'))
    print('rows', len(w.rows), 'missing', len(missing), 'bad', len(bad))
    print('missing_lines', missing[:10])
    for r in w.rows:
        rec = r.current
        text = r.widgets['sub'].text() if r.widgets else ''
        print(r.req.display, '=>', (a.core.record_fabric_name(rec) if rec else '-'),
              (rec.get('fname') if rec else ''), '|', text)
    app.quit()
    assert not bad, bad
    assert not missing, missing


QtCore.QTimer.singleShot(1200, check)
app.exec()
