# -*- coding: utf-8 -*-
"""同码异色回归：表里有同色号、但没有当前颜色时，不冒充标准色。"""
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
    '酒红色-["大身: 盛氏布行-SD322_世博绒优化版-DSH141766-A(WF132)/(酒红色)"]',
    '湖蓝-["大身: 盛氏布行-SD322_世博绒优化版-DSH141766-A(WF132)/(湖蓝)"]',
])

app = QtWidgets.QApplication([])
a.base.force_light(app)
app.setStyleSheet(a.base.QSS + a.V2_QSS)
w = a.MainWindow()
w.resize(1316, 882)
w.show()
w.editor.setPlainText(SAMPLE)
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
    assert len(w.rows) == 2, len(w.rows)
    assert w.rows[0].req.target == '酒红色'
    assert w.rows[0].current.get('color') == '湖蓝'
    assert w._row_mismatch(w.rows[0]) and not w._row_mismatch(w.rows[1])
    assert not w.rows[0].checked and w.rows[1].checked
    assert sum(1 for r in w.rows if w._row_std(r)) == 1
    w.set_all(True)
    w.dest_edit.setText(tempfile.mkdtemp())
    w.manifest_chk.setChecked(False)
    w.do_copy()
    assert '同码异色' in holder.get('msg', ''), holder
    assert '1 条' in holder['msg'], holder['msg']
    print('PASS mismatch=true auto-unchecked std=1 copy-warning=ok')
    app.quit()


QtCore.QTimer.singleShot(1000, check)
app.exec()
