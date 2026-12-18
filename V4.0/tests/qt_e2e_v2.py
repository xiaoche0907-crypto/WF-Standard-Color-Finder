# -*- coding: utf-8 -*-
"""P0-05 真实 Qt V4 引擎端到端冒烟（offscreen）。

验证：查询、候选、自动勾选、真实记录、旧引擎回滚。
不是人工验收，不替代人工真值。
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

# 默认真实 Windows 窗口；无桌面时可显式 QT_QPA_PLATFORM=offscreen。

from PySide6 import QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402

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
            for _ in range(5):
                app.processEvents()
                time.sleep(0.05)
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
        rid = str((r.current or {}).get('rid') or '')
        rows.append({
            'target': getattr(r.req, 'color', ''),
            'status': getattr(r, 'v2_status', 'legacy'),
            'engine': getattr(r, 'engine_mode', 'legacy'),
            'auto': bool(r.widgets['chk'].isChecked()) if 'chk' in r.widgets else None,
            'checked': bool(r.checked),
            'rid': rid,
            'candidates': len(r.cands),
            'engine_ms': round(float(getattr(r, 'v2_elapsed_ms', 0) or 0), 2),
        })
    win.resize(1400, 900)
    win.show()
    app.processEvents()
    win.grab().save(out_png)
    return {'mode': mode, 'ok': ok, 'query_wall_ms': query_wall_ms,
            'hit': win.hit_chip.text(), 'rows': rows,
            'status': win.status.text()}


def copy_test(app, win):
    dest = os.path.join(tempfile.gettempdir(), 'wf_p0_05_copy_smoke')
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
    end = time.time() + 30
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_copy_thread', None)
        if th is not None and not th.isRunning():
            for _ in range(4):
                app.processEvents()
                time.sleep(0.05)
            break
        time.sleep(0.05)
    files = []
    for base_name in os.listdir(dest) if os.path.isdir(dest) else []:
        path = os.path.join(dest, base_name)
        if os.path.isfile(path):
            files.append({'name': base_name, 'size': os.path.getsize(path)})
    return {'dest': dest, 'files': files, 'status': win.status.text(),
            'copy_wall_ms': round((time.perf_counter() - started) * 1000, 1),
            'copy_thread_running': bool(getattr(win, '_copy_thread', None)
                                        and win._copy_thread.isRunning())}


def main():
    app = QtWidgets.QApplication([])
    win = app_qt_v2.MainWindow()
    # 不在冒烟测试中写审查日志；生产路径的 record_results 由后续 E2E 单独验证。
    review.record_results = lambda *a, **k: 0
    out = {}
    out['v2'] = run(win, app, 'v2', os.path.join(ROOT, 'V4.0', 'data', 'p0_05_qt_e2e_v2.png'))
    out['copy'] = copy_test(app, win)
    out['legacy'] = run(win, app, 'legacy', os.path.join(ROOT, 'V4.0', 'data', 'p0_05_qt_e2e_legacy.png'))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    win.close()
    app.quit()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
