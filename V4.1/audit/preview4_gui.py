# -*- coding: utf-8 -*-
"""Preview 4 产品化验收：普通用户模式 / 开发者模式。

断言：
1. 默认普通用户模式：引擎 chip、异常审查、抽样入口全部隐藏；
2. 结果状态只出现「可直接使用 / 请选择色卡 / 暂无标准色」；
3. 筛选按钮文案是业务语言；底部按钮是「下载已选色卡（N）」；
4. 切到开发者模式：技术信息回来，文案回到「精确 / 待核对 / 缺失」，可再切回；
5. 两种模式下查询都能正常出结果（同色单同引擎）。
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

from PySide6 import QtWidgets  # noqa: E402
import app_qt_v2  # noqa: E402
import review  # noqa: E402

OUT = os.path.join(ROOT, 'V4.1', 'audit')
TEXT = '\n'.join([
    '深咖啡色-["大身:盛氏布行-SD2548-10支精棉高品质卫衣-120-A(WF023)/(深咖啡色)"]',
    '雾霾蓝-["大身:众合优品纺织-ZH1047-NZ0888/(雾霾蓝)"]',
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '卡其色-["大身:宏兴布行-HX9006-固色卡其/(卡其色)"]',
    '黑色-["大身:左右时尚-18287-1/(黑色)"]',
])


def pump(app, sec=0.25):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.03)


def wait_search(app, win, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        th = getattr(win, '_search_thread', None)
        if th is not None and not th.isRunning() and win.rows:
            pump(app, 0.5)
            return True
        time.sleep(0.05)
    return False


def labels(win):
    out = []
    for r in win.rows:
        try:
            out.append(r.widgets['status'].badge.text())
        except Exception:
            out.append('?')
    return out


def measure(win, tag, app):
    data = {
        'tag': tag,
        'ui_mode': app_qt_v2.current_ui_mode(),
        'engine_chip_visible': win.engine_chip.isVisible(),
        'engine_chip_hidden': win.engine_chip.isHidden(),
        'review_btn_hidden': win.review_btn.isHidden(),
        'sample_btn_hidden': win.sample_btn.isHidden(),
        'plugin_detail_hidden': win.plugin_detail_lbl.isHidden(),
        'copy_text': win.copy_btn.text(),
        'filters': {k: b.text() for k, b in win._filter_buttons.items()},
        'status_labels': labels(win),
        'status_bar': win.status.text(),
        'chips': {'hit': win.hit_chip.text(), 'std': win.std_chip.text(),
                  'sel': win.sel_chip.text()},
        'detail_score': win.d_score.text(),
        'detail_engine': win.d_engine.text(),
    }
    win.grab().save(os.path.join(OUT, f'p4_{tag}_main.png'))
    return data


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

    # 从干净状态开始：先写成 user
    app_qt_v2.save_ui_mode('user')
    win = app_qt_v2.MainWindow()
    win.resize(1440, 860)
    win.show()
    pump(app, 0.8)

    report = {'user': {}, 'dev': {}}
    win.editor.setPlainText(TEXT)
    win.do_search()
    ok = wait_search(app, win)
    report['search_ok'] = ok
    report['user'] = measure(win, 'user', app)

    # 打开设置浮层截图（普通用户：只留「色库更新于…」，无哈希/抽样）
    win.toggle_left_options(True)
    pump(app, 0.5)
    pop = win._settings_pop
    report['user']['settings_text'] = win.plugin_state_lbl.text()
    report['user']['settings_detail_visible'] = win.plugin_detail_lbl.isVisible()
    pop.grab().save(os.path.join(OUT, 'p4_user_settings.png'))
    win.toggle_left_options(False)
    pump(app, 0.3)

    # 点一条「请选择色卡」的行，看详情与选择入口
    choose_i = next((i for i, r in enumerate(win.rows)
                     if app_qt_v2.biz_bucket(r) == 'choose'), None)
    report['choose_row'] = choose_i
    if choose_i is not None:
        win.table.setCurrentCell(choose_i, 3)
        pump(app, 0.3)
        win.refresh_detail()
        pump(app, 0.3)
        win.grab().save(os.path.join(OUT, 'p4_user_choose.png'))
        report['user']['choose_detail_alert'] = win.d_unmarked_tip.text()
        win.open_candidate_for(win.rows[choose_i])
        pump(app, 0.6)
        if win._candidate_drawer and win._candidate_drawer.isVisible():
            win._candidate_drawer.grab().save(
                os.path.join(OUT, 'p4_user_drawer.png'))
            report['drawer_candidates'] = win._candidate_drawer.list.count()
            win._candidate_drawer.close()
            pump(app, 0.2)

    # 切到开发者模式
    win.dev_mode_chk.setChecked(True)
    pump(app, 0.5)
    report['dev'] = measure(win, 'dev', app)
    win.grab().save(os.path.join(OUT, 'p4_dev_main.png'))

    # 切回普通用户模式，确认状态能恢复且不残留
    win.dev_mode_chk.setChecked(False)
    pump(app, 0.5)
    report['back_to_user'] = measure(win, 'user_back', app)

    json.dump(report, open(os.path.join(OUT, 'preview4_gui_report.json'), 'w',
                          encoding='utf-8'), ensure_ascii=False, indent=2)
    print(json.dumps({
        'search_ok': report['search_ok'],
        'user': {k: report['user'][k] for k in
                 ('engine_chip_visible', 'engine_chip_hidden', 'review_btn_hidden',
                  'sample_btn_hidden', 'plugin_detail_hidden',
                  'copy_text', 'filters', 'status_labels', 'status_bar', 'chips',
                  'settings_text', 'settings_detail_visible') if k in report['user']},
        'dev': {k: report['dev'][k] for k in
                ('engine_chip_visible', 'engine_chip_hidden', 'review_btn_hidden',
                 'sample_btn_hidden', 'plugin_detail_hidden',
                 'copy_text', 'filters', 'status_labels', 'detail_engine')},
        'back': {k: report['back_to_user'][k] for k in
                 ('engine_chip_visible', 'engine_chip_hidden', 'copy_text',
                  'filters', 'status_labels')},
    }, ensure_ascii=False, indent=2))
    win.close()
    app.quit()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)