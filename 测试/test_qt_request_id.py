# -*- coding: utf-8 -*-
"""桌面端 do_search → 审查事件的 request_id 端到端测试（offscreen，不联网）。"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))

from PySide6 import QtCore, QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402


class FakeSearchThread(QtCore.QObject):
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def __init__(self, reqs, records, dd_records, category, print_mode, test_only):
        super().__init__()
        self.reqs = reqs

    def start(self):
        self.done.emit([{'req': r, 'cands': []} for r in self.reqs])

    def isRunning(self):
        return False


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = app_qt_v2.MainWindow()
    win.check_download_status = lambda *a, **k: None
    win.dd_records = [{'rid': 'fake', 'src': 'dd', 'cat': '2'}]
    win.render = lambda results: None

    original_thread = app_qt_v2.base.SearchThread
    app_qt_v2.base.SearchThread = FakeSearchThread
    captured = []

    def fake_record(results, dd_records, scope='', query_id='', version=''):
        captured.append({
            'query_id': query_id,
            'version': version,
            'request_ids': [x['req'].request_id for x in results],
            'batch_ids': [x['req'].request_batch_id for x in results],
        })
        return len(results)

    original_record = review.record_results
    review.record_results = fake_record
    try:
        reqs = app_qt_v2.core.parse_requests(
            '黑色-["大身:宏兴布行-HX6002-3(WF002)/(黑色)"]\n'
            '黑色-["大身:宏兴布行-HX6002-3(WF002)/(黑色)"]')
        win.do_search(reqs)
        assert len(reqs) == 2
        assert len({r.request_id for r in reqs}) == 2
        assert len(captured) == 1
        assert len(set(captured[0]['request_ids'])) == 2
        assert captured[0]['request_ids'] == [r.request_id for r in reqs]
        assert all(x == captured[0]['query_id'] for x in captured[0]['batch_ids'])
        print('qt_request_id_ok', captured[0])
    finally:
        review.record_results = original_record
        app_qt_v2.base.SearchThread = original_thread
        win.close()
        app.quit()


if __name__ == '__main__':
    main()
