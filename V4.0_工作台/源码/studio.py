"""V3.9.1 · 色单工作台使用的原生 Qt 控件。"""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt

INK = '#172B46'
PRIMARY = '#1956C5'


class Banner(W.QWidget):
    def __init__(self, path):
        super().__init__()
        self.image=G.QPixmap(path)
        self.setFixedHeight(148)
        v=W.QVBoxLayout(self)
        v.setContentsMargins(32,0,12,0)
        v.setSpacing(8)
        v.addStretch()
        title=W.QLabel('标准色查询')
        title.setStyleSheet('font-size:28px;font-weight:700;color:#001459;background:transparent;')
        v.addWidget(title)
        sub=W.QLabel('粘贴 ERP 或钉钉色单，批量查找面料标准色卡。')
        sub.setStyleSheet('font-size:14px;color:#4C607A;background:transparent;')
        v.addWidget(sub)
        v.addStretch()

    def paintEvent(self,event):
        p=G.QPainter(self)
        p.setRenderHints(G.QPainter.Antialiasing|G.QPainter.SmoothPixmapTransform)
        path=G.QPainterPath()
        path.addRoundedRect(C.QRectF(self.rect()),16,16)
        p.setClipPath(path)
        p.fillRect(self.rect(),G.QColor('#EEF3FF'))
        if not self.image.isNull():
            w,h=self.width(),self.height()
            sh=self.image.width()*h/w
            p.drawPixmap(C.QRectF(self.rect()),self.image,
                         C.QRectF(0,(self.image.height()-sh)/2,self.image.width(),sh))
            g=G.QLinearGradient(0,0,w,0)
            g.setColorAt(0,G.QColor('#EEF3FF'))
            g.setColorAt(.28,G.QColor('#F8FAFD'))
            g.setColorAt(.54,G.QColor(248,250,253,0))
            p.fillRect(self.rect(),g)
        p.end()


class Switch(W.QCheckBox):
    def __init__(self,title,tip,enabled=False):
        super().__init__(title)
        self.setChecked(enabled)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tip)
        self.setAccessibleName(title)
        self.setMinimumHeight(34)
        self.setMaximumHeight(54)
        self.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Expanding)
        self.setStyleSheet('font-size:14px;')
    def hitButton(self,pos):
        return self.rect().contains(pos)
    def paintEvent(self,event):
        p=G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        if not self.isEnabled(): p.setOpacity(.44)
        if self.hasFocus() or self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(G.QColor('#EEF3FF'))
            p.drawRoundedRect(self.rect(),7,7)
        p.setPen(G.QColor(INK))
        p.drawText(self.rect().adjusted(1,0,-50,0),Qt.AlignLeft|Qt.AlignVCenter,self.text())
        p.setPen(Qt.NoPen)
        x=self.width()-39
        y=(self.height()-21)/2
        p.setBrush(G.QColor(PRIMARY if self.isChecked() else '#CBD5E1'))
        p.drawRoundedRect(C.QRectF(x,y,38,21),10.5,10.5)
        p.setBrush(G.QColor('white'))
        p.drawEllipse(C.QRectF(x+(19.5 if self.isChecked() else 2.5),y+2.5,16,16))
        p.end()


def button(text,callback,icon=None,role='quiet',height=36):
    b=W.QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setObjectName(role)
    b.setFixedHeight(height)
    b.setStyleSheet(f'min-height:{height-2}px;max-height:{height-2}px;')
    if icon:
        b.setIcon(icon)
        b.setIconSize(C.QSize(17,17))
    if callback:
        b.clicked.connect(callback)
    return b


def separator():
    w=W.QFrame()
    w.setFixedHeight(1)
    w.setStyleSheet('background:#E3EAF3;border:none;')
    return w


