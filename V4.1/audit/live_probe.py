# -*- coding: utf-8 -*-
"""V4.1 真实 Qt 工作台测量：布局、状态单元格、筛选、候选抽屉。

只读测量 + 真实查询；不写审查日志、不落生产数据。
"""
import os
import sys
import time
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '源码'))

from PySide6 import QtWidgets, QtGui  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402

TEXT = '\n'.join([
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '鹅黄-["大身:佳润泰纺织-31018-9/(鹅黄)"]',
    '米色-["大身:瑞利纺织-RL062-92/(米色)"]',
    '卡其色-["大身:天壹-2/28S 高弹包芯纱-9547/(卡其色)"]',
])
SIZE = tuple(int(x) for x in (sys.argv[1] if len(sys.argv) > 1 else '1400x900').split('x'))
SCALE = os.environ.get('QT_SCALE_FACTOR', '1')
SUFFIX = '' if SCALE in ('1', '1.0') else '_' + SCALE.replace('.', '') + 'x'
LONGCODE = os.environ.get('UI_PROBE_LONGCODE') == '1'
TAG = '_longcode' if LONGCODE else ''


def pump(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.03)


def wait_search(app, win, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_search_thread', None)
        if th is not None and not th.isRunning() and win.rows:
            pump(app, 0.25)
            return True
        time.sleep(0.05)
    return False


def geom(w):
    g = w.geometry()
    return [g.x(), g.y(), g.width(), g.height()]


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
    win.resize(*SIZE)
    win.move(20, 20)
    win.show()
    pump(app, 0.5)
    os.environ['WF_MATCH_ENGINE'] = 'v2'
    win.editor.setPlainText(TEXT)
    win.do_search()
    ok = wait_search(app, win)
    pump(app, 0.5)
    if LONGCODE and win.rows:
        # 仅用于视觉回归：模拟真实的多标准色号长文本，不改查询结果与源数据。
        win.rows[0].widgets['code'].setText(
            'C297&AC014&AC242&AC039&AC119&AC029'.replace('&', '&\u200b'))
        pump(app, 0.2)

    out = {'ok': ok, 'screen': app.primaryScreen().size().toTuple(),
           'dpr': app.primaryScreen().devicePixelRatio(),
           'win': geom(win), 'body': geom(win.body),
           'splitter': win.body_sizes.text() if hasattr(win, 'body_sizes') else None}
    try:
        out['splitter_sizes'] = win.body.sizes()
    except Exception as exc:
        out['splitter_sizes'] = str(exc)
    out['left'] = geom(win.left_panel) if win.left_panel.isVisible() else None
    out['center'] = geom(win.table) if win.table.isVisible() else None
    out['detail'] = geom(win.detail_panel) if win.detail_panel.isVisible() else None
    out['columns'] = [win.table.columnWidth(i) for i in range(win.table.columnCount())]
    out['rows'] = win.table.rowCount()
    out['row_h'] = win.table.rowHeight(0) if win.rows else None
    out['viewport'] = [win.table.viewport().width(), win.table.viewport().height()]
    out['editor'] = geom(win.editor)
    out['editor_hscroll'] = win.editor.horizontalScrollBar().isVisible()
    out['editor_wrap'] = str(win.editor.lineWrapMode())
    out['left_opts_visible'] = win.left_opts.isVisible()
    out['filter'] = {b.text(): b.isChecked() for b in win._filter_buttons.values()}
    if win.rows:
        w = win.rows[0].widgets
        cell = win.table.cellWidget(0, 5)
        out['status0'] = {
            'cell': geom(cell) if cell else None,
            'sub_text': cell.sub.text() if cell else None,
            'sub_visible': cell.sub.isVisible() if cell else None,
            'sub_geom': geom(cell.sub) if cell else None,
            'badge_geom': geom(cell.badge) if cell else None,
        }
        out['code0'] = w['code'].text()
        out['name0'] = w['title'].text()
    # 候选抽屉：第 4 条待核对，12 候选
    if len(win.rows) > 3:
        win.table.setCurrentCell(3, 3)
        pump(app, 0.2)
        win.show_candidates()
        pump(app, 0.3)
        d = win._candidate_drawer
        out['drawer'] = {'visible': d.isVisible(), 'geom': geom(d),
                         'list_h': d.list.height(), 'count': d.list.count(),
                         'scroll_max': d.list.verticalScrollBar().maximum()}
        d.grab().save(str(ROOT / 'V4.1' / 'audit'
                          / f'drawer_{SIZE[0]}x{SIZE[1]}{SUFFIX}.png'))
        d.close()
    # 左栏折叠
    win.toggle_left_panel()
    pump(app, 0.3)
    out['left_collapsed'] = not win.left_panel.isVisible()
    out['split_after_collapse'] = win.body.sizes()
    win.toggle_left_panel()
    pump(app, 0.3)
    # 筛选：待核对
    win.set_filter('pending')
    pump(app, 0.3)
    out['visible_rows_pending'] = sum(1 for i in range(win.table.rowCount())
                                      if not win.table.isRowHidden(i))
    win.set_filter('all')
    pump(app, 0.3)

    if os.environ.get('UI_PROBE_DETAIL') == '1':
        win.toggle_detail(True)
        pump(app, 0.4)
        out['overlay_detail'] = geom(win.detail_panel)
        p = win.detail_panel
        out['overlay_parent'] = [type(p.parent()).__name__,
                                 p.parent().objectName() if p.parent() else None]
        out['overlay_children'] = {
            'panel_title': geom(p.findChild(QtWidgets.QLabel, '') or p),
            'd_title': [geom(win.d_title), win.d_title.isVisible(), win.d_title.text(),
                        win.d_title.palette().color(QtGui.QPalette.WindowText).name(),
                        win.d_title.styleSheet()],
            'd_code': [geom(win.d_code), win.d_code.isVisible(), win.d_code.text(),
                       win.d_code.palette().color(QtGui.QPalette.WindowText).name()],
            'evidence_key': [geom(win.d_ev['maker'][0].parentWidget()),
                             win.d_ev['maker'][0].isVisible(),
                             win.d_ev['maker'][0].text()],
            'panel_layout': geom(p.layout().parentWidget()) if p.layout() else None,
            'scroll_vp': geom(p.findChild(QtWidgets.QScrollArea).viewport())
            if p.findChild(QtWidgets.QScrollArea) else None,
        }
        win.grab().save(str(ROOT / 'V4.1' / 'audit'
                            / f'overlay_{SIZE[0]}x{SIZE[1]}{SUFFIX}.png'))
        win.toggle_detail(False)
        pump(app, 0.2)

    shot = ROOT / 'V4.1' / 'audit' / f'live_{SIZE[0]}x{SIZE[1]}{SUFFIX}{TAG}.png'
    win.grab().save(str(shot))
    out['shot'] = str(shot)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    win.close()
    app.quit()


if __name__ == '__main__':
    main()
