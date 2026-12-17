# -*- coding: utf-8 -*-
"""V3.8.26 回归：默认只查测试表；测试表没有才手动放开兜底。"""
import os, sys, time
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets
import app_qt_v2 as a
import core
import dd

app = QtWidgets.QApplication([])
app.setStyleSheet(a.base.QSS + a.V2_QSS)
f = app.font(); f.setFamily('Microsoft YaHei UI'); f.setPointSize(9); app.setFont(f)

def wait(w, limit=30):
    end = time.time() + limit
    while time.time() < end:
        app.processEvents()
        if w.rows and not (w._search_thread and w._search_thread.isRunning()):
            break
        time.sleep(0.06)
    app.processEvents()

def run(w, text, cat=''):
    idx = w.cat_combo.findData(cat)
    w.cat_combo.setCurrentIndex(idx)
    w.confirm_chk.setChecked(False)
    w.editor.setPlainText(text)
    w.do_search(reqs=core.parse_requests(text))
    wait(w)
    return [(r.req.seq, r.req.color, (r.current or {}).get('sheet'),
             (r.current or {}).get('std_code'), bool(r.current)) for r in w.rows]

w = a.MainWindow(); w.resize(1843, 949); w.setWindowOpacity(0.0); w.show(); app.processEvents()
assert w.test_only_chk.isChecked(), '默认必须勾选只查测试表'
assert '只查测试表' in w.scope_hint.text(), w.scope_hint.text()
print('default_hint:', w.scope_hint.text())

# 测试表有卡：即使下拉选了 10-牛仔，也必须先命中测试表。
text_test = '\n'.join([
    '大身:宏兴布行-HX6002-79# 薄荷绿',
    '大身:宏兴布行-HX6002-82# 奶黄',
    '大身:宏兴布行-HX6002-84# 荧光玫粉',
    '大身:宏兴布行-HX6002-78# 紫红色',
])
res = run(w, text_test, '10-牛仔')
print('test_hits:', res)
assert len(res) == 4, len(res)
assert all(x[2] == dd.TEST_SHEET[0] for x in res), res

# 严格模式：测试表没有，也不能自动跳 10-牛仔。
text_cat = '\n'.join([
    '大身:千汇纺织-F3317-特深蓝(WF011)',
    '大身:千汇纺织-F3317-黑面黑底(WF001)',
    '大身:千汇纺织-F3317H-2-黑面黑底(WF001)',
    '大身:嘉涵袋布-110*76-白色(WF001)',
    '大身:千汇纺织-F3317-复古蓝(WF011)',
])
res2 = run(w, text_cat, '10-牛仔')
print('strict_hits:', res2)
assert all(x[2] in (dd.TEST_SHEET[0], None) for x in res2), res2

# 手动取消勾选：先查测试表，测试表没有才回查 10-牛仔。
w.test_only_chk.setChecked(False)
assert '放开兜底' in w.scope_hint.text(), w.scope_hint.text()
res3 = run(w, text_cat, '10-牛仔')
print('fallback_hits:', res3)
assert any(x[2] == '10-牛仔' for x in res3), res3
assert all(x[2] in (dd.TEST_SHEET[0], '10-牛仔', None) for x in res3), res3
print('SCOPE-FALLBACK PASS')
