# -*- coding: utf-8 -*-
"""V3.8.28 UI Fix 1 自检：同步时间四态 + 持久化 + 布局开关。

不改动任何业务数据，只用临时 ini 存设置。
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, '源码')
sys.path.insert(0, SRC)
os.chdir(SRC)

from PySide6 import QtCore, QtWidgets  # noqa: E402

SD = os.path.join(HERE, '_selftest_settings')
os.makedirs(SD, exist_ok=True)
QtCore.QSettings.setDefaultFormat(QtCore.QSettings.IniFormat)
QtCore.QSettings.setPath(QtCore.QSettings.IniFormat, QtCore.QSettings.UserScope, SD)

import app_qt as base  # noqa: E402
import app_qt_v2 as m  # noqa: E402
import dd  # noqa: E402

app = QtWidgets.QApplication(sys.argv[:1])
app.setStyleSheet(base.QSS + m.V2_QSS)

ok = []
fail = []


def check(name, cond, detail=''):
    (ok if cond else fail).append(f'{name} {detail}'.strip())
    print(('PASS ' if cond else 'FAIL ') + name + (('  -> ' + detail) if detail else ''))


win = m.MainWindow()
win.check_download_status = lambda *a, **k: None
win.on_update_clicked = lambda *a, **k: None
win.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
win.resize(1366, 768)
win.show()
for _ in range(20):
    app.processEvents()
    time.sleep(0.02)

# 1) 正常态：显示完整日期 + 时间，来源是索引 built_at
txt = win.sync_lbl.text()
expect = time.strftime('%Y-%m-%d %H:%M', time.localtime(win._dd_built))
check('顶部显示完整日期时间', expect in txt, f'label={txt!r} built_at={expect}')
check('同步状态为 ok', win._sync_state == 'ok', win._sync_state)

# 2) 同步中
win._render_sync_label('syncing')
check('同步中提示', '正在同步' in win.sync_lbl.text(), win.sync_lbl.text())

# 3) 失败不覆盖上次成功时间
before = win._last_sync_ts
win._render_sync_label('failed')
check('失败提示', '同步失败' in win.sync_lbl.text(), win.sync_lbl.text())
check('失败后保留上次成功时间', win._last_sync_ts == before,
      f'{before} -> {win._last_sync_ts}')
check('失败提示 tooltip 带上次成功时间', '上次成功同步' in win.sync_lbl.toolTip())

# 4) 重启后保留（写设置 -> 新实例读设置）
win._save_sync_ts(1797486811)
saved = int(win.settings.value('lastSyncAt', 0) or 0)
check('成功时间写入本地设置', saved == 1797486811, str(saved))
win2 = m.MainWindow()
win2.check_download_status = lambda *a, **k: None
win2.on_update_clicked = lambda *a, **k: None
win2.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
win2.resize(1200, 700)
win2.show()
for _ in range(15):
    app.processEvents()
    time.sleep(0.02)
check('重启后保留上次同步时间', win2._last_sync_ts >= 1797486811,
      str(win2._last_sync_ts))
check('重启后仍显示完整日期', '2026-12-17' in win2.sync_lbl.text(), win2.sync_lbl.text())

# 5) 从未同步
win2._last_sync_ts = 0
win2.settings.setValue('lastSyncAt', 0)
win2._render_sync_label('none')
check('从未同步提示', '暂未同步' in win2.sync_lbl.text(), win2.sync_lbl.text())

# 6) 布局：收起色单输入 -> 结果区变高；再展开恢复
h_before = win.body.height()
win.toggle_input_panel(True)
for _ in range(10):
    app.processEvents()
h_collapsed = win.body.height()
check('收起色单输入区后结果区变高', h_collapsed > h_before,
      f'{h_before} -> {h_collapsed}')
check('收起后仍保留查询栏', win.search_btn.isVisible() and win.cat_combo.isVisible())
win.toggle_input_panel(False)
for _ in range(10):
    app.processEvents()
check('展开后恢复输入区', win.editor.isVisible())

# 7) 详情收起 / 展开
w0 = win.detail_panel.width()
win._detail_pinned = True
win._apply_detail(False)
for _ in range(10):
    app.processEvents()
check('收起详情后结果铺满', not win.detail_panel.isVisible(), f'detail was {w0}')
win._apply_detail(True)
for _ in range(10):
    app.processEvents()
ratio = win.detail_panel.width() / max(1, win.body.width())
check('展开详情约占 28%', 0.24 <= ratio <= 0.34, f'{ratio:.3f}')

# 8) 输入区横向满宽、无横向滚动条
check('输入框横向铺满', win.editor.width() > win.width() * 0.8, str(win.editor.width()))
check('无横向滚动条', win.editor.horizontalScrollBarPolicy() == QtCore.Qt.ScrollBarAlwaysOff,
      str(win.editor.horizontalScrollBarPolicy()))
check('长行自动换行', win.editor.lineWrapMode() == QtWidgets.QTextEdit.WidgetWidth,
      str(win.editor.lineWrapMode()))

print('-' * 50)
print(f'PASS {len(ok)} / FAIL {len(fail)}')
for f in fail:
    print('  FAILED:', f)
win._really_quit = True
win.close()
win2._really_quit = True
win2.close()
sys.exit(0 if not fail else 1)
