# -*- coding: utf-8 -*-
"""V3.8.25 品类范围逻辑回归：选具体品类后不能被“只查测试表”覆盖。"""
import os
import sys
import time
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets
import app_qt_v2 as a

app = QtWidgets.QApplication([])
w = a.MainWindow()
w.resize(1843, 949)
print('initial_test_only=', w.test_only_chk.isChecked())
print('initial_hint=', w.scope_hint.text())
assert w.test_only_chk.isChecked(), '启动默认必须勾选只查测试表'

idx = w.cat_combo.findData('10-牛仔')
print('牛仔_index=', idx)
assert idx >= 0
w.cat_combo.setCurrentIndex(idx)
app.processEvents()
print('after_category_test_only=', w.test_only_chk.isChecked(), 'enabled=', w.test_only_chk.isEnabled())
print('category_hint=', w.scope_hint.text())
assert not w.test_only_chk.isChecked()
assert not w.test_only_chk.isEnabled()
assert '10-牛仔' in w.scope_hint.text()

# 切回全品后，严格模式开关恢复可操作
idx0 = w.cat_combo.findData('')
w.cat_combo.setCurrentIndex(idx0)
app.processEvents()
print('back_all_enabled=', w.test_only_chk.isEnabled(), 'checked=', w.test_only_chk.isChecked())
assert w.test_only_chk.isEnabled()

# 印花模式与普通品类互相切换时，不能串模式
p = w.cat_combo.findData('__PRINT__')
w.cat_combo.setCurrentIndex(p)
app.processEvents()
print('print_mode=', w.print_mode.isChecked(), 'test_enabled=', w.test_only_chk.isEnabled())
assert w.print_mode.isChecked() and not w.test_only_chk.isEnabled()
w.cat_combo.setCurrentIndex(idx)
app.processEvents()
print('leave_print=', w.print_mode.isChecked(), 'test_enabled=', w.test_only_chk.isEnabled())
assert not w.print_mode.isChecked() and not w.test_only_chk.isEnabled()
w.cat_combo.setCurrentIndex(idx0)
app.processEvents()
print('back_all_print=', w.print_mode.isChecked(), 'test_enabled=', w.test_only_chk.isEnabled())
assert not w.print_mode.isChecked() and w.test_only_chk.isEnabled()

w.editor.setPlainText('大身:千汇纺织-F3317-特深蓝(WF011)\n大身:千汇纺织-F3317-黑色(WF001)')
w.cat_combo.setCurrentIndex(idx)
app.processEvents()
print('final_hint=', w.scope_hint.text())
print('PASS')
