# -*- coding: utf-8 -*-
"""V3.8.27 真实操作演示：贴色单 -> 点查找 -> 看绿色 -> 复制。
    用实际 Qt 窗口状态逐帧渲染，不用纯幻灯片。
"""
import os, sys, time
ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets, QtCore, QtGui
import app_qt_v2 as a
import core

OUT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\视频讲解_V3.8.27_过程版'
os.makedirs(os.path.join(OUT, 'frames'), exist_ok=True)
os.makedirs(os.path.join(OUT, 'voice'), exist_ok=True)

W, H = 1920, 1080
GAP_X, GAP_Y = 38, 74
FONT = r'C:\Windows\Fonts\msyh.ttc'
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
NAVY = (0, 20, 89)
BLUE = (49, 93, 231)
GREEN = (17, 133, 88)
MUTED = (100, 106, 120)

def f(s, bold=False): return QtGui.QFont('Microsoft YaHei UI', s, QtGui.QFont.Bold if bold else QtGui.QFont.Normal)

app = QtWidgets.QApplication([])
app.setStyleSheet(a.base.QSS + a.V2_QSS)
font = app.font(); font.setFamily('Microsoft YaHei UI'); font.setPointSize(9); app.setFont(font)
w = a.MainWindow(); w.resize(1843, 949); w.setWindowOpacity(0.0); w.show(); app.processEvents()
w.confirm_chk.setChecked(True)  # 与安装版默认一致：先核对识别结果
w.test_only_chk.setChecked(True)
w.cat_combo.setCurrentIndex(0)

LINES = [
    '大身:宏兴布行-HX6002-79# 薄荷绿',
    '大身:宏兴布行-HX6002-82# 奶黄',
    '大身:宏兴布行-HX6002-84# 荧光玫粉',
    '大身:宏兴布行-HX6002-78# 紫红色',
]

def grab():
    app.processEvents()
    return w.grab().toImage().convertToFormat(QtGui.QImage.Format_RGB888)

def base_canvas(im, step, title, sub, footer):
    canvas = QtGui.QImage(W, H, QtGui.QImage.Format_RGB888)
    canvas.fill(QtGui.QColor(248, 250, 252))
    p = QtGui.QPainter(canvas)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.fillRect(0, 0, W, 6, QtGui.QColor(*BLUE))
    p.setFont(f(13, True)); p.setPen(QtGui.QColor(100, 116, 139)); p.drawText(38, 28, 'WF沃芙 · 标准色查询助手  V3.8.27')
    p.setFont(f(30, True)); p.setPen(QtGui.QColor(*NAVY)); p.drawText(38, 64, title)
    p.setFont(f(15)); p.setPen(QtGui.QColor(*MUTED)); p.drawText(38, 92, sub)
    p.drawImage(QtCore.QPoint(GAP_X, GAP_Y), im.scaled(1843, 949, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
    p.fillRect(0, 1030, W, 50, QtGui.QColor(0, 20, 89))
    p.setFont(f(15, True)); p.setPen(QtGui.QColor(255, 255, 255)); p.drawText(38, 1061, footer)
    p.end()
    return canvas

def cursor_on(canvas, point, click=False):
    p = QtGui.QPainter(canvas)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    x, y = point.x() + GAP_X, point.y() + GAP_Y
    if click:
        p.setPen(QtGui.QPen(QtGui.QColor(49, 93, 231, 170), 4))
        p.setBrush(QtGui.QColor(49, 93, 231, 45))
        p.drawEllipse(QtCore.QPointF(x, y), 22, 22)
    pts = [QtCore.QPointF(x, y), QtCore.QPointF(x + 4, y + 28),
           QtCore.QPointF(x + 11, y + 20), QtCore.QPointF(x + 23, y + 20)]
    p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 3))
    p.setBrush(QtGui.QColor(15, 23, 42))
    p.drawPolygon(QtGui.QPolygonF(pts))
    p.setPen(QtGui.QPen(QtGui.QColor(15, 23, 42), 1))
    p.setBrush(QtGui.QColor(15, 23, 42))
    p.drawPolygon(QtGui.QPolygonF(pts))
    p.end()

