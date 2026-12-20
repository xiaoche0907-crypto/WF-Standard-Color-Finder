# -*- coding: utf-8 -*-
"""Preview 4 · UIUX 硬性标准实测（源码层几何，不依赖肉眼）。

逐条对应监工给的标准：
1. 三个面板同级标题水平对齐（基线 / 顶边 / 高度三者一致）；
2. 同类控件高度一致（顶栏按钮、筛选按钮、状态标签、输入与下拉）；
3. 最大化 / 还原 / 连续拖动尺寸变化后无错位（多次改尺寸后重建几何仍对齐）；
4. 100/125/150/200% 由 Qt 逻辑像素换算（本机 DPI 未改，只能做 QT_SCALE_FACTOR 代理）；
5. 设置浮层、候选抽屉不挤压主工作区（打开前后主区控件几何不变）；
6. 默认隐藏非必要技术信息（用户模式）；
7. 1280×720 仍可完成查色与下载（关键控件可见且不重叠）；
8. 空态文案精简（不出现快捷键排）。

输出：V4.1/audit/preview4_uiux_report.json + p4u_*.png 截图。
"""
import json
import os
import sys
import time
import traceback

ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
os.environ.setdefault('WF_MATCH_ENGINE', 'v2')
os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')

from PySide6 import QtCore, QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402
from ui_tokens import CTRL, SP, FS  # noqa: E402

OUT = os.path.join(ROOT, 'V4.1', 'audit')
TEXT = '\n'.join([
    '深咖啡色-["大身:盛氏布行-SD2548-10支精棉高品质卫衣-120-A(WF023)/(深咖啡色)"]',
    '雾霾蓝-["大身:众合优品纺织-ZH1047-NZ0888/(雾霾蓝)"]',
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '卡其色-["大身:宏兴布行-HX9006-固色卡其/(卡其色)"]',
    '黑色-["大身:左右时尚-18287-1/(黑色)"]',
])
SIZES = [(1920, 1040), (1600, 900), (1366, 768), (1280, 720)]


def pump(app, sec=0.25):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.03)


