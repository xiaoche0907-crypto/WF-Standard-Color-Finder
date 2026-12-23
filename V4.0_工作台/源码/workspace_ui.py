"""标准色工作台的导航、空白输入提示和查询历史。"""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt

STYLE = """
QWidget#root {background:#f4f6f9;}
QFrame#topbar {background:#fff;border:none;border-bottom:1px solid #e3e7ed;}
QLabel#brandTitle {font-size:17px;font-weight:700;color:#172336;}
QLabel#brandSub {font-size:11px;color:#68758a;background:#f0f3f7;border-radius:4px;padding:3px 6px;}
QLabel#topStatus {font-size:12px;color:#637086;}
QFrame#navigation {background:#19263c;border:none;}
QToolButton#rail {background:transparent;border:0;border-radius:9px;color:#ced8e8;font-size:12px;padding:0;}
QToolButton#rail:hover,QToolButton#rail:focus {background:#31425d;color:white;}
QToolButton#rail[active="true"] {background:#315fee;color:white;font-weight:600;}
QToolButton#rail[wide="true"] {font-size:14px;padding-left:12px;text-align:left;}
QFrame#entryPanel,QFrame#recentPanel {background:white;border:1px solid #e0e5ed;border-radius:12px;}
QLabel#sectionName {font-size:18px;color:#182338;font-weight:700;}
QLabel#countChip {background:transparent;color:#69788d;font-weight:400;font-size:12px;}
QFrame#topbar QPushButton,QFrame#entryPanel QPushButton,QFrame#recentPanel QPushButton {
    font-size:13px;color:#475870;border:1px solid transparent;border-radius:7px;padding:0 10px;background:transparent;}
QFrame#topbar QPushButton#outline,QFrame#entryPanel QPushButton#outline {border-color:#dce2ec;background:white;}
QFrame#topbar QPushButton:hover,QFrame#entryPanel QPushButton:hover,QFrame#recentPanel QPushButton:hover {
    background:#eef3ff;color:#214fcf;}
QFrame#entryPanel QPushButton:disabled {color:#99a5b7;}
QFrame#entryPanel QPushButton#primary {background:#2856de;border:none;color:white;font-size:14px;font-weight:600;padding:0 20px;}
QFrame#entryPanel QPushButton#primary:hover {background:#1947ca;}
QFrame#entryPanel QPushButton#primary:pressed {background:#153aa6;}
QFrame#entryPanel QPushButton#primary:disabled {background:#869aca;}
QFrame#entryPanel QPushButton:focus,QFrame#recentPanel QPushButton:focus,QFrame#topbar QPushButton:focus {border:1px solid #668afa;}
QTextEdit#editor {font-size:14px;color:#17273e;background:#f8f9fc;border:1px solid #dbe1ea;border-radius:8px;padding:10px 12px;selection-background-color:#d9e5ff;}
QTextEdit#editor:focus {background:#fbfcff;border:1px solid #7999eb;}
QComboBox#catCombo {border-radius:7px;border:1px solid #dce2ec;background-color:white;font-size:13px;color:#28364c;}
QLabel#keyHint {font-size:12px;color:#69788d;padding:0 4px;}
QListWidget#recentList::item {padding:0;border:0;background:transparent;}
QListWidget#recentList::item:hover {background:#f6f8fd;}
QListWidget#recentList::item:selected {background:#edf3ff;}
QFrame#rowHead {background:#f4f6f9;border-radius:5px;border:none;}
QFrame#recentRow {background:transparent;border:0;border-bottom:1px solid #edf0f4;}
QLabel#columnLabel {font-size:12px;color:#647186;background:transparent;}
QLabel#recordTitle {font-size:13px;color:#1e2c42;font-weight:600;background:transparent;}
QLabel#recordMeta {font-size:13px;color:#56657b;background:transparent;}
QFrame#recentPanel QPushButton#restore {color:#2553cc;font-size:13px;padding:0 4px;}
QFrame#statusbar {background:#fff;border-top:1px solid #e3e7ed;}
QLabel#statusText,QLabel#statusRight {font-size:12px;color:#63738b;}
"""


