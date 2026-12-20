# -*- coding: utf-8 -*-
"""Preview 3 冒烟：查询状态 / 插件设置卡 / 抽样复核入口 / 离线降级"""
import json
import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, '源码'))
os.environ.setdefault('WF_MATCH_ENGINE', 'v2')

from PySide6 import QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402
import plugin_index  # noqa: E402

OUT = os.path.join(ROOT, 'V4.1', 'audit')
TEXT = '\n'.join([
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '米色-["大身:瑞利纺织-RL062-92/(米色)"]',
    '卡其色-["大身:天壹-2/28S 高弹包芯纱-9547/(卡其色)"]',
    '雾霾蓝-["大身:众合优品纺织-ZH1047-NZ0888/(雾霾蓝)"]',
])


def pump(app, sec=0.25):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.03)


def wait_search(app, win, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_search_thread', None)
        if th is not None and not th.isRunning() and win.rows:
            pump(app, 0.3)
            return True
        time.sleep(0.05)
    return False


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
    win.resize(1366, 768)
    win.show()
    pump(app, 0.6)

    out = {'plugin': plugin_index.meta(), 'plugin_stats': plugin_index.stats(),
           'fill': dict(getattr(win, '_plugin_fill', {}) or {}),
           'dd_records': len(win.dd_records)}

    # 1) 查询
    win.editor.setPlainText(TEXT)
    win.do_search()
    out['search_ok'] = wait_search(app, win)
    rows = []
    for r in win.rows:
        rows.append({'target': r.req.color, 'status': r.v2_status,
                     'checked': bool(r.checked),
                     'plugin_hits': len(getattr(r, 'plugin_hits', []) or [])})
    out['rows'] = rows
    win.grab().save(os.path.join(OUT, 'p3_main.png'))

    # 2) 设置浮层
    win.toggle_left_options(True)
    pump(app, 0.4)
    pop = win._settings_pop
    out['settings'] = {
        'visible': pop.isVisible(),
        'plugin_state': win.plugin_state_lbl.text(),
        'plugin_detail': win.plugin_detail_lbl.text(),
    }
    pop.grab().save(os.path.join(OUT, 'p3_settings.png'))
    win.toggle_left_options(False)
    pump(app, 0.2)

    # 3) 抽样复核
    ans_path = os.path.join(app_qt_v2.core.APP_DIR, 'review', 'sample_review.jsonl')
    if os.path.exists(ans_path):
        os.remove(ans_path)
    win.open_sample_review()
    pump(app, 0.5)
    dlg = win._sample_dlg
    out['sample'] = {'visible': dlg.isVisible(), 'rows': len(dlg.rows),
                     'title': dlg.title_lbl.text()}
    dlg.radios['identity'][1]['对'].setChecked(True)
    dlg.radios['std_image'][1]['无'].setChecked(True)
    dlg.radios['usable'][1]['不可'].setChecked(True)
    dlg._save(next_=True)
    pump(app, 0.3)
    lines = 0
    if os.path.exists(ans_path):
        with open(ans_path, encoding='utf-8') as fh:
            lines = len([l for l in fh if l.strip()])
    out['sample']['saved_lines'] = lines
    out['sample']['after_idx'] = dlg.idx
    dlg.grab().save(os.path.join(OUT, 'p3_sample_review.png'))
    dlg.close()

    # 4) 详情面板：新状态说明
    for i, r in enumerate(win.rows):
        if r.v2_status == 'identified_no_std':
            win.table.setCurrentCell(i, 3)
            pump(app, 0.3)
            out['detail_note'] = win.d_engine_note.text()
            win.grab().save(os.path.join(OUT, 'p3_identified.png'))
            break

    out['status_bar'] = win.status.text()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    win.close()
    app.quit()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)