# -*- coding: utf-8 -*-
"""V2 复制回归：验证固定底栏复制按钮仍然走原有 CopyThread，输出图片与 CSV 可打开。"""
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '源码'))
from PySide6 import QtWidgets
import core
import dd
import app_qt as base
import app_qt_v2 as v2

DEST = r'C:\Users\admin\AppData\Local\Temp\v2_copy_test'
TEXT = r'C:\Users\admin\AppData\Local\Temp\v2_sel2.txt'


def main():
    shutil.rmtree(DEST, ignore_errors=True)
    os.makedirs(DEST, exist_ok=True)

    app = QtWidgets.QApplication(sys.argv)
    base.force_light(app)
    app.setStyleSheet(base.QSS + v2.V2_QSS)
    w = v2.MainWindow()
    w.resize(1500, 940)
    w.show()
    app.processEvents()

    reqs = core.parse_requests(open(TEXT, encoding='utf-8').read())
    recs = dd.load_index()['records']
    results = base.search_dd_test_first(reqs, [], recs, '', topn=6)
    w.render(results)
    app.processEvents()
    assert len(w.rows) == 18

    base.dlg_confirm = lambda *a, **k: True
    errors = []
    base.dlg_error = lambda *a, **k: errors.append(a)
    w.dest_edit.setText(DEST)
    w.copy_btn.click()
    deadline = time.time() + 120
    while w._copy_thread.isRunning() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    assert not w._copy_thread.isRunning(), '复制线程超时'
    assert not errors, errors

    files = [f for f in os.listdir(DEST) if os.path.splitext(f)[1].lower() in ('.jpg', '.jpeg', '.png', '.webp')]
    assert len(files) == 18, len(files)
    numbered = [f for f in files if re.match(r'^\d+_', f)]
    assert not numbered, numbered
    placeholders = [f for f in files if dd.is_placeholder_file(os.path.join(DEST, f))]
    assert not placeholders, placeholders
    csv = os.path.join(DEST, '标准色清单.csv')
    assert os.path.exists(csv) and os.path.getsize(csv) > 0
    assert '已完成' in w.status.text(), w.status.text()
    print('V2_COPY_TEST PASS')
    print('copied=%d csv=%d' % (len(files), os.path.getsize(csv)))
    app.quit()


if __name__ == '__main__':
    main()