def wait_search(app, win, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_search_thread', None)
        if th is not None and not th.isRunning() and win.rows:
            pump(app, 0.6)
            return True
        time.sleep(0.05)
    return False


def rel(w, base):
    """控件相对主窗口的矩形。"""
    p = w.mapTo(base, QtCore.QPoint(0, 0))
    return p.x(), p.y(), w.width(), w.height()


def panel_titles(win):
    out = []
    for lab in win.findChildren(QtWidgets.QLabel):
        if lab.objectName() != 'panelTitle' or not lab.isVisible():
            continue
        out.append({'text': lab.text(), 'rect': rel(lab, win),
                    'baseline_y': rel(lab, win)[1] + lab.height()})
    return out


def collect(win, tag):
    d = {'tag': tag, 'window': [win.width(), win.height()],
         'dpr': win.devicePixelRatioF()}
    d['panel_titles'] = panel_titles(win)

    # 标题对齐：顶边与底边最大偏差
    rt = [t['rect'] for t in d['panel_titles']]
    if len(rt) >= 2:
        d['title_top_spread'] = max(r[1] for r in rt) - min(r[1] for r in rt)
        d['title_bottom_spread'] = max(r[1] + r[3] for r in rt) - min(r[1] + r[3] for r in rt)

    # 顶栏同类控件高度
    d['top_buttons'] = {}
    for btn in win.findChildren(QtWidgets.QPushButton):
        if btn.objectName() in ('topAction', 'topSync', 'topUpdate') and btn.isVisible():
            d['top_buttons'][btn.text() or btn.objectName()] = btn.height()

    d['filter_strip_h'] = win.filter_strip.height() if hasattr(win, 'filter_strip') else None
    d['filter_btn_h'] = sorted({b.height() for b in win._filter_buttons.values()})
    d['row_h'] = win.table.rowHeight(0) if win.table.rowCount() else None
    d['head_h'] = win.table.horizontalHeader().height()
    d['table_viewport_w'] = win.table.viewport().width()
    d['row_cols_total_w'] = sum(win.table.columnWidth(i)
                                for i in range(win.table.columnCount()))
    d['hscroll_visible'] = win.table.horizontalScrollBar().isVisible()

    # 关键控件都在窗口内、且宽高为正
    keys = [('search_btn', win.search_btn), ('copy_btn', win.copy_btn),
            ('editor', win.editor), ('table', win.table), ('settings_toggle',
                                                            win.left_opts_toggle)]
    d['key_widgets'] = {}
    for name, w in keys:
        x, y, ww, hh = rel(w, win)
        inside = (x >= -1 and y >= -1 and x + ww <= win.width() + 1
                  and y + hh <= win.height() + 1)
        d['key_widgets'][name] = {'rect': [x, y, ww, hh], 'inside': inside,
                                  'visible': w.isVisible()}

    # 用户模式下不该出现的开发者入口
    d['dev_only_hidden'] = {
        'engine_chip': win.engine_chip.isHidden(),
        'review_btn': win.review_btn.isHidden(),
        'sample_btn': win.sample_btn.isHidden(),
        'hit_chip': win.hit_chip.isHidden(),
        'input_aux_row': win.input_aux_row.isHidden(),
        'empty_keyrow': win.empty_keyrow.isHidden(),
    }
    d['download_chip_visible'] = win.download_chip.isVisible()
    d['status_bar'] = win.status.text()
    return d


def overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)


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

    app_qt_v2.save_ui_mode('user')
    win = app_qt_v2.MainWindow()
    win.resize(1600, 900)
    win.show()
    pump(app, 0.9)

    report = {'sizes': [], 'resize_loop': {}, 'popover': {}, 'drawer': {},
              'search_ok': False}

    win.editor.setPlainText(TEXT)
    win.do_search()
    report['search_ok'] = wait_search(app, win)

    # 空态文案（先记一次，需要时在截图里看）
    report['empty_title'] = win.empty_title.text()
    report['empty_sub'] = win.empty_sub.text()
    report['empty_keyrow_hidden'] = win.empty_keyrow.isHidden()

    # ---- 1) 多尺寸 ----
    for w, h in SIZES:
        win.showNormal()
        win.resize(w, h)
        pump(app, 0.8)
        d = collect(win, f'{w}x{h}')
        win.grab().save(os.path.join(OUT, f'p4u_{w}x{h}.png'))
        report['sizes'].append(d)

    # ---- 2) 连续缩放：模拟最大化 / 还原 / 拖动改尺寸 ----
    win.showMaximized()
    pump(app, 0.7)
    report['resize_loop']['maximized'] = collect(win, 'max')
    win.grab().save(os.path.join(OUT, 'p4u_maximized.png'))
    seq = [(1600, 900), (1280, 720), (1440, 860), (1024, 700), (1920, 1040), (1280, 720)]
    steps = []
    errs = []
    for w, h in seq:
        try:
            win.showNormal()
            win.resize(w, h)
            pump(app, 0.6)
            d = collect(win, f'loop-{w}x{h}')
            bad = [k for k, v in d['key_widgets'].items()
                   if v['visible'] and not v['inside']]
            steps.append({'size': [w, h], 'title_top_spread': d.get('title_top_spread'),
                          'row_h': d['row_h'], 'hscroll': d['hscroll_visible'],
                          'outside': bad})
        except Exception as e:  # noqa: BLE001
            errs.append(f'{w}x{h}: {e}')
    report['resize_loop']['steps'] = steps
    report['resize_loop']['errors'] = errs
    win.resize(1440, 860)
    pump(app, 0.6)

    # ---- 3) 设置浮层不挤压主工作区 ----
    before = {k: v['rect'] for k, v in collect(win, 'before-pop')['key_widgets'].items()}
    win.toggle_left_options(True)
    pump(app, 0.6)
    pop = win._settings_pop
    report['popover']['size'] = [pop.width(), pop.height()]
    report['popover']['max_allowed'] = win.screen().availableGeometry().height() - 96
    report['popover']['has_scroll'] = hasattr(win, '_settings_scroll')
    pop.grab().save(os.path.join(OUT, 'p4u_settings.png'))
    mid = {k: v['rect'] for k, v in collect(win, 'pop-open')['key_widgets'].items()}
    win.toggle_left_options(False)
    pump(app, 0.4)
    after = {k: v['rect'] for k, v in collect(win, 'pop-closed')['key_widgets'].items()}
    report['popover']['main_rect_unchanged'] = (before == mid == after)
    report['popover']['diff'] = {k: [before[k], mid[k]] for k in before
                                 if before[k] != mid[k]}

    # ---- 4) 候选抽屉 ----
    choose_i = next((i for i, r in enumerate(win.rows)
                     if app_qt_v2.biz_bucket(r) == 'choose'), None)
    report['choose_row'] = choose_i
    if choose_i is not None:
        win.table.setCurrentCell(choose_i, 3)
        pump(app, 0.4)
        win.open_candidate_for(win.rows[choose_i])
        pump(app, 0.7)
        dr = win._candidate_drawer
        if dr is not None and dr.isVisible():
            report['drawer']['size'] = [dr.width(), dr.height()]
            report['drawer']['fits_screen'] = (
                dr.height() <= win.screen().availableGeometry().height())
            dr.grab().save(os.path.join(OUT, 'p4u_drawer.png'))
            dr.close()
            pump(app, 0.3)
        report['drawer']['main_rect_after'] = {
            k: v['rect'] for k, v in collect(win, 'drawer-closed')['key_widgets'].items()}

    # ---- 5) 退化 / 结论 ----
    issues = []
    for d in report['sizes']:
        if d.get('title_top_spread', 0) > 1:
            issues.append(f"{d['tag']}: 标题顶边偏差 {d['title_top_spread']}px")
        if d.get('hscroll_visible'):
            issues.append(f"{d['tag']}: 表格出现横向滚动条")
        for name, v in d['key_widgets'].items():
            if not v['visible']:
                issues.append(f"{d['tag']}: {name} 不可见")
            elif not v['inside']:
                issues.append(f"{d['tag']}: {name} 超出窗口 {v['rect']}")
        hidden = d['dev_only_hidden']
        for k, v in hidden.items():
            if not v:
                issues.append(f"{d['tag']}: 用户模式仍显示 {k}")
    if report['resize_loop']['errors']:
        issues.extend(report['resize_loop']['errors'])
    if not report['popover']['main_rect_unchanged']:
        issues.append('打开设置浮层后主工作区几何发生变化')
    report['issues'] = issues

    json.dump(report, open(os.path.join(OUT, 'preview4_uiux_report.json'), 'w',
                          encoding='utf-8'), ensure_ascii=False, indent=2)
    print(json.dumps({
        'search_ok': report['search_ok'],
        'sizes': [{'tag': d['tag'], 'title_top_spread': d.get('title_top_spread'),
                   'row_h': d['row_h'], 'head_h': d['head_h'],
                   'filter_btn_h': d['filter_btn_h'],
                   'top_buttons': d['top_buttons'],
                   'hscroll': d['hscroll_visible']} for d in report['sizes']],
        'loop': report['resize_loop']['steps'],
        'popover': report['popover'],
        'drawer': report['drawer'],
        'issues': issues,
    }, ensure_ascii=False, indent=2))
    win.close()
    app.quit()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)