def widget_center(widget):
    return widget.mapTo(w, QtCore.QPoint(widget.width() // 2, widget.height() // 2))

def save(canvas, name):
    canvas.save(os.path.join(OUT, 'frames', name), 'PNG')

# 01 空输入：真实界面
w.editor.setPlainText('')
app.processEvents()
img = grab()
c = base_canvas(img, '①', '先把整张色单贴进来', '一行一条；ERP 复制的原样粘贴，不拆行', '入口：左侧输入框（不是搜索框）')
cur = w.editor.mapTo(w, QtCore.QPoint(44, 60))
cursor_on(c, cur)
save(c, '01_empty.png')

# 02 输入两行
w.editor.setPlainText('\n'.join(LINES[:2])); app.processEvents()
c = base_canvas(grab(), '①', '贴整张色单，一行一条', '厂家 + 面料品名 + 色号，原样保留', '不要只贴色号，也不要手工改品名')
cursor_on(c, w.editor.mapTo(w, QtCore.QPoint(50, 80)))
save(c, '02_two_lines.png')

# 03 全部输入
w.editor.setPlainText('\n'.join(LINES)); app.processEvents()
c = base_canvas(grab(), '①', '整张色单已贴好', '4 行 · 一次查完，不用一条一条查', '核对左侧行数与 ERP 一致')
cursor_on(c, w.editor.mapTo(w, QtCore.QPoint(50, 120)))
save(c, '03_all_lines.png')

# 04 准备点查找
c = base_canvas(grab(), '②', '点「查找标准色」', '快捷键 Ctrl+Enter 也可以', '只查测试表：正常不会去别的分表')
cursor_on(c, widget_center(w.search_btn), click=False)
save(c, '04_search_hover.png')

w.search_btn.setDown(True); app.processEvents()
c = base_canvas(grab(), '②', '点「查找标准色」', '按钮按下后开始匹配', '查询范围：测试表 · 全品类')
cursor_on(c, widget_center(w.search_btn), click=True)
save(c, '05_search_click.png')
w.search_btn.setDown(False); app.processEvents()

# 05b 真实「先确认色号」弹窗：点击查找后必须先核对再确认
DLG = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\dlg_confirm_v3826.png'
c = base_canvas(grab(), '③', '先核对识别结果，确认再查', '4 条全部识别到；确认后才开始匹配', '黄色列是系统识别出的标准色号，不对就双击改')
p = QtGui.QPainter(c)
p.setRenderHint(QtGui.QPainter.Antialiasing)
p.fillRect(GAP_X, GAP_Y, 1843, 949, QtGui.QColor(15, 23, 42, 38))
dlg_img = QtGui.QImage(DLG)
dx, dy = (W - dlg_img.width()) // 2, (H - dlg_img.height()) // 2
p.fillRect(dx - 8, dy - 8, dlg_img.width() + 16, dlg_img.height() + 16, QtGui.QColor(15, 23, 42, 55))
p.drawImage(QtCore.QPoint(dx, dy), dlg_img)
p.end()
cursor_on(c, QtCore.QPoint(dx + 941, dy + 333), click=True)
save(c, '05b_confirm.png')

# 06 搜索中（真实线程，先抓运行态）
w.editor.setPlainText('\n'.join(LINES)); app.processEvents()
w.do_search(reqs=core.parse_requests(w.editor.toPlainText()))
app.processEvents()
c = base_canvas(grab(), '④', '确认后开始查测试表', '先查测试表，不跨表；查到就直接出结果', '这一版默认严格只查测试表')
cursor_on(c, widget_center(w.search_btn), click=True)
save(c, '06_searching.png')

# 等结果
end = time.time() + 30
while time.time() < end:
    app.processEvents()
    if w.rows and not (w._search_thread and w._search_thread.isRunning()):
        break
    time.sleep(0.05)
app.processEvents()
# 让 4 行都选中
for r in w.rows:
    if r.current:
        r.checked = True
w.refresh_footer() if hasattr(w, 'refresh_footer') else None
app.processEvents()
c = base_canvas(grab(), '⑤', '结果只认绿色「标准色」', '4 行全部在测试表命中；绿色标签才是标准卡', '蓝色只是同品类最近色，不能当标准色')
cursor_on(c, w.table.mapTo(w, QtCore.QPoint(140, 170)) if hasattr(w, 'table') else QtCore.QPoint(800, 500), click=False)
save(c, '07_results.png')

# 08 选中行（真实界面）
for r in w.rows:
    r.checked = bool(r.current)
try:
    w.update_copy_button()
except Exception:
    pass
app.processEvents()
c = base_canvas(grab(), '⑥', '勾选绿色标准色行', '按钮会显示可复制图片数 N', 'N 不是勾选行数，也不是色单行数')
cursor_on(c, w.copy_btn.mapTo(w, QtCore.QPoint(w.copy_btn.width() // 2, w.copy_btn.height() // 2)), click=False)
save(c, '08_select.png')

# 09 复制按钮按下
w.copy_btn.setDown(True); app.processEvents()
c = base_canvas(grab(), '⑥', '点「复制已选 N」', '只复制有标准色图的图片，不改源文件', '保存目录按底部当前项目走')
cursor_on(c, w.copy_btn.mapTo(w, QtCore.QPoint(w.copy_btn.width() // 2, w.copy_btn.height() // 2)), click=True)
save(c, '09_copy_click.png')
w.copy_btn.setDown(False); app.processEvents()

# 10 结尾：测试表优先，兜底才用
c = base_canvas(grab(), '✓', '平时只查测试表；确实没有才放开兜底', '默认勾选「只查测试表」；测不到再取消勾选', '不要一上来就查其他表，也不要跨表硬拿图')
save(c, '10_end.png')

print(OUT, 'rows', len(w.rows), 'checked', sum(1 for r in w.rows if r.checked))
print('hint', w.scope_hint.text())


