# -*- coding: utf-8 -*-
"""表内未标 UI 回归：顶部提醒条、定位、详情提示、复制确认。"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
from PySide6 import QtWidgets, QtCore  # noqa: E402
import app_qt_v2 as a  # noqa: E402

SAMPLE = '\n'.join([
    '酒红色-["大身:腾发毛绒-金托卡088-A80867-C(WF005)/(酒红色)"]',
    '湖蓝-["大身:盛氏布行-SD322_世博绒优化版-DSH141766-A(WF132)/(湖蓝)"]',
    '杏色-["大身:盛丰纺织-SF3550-120-A(WF023)/(杏色)"]',
    '灰色-["大身:瑞利纺织-RL062-BNR223181-A(WF017)/(灰色)"]',
    '黑色-["大身:盛氏布行-330G世博绒细摇粒-DSH141649-A(WF001)/(活性黑)"]',
    '深蓝色-["大身:瑞利纺织-瑞利纺织RL707+RL708复合-RL707-A0877-C+RL708-6(WF014)/(深蓝色)"]',
    '米色-["大身:测试新厂-ABC456-A－（WF123）/(米色)"]',
])

app = QtWidgets.QApplication([])
a.base.force_light(app)
app.setStyleSheet(a.base.QSS + a.V2_QSS)
w = a.MainWindow()
w.resize(1316, 882)
w.show()
w.editor.setPlainText(SAMPLE)
QtCore.QTimer.singleShot(0, w.editor.reveal_first_code)
w.do_search()
holder = {}


def fake_confirm(parent, title, msg, **kw):
    holder['msg'] = msg
    return False


a.base.dlg_confirm = fake_confirm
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
    assert len(w.rows) == 7, len(w.rows)
    n = sum(1 for r in w.rows if w._row_unmarked(r))
    assert n == 3, f'unmarked={n}'
    assert w.unmarked_bar.isVisible(), 'banner hidden'
    w.table.setCurrentCell(1, 3)
    app.processEvents()
    w.focus_first_unmarked()
    app.processEvents()
    assert w.table.currentRow() == 0, w.table.currentRow()
    w.dest_edit.setText(tempfile.mkdtemp())
    w.manifest_chk.setChecked(False)
    w.do_copy()
    assert '表内未标' in holder.get('msg', ''), holder
    assert '3 条' in holder['msg'], holder['msg']
    print('PASS rows=7 unmarked=3 banner=visible jump=0 copy-warning=ok')
    app.quit()


QtCore.QTimer.singleShot(1000, check)
app.exec()
