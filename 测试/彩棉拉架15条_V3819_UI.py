# -*- coding: utf-8 -*-
"""15 条瑞利彩棉拉架 UI 回归：结果行品名只能是测试表真实名，不能出现 C-41428。"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
from PySide6 import QtWidgets, QtCore
import app_qt_v2 as a
from fabric_names import TEST_FABRIC_NAMES

SAMPLE = '\n'.join(
    '西瓜红-["大身: 瑞利纺织-瑞利180g彩棉拉架-33(WF069)/(西瓜红)"]'
    for _ in range(15))

app = QtWidgets.QApplication([])
a.base.force_light(app)
app.setStyleSheet(a.base.QSS + a.V2_QSS)
w = a.MainWindow()
w.resize(1316, 882)
w.show()
w.test_only_chk.setChecked(True)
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
    assert len(w.rows) == 15, len(w.rows)
    bad = []
    names = set()
    for r in w.rows:
        rec = r.current
        text = r.widgets['sub'].text() if r.widgets else ''
        names.add((text or '')[:80])
        if 'C-41428' in text:
            bad.append(text)
        if rec:
            fn = a.core.record_fabric_name(rec)
            if fn and fn not in TEST_FABRIC_NAMES:
                bad.append('bad-fabric:' + fn)
    w.grab().save(str(ROOT / '测试' / 'wf_v3819_cotton15.png'))
    print('rows', len(w.rows), 'bad', len(bad), 'texts', list(names)[:5])
    assert not bad, bad
    app.quit()


QtCore.QTimer.singleShot(1000, check)
app.exec()