QSS = """
QWidget#root { background:#F1F5FA; }
QFrame#topbar { border:none; border-top:3px solid #1956C5; border-bottom:1px solid #D9E1ED; background:white; }
QLabel#topStatus { color:#4C607A; font-size:14px; }
QFrame#surface, QFrame#panel { background:white; border:1px solid #D9E1ED; border-radius:14px; }
QLabel#panelTitle { font-size:17px; font-weight:600; color:#172B46; }
QLabel#muted { font-size:14px; color:#4C607A; }
QLabel#countChip { font-size:14px; color:#4C607A; }
QLabel#countChip[accent="true"] { color:#087353; }
QPushButton#quiet,QPushButton#outline,QPushButton#topAction,QPushButton#ghost {
    color:#4C607A; background:transparent; font-size:14px; border:1px solid transparent;
    padding:0 9px; border-radius:7px; min-height:24px; }
QPushButton#ghost { padding:0 4px; font-size:13px; }
QPushButton#outline { border-color:#D9E1ED; background:white; padding:0 14px; }
QPushButton#quiet:hover,QPushButton#outline:hover,QPushButton#topAction:hover,QPushButton#ghost:hover {
    color:#103F9F; background:#EEF3FF; }
QPushButton#soft { color:#1956C5; background:#EEF3FF; font-size:14px; font-weight:600;
    border:none; padding:0 18px; border-radius:8px; }
QPushButton#soft:hover { background:#DCE6FF; }
QPushButton#primary { color:white; background:#1956C5; font-size:15px; font-weight:600; border:none; border-radius:9px; }
QPushButton#primary:hover { background:#103F9F; }
QPushButton#primary:pressed { background:#1F43B8; }
QPushButton#primary:disabled { background:#E3EAF3; color:#60728A; }
QPushButton:disabled { color:#98A2B3; }
QPushButton:focus, QComboBox:focus { outline:none; border:1px solid #3978DB; }
QTextEdit#editor { font-family:"Microsoft YaHei UI"; font-size:15px; color:#172B46;
    background:#F8FAFD; border:1px solid #D9E1ED; border-radius:10px;
    selection-background-color:#DCE6FF; padding:12px 10px 12px 4px; }
QTextEdit#editor:focus { border:1px solid #3978DB; background:#FFFFFF; }
QComboBox#catCombo { min-height:40px; color:#172B46; font-size:14px; border:1px solid #D9E1ED;
    border-radius:8px; background:#F8FAFD; padding:0 30px 0 12px; }
QComboBox#catCombo:hover { border-color:#3978DB; }
QPushButton#filter { padding:0 8px; font-size:13px; color:#4C607A; border:none; background:#EFF3F8; border-radius:7px; }
QPushButton#filter:checked { background:#1956C5; color:white; }
QPushButton#filter:hover:!checked { background:#E8F1FF; }
QPushButton#filter:disabled { color:#60728A; }
QFrame#footer { background:white; border-top:1px solid #D9E1ED; }
QFrame#statusbar { background:#F1F5FA; border:none; }
QLabel#statusText,QLabel#statusRight,QPushButton#health { color:#60728A; font-size:12px; }
QHeaderView::section { background:#EFF4FA; color:#4C607A; font-size:14px; border:none; }
QTableWidget#resultTable::item:selected { background:#E8F1FF; }
QMenu { background:white; border:1px solid #D9E1ED; padding:6px; }
QMenu::item { color:#172B46; font-size:14px; padding:9px 30px 9px 16px; }
QMenu::item:selected { background:#E8F1FF; }
QMenu::item:disabled { color:#98A2B3; }
QMenu::separator { height:1px; background:#E3EAF3; margin:5px; }
QSplitter::handle { background:#F1F5FA; width:12px; }

QLabel#detailMetaKey { color:#60728A; font-size:12px; }
QLabel#detailMetaVal { color:#172B46; font-size:13px; }
QLabel#detailColorName { color:#4C607A; font-size:13px; }
QTableWidget#confirmTable { background:white; border:1px solid #D9E1ED; color:#172B46; font-size:14px; }
QTableWidget#confirmTable::item { border-bottom:1px solid #E3EAF3; padding:0 6px; }
QTableWidget#confirmTable::item:selected { background:#E8F1FF; color:#103F9F; }
QDialog#fixDlg { background:white; }
QLabel#fixTitle { font-size:18px; font-weight:600; color:#172B46; }
QLabel#fixHint { font-size:13px; color:#4C607A; }
QPushButton#dlgPrimary { background:#1956C5; color:white; border-radius:7px; padding:0 20px; min-height:38px; font-size:14px; }
QPushButton#dlgPrimary:hover { background:#103F9F; }
QPushButton#dlgGhost { color:#4C607A; border:1px solid #D9E1ED; border-radius:7px; padding:0 15px; min-height:36px; font-size:14px; }
QPushButton#dlgGhost:hover { background:#EEF3FF; }

QFrame#panel, QFrame#surface { border-radius:9px; }
QTableWidget#resultTable::item { border-bottom:1px solid #E8EDF5; }
QFrame#previewBox { background:#F1F5FA; border:1px solid #D9E1ED; border-radius:8px; }
QLabel#panelTitle { font-size:17px; font-weight:700; }
QLabel#detailMetaVal { font-size:14px; }
QLabel#detailMetaKey { font-size:12px; }
QFrame#footer { border:1px solid #D9E1ED; border-radius:8px; }
"""