def paint_swatches(viewport):
    """空输入框右侧的色票图形，输入后完全让位给色单。"""
    if viewport.width() < 520 or viewport.height() < 66:
        return
    p = G.QPainter(viewport)
    p.setRenderHint(G.QPainter.Antialiasing)
    size = min(116, viewport.height() - 6)
    p.translate(viewport.width() - size * .85, (viewport.height() + size * .63) / 2)
    p.scale(size / 110, size / 110)
    p.setPen(Qt.NoPen)
    for angle, color in zip((-62,-38,-14,10,34), ('#e99076','#eeb862','#69b9ae','#6898de','#6265be')):
        p.save()
        p.rotate(angle)
        p.setBrush(G.QColor(30, 53, 92, 24))
        p.drawRoundedRect(C.QRectF(-13,-81,30,98), 4,4)
        p.setBrush(G.QColor('white'))
        p.drawRoundedRect(C.QRectF(-15,-83,30,98), 4,4)
        p.setBrush(G.QColor(color))
        for i in range(3):
            p.setOpacity(1 - i * .24)
            p.drawRect(C.QRectF(-12,-80+i*22,24,21))
        p.restore()
    p.setBrush(G.QColor('#a1aec3'))
    p.drawEllipse(C.QPointF(0,0), 4,4)
    p.end()


def recent_row(elide, values=None, restore=None):
    header = values is None
    frame = W.QFrame()
    frame.setObjectName('rowHead' if header else 'recentRow')
    line = W.QHBoxLayout(frame)
    line.setContentsMargins(14,0,10,0)
    line.setSpacing(12)
    for i, text in enumerate(values or ('色单 / 面料','颜色','条数','查询时间','操作')):
        if i == 4 and not header:
            button = W.QPushButton('载入')
            button.setObjectName('restore')
            button.setFixedSize(64,30)
            button.setCursor(Qt.PointingHandCursor)
            button.setAccessibleName('载入 ' + values[0])
            button.clicked.connect(restore)
            line.addWidget(button)
            continue
        label = elide(text) if i < 2 and not header else W.QLabel(text)
        label.setObjectName('columnLabel' if header else ('recordTitle' if not i else 'recordMeta'))
        label.setTextFormat(Qt.PlainText)
        label.setToolTip(text)
        label.setAttribute(Qt.WA_TransparentForMouseEvents)
        if i >= 2:
            label.setFixedWidth((76,166,64)[i-2])
            label.setAlignment(Qt.AlignCenter)
        else:
            label.setMinimumWidth(0)
            label.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
        line.addWidget(label, (6,5,0,0,0)[i])
    if header:
        frame.setFixedHeight(32)
    return frame


def natural_icon(pixmap):
    """色卡不能随系统选中高亮改变颜色。"""
    icon = G.QIcon(pixmap)
    for mode in (G.QIcon.Active, G.QIcon.Selected):
        if isinstance(pixmap, str):
            icon.addFile(pixmap, C.QSize(), mode, G.QIcon.Off)
        else:
            icon.addPixmap(pixmap, mode, G.QIcon.Off)
    return icon


