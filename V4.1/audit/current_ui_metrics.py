# -*- coding: utf-8 -*-
"""V4.1 phase 1: measure the frozen V4.0 Qt shell, read-only."""
import os, sys, time, json
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, '源码'))
from PySide6 import QtWidgets
import app_qt_v2
import review

TEXT = '\n'.join([
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '鹅黄-["大身:佳润泰纺织-31018-9/(鹅黄)"]',
    '米色-["大身:瑞利纺织-RL062-92/(米色)"]',
    '卡其色-["大身:天壹-2/28S 高弹包芯纱-9547/(卡其色)"]',
])

def wait_for(app, win, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_search_thread', None)
        if th is not None and not th.isRunning() and win.rows:
            for _ in range(4):
                app.processEvents(); time.sleep(0.04)
            return True
        time.sleep(0.04)
    return False

def main():
    os.environ['WF_MATCH_ENGINE'] = 'v2'
    app = QtWidgets.QApplication([])
    win = app_qt_v2.MainWindow()
    review.record_results = lambda *a, **k: 0
    win.editor.setPlainText(TEXT)
    win.do_search()
    ok = wait_for(app, win)
    win.show()
    app.processEvents()
    out = {'query_ok': ok, 'table_rows': len(win.rows), 'resolutions': []}
    for w, h in ((1280, 720), (1366, 768), (1920, 1080)):
        win.resize(w, h)
        app.processEvents(); time.sleep(0.08); app.processEvents()
        table = win.table
        cols = [table.columnWidth(i) for i in range(table.columnCount())]
        viewport = table.viewport().width()
        cand = win.detail_panel.findChild(QtWidgets.QListWidget, 'candList')
        row = {
            'requested': f'{w}x{h}',
            'actual': f'{win.width()}x{win.height()}',
            'split_sizes': [int(x) for x in win.body.sizes()],
            'detail_visible': bool(win.detail_panel.isVisible()),
            'table_viewport': viewport,
            'table_columns': cols,
            'table_fixed_sum': sum(cols) - cols[3],
            'table_name_column': cols[3],
            'table_hscroll': bool(table.horizontalScrollBar().isVisible()),
            'candidate_list_width': cand.viewport().width() if cand else None,
            'candidate_hscroll': bool(cand.horizontalScrollBar().isVisible()) if cand else None,
            'candidate_count': cand.count() if cand else None,
            'candidate_scroll_max': cand.verticalScrollBar().maximum() if cand else None,
            'candidate_height': cand.height() if cand else None,
            'row_height': table.rowHeight(0),
        }
        out['resolutions'].append(row)
        win.grab().save(os.path.join(ROOT, 'V4.1', 'audit', f'current_{w}x{h}.png'))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    win.close()

if __name__ == '__main__':
    main()
