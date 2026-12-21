# -*- coding: utf-8 -*-
"""V3.8.28 UI Fix 1 验收工具：离屏渲染截图 + 结果数据导出。

用法示例：
    python ui_snapshot.py --w 1920 --h 1080 --out shot.png --text 工具/验收色单.txt --search
    python ui_snapshot.py --w 1366 --h 768 --out small.png --text 工具/验收色单.txt --search --detail 0
    python ui_snapshot.py --src <基准源码目录> --dump baseline.json --search

说明：
  * QSettings 指向临时 ini 目录，不会污染用户真实设置；
  * 窗口用 WA_DontShowOnScreen 离屏渲染，可截出大于屏幕的 2560×1440；
  * 只读索引、只读图片，不写任何业务数据。
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_SRC = os.path.join(ROOT, '源码')


def pump(app, ms=250):
    end = time.time() + ms / 1000.0
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default=DEFAULT_SRC)
    ap.add_argument('--w', type=int, default=1920)
    ap.add_argument('--h', type=int, default=1080)
    ap.add_argument('--text', default='')
    ap.add_argument('--search', action='store_true')
    ap.add_argument('--detail', default='1')
    ap.add_argument('--collapse-input', action='store_true')
    ap.add_argument('--sync-state', default='')
    ap.add_argument('--select', type=int, default=-1)
    ap.add_argument('--out', default='')
    ap.add_argument('--dump', default='')
    ap.add_argument('--settings-dir', default='')
    ap.add_argument('--set-lastsync', type=int, default=0)
    ap.add_argument('--review', action='store_true', help='搜索后打开审查面板并截图')
    ap.add_argument('--out-review', default='')
    ap.add_argument('--review-tab', type=int, default=0)
    args = ap.parse_args()

    src = os.path.abspath(args.src)
    sys.path.insert(0, src)
    os.chdir(src)

    from PySide6 import QtCore, QtGui, QtWidgets
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_DontUseNativeMenuBar, True)

    settings_dir = args.settings_dir or os.path.join(HERE, '_tmp_settings')
    os.makedirs(settings_dir, exist_ok=True)
    QtCore.QSettings.setDefaultFormat(QtCore.QSettings.IniFormat)
    QtCore.QSettings.setPath(QtCore.QSettings.IniFormat,
                             QtCore.QSettings.UserScope, settings_dir)

    import app_qt as base
    import app_qt_v2 as m
    import core

    app = QtWidgets.QApplication(sys.argv[:1])
    base.force_light(app)
    base.install_translator(app)
    app.setStyleSheet(base.QSS + m.V2_QSS)
    f = app.font()
    f.setFamily('Microsoft YaHei UI')
    f.setPointSize(9)
    app.setFont(f)

    win = m.MainWindow()
    # 关掉会联网/弹窗的一切后台探测，保证截图确定性。
    win.check_download_status = lambda *a, **k: None
    win.on_update_clicked = lambda *a, **k: None

    if args.set_lastsync:
        win._save_sync_ts(args.set_lastsync)
    if args.sync_state:
        win._render_sync_label(args.sync_state)

    win.resize(args.w, args.h)
    win.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
    win.show()
    pump(app, 500)
    win.resize(args.w, args.h)
    pump(app, 300)

    text = ''
    if args.text:
        path = args.text if os.path.isabs(args.text) else os.path.join(ROOT, args.text)
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as fh:
                text = fh.read()
        else:
            text = args.text.replace('\\n', '\n')
    if text:
        win.editor.setPlainText(text)
        pump(app, 300)

    if args.detail in ('0', 'false', 'False'):
        win._detail_pinned = True
        win._apply_detail(False)
        pump(app, 150)

    if args.collapse_input:
        win.toggle_input_panel(True)
        pump(app, 200)

    if args.review:
        # 截图用的审查库落到临时目录，别污染用户真实的查询记录
        import tempfile
        import review2
        tmpdir = tempfile.mkdtemp(prefix='wf_review_snap_')
        _orig_init = review2.BatchStore.__init__

        def _init(self, root=None):
            _orig_init(self, root or os.path.join(tmpdir, 'query_batches'))
        review2.BatchStore.__init__ = _init

    if args.search:
        win.do_search()
        deadline = time.time() + 240
        while time.time() < deadline:
            app.processEvents()
            th = win._search_thread
            if th is not None and not th.isRunning() and win.rows:
                break
            time.sleep(0.05)
        pump(app, 600)
    if args.select >= 0 and win.rows:
        win.table.setCurrentCell(min(args.select, len(win.rows) - 1), 3)
        pump(app, 300)

    if args.sync_state:
        win._render_sync_label(args.sync_state)
        pump(app, 100)

    if args.out:
        out = args.out if os.path.isabs(args.out) else os.path.join(ROOT, args.out)
        os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
        pm = win.grab()
        ok = pm.save(out)
        dpr = pm.devicePixelRatio()
        print(f'[snapshot] {out} size={pm.width()}x{pm.height()} dpr={dpr} ok={ok}')

    if args.review:
        import review2
        dlg = review2.ReviewDialog(win, win.dd_records, version=m.APP_VERSION,
                                   on_requery=None)
        dlg.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
        dlg.resize(max(900, args.w - 120), max(620, args.h - 100))
        dlg.show()
        pump(app, 600)
        dlg.reload()
        pump(app, 300)
        dlg.tabs.setCurrentIndex(max(0, min(2, args.review_tab)))
        pump(app, 300)
        out_r = args.out_review or (os.path.splitext(args.out)[0] + '_审查.png' if args.out else '')
        if out_r:
            out_r = out_r if os.path.isabs(out_r) else os.path.join(ROOT, out_r)
            os.makedirs(os.path.dirname(out_r) or '.', exist_ok=True)
            pm = dlg.grab()
            ok = pm.save(out_r)
            print(f'[review] {out_r} size={pm.width()}x{pm.height()} ok={ok} '
                  f'batches={dlg.list.count()} miss={dlg.miss_table.rowCount()} '
                  f'abnormal={dlg.ab_table.rowCount()}')
        dlg.close()

    if args.dump:
        out = args.dump if os.path.isabs(args.dump) else os.path.join(ROOT, args.dump)
        rows = []
        for r in win.rows:
            cur = r.current or {}
            rows.append({
                'raw': getattr(r.req, 'raw', ''),
                'std_display': getattr(r.req, 'std_display', ''),
                'display': getattr(r.req, 'display', ''),
                'current_key': core.rec_key(cur) if cur else '',
                'current_fname': cur.get('fname', '') if cur else '',
                'score': int(m.row_score(r)),
                'cands': [[int(s), core.rec_key(rec)] for s, rec in (r.cands or [])],
                'checked': bool(r.checked),
                'code_cell': (r.widgets['code'].text() if r.widgets else ''),
            })
        payload = {'rows': rows, 'count': len(rows),
                   'sync_text': win.sync_lbl.text()}
        with open(out, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
        print(f'[dump] {out} rows={len(rows)}')

    win._really_quit = True
    win.close()
    app.processEvents()


if __name__ == '__main__':
    main()