class CardPicker(W.QDialog):
    """只在确认后将候选写回结果行，浏览和取消不改变勾选。"""
    def __init__(self, window, row):
        super().__init__(window)
        self.records = [rec for _, rec in row.cands]
        multiple = len(self.records) > 1
        self.setWindowTitle('选择色卡' if multiple else '色卡详情')
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(560, min(490, 138 + len(self.records) * 122))
        box = W.QVBoxLayout(self)
        box.setContentsMargins(18, 14, 18, 14)
        box.setSpacing(10)
        heading = W.QLabel()
        heading.setTextFormat(Qt.PlainText)
        heading.setObjectName('sectionName')
        heading.setText(f'第 {row.idx + 1} 条  ·  {row.req.color or "未标颜色"}  ·  {len(self.records)} 张色卡')
        heading.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        heading.setToolTip(row.req.raw)
        box.addWidget(heading)
        self.choices = W.QListWidget()
        self.choices.setObjectName('cardChoices')
        self.choices.setIconSize(C.QSize(86, 106))
        self.choices.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.choices.setVerticalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.choices.setStyleSheet("""
            QListWidget#cardChoices {background:white;border:1px solid #dce3ee;border-radius:8px;outline:none;}
            QListWidget#cardChoices::item {padding:4px 10px;color:#243751;border:1px solid transparent;border-bottom-color:#e8ecf2;}
            QListWidget#cardChoices::item:hover {background:#f4f7fc;}
            QListWidget#cardChoices::item:selected {background:#eaf1ff;color:#1547bb;border:1px solid #668eed;}
        """)
        box.addWidget(self.choices, 1)
        current = 0
        for i, rec in enumerate(self.records):
            if rec is row.current:
                current = i
            code = rec.get('std_code') or rec.get('code') or '—'
            color = rec.get('color') or rec.get('pic_color') or row.req.color or '—'
            source = rec.get('sheet') or '共享盘'
            filename = rec.get('fname') or rec.get('sku') or '—'
            text = f'{i+1}.   {color}   ·   {code}\n{source}\n{filename}'
            item = W.QListWidgetItem(text)
            item.setToolTip(text)
            item.setSizeHint(C.QSize(0, 120))
            thumb = window._thumb_pixmap(rec.get('thumb') or rec.get('path'), 86, 106)
            if thumb is not None:
                item.setIcon(natural_icon(thumb))
            self.choices.addItem(item)
        self.choices.setCurrentRow(current)
        actions = W.QHBoxLayout()
        box.addLayout(actions)
        hint = W.QLabel('选择一张后确认，复制前仍会提示核对。' if multiple else '点击结果中的色卡缩略图可查看大图。')
        hint.setObjectName('recordMeta')
        actions.addWidget(hint)
        actions.addStretch()
        close = W.QPushButton('取消' if multiple else '关闭')
        close.setObjectName('dlgGhost')
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        if multiple:
            confirm = W.QPushButton('采用并勾选')
            confirm.setObjectName('dlgPrimary')
            confirm.setDefault(True)
            confirm.clicked.connect(self.accept)
            actions.addWidget(confirm)
        self.choices.setFocus()

    def selected_record(self):
        return self.records[self.choices.currentRow()]

def fit_window(widget, width, height):
    """按窗口所在屏幕的逻辑像素预留标题栏和任务栏空间。"""
    screen = (widget.parentWidget() or widget).screen().availableGeometry()
    widget.resize(min(width, screen.width() - 32), min(height, screen.height() - 64))


