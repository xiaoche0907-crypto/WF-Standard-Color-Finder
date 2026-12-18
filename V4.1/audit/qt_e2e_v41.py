# -*- coding: utf-8 -*-
"""V4.1 UIUX Preview 真实 Qt 冒烟：查询 / 筛选 / 候选切换 / 复制 / Legacy 回滚。

只读真实钉钉缓存；预览版数据目录独立，不写生产缓存。
"""
import os
import sys
import time
import json
import traceback
import tempfile
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, '源码'))

from PySide6 import QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402

TEXT = '\n'.join([
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '鹅黄-["大身:佳润泰纺织-31018-9/(鹅黄)"]',
    '米色-["大身:瑞利纺织-RL062-92/(米色)"]',
    '卡其色-["大身:天壹-2/28S 高弹包芯纱-9547/(卡其色)"]',
])
OUT = os.path.join(ROOT, 'V4.1', 'audit')


def pump(app, sec=0.2):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.03)


def wait_for(app, win, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_search_thread', None)
        if th is not None and not th.isRunning() and win.rows:
            pump(app, 0.25)
            return True
        time.sleep(0.05)
    return False


def run(win, app, mode, out_png):
    os.environ['WF_MATCH_ENGINE'] = mode
    win.editor.setPlainText(TEXT)
    win.rows = []
    win.table.setRowCount(0)
    started = time.perf_counter()
    win.do_search()
    ok = wait_for(app, win)
    query_wall_ms = round((time.perf_counter() - started) * 1000, 1)
    rows = []
    for r in win.rows:
        rows.append({
            'target': getattr(r.req, 'color', ''),
            'status': getattr(r, 'v2_status', 'legacy'),
            'engine': getattr(r, 'engine_mode', 'legacy'),
            'checked': bool(r.checked),
            'rid': str((r.current or {}).get('rid') or ''),
            'candidates': len(r.cands),
            'engine_ms': round(float(getattr(r, 'v2_elapsed_ms', 0) or 0), 2),
        })
    win.resize(1280, 720)
    win.show()
    pump(app, 0.35)
    win.grab().save(out_png)
    return {'mode': mode, 'ok': ok, 'query_wall_ms': query_wall_ms,
            'hit': win.hit_chip.text(), 'rows': rows,
            'status': win.status.text()}


def ui_checks(app, win):
    out = {}
    win.set_filter('pending')
    pump(app, 0.2)
    out['pending_visible'] = sum(1 for i in range(win.table.rowCount())
                                 if not win.table.isRowHidden(i))
    win.set_filter('all')
    pump(app, 0.2)
    out['all_visible'] = sum(1 for i in range(win.table.rowCount())
                             if not win.table.isRowHidden(i))
    if len(win.rows) > 3:
        win.table.setCurrentCell(3, 3)
        pump(app, 0.2)
        before = str((win.rows[3].current or {}).get('rid') or '')
        win.show_candidates()
        pump(app, 0.25)
        d = win._candidate_drawer
        out['drawer'] = {'visible': d.isVisible(), 'count': d.list.count(),
                         'scroll_max': d.list.verticalScrollBar().maximum()}
        if d.list.count() > 2:
            d.list.setCurrentRow(2)
            pump(app, 0.3)
            after = str((win.rows[3].current or {}).get('rid') or '')
            out['candidate_pick'] = {'before': before, 'after': after,
                                     'changed': before != after,
                                     'row_index': 3}
        d.close()
    win.table.setCurrentCell(0, 3)
    pump(app, 0.2)
    return out


def copy_test(app, win):
    dest = os.path.join(tempfile.gettempdir(), 'wf_v41_copy_smoke')
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest, exist_ok=True)
    win.dest_edit.setText(dest)
    app_qt_v2.base.dlg_confirm = lambda *a, **k: True
    app_qt_v2.base.dlg_info = lambda *a, **k: None
    app_qt_v2.base.dlg_error = lambda *a, **k: None
    app_qt_v2.base.dlg_warn = lambda *a, **k: None
    os.startfile = lambda *a, **k: None
    started = time.perf_counter()
    win.do_copy()
    end = time.time() + 120
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_copy_thread', None)
        if th is not None and not th.isRunning():
            pump(app, 0.25)
            break
        time.sleep(0.05)
    files = []
    for name in os.listdir(dest) if os.path.isdir(dest) else []:
        path = os.path.join(dest, name)
        if os.path.isfile(path):
            files.append({'name': name, 'size': os.path.getsize(path)})
    return {'dest': dest, 'files': files, 'status': win.status.text(),
            'copy_wall_ms': round((time.perf_counter() - started) * 1000, 1),
            'copy_thread_running': bool(getattr(win, '_copy_thread', None)
                                        and win._copy_thread.isRunning())}


def main():
    app = QtWidgets.QApplication([])
    base = app_qt_v2.base
    base.force_light(app)
    app.setStyleSheet(base.QSS + app_qt_v2.V2_QSS)
    f = app.font()
    f.setFamily('Microsoft YaHei UI')
    f.setPointSize(9)
    app.setFont(f)
    review.record_results = lambda *a, **k: 0
    win = app_qt_v2.MainWindow()
    win.resize(1280, 720)
    win.show()
    pump(app, 0.4)
    out = {}
    out['v2'] = run(win, app, 'v2', os.path.join(OUT, 'e2e_v41_v2.png'))
    out['ui'] = ui_checks(app, win)
    out['copy'] = copy_test(app, win)
    out['legacy'] = run(win, app, 'legacy', os.path.join(OUT, 'e2e_v41_legacy.png'))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    win.close()
    app.quit()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