class FitImage(W.QLabel):
    """始终从原图按比例重绘，不让图片像素尺寸撑大对话框。"""
    def __init__(self, text=''):
        super().__init__(text)
        self.source = G.QPixmap()
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
        self.setMinimumSize(96, 96)
        self.setWordWrap(True)

    def setText(self, text):
        self.source = G.QPixmap()
        super().setText(text)

    def setPixmap(self, pixmap):
        self.source = pixmap
        self._scale()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale()

    def _scale(self):
        if not self.source.isNull():
            size = self.contentsRect().size() - C.QSize(8, 8)
            if not size.isEmpty():
                ratio = self.devicePixelRatioF()
                image = self.source.scaled(size * ratio, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                image.setDevicePixelRatio(ratio)
                super().setPixmap(image)
 
# 统一结果工具栏、业务表格及设置页。选择器限定在工作台和自有弹窗。
STYLE += """
QFrame#panel,QFrame#surface,QFrame#footer {background:white;border:1px solid #dfe5ef;border-radius:10px;}
QFrame#footer QPushButton#ghost {font-size:13px;color:#455871;padding:0 6px;border-radius:6px;}
QFrame#footer QPushButton#ghost:hover {background:#edf2ff;color:#214fcf;}
QFrame#footer QPushButton#primary {background:#2856de;color:white;border-radius:7px;font-size:14px;font-weight:600;}
QFrame#footer QPushButton#primary:hover {background:#1947ca;}
QFrame#footer QPushButton#primary:disabled {background:#e7ecf4;color:#60728a;}
QLabel#queryTitle {font-size:17px;font-weight:600;color:#19273e;}
QFrame#surface QLabel#muted {font-size:12px;color:#566782;}
QFrame#resultsTools QPushButton {font-size:13px;color:#40536d;padding:0 7px;border-radius:6px;}
QFrame#resultsTools QPushButton:hover {background:#eff4ff;color:#2553cc;}
QFrame#resultsTools QLineEdit {font-size:13px;color:#19273e;background:#f8fafe;border:1px solid #dfe5ee;border-radius:6px;}
QFrame#resultsTools QLineEdit:focus {border-color:#6787e7;background:white;}
QPushButton#filter {padding:0 9px;font-size:13px;}
QPushButton#filter:disabled {color:#78869c;background:transparent;}
QTableView#resultTable, QTableWidget#confirmTable,QDialog#library QTableWidget {
 background:white;alternate-background-color:#f7f9fc;selection-background-color:#e8efff;selection-color:#162842;
 border:0;outline:0;gridline-color:#e5eaf2;color:#182a43;}
QDialog#library QTableWidget,QTableWidget#confirmTable {font-size:13px;border:1px solid #dfe5ee;border-radius:6px;}
QTableView#resultTable QHeaderView::section,QTableWidget#confirmTable QHeaderView::section,QDialog#library QHeaderView::section {
 background:#eef2f8;color:#465974;border:none;border-bottom:1px solid #dfe6ef;font-size:13px;font-weight:600;padding:0 3px;}
QTableWidget#confirmTable::item,QDialog#library QTableWidget::item {padding:0 4px;border:0;border-bottom:1px solid #e8edf4;}
QDialog#settingsDialog,QDialog#library,QDialog#sortDialog {background:#f4f6fa;}
QDialog#settingsDialog QScrollArea,QWidget#settingsPage {background:white;border-radius:9px;}
QListWidget#settingsCategories {background:#eaf0f8;border-radius:9px;padding:4px;}
QListWidget#settingsCategories::item {padding:10px 8px;font-size:13px;color:#455771;border-radius:6px;}
QListWidget#settingsCategories::item:selected {background:white;color:#2454ce;font-weight:600;}
QListWidget#settingsCategories::item:hover {background:#f7f9ff;}
QWidget#settingsPage QLabel {font-size:13px;color:#344961;}
QWidget#settingsPage QLabel#panelTitle {font-size:17px;font-weight:600;color:#19273e;padding:4px 0 8px;}
QWidget#settingsPage QCheckBox {min-height:30px;}
QWidget#settingsPage QComboBox,QWidget#settingsPage QLineEdit,QWidget#settingsPage QSpinBox,QDialog#sortDialog QComboBox {
 background-color:#f7f9fc;border:1px solid #dae1eb;border-radius:6px;min-height:32px;font-size:13px;padding:0 9px;}
QWidget#settingsPage QComboBox {padding-right:26px;}
QWidget#settingsPage QPushButton,QDialogButtonBox QPushButton {border-radius:6px;background:white;
 border:1px solid #d6deea;color:#344961;font-size:13px;padding:0 14px;min-height:32px;}
QWidget#settingsPage QPushButton:hover,QDialogButtonBox QPushButton:hover {border-color:#849dee;background:#f2f6ff;}
QDialogButtonBox QPushButton#primary {background:#2856de;color:white;border:1px solid #2856de;}
QListWidget#candList::item,QListWidget#candList::item:selected {padding:0;border:0;border-bottom:1px solid #e6ebf3;}
QDialog#feedbackDialog QPlainTextEdit,QPlainTextEdit#printInput {background:#fff;border:1px solid #dce3ec;border-radius:7px;padding:7px;font-size:13px;}
QDialog#feedbackDialog QPlainTextEdit:focus,QPlainTextEdit#printInput:focus {border-color:#6488e9;}
QDialog#feedbackDialog QPushButton#primary,QDialog#feedbackDialog QPushButton#secondary {padding:0 16px;min-height:34px;font-size:13px;}
QWidget#settingsPage QSpinBox:focus,QWidget#settingsPage QComboBox:focus,QWidget#settingsPage QLineEdit:focus,
QWidget#settingsPage QPushButton:focus,QDialogButtonBox QPushButton:focus {border:1px solid #6589ef;}
QDialog#fixDlg QLabel#fixTitle {font-size:17px;color:#18283f;}
QDialog#fixDlg QLabel#fixField {font-size:13px;color:#42536c;}
QDialog#fixDlg QLabel#fixSub,QDialog#fixDlg QLabel#fixHint {font-size:12px;color:#56677f;}
QDialog#fixDlg QLineEdit {font-size:13px;}
QTreeWidget#printTree {font-size:13px;outline:0;}
"""
