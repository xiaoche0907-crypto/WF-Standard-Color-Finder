# -*- coding: utf-8 -*-
"""标准色查询助手 · 标准色检索工作台（V3.4 交付版）

业务逻辑全部复用 core / dd 与 v70 的搜索、同步、复制线程；
本文件只重做表现层：顶部工具栏 + 左输入面板 + 中央紧凑结果表 +
按需展开的右侧详情面板 + 固定底部操作区。
"""
import json
import os
import re
import sys
import time
import traceback
import unicodedata
import uuid

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtSvg import QSvgRenderer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core
import dd
import app_qt as base
import review
import review2

# 单文件版启动时后台线程会立即探测钉钉缩略图；先在主线程完成 PIL 插件导入，
# 避免后台线程首次 import 触发 Pillow 懒加载在 Python 3.13 / PyInstaller 下崩溃。
from PIL import Image as _PILImage
_PILImage.init()

# ---------------- Design Tokens / V2.0 ----------------
PRIMARY = '#315DE7'
PRIMARY_HOVER = '#244CCB'
PRIMARY_SOFT = '#EEF3FF'
WORKSPACE = '#F5F5F6'
PANEL = '#FFFFFF'
BORDER = '#E4E4E7'
BORDER_SOFT = '#EFEFF2'
TEXT = '#27272A'
MUTED = '#71717A'
FAINT = '#A1A1AA'
SUCCESS = '#18845B'
SUCCESS_SOFT = '#EDF8F2'
WARN = '#C17920'
WARN_SOFT = '#FFF7E8'
DANGER = '#C24B4B'
DANGER_SOFT = '#FFF0F0'
HOVER = '#FAFAFB'
SELECTED = '#F3F6FF'
BRAND_NAVY = '#001459'
BRAND_BLUE = '#0A6CFF'

FONT_UI = '"Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei"'
FONT_MONO = '"Cascadia Mono", "Consolas", "Microsoft YaHei UI"'

APP_NAME = 'WF沃芙 标准色查询助手'
APP_VERSION = 'V3.8.28'
# 仅 UI 迭代标签：不改动引擎版本号，避免影响更新比对与审查记录口径。
APP_UI_LABEL = 'V3.8.28 UI Fix 3'
VIDEO_HELP_NAME = '使用视频_30秒.mp4'
USAGE_PDF_NAME = '使用说明_V3.8.28.pdf'


def bundled_asset(*rel_paths):
    """按开发目录、onedir 安装目录、PyInstaller _MEIPASS 顺序找随包文件。"""
    roots = []
    meipass = getattr(sys, '_MEIPASS', '')
    if meipass:
        roots.append(meipass)
    if getattr(sys, 'frozen', False):
        roots.append(os.path.dirname(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    roots.extend([here, os.path.dirname(here)])
    seen = set()
    for root in roots:
        if not root or root in seen:
            continue
        seen.add(root)
        for rel in rel_paths:
            path = os.path.join(root, rel)
            if os.path.isfile(path):
                return path
    return ''



def _dir_key(name):
    """把文件夹名压成比较键，容忍 Photoshop 少写/多写一个下划线。"""
    s = unicodedata.normalize('NFKC', str(name or ''))
    s = s.replace('_', '').replace(' ', '').replace('－', '-')
    return s.casefold()


def repair_existing_dir(path):
    """返回磁盘上真实存在的目录；路径只差下划线/空格时自动纠正。

    例：色单/PSD 生成
    ``..._老品加新图_田育财_1899-12-30\\标准色``
    磁盘实际
    ``..._老品加新图__田育财_1899-12-30\\标准色``
    """
    raw = str(path or '').strip().strip('"').strip("'")
    if not raw:
        return ''
    raw = os.path.expandvars(os.path.expanduser(raw))
    p = os.path.normpath(raw)
    if os.path.isdir(p):
        return p

    missing = []
    cur = p
    while cur:
        if os.path.isdir(cur):
            break
        parent, tail = os.path.split(cur)
        if not tail or parent == cur:
            return ''
        missing.insert(0, tail)
        cur = parent
    if not os.path.isdir(cur) or len(missing) > 4:
        return ''

    def walk(root, names):
        if not names:
            return root
        try:
            entries = [e for e in os.scandir(root)
                       if e.is_dir(follow_symlinks=False)]
        except OSError:
            return ''
        key = _dir_key(names[0])
        matches = [e for e in entries if _dir_key(e.name) == key]
        if not matches:
            return ''
        # 完全同名的优先；否则只允许唯一候选，避免跳到别的项目目录。
        exact = [e for e in matches if e.name == names[0]]
        candidates = exact or (matches if len(matches) == 1 else [])
        for e in candidates:
            got = walk(e.path, names[1:])
            if got:
                return got
        return ''

    return walk(cur, missing)
APP_ICON = base.asset_path('WF沃芙.ico')
BRAND_MARK = base.asset_path('brand_mark.png')
EMPTY_ART = base.asset_path('empty_cards.png')
FEEDBACK_FILE = os.path.join(dd.APP_DIR, 'feedback.jsonl')

import updater
import wf_logging


class _UpdateCheckThread(QtCore.QThread):
    ok = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def run(self):
        try:
            res = updater.check_for_update(APP_VERSION)
            self.ok.emit(res)
        except Exception as exc:
            wf_logging.update().exception('检查更新线程异常')
            self.failed.emit(str(exc))


class _UpdateDownloadThread(QtCore.QThread):
    progress = QtCore.Signal(int)
    ok = QtCore.Signal(str)
    failed = QtCore.Signal(str)

    def __init__(self, manifest, parent=None):
        super().__init__(parent)
        self.manifest = manifest
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            path = updater.download_package(
                self.manifest, progress=self.progress.emit, cancelled=lambda: self._cancel)
            self.ok.emit(path)
        except Exception as exc:
            wf_logging.update().exception('下载更新包线程异常')
            self.failed.emit(str(exc))


V2_QSS = '''
* { font-family: %(FONT_UI)s; font-size: 12px; color: %(TEXT)s; }
QMainWindow, QWidget#root { background: %(WORKSPACE)s; }
QToolTip { background: #18181B; color: #FFFFFF; border: none; padding: 6px 9px; font-size: 11px; }

QFrame#topbar { background: %(PANEL)s; border-bottom: 1px solid %(BORDER)s; }
QLabel#brandTitle { color: %(BRAND_NAVY)s; font-size: 18px; font-weight: 600; }
QLabel#brandSub { color: %(MUTED)s; font-size: 11px; }
QLabel#topStatus { color: %(MUTED)s; font-size: 11px; }
QLabel#topStatusNumber { color: %(TEXT)s; font-family: %(FONT_MONO)s; font-size: 11px; }
QLabel#connDot { font-size: 12px; }
QFrame#topDivider { background: %(BORDER)s; }
QPushButton#topAction { background: transparent; color: %(MUTED)s; border: none;
                        padding: 0 8px; min-height: 30px; font-size: 11px; border-radius: 4px; }
QPushButton#topAction:hover { color: %(TEXT)s; background: %(HOVER)s; }
QPushButton#topUpdate { background: %(PRIMARY_SOFT)s; color: %(PRIMARY)s; border: 1px solid #D5E0FF;
                        padding: 0 10px; min-height: 30px; font-size: 11px; font-weight: 600;
                        border-radius: 5px; }
QPushButton#topUpdate:hover { background: #E3ECFF; border-color: #B9CDFF; color: %(PRIMARY_HOVER)s; }
QPushButton#topSync { background: transparent; color: %(MUTED)s; border: none;
                      padding: 0 10px; min-height: 30px; font-size: 12px; border-radius: 5px; }
QPushButton#topSync:hover { color: %(PRIMARY)s; background: %(PRIMARY_SOFT)s; }
QPushButton#health { background: transparent; border: none; padding: 0 2px; min-height: 20px;
                     font-size: 10.5px; font-weight: 400; }

QFrame#syncBanner { background: #FFF8EC; border-bottom: 1px solid #F0E2C8; }
QLabel#syncBannerText { color: %(WARN)s; font-size: 11px; }
QPushButton#syncBannerBtn { background: transparent; color: %(WARN)s; border: none;
                            font-size: 11px; font-weight: 500; padding: 0 6px; }
QPushButton#syncBannerBtn:hover { color: #9A5C12; text-decoration: underline; }
QPushButton#syncBannerClose { background: transparent; color: #A98A55; border: none;
                              font-size: 14px; padding: 0 4px; }

QFrame#panel { background: %(PANEL)s; border: none; border-radius: 0; }
QFrame#inputPanel { background: %(PANEL)s; border: none; border-bottom: 1px solid %(BORDER)s; }
QWidget#queryBar { background: %(PANEL)s; }
QLabel#panelNo { color: %(FAINT)s; font-family: %(FONT_MONO)s; font-size: 9px;
                 font-weight: 400; }
QLabel#panelTitle { color: %(TEXT)s; font-size: 13px; font-weight: 600; }
QLabel#panelHint { color: %(FAINT)s; font-size: 11px; }
QLabel#sectionLabel { color: %(MUTED)s; font-size: 11px; font-weight: 600; }
QLabel#scopeHint { color: %(PRIMARY)s; background: #EEF3FF; border: 1px solid #D6E2FF;
                   border-radius: 6px; padding: 5px 7px; font-size: 10.5px; }
QLabel#meta { color: %(MUTED)s; font-size: 12px; }
QLabel#metaStrong { color: %(TEXT)s; font-size: 12px; font-weight: 600; }
QLabel#emptyTitle { color: %(TEXT)s; font-size: 17px; font-weight: 600; }
QLabel#parsedNum { color: %(BRAND_NAVY)s; font-family: %(FONT_MONO)s; font-size: 56px;
                   font-weight: 600; }
QLabel#emptySub { color: %(MUTED)s; font-size: 12px; }
QLabel#emptyStep { color: %(MUTED)s; font-size: 10.5px; }
QLabel#keyCap { color: #52525B; background: #F4F4F5; border-radius: 3px;
                padding: 2px 6px; font-family: %(FONT_MONO)s; font-size: 9.5px; }
QLabel#statusText { color: %(MUTED)s; font-size: 10.5px; }
QLabel#statusRight { color: %(FAINT)s; font-size: 10.5px; }
QLabel#statusOk { color: %(SUCCESS)s; font-size: 10.5px; }
QLabel#statusErr { color: %(DANGER)s; font-size: 10.5px; }
QLabel#countChip { color: %(FAINT)s; background: transparent; border: none;
                   padding: 0 2px; font-size: 11px; }
QLabel#countChip[accent="true"] { color: %(SUCCESS)s; }

QTextEdit#editor { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 6px;
                   padding: 9px 10px 10px 4px; color: %(TEXT)s;
                   font-family: %(FONT_MONO)s; font-size: 11.5px;
                   selection-background-color: #DCE6FF; selection-color: %(TEXT)s; }
QTextEdit#editor:focus { border: 1px solid #C9D6F8; }

QLineEdit { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 6px;
            padding: 0 10px; min-height: 34px; color: %(TEXT)s; font-size: 12px; }
QLineEdit:focus { border: 1px solid #C9D6F8; }
QLineEdit#destEdit { background: #F6F6F7; border: 1px solid transparent; border-radius: 5px;
                     font-family: %(FONT_MONO)s; font-size: 10.5px; color: #52525B;
                     padding: 0 10px; min-height: 32px; }
QLineEdit#destEdit:focus { border: 1px solid #D8DEEF; background: #FFFFFF; }

QPushButton { background: transparent; color: %(TEXT)s; border: none;
              border-radius: 6px; padding: 0 10px; min-height: 30px; font-size: 12px; }
QPushButton:hover { background: %(HOVER)s; }
QPushButton:pressed { background: #F2F2F4; }
QPushButton:disabled { color: %(FAINT)s; background: transparent; }
QPushButton#primary { background: %(PRIMARY)s; color: #FFFFFF; border: none;
                      font-weight: 500; }
QPushButton#primary:hover { background: %(PRIMARY_HOVER)s; }
QPushButton#primary:pressed { background: #1F43B8; }
QPushButton#primary:disabled { background: #ECECEF; color: %(FAINT)s; }
QPushButton#secondary { background: #F4F4F5; color: #3F3F46; border: none; }
QPushButton#secondary:hover { background: #ECECEF; }
QPushButton#ghost { background: transparent; color: %(MUTED)s; border: none;
                    padding: 0 6px; min-height: 24px; font-size: 11px; border-radius: 4px; }
QPushButton#ghost:hover { color: %(TEXT)s; background: %(HOVER)s; }
QPushButton#linkBtn { background: transparent; color: %(PRIMARY)s; border: none;
                      padding: 0; min-height: 24px; font-size: 12px; text-align: left; }
QPushButton#linkBtn:hover { text-decoration: underline; }
QPushButton#toggle { background: transparent; color: %(MUTED)s; border: none;
                     border-radius: 4px; padding: 0 6px; min-height: 26px; font-size: 11px; }
QPushButton#toggle:hover { color: %(TEXT)s; background: %(HOVER)s; }
QPushButton#toggle:checked { color: %(PRIMARY)s; background: transparent; }
QPushButton#iconBtn { background: transparent; border: none; color: %(MUTED)s;
                      padding: 0; min-height: 28px; min-width: 28px; border-radius: 4px; }
QPushButton#iconBtn:hover { color: %(TEXT)s; background: %(HOVER)s; }

QComboBox { border: 1px solid transparent; border-radius: 5px; padding: 0 26px 0 9px;
            min-height: 32px; background: #F6F6F7; color: %(TEXT)s; font-size: 11.5px; }
QComboBox:hover { background: #F1F1F3; }
QComboBox:focus { border: 1px solid #D8DEEF; background: #FFFFFF; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right;
                       width: 26px; border: none; background: transparent; }
QComboBox::down-arrow { image: url("%(ARROW)s"); width: 11px; height: 11px; }
QComboBox QAbstractItemView { border: 1px solid %(BORDER)s; border-radius: 6px;
                              background: #FFFFFF; color: %(TEXT)s; outline: 0; padding: 4px;
                              selection-background-color: %(PRIMARY_SOFT)s;
                              selection-color: %(TEXT)s; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 0 10px; color: %(TEXT)s; }
QComboBox QAbstractItemView::item:hover { background: %(HOVER)s; }

QCheckBox { color: %(MUTED)s; spacing: 7px; font-size: 11px; }
QCheckBox::indicator { width: 15px; height: 15px; border-radius: 4px;
                       border: 1px solid #D4D4D8; background: #FFFFFF; }
QCheckBox::indicator:hover { border-color: #B9C4E7; }
QCheckBox::indicator:checked { background: %(PRIMARY)s; border-color: %(PRIMARY)s;
                               image: url("%(CHECK)s"); }
QCheckBox::indicator:disabled { background: #F4F4F5; border-color: %(BORDER)s; }
QCheckBox#optionChk { color: #3F3F46; font-size: 11px; }

QTableWidget#resultTable { background: %(PANEL)s; border: none; gridline-color: transparent;
                           outline: 0; selection-background-color: %(SELECTED)s; }
QTableWidget#resultTable::item { border-bottom: 1px solid #F1F1F3; padding: 0; }
QTableWidget#resultTable::item:selected { background: %(SELECTED)s; color: %(TEXT)s; }
QTableWidget#resultTable::item:hover { background: %(HOVER)s; }
QHeaderView::section { background: %(PANEL)s; color: %(MUTED)s; border: none;
                       border-bottom: 1px solid %(BORDER_SOFT)s; padding: 0 6px;
                       font-size: 10.5px; font-weight: 400; }
QTableWidget QTableCornerButton::section { background: %(PANEL)s; border: none; }

QListWidget#candList { background: transparent; border: none; padding: 0; outline: 0; }
QListWidget#candList::item { padding: 8px 8px 8px 10px; border-radius: 0; color: %(TEXT)s;
                             border-bottom: 1px solid #F1F1F3; }
QListWidget#candList::item:selected { background: %(PRIMARY_SOFT)s; color: %(TEXT)s;
                                      border-left: 2px solid %(PRIMARY)s; }
QListWidget#candList::item:hover { background: %(HOVER)s; }

QFrame#previewBox { background: #F4F4F5; border: none; border-radius: 0; }
QLabel#detailTitle { color: %(TEXT)s; font-size: 13px; font-weight: 400; }
QLabel#detailCode { color: %(TEXT)s; font-family: %(FONT_MONO)s; font-size: 25px;
                    font-weight: 600; }
QLabel#detailColorName { color: #52525B; font-size: 12px; }
QLabel#detailMetaKey { color: %(FAINT)s; font-size: 10px; }
QLabel#detailMetaVal { color: #3F3F46; font-size: 11px; }
QLabel#detailFile { color: %(FAINT)s; font-family: %(FONT_MONO)s; font-size: 9.5px; }

QFrame#footer { background: %(PANEL)s; border-top: 1px solid %(BORDER)s; }
QFrame#statusbar { background: %(WORKSPACE)s; border-top: 1px solid #ECECEF; }
QProgressBar { border: none; border-radius: 2px; background: #E4E7EC; height: 3px; }
QProgressBar::chunk { background: %(PRIMARY)s; border-radius: 2px; }

QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 7px; margin: 2px 1px; }
QScrollBar::handle:vertical { background: #D4D4D8; border-radius: 4px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: #A1A1AA; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 7px; margin: 1px 2px; }
QScrollBar::handle:horizontal { background: #D4D4D8; border-radius: 4px; min-width: 36px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QSplitter::handle { background: %(BORDER)s; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
''' % dict(FONT_UI=FONT_UI, FONT_MONO=FONT_MONO, PRIMARY=PRIMARY, PRIMARY_HOVER=PRIMARY_HOVER,
           PRIMARY_SOFT=PRIMARY_SOFT, WORKSPACE=WORKSPACE, PANEL=PANEL, BORDER=BORDER,
           BORDER_SOFT=BORDER_SOFT, TEXT=TEXT, MUTED=MUTED, FAINT=FAINT, SUCCESS=SUCCESS,
           SUCCESS_SOFT=SUCCESS_SOFT, HOVER=HOVER, SELECTED=SELECTED, DANGER=DANGER,
           BRAND_NAVY=BRAND_NAVY, WARN=WARN,
           ARROW=base.asset_path('chevron_down.png').replace('\\', '/'),
           CHECK=base.asset_path('check_white.png').replace('\\', '/'))


class ElideLabel(QtWidgets.QLabel):
    def __init__(self, text='', parent=None, mode=Qt.ElideRight):
        super().__init__(parent)
        self._full = text or ''
        self._mode = mode
        self.setWordWrap(False)
        QtWidgets.QLabel.setText(self, self._full)

    def setText(self, text):
        self._full = text or ''
        self._apply()

    def full_text(self):
        return self._full

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply()

    def _apply(self):
        w = max(self.width() - 2, 30)
        QtWidgets.QLabel.setText(
            self, self.fontMetrics().elidedText(self._full, self._mode, w))


class ClickLabel(QtWidgets.QLabel):
    clicked = QtCore.Signal()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
            e.accept()
            return
        super().mousePressEvent(e)


# 统一图标：只使用一套 1.5px 线宽的 Lucide 路径，由代码着色。
_ICON_PATHS = {
    'search': '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.2-3.2"/>',
    'clipboard': '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>',
    'x': '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    'refresh': '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M3 21v-5h5"/>',
    'help': '<circle cx="12" cy="12" r="9"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    'message': '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    'contact': '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    'folder': '<path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-1L9.5 3.4A2 2 0 0 0 7.8 2.6H4a2 2 0 0 0-2 2V18a2 2 0 0 0 2 2z"/>',
    'copy': '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    'check': '<path d="m5 12 5 5L20 7"/>',
    'chevron-left': '<path d="m15 18-6-6 6-6"/>',
    'chevron-right': '<path d="m9 18 6-6-6-6"/>',
    'panel': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
    'image': '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-4.5-4.5L9 18"/>',
    'alert': '<path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.7 2.4 17.1A2 2 0 0 0 4.1 20h15.8a2 2 0 0 0 1.7-2.9L13.7 3.7a2 2 0 0 0-3.4 0z"/>',
    'download': '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
    'sliders': '<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M1 14h6"/><path d="M9 8h6"/><path d="M17 16h6"/>',
}


def svg_pixmap(name, size=16, color='#71717A'):
    paths = _ICON_PATHS.get(name, '')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
           f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.5" '
           f'stroke-linecap="round" stroke-linejoin="round">{paths}</svg>')
    pm = QtGui.QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    renderer = QSvgRenderer(QtCore.QByteArray(svg.encode('utf-8')))
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    renderer.render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def svg_icon(name, color='#71717A'):
    return QtGui.QIcon(svg_pixmap(name, 16, color))


class ConfidenceBars(QtWidgets.QWidget):
    """三根细柱表示匹配置信度，替代旧的彩色胶囊标签。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = '高'
        self.setFixedSize(26, 15)

    def set_level(self, level):
        self.level = level or '低'
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        if self.level == '无':
            p.end()
            return
        color = {'高': QtGui.QColor(SUCCESS),
                 '中': QtGui.QColor(WARN)}.get(self.level, QtGui.QColor(DANGER))
        filled = {'高': 3, '中': 2}.get(self.level, 1)
        heights = [6, 10, 14]
        for i, h in enumerate(heights):
            x = i * 8
            p.setPen(Qt.NoPen)
            p.setBrush(color if i < filled else QtGui.QColor('#E4E4E7'))
            p.drawRoundedRect(QtCore.QRectF(x, 15 - h, 4, h), 1.2, 1.2)
        p.end()


class TypeCell(QtWidgets.QWidget):
    """状态点 + 文字；标准色用浅绿标签把结果直接推到眼前。"""

    def __init__(self, text='', color=MUTED, parent=None):
        super().__init__(parent)
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        h.addStretch(1)
        self.dot = QtWidgets.QLabel('●')
        self.dot.setFixedWidth(8)
        self.dot.setStyleSheet(f'color:{color};font-size:8px;background:transparent;')
        h.addWidget(self.dot, 0, Qt.AlignVCenter)
        self.text = QtWidgets.QLabel(text)
        self.text.setStyleSheet(f'color:{TEXT};font-size:10.5px;background:transparent;')
        h.addWidget(self.text, 0, Qt.AlignVCenter)
        h.addStretch(1)

    def set_kind(self, text, color=MUTED, strong=False, tag=False):
        self.dot.setStyleSheet(f'color:{color};font-size:8px;background:transparent;')
        self.text.setText(text)
        if tag:
            self.dot.hide()
            self.text.setStyleSheet(
                f'color:{color};font-size:10.5px;font-weight:600;'
                'background:#EAF7F1;border:1px solid #C9EBDD;'
                'border-radius:4px;padding:3px 8px;')
        else:
            self.dot.show()
            self.text.setStyleSheet(
                f'color:{TEXT if strong else "#52525B"};font-size:10.5px;'
                f'background:transparent;font-weight:{500 if strong else 400};')


class V2Gutter(QtWidgets.QWidget):
    """左侧行号轨道：不覆盖正文，滚动时跟随。"""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor('#FAFBFC'))
        p.setPen(QtGui.QColor('#E9ECF0'))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.setFont(QtGui.QFont('Consolas', 8))
        if not self.editor.toPlainText().strip():
            r0 = self.editor.cursorRect(QtGui.QTextCursor(self.editor.document()))
            lh = max(16, r0.height())
            for n in range(1, 13):
                top = r0.top() + (n - 1) * lh
                if top > self.height():
                    break
                p.setPen(QtGui.QColor('#B4B4B8'))
                p.drawText(QtCore.QRectF(0, top, self.width() - 7, lh),
                           Qt.AlignRight | Qt.AlignVCenter, str(n))
            p.end()
            return
        block = self.editor.document().begin()
        while block.isValid():
            r = self.editor.cursorRect(QtGui.QTextCursor(block))
            if r.top() > self.height():
                break
            if r.bottom() >= 0:
                p.setPen(QtGui.QColor('#98A2B3'))
                p.drawText(QtCore.QRectF(0, r.top(), self.width() - 7, r.height()),
                           Qt.AlignRight | Qt.AlignVCenter,
                           str(block.blockNumber() + 1))
            block = block.next()
        p.end()


class V2TextEdit(QtWidgets.QTextEdit):
    """固定面板内自适应高度的色单输入框；行号 1/2/3 + 标准色号高亮。"""

    def __init__(self, parent=None, wrap=True):
        super().__init__(parent)
        self._gutter_w = 30
        self.setViewportMargins(self._gutter_w, 0, 0, 0)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff if wrap else Qt.ScrollBarAsNeeded)
        self.horizontalScrollBar().setStyleSheet(
            'QScrollBar:horizontal{background:transparent;height:10px;margin:2px;}'
            'QScrollBar::handle:horizontal{background:#C9CDD4;border-radius:5px;min-width:40px;}'
            'QScrollBar::handle:horizontal:hover{background:#A1A1AA;}'
            'QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0;}')
        # 横向满宽后长色单只做视觉换行：不改动原文、行号与解析结果，也不出现横向滚动条。
        self.setLineWrapMode(QtWidgets.QTextEdit.WidgetWidth if wrap
                             else QtWidgets.QTextEdit.NoWrap)
        self.document().blockCountChanged.connect(self._sync_gutter)
        self.textChanged.connect(self._sync_gutter)
        self.verticalScrollBar().valueChanged.connect(lambda *_: self.gutter.update())
        self._highlighter = base.StandardCodeHighlighter(self.document())
        self.gutter = V2Gutter(self)
        self.gutter.show()
        QtCore.QTimer.singleShot(0, self._sync_gutter)

    def reveal_first_code(self):
        """批量填入后定位到第一个黄色标准色号，不跳到整行末尾。"""
        text = self.toPlainText()
        best = -1
        try:
            reqs = core.parse_requests(text)
            for req in reqs:
                token = (getattr(req, 'std_display', '') or '').strip().strip('#＃ ')
                if not token:
                    continue
                parts = re.split(r'&|＋', token) if ('&' in token or '＋' in token) else [token]
                for part in parts:
                    part = part.strip()
                    if not part or not re.search(r'[A-Za-z0-9]', part):
                        continue
                    m = re.search(r'(?<![A-Za-z0-9])' + re.escape(part) +
                                  r'(?![A-Za-z0-9])', text, re.I)
                    if m and (best < 0 or m.start() < best):
                        best = m.start()
        except Exception:
            best = -1
        cursor = QtGui.QTextCursor(self.document())
        cursor.setPosition(best if best >= 0 else 0)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()
        sb = self.horizontalScrollBar()
        r = self.cursorRect(cursor)
        vw = self.viewport().width()
        if r.left() > vw - 40:
            sb.setValue(sb.value() + r.left() - max(24, vw // 5))
        elif r.left() < 12:
            sb.setValue(max(0, sb.value() + r.left() - 12))

    def _sync_gutter(self):
        width = max(26, 9 + 7 * len(str(max(1, self.document().blockCount()))))
        self._gutter_w = width
        self.setViewportMargins(width, 0, 0, 0)
        vp = self.viewport().geometry()
        self.gutter.setGeometry(0, vp.top(), width, vp.height())
        self.gutter.raise_()
        self.gutter.update()
        self.viewport().update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._sync_gutter()


class CandidateList(QtWidgets.QListWidget):
    def wheelEvent(self, ev):
        ev.ignore()


def row_score(row):
    return next((s for s, r in row.cands
                 if core.rec_key(r) == core.rec_key(row.current)), 0)


def rec_color_label(rec):
    label = (rec.get('color') or rec.get('pic_color') or '').strip()
    if not label:
        _, col = core.parse_stem(os.path.splitext(rec.get('fname') or '')[0])
        label = col
    return label or (rec.get('code') or rec.get('sku') or '')


def short_sheet(name):
    if not name:
        return ''
    if name == dd.TEST_SHEET[0]:
        return '测试表'
    label = dd.sheet_label(name)
    label = label.split('&')[0].strip()
    return label if len(label) <= 12 else label[:11] + '…'


def std_label_for(req):
    """显示用标准色号：纯中文色名不要把颜色当成色号。

    HX9006-固色黑 的 `固色黑` 是颜色名，表里找图靠 HX9006；
    搜索仍用解析出的颜色名，避免把 HX9006 误当标准色命中别的颜色，
    但列表/详情显示 HX9006，用户看到的才是可用色号。
    """
    std = (getattr(req, 'std_display', '') or getattr(req, 'std_code', '')
           or getattr(req, 'seq', '') or '').strip()
    code = (getattr(req, 'code', '') or '').strip()
    if (std and re.fullmatch(r'[\u4e00-\u9fff]+', std)
            and code and re.search(r'[A-Za-z]', code)
            and re.search(r'\d', code)):
        return code
    return std


def rec_color_score(rec, req):
    """当前记录颜色与色单目标的相似度；没有颜色证据时返回 None。"""
    colors = ([rec.get('color')] if rec.get('color') else []) + \
             list(rec.get('colors') or []) + \
             ([rec.get('pic_color')] if rec.get('pic_color') else [])
    target = getattr(req, 'target', '')
    if not target or not colors:
        return None
    return max(core.color_similarity(target, c) for c in colors if c)


def same_code_color_mismatch(rec, req):
    """表里有同一个标准色号，但没有当前颜色的图。"""
    if not rec or rec.get('src') != 'dd':
        return False
    # 测试表里已勾「标准色」且色号精确对上的，是产品侧权威卡；
    # 颜色中文可能写得比色单粗（如 275 测试卡写灰杏、色单写烟紫），
    # 不能因此打成“同码异色”，否则用户会以为表里没有这张标准色。
    if core.is_test_table_standard(rec, req):
        return False
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip()
    if not std or not core.std_code_in_rec(rec, std, include_text=False):
        return False
    score = rec_color_score(rec, req)
    return score is not None and score < 95


def std_unmarked_evidence(rec, req):
    """表里已有这张同色图、且明确写着该标准色号，但「标准色」字段没勾。

    这类不是“查不到”，而是表格侧没标标准；单独用橙色提示，避免被误认为无标准色。
    """
    if not rec or rec.get('src') != 'dd' or core.is_standard_record(rec):
        return False
    code = (getattr(req, 'std_code', '') or '').strip()
    if not code:
        return False
    if not core.std_code_in_rec(rec, code, include_text=True):
        return False
    score = rec_color_score(rec, req)
    return score is None or score >= 95


def candidate_text(score, rec, req):
    lvl = core.confidence(score)[0]
    is_std = (rec.get('src') == 'dd' and core.is_standard_record(rec)
              and not same_code_color_mismatch(rec, req))
    name = rec_color_label(rec)
    code = (rec.get('std_code') or rec.get('code') or '').strip()
    if is_std:
        body = f'★ 标准色 {code}'.strip()
        if name and name != code:
            body += f' · {name}'
    else:
        src = '钉钉' if rec.get('src') == 'dd' else '共享盘'
        sh = short_sheet(rec.get('sheet') or '')
        if sh:
            src += ' · ' + sh
        body = f'{src} · {name or code or "—"}'
    stem = os.path.splitext(rec.get('fname') or '')[0]
    if stem and stem.lower() not in ('image',):
        body += ' · ' + (stem if len(stem) <= 20 else stem[:19] + '…')
    return f'[{lvl}]  {body}'


class DownloadHealthThread(QtCore.QThread):
    """后台实测一张 80px 缩略图，判断钉钉图片通道是否可用。"""
    done = QtCore.Signal(bool, str, str)

    def __init__(self, cookies='', parent=None):
        super().__init__(parent)
        self.cookies = cookies or ''
        self._stop = False

    def run(self):
        cookies = self.cookies
        try:
            if not cookies:
                cookies = dd.read_cookies()
            ok, reason = dd.probe_download(cookies)
        except Exception:
            ok, reason = False, 'network'
        self.done.emit(ok, reason, cookies)

    def stop(self):
        self._stop = True


def save_feedback(record, path=None):
    """一条反馈写一行 JSONL；后续接入钉钉表格时按字段映射上传。"""
    path = path or FEEDBACK_FILE
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n')
    return path


def load_feedback(path=None):
    path = path or FEEDBACK_FILE
    items = []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    items.append(json.loads(line))
    except (OSError, ValueError):
        pass
    return items


class FeedbackDialog(QtWidgets.QDialog):
    """需求 / 满意度 / 优化建议暂存。字段可在接入钉钉表后调整映射。"""

    TYPES = ('提需求', '满意度', '优化建议', '问题反馈')
    SATISFACTION = (
        ('不填写', ''),
        ('1 很不满意', '1'),
        ('2 不太满意', '2'),
        ('3 一般', '3'),
        ('4 比较满意', '4'),
        ('5 很满意', '5'),
    )

    def __init__(self, parent=None, context=None):
        super().__init__(parent)
        self.setWindowTitle('反馈与建议')
        self.setModal(True)
        self.resize(540, 500)
        self.setMinimumSize(500, 460)
        self.record = None
        self.context = context or {}

        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(12)

        title = QtWidgets.QLabel('反馈与建议')
        title.setObjectName('panelTitle')
        v.addWidget(title)

        sub = QtWidgets.QLabel('记录使用需求、满意度和优化建议；当前先保存在本机，接入钉钉反馈表后统一同步。')
        sub.setObjectName('meta')
        sub.setWordWrap(True)
        v.addWidget(sub)

        form = QtWidgets.QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        self.type_combo = QtWidgets.QComboBox()
        self.type_combo.addItems(self.TYPES)
        self.type_combo.setFixedHeight(34)
        form.addRow('类型', self.type_combo)

        self.sat_combo = QtWidgets.QComboBox()
        for label, value in self.SATISFACTION:
            self.sat_combo.addItem(label, value)
        self.sat_combo.setFixedHeight(34)
        form.addRow('满意度（可选）', self.sat_combo)

        self.editor = QtWidgets.QPlainTextEdit()
        self.editor.setPlaceholderText(
            '例如：希望复制完成后自动打开文件夹；或这次配色核对是否顺手、哪一步最费时间。')
        self.editor.setMinimumHeight(150)
        form.addRow('内容', self.editor)

        self.contact = QtWidgets.QLineEdit()
        self.contact.setPlaceholderText('姓名 / 部门 / 手机号（可不填）')
        self.contact.setFixedHeight(34)
        form.addRow('联系方式', self.contact)

        self.allow_contact = QtWidgets.QCheckBox('可以联系我进一步了解这条反馈')
        self.allow_contact.setChecked(True)
        form.addRow('', self.allow_contact)
        v.addLayout(form)

        self.copy_chk = QtWidgets.QCheckBox('保存后复制反馈内容，方便直接发到群里')
        v.addWidget(self.copy_chk)

        note = QtWidgets.QLabel('本机暂存位置：%LOCALAPPDATA%\\标准色查询助手\\feedback.jsonl')
        note.setObjectName('statusRight')
        note.setWordWrap(True)
        v.addWidget(note)

        contact_link = QtWidgets.QPushButton('也可以直接找作者小彻 · 钉钉扫码')
        contact_link.setObjectName('linkBtn')
        contact_link.setCursor(Qt.PointingHandCursor)
        contact_link.setStyleSheet('text-align:left;padding:0;')
        contact_link.clicked.connect(self.open_contact)
        v.addWidget(contact_link)
        v.addStretch(1)

        btns = QtWidgets.QHBoxLayout()
        btns.addStretch(1)
        cancel = QtWidgets.QPushButton('取消')
        cancel.setObjectName('secondary')
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        save = QtWidgets.QPushButton('保存反馈')
        save.setObjectName('primary')
        save.clicked.connect(self.on_save)
        btns.addWidget(save)
        v.addLayout(btns)

        self.type_combo.currentTextChanged.connect(self.on_type_changed)
        self.on_type_changed(self.type_combo.currentText())

    def on_type_changed(self, text):
        self.editor.setFocus()

    def open_contact(self):
        parent = self.parent()
        if parent is not None and hasattr(parent, 'show_contact_author'):
            parent.show_contact_author()
        else:
            base.dlg_info(self, '联系作者', '请从主界面右上角「找小彻」打开二维码。')

    def on_save(self):
        content = self.editor.toPlainText().strip()
        if not content:
            base.dlg_info(self, '还差内容', '请先填写需求、满意度感受或优化建议。')
            self.editor.setFocus()
            return
        rec = {
            'feedback_id': uuid.uuid4().hex,
            'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'type': self.type_combo.currentText(),
            'satisfaction': self.sat_combo.currentData() or '',
            'content': content,
            'contact': self.contact.text().strip(),
            'allow_contact': bool(self.allow_contact.isChecked()),
            'app_version': APP_VERSION,
            'status': '待同步',
            'table_record_id': '',
            'context': self.context,
        }
        try:
            save_feedback(rec)
        except OSError as e:
            base.dlg_error(self, '保存失败', f'无法写入本机反馈文件：\n{e}')
            return
        self.record = rec
        if self.copy_chk.isChecked():
            text = (f"【{rec['type']}】\n{rec['content']}\n"
                    f"满意度：{self.sat_combo.currentText() if rec['satisfaction'] else '未填写'}\n"
                    f"联系方式：{rec['contact'] or '未填写'}\n"
                    f"版本：{APP_VERSION} · {rec['created_at']}")
            QtWidgets.QApplication.clipboard().setText(text)
        self.accept()


class ContactAuthorDialog(QtWidgets.QDialog):
    """联系作者 · 小彻：使用问题、找不到色号、同步异常、提意见都可以直接找。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('联系作者 · 小彻')
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(780, 620)
        self.setMinimumSize(720, 560)
        self.setStyleSheet(
            'QDialog{background:#F3F5F9;}'
            'QFrame#caHead{background:#FFFFFF;border-bottom:1px solid #E5E7EB;}'
            'QLabel#caKicker{color:#315DE7;font-size:10px;font-weight:700;}'
            'QLabel#caTitle{color:#111827;font-size:23px;font-weight:700;}'
            'QLabel#caSub{color:#6B7280;font-size:11px;}'
            'QFrame#caCard{background:#FFFFFF;border:1px solid #E5E7EB;border-radius:14px;}'
            'QLabel#caName{color:#111827;font-size:16px;font-weight:700;}'
            'QLabel#caRole{color:#71717A;font-size:10.5px;}'
            'QLabel#caSection{color:#111827;font-size:12px;font-weight:700;}'
            'QLabel#caBody{color:#3F3F46;font-size:10.5px;}'
            'QLabel#caNote{background:#EDF8F2;color:#166534;border-radius:9px;'
            'padding:10px 12px;font-size:10px;}'
            'QPushButton#caPrimary{background:#315DE7;color:#FFFFFF;border:0;'
            'border-radius:7px;height:34px;padding:0 16px;font-size:11px;font-weight:700;}'
            'QPushButton#caPrimary:hover{background:#244CCB;}'
            'QPushButton#caGhost{background:#FFFFFF;color:#315DE7;border:1px solid #C9D7FF;'
            'border-radius:7px;height:32px;padding:0 12px;font-size:10.5px;font-weight:600;}'
            'QPushButton#caGhost:hover{background:#EEF3FF;}'
            'QPushButton#caQuiet{background:#FFFFFF;color:#52525B;border:1px solid #E4E4E7;'
            'border-radius:7px;height:32px;padding:0 12px;font-size:10.5px;}'
            'QPushButton#caQuiet:hover{background:#F4F4F5;}'
        )

        self.qr_path = bundled_asset('contact_xiaoche.png')
        self.qr_pixmap = QtGui.QPixmap(self.qr_path) if self.qr_path else QtGui.QPixmap()

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QtWidgets.QFrame()
        head.setObjectName('caHead')
        head.setFixedHeight(86)
        hh = QtWidgets.QVBoxLayout(head)
        hh.setContentsMargins(26, 12, 24, 10)
        hh.setSpacing(2)
        kicker = QtWidgets.QLabel('作者直连 · 小彻')
        kicker.setObjectName('caKicker')
        hh.addWidget(kicker)
        title = QtWidgets.QLabel('有问题，直接找小彻')
        title.setObjectName('caTitle')
        hh.addWidget(title)
        sub = QtWidgets.QLabel('使用上的问题、找不到色号、同步报错，或者想提意见，都可以直接找我。')
        sub.setObjectName('caSub')
        hh.addWidget(sub)
        root.addWidget(head)

        body = QtWidgets.QWidget()
        bh = QtWidgets.QHBoxLayout(body)
        bh.setContentsMargins(22, 16, 22, 12)
        bh.setSpacing(16)
        root.addWidget(body, 1)

        left = QtWidgets.QFrame()
        left.setObjectName('caCard')
        left.setFixedWidth(370)
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(14, 14, 14, 14)
        lv.setSpacing(7)
        name_row = QtWidgets.QHBoxLayout()
        name_row.setSpacing(9)
        avatar = QtWidgets.QLabel('彻')
        avatar.setFixedSize(32, 32)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet('background:#315DE7;color:#FFFFFF;border-radius:16px;'
                             'font-size:14px;font-weight:700;')
        name_row.addWidget(avatar, 0, Qt.AlignVCenter)
        names = QtWidgets.QVBoxLayout()
        names.setSpacing(0)
        name = QtWidgets.QLabel('小彻')
        name.setObjectName('caName')
        names.addWidget(name)
        role = QtWidgets.QLabel('标准色查询助手 作者')
        role.setObjectName('caRole')
        names.addWidget(role)
        name_row.addLayout(names, 1)
        lv.addLayout(name_row)

        qr_box = QtWidgets.QFrame()
        qr_box.setStyleSheet('QFrame{background:#FFFFFF;border:1px solid #E5E7EB;'
                             'border-radius:10px;}')
        qv = QtWidgets.QVBoxLayout(qr_box)
        qv.setContentsMargins(9, 9, 9, 7)
        qv.setSpacing(4)
        self.qr_label = QtWidgets.QLabel()
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setFixedSize(316, 316)
        if not self.qr_pixmap.isNull():
            self.qr_label.setPixmap(self.qr_pixmap.scaled(
                300, 300, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.qr_label.setText('二维码未随包\n请重新安装完整安装包')
            self.qr_label.setStyleSheet('color:#A1A1AA;font-size:12px;')
        qv.addWidget(self.qr_label, 0, Qt.AlignCenter)
        tip = QtWidgets.QLabel('用钉钉「扫一扫」，加小彻好友')
        tip.setAlignment(Qt.AlignCenter)
        tip.setStyleSheet('color:#71717A;font-size:10px;border:0;background:transparent;')
        qv.addWidget(tip)
        lv.addWidget(qr_box, 0, Qt.AlignHCenter)
        lv.addStretch(1)
        bh.addWidget(left, 0)

        right = QtWidgets.QVBoxLayout()
        right.setSpacing(10)
        section = QtWidgets.QLabel('这些问题都可以找我')
        section.setObjectName('caSection')
        right.addWidget(section)
        topics = [
            ('使用问题', '色单贴了查不到、复制失败、帮助视频打不开'),
            ('色号 / 品名', '新品名或新厂家没有显示、测试表与结果对不上'),
            ('同步异常', '钉钉登录失效、同步报错、图片下载失败'),
            ('提意见', '界面不顺手、流程想简化、希望增加的新功能'),
        ]
        for topic, text in topics:
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(8)
            dot = QtWidgets.QLabel('●')
            dot.setFixedWidth(10)
            dot.setStyleSheet('color:#315DE7;font-size:8px;')
            row.addWidget(dot, 0, Qt.AlignTop)
            lab = QtWidgets.QLabel(f'<b>{topic}</b><br><span style="color:#71717A">{text}</span>')
            lab.setObjectName('caBody')
            lab.setWordWrap(True)
            row.addWidget(lab, 1)
            right.addLayout(row)

        right.addSpacing(2)
        note = QtWidgets.QLabel(
            '发问题时带上：<b>软件版本</b> + <b>色单原文</b> + <b>截图</b>。<br>'
            '这样不用来回问，能直接定位。')
        note.setObjectName('caNote')
        note.setWordWrap(True)
        right.addWidget(note)
        right.addStretch(1)
        bh.addLayout(right, 1)

        foot = QtWidgets.QFrame()
        foot.setStyleSheet('QFrame{background:#FFFFFF;border-top:1px solid #E5E7EB;}')
        foot.setFixedHeight(58)
        fh = QtWidgets.QHBoxLayout(foot)
        fh.setContentsMargins(22, 10, 22, 10)
        fh.setSpacing(8)
        self.copy_btn = QtWidgets.QPushButton('复制问题模板')
        self.copy_btn.setObjectName('caPrimary')
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.clicked.connect(self.copy_template)
        fh.addWidget(self.copy_btn)
        save_btn = QtWidgets.QPushButton('保存二维码')
        save_btn.setObjectName('caGhost')
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.clicked.connect(self.save_qr)
        fh.addWidget(save_btn)
        feedback_btn = QtWidgets.QPushButton('打开反馈记录')
        feedback_btn.setObjectName('caQuiet')
        feedback_btn.setCursor(Qt.PointingHandCursor)
        feedback_btn.clicked.connect(self.open_feedback)
        fh.addWidget(feedback_btn)
        fh.addStretch(1)
        self.status = QtWidgets.QLabel('')
        self.status.setObjectName('caRole')
        fh.addWidget(self.status, 0, Qt.AlignVCenter)
        close_btn = QtWidgets.QPushButton('关闭')
        close_btn.setObjectName('caQuiet')
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.close)
        fh.addWidget(close_btn)
        root.addWidget(foot)

    def copy_template(self):
        text = (
            '【WF标准色查询助手 · 问题反馈】\n'
            f'版本：{APP_VERSION}\n'
            '问题类型：使用问题 / 提意见\n'
            '色单原文：\n'
            '截图：\n'
        )
        QtWidgets.QApplication.clipboard().setText(text)
        self.copy_btn.setText('已复制')
        self.status.setText('直接粘贴到钉钉发给小彻')
        QtCore.QTimer.singleShot(1800, self._reset_copy_btn)

    def _reset_copy_btn(self):
        try:
            self.copy_btn.setText('复制问题模板')
            self.status.setText('')
        except RuntimeError:
            pass

    def save_qr(self):
        if self.qr_pixmap.isNull():
            base.dlg_info(self, '没有二维码', '请重新安装完整安装包。')
            return
        default = os.path.join(os.path.expanduser('~'), 'Downloads', '小彻_钉钉二维码.png')
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, '保存小彻的钉钉二维码', default, 'PNG 图片 (*.png)')
        if not path:
            return
        if not path.lower().endswith('.png'):
            path += '.png'
        if self.qr_pixmap.save(path, 'PNG'):
            self.status.setText('二维码已保存')
        else:
            base.dlg_error(self, '保存失败', '无法写入图片文件：\n' + path)

    def open_feedback(self):
        parent = self.parent()
        if parent is not None and hasattr(parent, 'open_feedback'):
            self.close()
            parent.open_feedback()
        else:
            base.dlg_info(self, '反馈入口', '请从主界面右上角「反馈」打开反馈记录。')


class VideoCanvas(QtWidgets.QWidget):
    """把视频帧直接画到普通控件里，避开 QVideoWidget 在打包环境里黑屏的问题。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = QtGui.QImage()
        self.setMinimumSize(320, 180)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setStyleSheet('background:#0B1020;')

    def set_frame(self, frame):
        try:
            if frame is None or not frame.isValid():
                return
            image = frame.toImage()
            if image.isNull():
                return
            self._image = image
            self.update()
        except Exception:
            pass

    def clear(self):
        self._image = QtGui.QImage()
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor('#0B1020'))
        if not self._image.isNull():
            scaled = self._image.scaled(self.size(), Qt.KeepAspectRatio,
                                        Qt.SmoothTransformation)
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            painter.drawImage(x, y, scaled)
        painter.end()


class VideoHelpDialog(QtWidgets.QDialog):
    """帮助中心：软件内直接播放 30 秒真实操作视频。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('使用视频 · ' + APP_NAME)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setStyleSheet(
            'QDialog{background:#F3F5F9;}'
            'QFrame#vhHead{background:#FFFFFF;border-bottom:1px solid #E5E7EB;}'
            'QLabel#vhKicker{color:#315DE7;font-size:10px;font-weight:700;}'
            'QLabel#vhTitle{color:#111827;font-size:22px;font-weight:700;}'
            'QLabel#vhSub{color:#6B7280;font-size:11px;}'
            'QLabel#vhBadge{background:#EEF3FF;color:#315DE7;border-radius:9px;'
            'padding:4px 9px;font-size:10px;font-weight:700;}'
            'QFrame#vhVideoCard{background:#0B1020;border-radius:12px;}'
            'QFrame#vhControls{background:#FFFFFF;border:1px solid #E5E7EB;border-radius:9px;}'
            'QFrame#vhCard{background:#FFFFFF;border:1px solid #E5E7EB;border-radius:12px;}'
            'QLabel#vhCardTitle{color:#111827;font-size:13px;font-weight:700;}'
            'QLabel#vhStep{color:#3F3F46;font-size:10.5px;}'
            'QLabel#vhNote{background:#EDF8F2;color:#166534;border-radius:8px;'
            'padding:9px 11px;font-size:10px;}'
            'QPushButton#vhPrimary{background:#315DE7;color:#FFFFFF;border:0;'
            'border-radius:7px;height:34px;padding:0 15px;font-size:11px;font-weight:700;}'
            'QPushButton#vhPrimary:hover{background:#244CCB;}'
            'QPushButton#vhGhost{background:#FFFFFF;color:#315DE7;border:1px solid #C9D7FF;'
            'border-radius:7px;height:32px;padding:0 11px;font-size:10.5px;font-weight:600;}'
            'QPushButton#vhGhost:hover{background:#EEF3FF;}'
            'QPushButton#vhQuiet{background:#FFFFFF;color:#52525B;border:1px solid #E4E4E7;'
            'border-radius:7px;height:32px;padding:0 11px;font-size:10.5px;}'
            'QPushButton#vhQuiet:hover{background:#F4F4F5;}'
            'QSlider::groove:horizontal{height:4px;background:#E5E7EB;border-radius:2px;}'
            'QSlider::sub-page:horizontal{background:#315DE7;border-radius:2px;}'
            'QSlider::handle:horizontal{width:12px;margin:-4px 0;'
            'background:#315DE7;border-radius:6px;}'
            'QLabel#vhTime{color:#71717A;font-size:10px;}'
            'QFrame#vhFoot{background:#FFFFFF;border-top:1px solid #E5E7EB;}'
            'QLabel#vhFootNote{color:#71717A;font-size:10px;}'
        )
        avail = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1240, avail.width() - 80), min(800, avail.height() - 80))

        self.video_path = bundled_asset('使用视频/' + VIDEO_HELP_NAME)
        self.pdf_path = bundled_asset(USAGE_PDF_NAME)
        self._dragging = False
        self._player = None
        self._video = None
        self._audio = None
        self._is_fullscreen = False
        self._normal_geometry = None

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QtWidgets.QFrame()
        head.setObjectName('vhHead')
        head.setFixedHeight(78)
        hh = QtWidgets.QHBoxLayout(head)
        hh.setContentsMargins(22, 10, 20, 10)
        hh.setSpacing(12)
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(2)
        kicker = QtWidgets.QLabel('帮助中心 · 使用视频')
        kicker.setObjectName('vhKicker')
        titles.addWidget(kicker)
        title = QtWidgets.QLabel('30 秒看懂：贴色单 → 查标准色 → 复制')
        title.setObjectName('vhTitle')
        titles.addWidget(title)
        sub = QtWidgets.QLabel('视频里的按钮就是当前软件的按钮；先看一遍，再照着做。')
        sub.setObjectName('vhSub')
        titles.addWidget(sub)
        hh.addLayout(titles, 1)
        badge = QtWidgets.QLabel(APP_VERSION)
        badge.setObjectName('vhBadge')
        hh.addWidget(badge, 0, Qt.AlignVCenter)
        root.addWidget(head)
        self._head = head

        body = QtWidgets.QWidget()
        bh = QtWidgets.QHBoxLayout(body)
        bh.setContentsMargins(18, 14, 18, 10)
        bh.setSpacing(14)
        root.addWidget(body, 1)

        left = QtWidgets.QVBoxLayout()
        left.setSpacing(8)
        video_card = QtWidgets.QFrame()
        video_card.setObjectName('vhVideoCard')
        vl = QtWidgets.QVBoxLayout(video_card)
        vl.setContentsMargins(2, 2, 2, 2)
        vl.setSpacing(0)
        left.addWidget(video_card, 1)
        bh.addLayout(left, 1)

        self._video_host = vl
        self._missing_label = QtWidgets.QLabel(
            '没有找到随包视频。\n请重新安装完整安装包，或点右下角「用播放器打开」选择视频文件。', self)
        self._missing_label.setAlignment(Qt.AlignCenter)
        self._missing_label.setStyleSheet(
            'color:#CBD5E1;font-size:12px;background:#0B1020;border-radius:10px;')
        self._missing_label.setWordWrap(True)
        self._missing_label.hide()

        controls = QtWidgets.QFrame()
        controls.setObjectName('vhControls')
        controls.setFixedHeight(44)
        ch = QtWidgets.QHBoxLayout(controls)
        ch.setContentsMargins(8, 4, 10, 4)
        ch.setSpacing(8)
        self._play_btn = QtWidgets.QPushButton('播放')
        self._play_btn.setObjectName('vhPrimary')
        self._play_btn.setFixedWidth(72)
        self._play_btn.setCursor(Qt.PointingHandCursor)
        ch.addWidget(self._play_btn)
        self._replay_btn = QtWidgets.QPushButton('重播')
        self._replay_btn.setObjectName('vhQuiet')
        self._replay_btn.setCursor(Qt.PointingHandCursor)
        self._replay_btn.setFixedWidth(56)
        ch.addWidget(self._replay_btn)
        self._slider = QtWidgets.QSlider(Qt.Horizontal)
        self._slider.setRange(0, 0)
        self._slider.setCursor(Qt.PointingHandCursor)
        ch.addWidget(self._slider, 1)
        self._time_label = QtWidgets.QLabel('00:00 / 00:00')
        self._time_label.setObjectName('vhTime')
        self._time_label.setFixedWidth(88)
        self._time_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        ch.addWidget(self._time_label)
        self._fs_btn = QtWidgets.QPushButton('全屏')
        self._fs_btn.setObjectName('vhQuiet')
        self._fs_btn.setCursor(Qt.PointingHandCursor)
        self._fs_btn.setFixedWidth(58)
        ch.addWidget(self._fs_btn)
        left.addWidget(controls)

        side = QtWidgets.QFrame()
        side.setObjectName('vhCard')
        side.setFixedWidth(300)
        sv = QtWidgets.QVBoxLayout(side)
        sv.setContentsMargins(15, 14, 15, 14)
        sv.setSpacing(9)
        side_title = QtWidgets.QLabel('视频里的 5 个动作')
        side_title.setObjectName('vhCardTitle')
        sv.addWidget(side_title)
        steps = [
            ('01', '贴整张色单', '一行一条，不拆行、不改品名'),
            ('02', '点「查找标准色」', 'Ctrl+Enter 也可以'),
            ('03', '核对识别结果', '勾了「先确认色号」就点确认'),
            ('04', '只认绿色「标准色」', '蓝色只是最近色，不能替代'),
            ('05', '勾绿色行 → 复制', 'N 是图片数，不是勾选行数'),
        ]
        for no, name, hint in steps:
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(9)
            num = QtWidgets.QLabel(no)
            num.setFixedWidth(22)
            num.setStyleSheet('color:#315DE7;font-size:10px;font-weight:700;')
            row.addWidget(num, 0, Qt.AlignTop)
            txt = QtWidgets.QLabel(f'<b>{name}</b><br><span style="color:#71717A">{hint}</span>')
            txt.setObjectName('vhStep')
            txt.setWordWrap(True)
            row.addWidget(txt, 1)
            sv.addLayout(row)
        sv.addStretch(1)
        note = QtWidgets.QLabel('默认勾选「只查测试表」。测试表确实没有，才取消勾选兜底。')
        note.setObjectName('vhNote')
        note.setWordWrap(True)
        sv.addWidget(note)
        self._pdf_btn = QtWidgets.QPushButton('图文说明')
        self._pdf_btn.setObjectName('vhGhost')
        self._pdf_btn.setCursor(Qt.PointingHandCursor)
        self._pdf_btn.setEnabled(bool(self.pdf_path))
        self._pdf_btn.setToolTip('打开两页图文说明')
        link_row = QtWidgets.QHBoxLayout()
        link_row.setSpacing(6)
        link_row.addWidget(self._pdf_btn, 1)
        contact_btn = QtWidgets.QPushButton('找小彻')
        contact_btn.setObjectName('vhGhost')
        contact_btn.setCursor(Qt.PointingHandCursor)
        contact_btn.setToolTip('使用问题、找不到色号、提意见，直接联系作者')
        contact_btn.clicked.connect(self._open_contact)
        link_row.addWidget(contact_btn, 0)
        sv.addLayout(link_row)
        bh.addWidget(side, 0)
        self._side = side

        foot = QtWidgets.QFrame()
        foot.setObjectName('vhFoot')
        foot.setFixedHeight(48)
        fh = QtWidgets.QHBoxLayout(foot)
        fh.setContentsMargins(18, 6, 18, 6)
        fh.setSpacing(8)
        foot_note = QtWidgets.QLabel('29 秒 · 本地视频，不联网也能看 · 随时可以关掉继续干活')
        foot_note.setObjectName('vhFootNote')
        fh.addWidget(foot_note, 1)
        self._open_btn = QtWidgets.QPushButton('用播放器打开')
        self._open_btn.setObjectName('vhQuiet')
        self._open_btn.setCursor(Qt.PointingHandCursor)
        fh.addWidget(self._open_btn)
        text_btn = QtWidgets.QPushButton('文字步骤')
        text_btn.setObjectName('vhQuiet')
        text_btn.setCursor(Qt.PointingHandCursor)
        fh.addWidget(text_btn)
        close_btn = QtWidgets.QPushButton('关闭')
        close_btn.setObjectName('vhGhost')
        close_btn.setCursor(Qt.PointingHandCursor)
        fh.addWidget(close_btn)
        root.addWidget(foot)
        self._foot = foot

        self._play_btn.clicked.connect(self._toggle_play)
        self._fs_btn.clicked.connect(self._toggle_fullscreen)
        self._replay_btn.clicked.connect(self._replay)
        self._slider.sliderPressed.connect(self._slider_pressed)
        self._slider.sliderReleased.connect(self._slider_released)
        self._slider.sliderMoved.connect(self._seek)
        self._open_btn.clicked.connect(self._open_external)
        self._pdf_btn.clicked.connect(self._open_pdf)
        text_btn.clicked.connect(self._show_text_steps)
        close_btn.clicked.connect(self.close)

        if self.video_path:
            self._embed_player()
        else:
            vl.addWidget(self._missing_label)
            self._play_btn.setEnabled(False)
            self._replay_btn.setEnabled(False)
            self._slider.setEnabled(False)

    def _embed_player(self):
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
        except Exception as exc:
            self._video_host.addWidget(self._missing_label)
            self._missing_label.setText('当前系统组件不支持软件内播放。\n' + str(exc) +
                                        '\n请点右下角「用播放器打开」。')
            self._play_btn.setEnabled(False)
            self._replay_btn.setEnabled(False)
            self._slider.setEnabled(False)
            return

        self._video = VideoCanvas(self)
        self._video_host.addWidget(self._video, 1)
        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self)
        self._audio.setVolume(0.62)
        self._player.setAudioOutput(self._audio)
        self._sink = QVideoSink(self)
        self._sink.videoFrameChanged.connect(self._video.set_frame)
        self._player.setVideoSink(self._sink)
        self._player.setSource(QtCore.QUrl.fromLocalFile(self.video_path))
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.positionChanged.connect(self._on_position)
        self._player.durationChanged.connect(self._on_duration)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        self._player.errorOccurred.connect(self._on_error)
        QtCore.QTimer.singleShot(120, self._player.play)
        self._play_btn.setText('暂停')

    def _toggle_play(self):
        if not self._player:
            return
        if self._player.playbackState() == self._player.PlaybackState.PlayingState:
            self._player.pause()
        elif self._player.position() >= max(0, self._player.duration() - 300):
            self._player.setPosition(0)
            self._player.play()
        else:
            self._player.play()

    def _replay(self):
        if not self._player:
            return
        self._player.setPosition(0)
        self._player.play()

    def _on_state(self, state):
        playing = state == self._player.PlaybackState.PlayingState
        paused = state == self._player.PlaybackState.PausedState
        self._play_btn.setText('暂停' if playing else ('继续' if paused else '播放'))

    def _on_position(self, pos):
        if not self._dragging:
            self._slider.setValue(pos)
        self._update_time(pos, self._player.duration() if self._player else 0)

    def _on_duration(self, dur):
        self._slider.setRange(0, max(0, dur))
        self._update_time(self._player.position() if self._player else 0, dur)

    def _on_media_status(self, status):
        if status == self._player.MediaStatus.EndOfMedia:
            self._play_btn.setText('重播')

    def _on_error(self, error, message):
        if error == self._player.Error.NoError:
            return
        self._missing_label.setText('视频播放失败：' + (message or '未知错误') +
                                    '\n可以点右下角「用播放器打开」。')
        if self._video is not None:
            self._video.hide()
        self._video_host.addWidget(self._missing_label)
        self._missing_label.show()
        self._play_btn.setEnabled(False)
        self._replay_btn.setEnabled(False)

    def _update_time(self, pos, dur):
        def fmt(ms):
            s = max(0, int(ms) // 1000)
            return f'{s // 60:02d}:{s % 60:02d}'
        self._time_label.setText(f'{fmt(pos)} / {fmt(dur)}')

    def _slider_pressed(self):
        self._dragging = True

    def _slider_released(self):
        self._dragging = False
        if self._player:
            self._player.setPosition(self._slider.value())

    def _seek(self, value):
        if self._player:
            self._player.setPosition(value)

    def _open_external(self):
        if not self.video_path:
            base.dlg_info(self, '没有视频文件', '请重新运行完整安装包。')
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.video_path))

    def _open_pdf(self):
        if not self.pdf_path:
            base.dlg_info(self, '没有图文说明', '请重新运行完整安装包。')
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.pdf_path))

    def _open_contact(self):
        parent = self.parent()
        if parent is not None and hasattr(parent, 'show_contact_author'):
            self.close()
            parent.show_contact_author()
        else:
            base.dlg_info(self, '找小彻', '请从主界面右上角「找小彻」打开联系作者。')

    def _show_text_steps(self):        base.dlg_info(
            self, '四步完成一次对色',
            '粘贴色单 → 查找标准色 → 核对绿色标准色卡 → 勾选复制',
            '1. 整张色单贴左侧，一行一条；行号与结果表序号对应。\n'
            '2. 默认只查测试表；测试表确实没有，才取消勾选兜底。\n'
            '3. 绿色「标准色卡」才是标准图；蓝色只是最近色。\n'
            '4. 勾选绿色行后点「复制已选 N」，N 是可复制图片数。')

    def _toggle_fullscreen(self):
        self._is_fullscreen = not self._is_fullscreen
        if self._is_fullscreen:
            self._normal_geometry = self.geometry()
            self._head.hide()
            self._side.hide()
            self._foot.hide()
            self.showFullScreen()
            self._fs_btn.setText('退出全屏')
            self._fs_btn.setFixedWidth(76)
            self.raise_()
            self.activateWindow()
        else:
            self.showNormal()
            if self._normal_geometry:
                self.setGeometry(self._normal_geometry)
            self._head.show()
            self._side.show()
            self._foot.show()
            self._fs_btn.setText('全屏')
            self._fs_btn.setFixedWidth(58)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if self._is_fullscreen:
                self._toggle_fullscreen()
            else:
                self.close()
            event.accept()
            return
        if event.key() == Qt.Key_Space and self._player:
            self._toggle_play()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        if self._player:
            try:
                self._player.stop()
                self._player.setSource(QtCore.QUrl())
            except Exception:
                pass
        super().closeEvent(event)


class ResultRow:
    def __init__(self, idx, item, win):
        self.app = win
        self.idx = idx
        self.req = item['req']
        self.cands = item['cands']
        self.current = self.cands[0][1] if self.cands else None
        self.checked = False
        self.widgets = {}
        self.apply_cands(self.req, self.cands, self.current)

    def apply_cands(self, req, cands, selected=None):
        self.req = req
        self.cands = cands or []
        self.current = selected or (self.cands[0][1] if self.cands else None)
        self.app.refresh_row(self.idx)
        self.app.update_selection()
        if self.app.current_row() is self:
            self.app.refresh_detail(keep_candidate=False)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f'{APP_NAME} · {APP_UI_LABEL}')
        if os.path.exists(APP_ICON):
            self.setWindowIcon(QtGui.QIcon(APP_ICON))
        scr = QtWidgets.QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else QtCore.QRect(0, 0, 1500, 940)
        self.resize(max(1200, min(avail.width(), int(avail.width() * 0.96))),
                    max(760, min(avail.height(), int(avail.height() * 0.92))))
        self.setMinimumSize(1120, 640)
        self.records = []
        self.dd_records = []
        self.use_shared = False
        self.rows = []
        self.dest = ''
        self._scan_thread = None
        self._sync_thread = None
        self._dd_cookies = ''
        self._copy_thread = None
        self._search_thread = None
        self._search_dots = 0
        self._health_thread = None
        self._health_state = 'unknown'
        self._health_detail = ''
        self._search_timer = QtCore.QTimer(self)
        self._search_timer.setInterval(360)
        self._search_timer.timeout.connect(self._tick_search)
        self.settings = QtCore.QSettings('标准色助手', '标准色查询助手 V2')
        self._really_quit = False
        self._tray_tip_shown = False
        self.tray = None
        self._detail_visible = True
        self._detail_width = 420
        self._detail_pinned = False
        self._dd_built = 0
        self._review_query_id = ''
        self._review_scope = ''
        self._input_collapsed = False
        self._input_saved_sizes = None
        # 顶部同步状态：ok / syncing / failed / none；时间戳只记录「最后一次成功」。
        self._last_sync_ts = 0
        self._sync_state = 'none'
        self._split_inited = False
        try:
            self._last_sync_ts = int(self.settings.value('lastSyncAt', 0) or 0)
        except Exception:
            self._last_sync_ts = 0

        root = QtWidgets.QWidget()
        root.setObjectName('root')
        self.setCentralWidget(root)
        lay = QtWidgets.QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        lay.addWidget(self._build_topbar())
        self.sync_banner = self._build_sync_banner()
        lay.addWidget(self.sync_banner)

        # 上下分区：上方「色单输入 + 查询操作栏」横向满宽；下方「匹配结果 + 图片详情」。
        self.vsplit = QtWidgets.QSplitter(Qt.Vertical)
        self.vsplit.setObjectName('vsplit')
        self.vsplit.setChildrenCollapsible(False)
        self.vsplit.setHandleWidth(1)
        self.input_panel = self._build_input_panel()
        self.vsplit.addWidget(self.input_panel)

        self.body = QtWidgets.QSplitter(Qt.Horizontal)
        self.body.setObjectName('body')
        self.body.setChildrenCollapsible(False)
        self.body.setHandleWidth(1)
        self.center_panel = self._build_center_panel()
        self.detail_panel = self._build_detail_panel()
        self.body.addWidget(self.center_panel)
        self.body.addWidget(self.detail_panel)
        self.body.setStretchFactor(0, 1)
        self.body.setStretchFactor(1, 0)
        self.body.setSizes([72, 28])
        self.vsplit.addWidget(self.body)
        self.vsplit.setStretchFactor(0, 0)
        self.vsplit.setStretchFactor(1, 1)
        self.vsplit.setSizes([25, 75])
        lay.addWidget(self.vsplit, 1)

        lay.addWidget(self._build_footer())
        lay.addWidget(self._build_statusbar())

        self.load_index()
        self._refresh_review_badge()
        geo = self.settings.value('geometry')
        if geo:
            self.restoreGeometry(geo)
            if self.width() > avail.width() or self.height() > avail.height():
                self.resize(min(self.width(), avail.width()),
                             min(self.height(), avail.height()))
            # 旧设置里存过很小的窗口，恢复后仍然只有 1350×830；
            # 用户明确要求面板尽量大，低于 1440×860 就自动放大。
            if (self.width() < min(1440, avail.width() - 40)
                    or self.height() < min(860, avail.height() - 40)):
                self.resize(min(1440, avail.width() - 20),
                             min(880, avail.height() - 20))
        split = self.settings.value('split')
        if split:
            try:
                self.body.restoreState(split)
            except Exception:
                pass
        # 输入区高度按「占可用高度的比例」记忆：换分辨率 / 缩放后比例不变，不会挤成一条缝。
        try:
            self._vsplit_ratio = float(self.settings.value('vsplitRatio', 0.25) or 0.25)
        except Exception:
            self._vsplit_ratio = 0.25
        if not self.rows:
            self._apply_detail(False)
        dest = self.settings.value('dest')
        if dest:
            fixed_dest = repair_existing_dir(str(dest))
            if fixed_dest:
                self.dest_edit.setText(fixed_dest)

        sc = QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Return'), self)
        sc.activated.connect(self.request_search)
        self._init_tray()
        QtCore.QTimer.singleShot(1800, lambda: self.check_download_status(False))
        QtCore.QTimer.singleShot(7000, lambda: self.on_update_clicked(auto=True))

    # ---------------- Top bar ----------------
    def _vline(self, h=16):
        line = QtWidgets.QFrame()
        line.setObjectName('topDivider')
        line.setFixedSize(1, h)
        return line

    def _build_topbar(self):
        bar = QtWidgets.QFrame()
        bar.setObjectName('topbar')
        bar.setFixedHeight(64)
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(20, 0, 18, 0)
        h.setSpacing(0)

        brand = QtWidgets.QWidget()
        bh = QtWidgets.QHBoxLayout(brand)
        bh.setContentsMargins(0, 0, 0, 0)
        bh.setSpacing(10)
        mark = QtWidgets.QLabel()
        mark.setFixedSize(32, 32)
        pm = QtGui.QPixmap(BRAND_MARK)
        if not pm.isNull():
            mark.setPixmap(pm.scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        mark.setStyleSheet('background:transparent;')
        bh.addWidget(mark, 0, Qt.AlignVCenter)

        bc = QtWidgets.QVBoxLayout()
        bc.setContentsMargins(0, 0, 0, 0)
        bc.setSpacing(1)
        title = QtWidgets.QLabel('WF沃芙')
        title.setObjectName('brandTitle')
        title.setStyleSheet(f'color:{BRAND_NAVY};')
        bc.addWidget(title)
        sub = QtWidgets.QLabel('标准色查询助手')
        sub.setObjectName('brandSub')
        bc.addWidget(sub)
        bh.addLayout(bc)
        h.addWidget(brand, 0, Qt.AlignVCenter)

        h.addStretch(1)

        self.conn_dot = QtWidgets.QLabel('●')
        self.conn_dot.setObjectName('connDot')
        self.conn_dot.setStyleSheet(f'color:{SUCCESS};font-size:11px;background:transparent;')
        h.addWidget(self.conn_dot, 0, Qt.AlignVCenter)
        self.conn_text = QtWidgets.QLabel('钉钉 已连接')
        self.conn_text.setObjectName('topStatus')
        h.addWidget(self.conn_text, 0, Qt.AlignVCenter)
        h.addSpacing(11)
        h.addWidget(self._vline(), 0, Qt.AlignVCenter)
        h.addSpacing(11)

        self.lib_chip = QtWidgets.QLabel('11,420 标准色')
        self.lib_chip.setObjectName('topStatus')
        self.lib_chip.setToolTip('钉钉「产品标准色库」本地只读副本')
        h.addWidget(self.lib_chip, 0, Qt.AlignVCenter)
        h.addSpacing(11)
        h.addWidget(self._vline(), 0, Qt.AlignVCenter)
        h.addSpacing(11)

        self.sync_lbl = QtWidgets.QLabel('暂未同步')
        self.sync_lbl.setObjectName('topStatus')
        self.sync_lbl.setTextFormat(Qt.RichText)
        self.sync_lbl.setToolTip('还没有同步过钉钉色库')
        h.addWidget(self.sync_lbl, 0, Qt.AlignVCenter)

        h.addStretch(1)
        h.addSpacing(8)

        feedback_btn = QtWidgets.QPushButton('反馈')
        feedback_btn.setObjectName('topAction')
        feedback_btn.setCursor(Qt.PointingHandCursor)
        feedback_btn.setFixedHeight(30)
        feedback_btn.setIcon(svg_icon('message'))
        feedback_btn.setIconSize(QtCore.QSize(15, 15))
        feedback_btn.setToolTip('提需求、记录满意度或优化建议；当前先存本机，后续同步到钉钉反馈表')
        feedback_btn.clicked.connect(self.open_feedback)
        h.addWidget(feedback_btn, 0, Qt.AlignVCenter)

        contact_btn = QtWidgets.QPushButton('找小彻')
        contact_btn.setObjectName('topAction')
        contact_btn.setCursor(Qt.PointingHandCursor)
        contact_btn.setFixedHeight(30)
        contact_btn.setIcon(svg_icon('contact'))
        contact_btn.setIconSize(QtCore.QSize(15, 15))
        contact_btn.setToolTip('联系作者小彻：使用问题、找不到色号、提意见都可以')
        contact_btn.clicked.connect(self.show_contact_author)
        h.addWidget(contact_btn, 0, Qt.AlignVCenter)

        self.review_btn = QtWidgets.QPushButton('审查')
        self.review_btn.setObjectName('topAction')
        self.review_btn.setCursor(Qt.PointingHandCursor)
        self.review_btn.setFixedHeight(30)
        self.review_btn.setIcon(svg_icon('alert'))
        self.review_btn.setIconSize(QtCore.QSize(15, 15))
        self.review_btn.setToolTip('查看查不到的色号：按色号、面料品名和厂家记录查询次数')
        self.review_btn.clicked.connect(self.open_review_panel)
        h.addWidget(self.review_btn, 0, Qt.AlignVCenter)

        help_btn = QtWidgets.QPushButton('帮助')
        help_btn.setObjectName('topAction')
        help_btn.setCursor(Qt.PointingHandCursor)
        help_btn.setFixedHeight(30)
        help_btn.setIcon(svg_icon('help'))
        help_btn.setIconSize(QtCore.QSize(15, 15))
        help_btn.setToolTip('打开 30 秒使用视频；也可以查看文字步骤')
        help_btn.clicked.connect(self.show_video_help)
        h.addWidget(help_btn, 0, Qt.AlignVCenter)

        self.update_btn = QtWidgets.QPushButton('检查更新')
        self.update_btn.setObjectName('topAction')
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.setFixedHeight(30)
        self.update_btn.setIcon(svg_icon('download'))
        self.update_btn.setIconSize(QtCore.QSize(15, 15))
        self.update_btn.setToolTip('检查共享盘更新；有新版时点一下即可下载并静默安装')
        self.update_btn.clicked.connect(self.on_update_clicked)
        h.addWidget(self.update_btn, 0, Qt.AlignVCenter)
        self._update_manifest = None
        self._update_check_thread = None
        self._update_download_thread = None
        self._update_progress = None
        self._update_state = 'idle'
        self._update_installer = None

        self.sync_btn = QtWidgets.QPushButton('同步钉钉')
        self.sync_btn.setObjectName('topSync')
        self.sync_btn.setFixedHeight(30)
        self.sync_btn.setCursor(Qt.PointingHandCursor)
        self.sync_btn.setIcon(svg_icon('refresh', PRIMARY))
        self.sync_btn.setIconSize(QtCore.QSize(15, 15))
        self.sync_btn.setToolTip('更新钉钉色库；未登录时会先弹出扫码登录')
        self.sync_btn.clicked.connect(self.sync_dingtalk)
        h.addWidget(self.sync_btn, 0, Qt.AlignVCenter)
        return bar

    # ---------------- Sync status (top right) ----------------
    @staticmethod
    def _fmt_sync_time(ts):
        try:
            ts = int(ts or 0)
        except Exception:
            ts = 0
        if ts <= 0:
            return ''
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))

    def _render_sync_label(self, state=None, when=None):
        """四态同步提示：🟢 上次同步 <完整日期时间> / 🔵 正在同步… / 🔴 同步失败 / ⚪ 暂未同步。

        只展示「最后一次成功同步」的时间；失败不会覆盖它，重启后从设置里恢复。
        """
        if state:
            self._sync_state = state
        state = getattr(self, '_sync_state', 'none') or 'none'
        if when is not None:
            try:
                when = int(when)
            except Exception:
                when = 0
            if when > 0:
                self._last_sync_ts = max(int(getattr(self, '_last_sync_ts', 0) or 0), when)
        last = self._fmt_sync_time(getattr(self, '_last_sync_ts', 0))
        if state == 'syncing':
            dot, text, tip = PRIMARY, '正在同步…', '正在读取钉钉标准色库，请稍候。'
        elif state == 'failed':
            dot, text = DANGER, '同步失败'
            tip = ('同步失败，上次成功同步：' + last) if last else '同步失败，还没有成功同步过'
        elif state == 'ok' and last:
            dot, text, tip = SUCCESS, f'上次同步 {last}', f'上次成功同步钉钉色库：{last}'
        else:
            dot, text, tip = FAINT, '暂未同步', '还没有同步过钉钉色库；点右侧「同步钉钉」开始第一次同步。'
        self.sync_lbl.setText(
            f'<span style="color:{dot};">●</span> '
            f'<span style="color:{MUTED};">{text}</span>')
        self.sync_lbl.setToolTip(tip)

    def _save_sync_ts(self, ts):
        try:
            ts = int(ts or 0)
        except Exception:
            ts = 0
        if ts <= 0:
            return
        self._last_sync_ts = max(int(getattr(self, '_last_sync_ts', 0) or 0), ts)
        try:
            self.settings.setValue('lastSyncAt', int(self._last_sync_ts))
            self.settings.sync()
        except Exception:
            pass

    # ---------------- Left panel ----------------
    def _panel_head(self, no, title, hint=''):
        host = QtWidgets.QWidget()
        host.setFixedHeight(30)
        h = QtWidgets.QHBoxLayout(host)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(7)
        if no:
            n = QtWidgets.QLabel(no)
            n.setObjectName('panelNo')
            h.addWidget(n, 0, Qt.AlignVCenter)
        t = QtWidgets.QLabel(title)
        t.setObjectName('panelTitle')
        h.addWidget(t, 0, Qt.AlignVCenter)
        if hint:
            s = QtWidgets.QLabel(hint)
            s.setObjectName('panelHint')
            h.addWidget(s, 0, Qt.AlignVCenter)
        h.addStretch(1)
        host._head = h
        return host

    # ---------------- Input panel (top, full width) ----------------
    def _build_input_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('inputPanel')
        panel.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                            QtWidgets.QSizePolicy.Preferred)
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(20, 8, 20, 8)
        v.setSpacing(6)
        self._input_lay = v

        head = QtWidgets.QWidget()
        head.setFixedHeight(28)
        hh = QtWidgets.QHBoxLayout(head)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(8)
        t = QtWidgets.QLabel('色单输入')
        t.setObjectName('panelTitle')
        hh.addWidget(t, 0, Qt.AlignVCenter)
        self.parsed_chip = QtWidgets.QLabel('0 条')
        self.parsed_chip.setObjectName('countChip')
        hh.addWidget(self.parsed_chip, 0, Qt.AlignVCenter)

        # 范围提示放在输入区标题行：横向铺满后这里最省纵向空间，且始终可见。
        self.scope_hint = ElideLabel('只查测试表（严格）；测试表没有就留空，其他表不参与。')
        self.scope_hint.setObjectName('scopeHint')
        self.scope_hint.setMinimumWidth(0)
        self.scope_hint.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                      QtWidgets.QSizePolicy.Preferred)
        hh.addSpacing(4)
        hh.addWidget(self.scope_hint, 0, Qt.AlignVCenter)
        hh.addStretch(1)

        b_sample = QtWidgets.QPushButton('填入示例')
        b_sample.setObjectName('ghost')
        b_sample.setFixedHeight(24)
        b_sample.setCursor(Qt.PointingHandCursor)
        b_sample.clicked.connect(self.fill_sample)
        hh.addWidget(b_sample, 0, Qt.AlignVCenter)

        b_paste = QtWidgets.QPushButton()
        b_paste.setObjectName('iconBtn')
        b_paste.setFixedSize(26, 26)
        b_paste.setIcon(svg_icon('clipboard'))
        b_paste.setIconSize(QtCore.QSize(15, 15))
        b_paste.setCursor(Qt.PointingHandCursor)
        b_paste.setToolTip('从系统剪贴板读取色单（Ctrl + Shift + V）')
        b_paste.clicked.connect(self.paste_clipboard)
        hh.addWidget(b_paste, 0, Qt.AlignVCenter)

        b_clear = QtWidgets.QPushButton()
        b_clear.setObjectName('iconBtn')
        b_clear.setFixedSize(26, 26)
        b_clear.setIcon(svg_icon('x'))
        b_clear.setIconSize(QtCore.QSize(14, 14))
        b_clear.setCursor(Qt.PointingHandCursor)
        b_clear.setToolTip('清空当前色单')
        hh.addWidget(b_clear, 0, Qt.AlignVCenter)

        self.input_toggle_btn = QtWidgets.QPushButton()
        self.input_toggle_btn.setObjectName('iconBtn')
        self.input_toggle_btn.setFixedSize(26, 26)
        self.input_toggle_btn.setIcon(svg_icon('chevron-up'))
        self.input_toggle_btn.setIconSize(QtCore.QSize(14, 14))
        self.input_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.input_toggle_btn.setToolTip('收起色单输入区，把空间让给下方匹配结果')
        self.input_toggle_btn.clicked.connect(lambda: self.toggle_input_panel())
        hh.addWidget(self.input_toggle_btn, 0, Qt.AlignVCenter)
        v.addWidget(head)

        self.input_body = QtWidgets.QWidget()
        ib = QtWidgets.QVBoxLayout(self.input_body)
        ib.setContentsMargins(0, 0, 0, 0)
        ib.setSpacing(0)

        self.editor = V2TextEdit(wrap=True)
        self.editor.setObjectName('editor')
        self.editor.setMinimumHeight(100)
        self.editor.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                  QtWidgets.QSizePolicy.Expanding)
        self.editor.setToolTip(
            '每行一条色单；左侧 1/2/3 与结果表行号对应。\n'
            '黄色高亮 = 自动识别出的标准色号。\n'
            '长色单自动换行显示，只影响视觉，不改动原始数据、行号与解析结果。')
        self.editor.textChanged.connect(self.update_parsed)
        b_clear.clicked.connect(self.editor.clear)
        ib.addWidget(self.editor, 1)

        self.editor_hint = QtWidgets.QLabel(self.editor.viewport())
        self.editor_hint.setWordWrap(True)
        self.editor_hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.editor_hint.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.editor_hint.setStyleSheet(
            'color:#A1A1AA; font-size:11px; background:transparent; '
            'font-family:"Microsoft YaHei UI"; line-height:18px;')
        self.editor_hint.setText(
            '粘贴 ERP / 钉钉色单，每行一条。\n'
            '保留原始行号、标准色号与面料。')
        self.editor_hint.show()
        v.addWidget(self.input_body, 1)

        v.addWidget(self._build_query_bar())
        self.update_scope_hint()
        return panel

    # 兼容旧调用名：外部若引用 _build_left_panel，仍然能拿到输入区。
    def _build_left_panel(self):
        return self._build_input_panel()

    def _build_query_bar(self):
        """查询操作栏：横排在色单输入框下方，一屏内完成范围 + 选项 + 查找。"""
        bar = QtWidgets.QWidget()
        bar.setObjectName('queryBar')
        bar.setFixedHeight(44)
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)

        lab = QtWidgets.QLabel('查询范围')
        lab.setObjectName('sectionLabel')
        h.addWidget(lab, 0, Qt.AlignVCenter)

        self.cat_combo = base.CategoryCombo()
        self.cat_combo.setObjectName('catCombo')
        self.cat_combo.setFixedHeight(32)
        self.cat_combo.setMinimumWidth(190)
        self.cat_combo.setMaximumWidth(320)
        self.cat_combo.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                                     QtWidgets.QSizePolicy.Fixed)
        self.cat_combo.setToolTip(
            '默认「全品」= 先查测试表；测试表没有标准卡，才查正式分表兜底。\n'
            '共享盘默认关闭，开启后才兜底。\n\n分类包含：\n' + dd.CATEGORY_HELP)
        self.cat_combo.addItem('全品 · 只查测试表', '')
        for _name, _sid in dd.ALL_SHEETS:
            idx = self.cat_combo.count()
            text = ('　↳ 兜底：' + dd.sheet_label(_name)
                    if _name != dd.TEST_SHEET[0] else '　↳ ' + dd.sheet_label(_name))
            self.cat_combo.addItem(text, _name)
            self.cat_combo.setItemData(idx, dd.sheet_tip(_name, _sid), Qt.ToolTipRole)
        self.cat_combo.addItem('印花大类 · 全部分表', '__PRINT__')
        self.cat_combo.currentIndexChanged.connect(self.on_category_changed)
        h.addWidget(self.cat_combo, 0, Qt.AlignVCenter)
        h.addSpacing(6)

        self.confirm_chk = QtWidgets.QCheckBox('先确认色号')
        self.confirm_chk.setObjectName('optionChk')
        self.confirm_chk.setChecked(True)
        self.confirm_chk.setCursor(Qt.PointingHandCursor)
        self.confirm_chk.setToolTip('查找前先弹出识别结果，可双击修正标准色号')
        h.addWidget(self.confirm_chk, 0, Qt.AlignVCenter)

        self.print_mode = QtWidgets.QCheckBox('有印花')
        self.print_mode.setObjectName('optionChk')
        self.print_mode.setCursor(Qt.PointingHandCursor)
        self.print_mode.setToolTip('按印花规则拆分印花编号 / 花号 / 颜色')
        self.print_mode.toggled.connect(self.on_print_mode_toggle)
        h.addWidget(self.print_mode, 0, Qt.AlignVCenter)

        self.test_only_chk = QtWidgets.QCheckBox('只查测试表')
        self.test_only_chk.setObjectName('optionChk')
        self.test_only_chk.setCursor(Qt.PointingHandCursor)
        self.test_only_chk.setToolTip(
            '默认开启：只在「测试表 · 全品类」里找，正常不跨表。\n'
            '测试表确实没有这张卡时，才取消勾选，按“测不到再查其他表”兜底。')
        self.test_only_chk.setChecked(True)
        self.test_only_chk.toggled.connect(self.update_scope_hint)
        h.addWidget(self.test_only_chk, 0, Qt.AlignVCenter)

        self.shared_chip = QtWidgets.QPushButton('包含共享盘')
        self.shared_chip.setObjectName('toggle')
        self.shared_chip.setCheckable(True)
        self.shared_chip.setCursor(Qt.PointingHandCursor)
        self.shared_chip.setFixedHeight(26)
        self.shared_chip.setToolTip('默认开启：测试表优先，测试表缺卡时用共享盘色卡只读兜底')
        self.shared_chip.clicked.connect(self.on_shared_toggle)
        h.addWidget(self.shared_chip, 0, Qt.AlignVCenter)

        self.rebuild_btn = QtWidgets.QPushButton('重建索引')
        self.rebuild_btn.setObjectName('ghost')
        self.rebuild_btn.setFixedHeight(26)
        self.rebuild_btn.setCursor(Qt.PointingHandCursor)
        self.rebuild_btn.setEnabled(False)
        self.rebuild_btn.setToolTip('共享盘关闭时不可用；先勾选「包含共享盘」')
        self.rebuild_btn.clicked.connect(self.rebuild_index)
        h.addWidget(self.rebuild_btn, 0, Qt.AlignVCenter)

        h.addStretch(1)

        self.print_btn = QtWidgets.QPushButton('印花批量查找')
        self.print_btn.setObjectName('secondary')
        self.print_btn.setFixedHeight(32)
        self.print_btn.setCursor(Qt.PointingHandCursor)
        self.print_btn.setToolTip('印花编号 / 花号 / 颜色 / 文件名，查全部分表')
        self.print_btn.setIcon(svg_icon('search'))
        self.print_btn.setIconSize(QtCore.QSize(13, 13))
        self.print_btn.clicked.connect(self.open_print_search)
        h.addWidget(self.print_btn, 0, Qt.AlignVCenter)

        self.search_btn = QtWidgets.QPushButton('查找标准色')
        self.search_btn.setObjectName('primary')
        self.search_btn.setFixedHeight(34)
        self.search_btn.setMinimumWidth(138)
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.setIcon(svg_icon('search', '#FFFFFF'))
        self.search_btn.setIconSize(QtCore.QSize(16, 16))
        self.search_btn.setToolTip('Ctrl + Enter 也可直接查询')
        self.search_btn.clicked.connect(self.request_search)
        h.addWidget(self.search_btn, 0, Qt.AlignVCenter)
        return bar

    def toggle_input_panel(self, collapse=None):
        """收起 / 展开色单输入区；查询操作栏始终保留，避免收起后无法查询。"""
        if collapse is None:
            collapse = not getattr(self, '_input_collapsed', False)
        collapse = bool(collapse)
        if collapse == getattr(self, '_input_collapsed', False):
            return
        self._input_collapsed = collapse
        if collapse:
            self._input_saved_sizes = list(self.vsplit.sizes())
            self.input_body.hide()
            self.input_toggle_btn.setIcon(svg_icon('chevron-down'))
            self.input_toggle_btn.setToolTip('展开色单输入区')
            self.input_panel.setMaximumHeight(self.input_panel.sizeHint().height())
            h = self.vsplit.height()
            top = self.input_panel.maximumHeight()
            self._applying_split = True
            self.vsplit.setSizes([top, max(200, h - top)])
            self._applying_split = False
        else:
            self.input_panel.setMaximumHeight(16777215)
            self.input_body.show()
            self.input_toggle_btn.setIcon(svg_icon('chevron-up'))
            self.input_toggle_btn.setToolTip('收起色单输入区，把空间让给下方匹配结果')
            sizes = getattr(self, '_input_saved_sizes', None)
            self._applying_split = True
            if sizes and len(sizes) == 2 and sizes[0] > 120:
                self.vsplit.setSizes(sizes)
            else:
                self._apply_vsplit_ratio()
            self._applying_split = False
        self._input_collapsed = collapse
        self.settings.setValue('inputCollapsed', int(collapse))

    # ---------------- Center panel ----------------
    def _build_center_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('panel')
        panel.setMinimumWidth(460)
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        head = QtWidgets.QWidget()
        head.setFixedHeight(50)
        h = QtWidgets.QHBoxLayout(head)
        h.setContentsMargins(24, 10, 20, 8)
        h.setSpacing(8)
        t = QtWidgets.QLabel('匹配结果')
        t.setObjectName('panelTitle')
        h.addWidget(t, 0, Qt.AlignVCenter)
        h.addSpacing(4)
        self.hit_chip = QtWidgets.QLabel('等待输入')
        self.hit_chip.setObjectName('countChip')
        h.addWidget(self.hit_chip, 0, Qt.AlignVCenter)
        self.std_chip = QtWidgets.QLabel('标准色 0')
        self.std_chip.setObjectName('countChip')
        self.std_chip.setProperty('accent', False)
        h.addWidget(self.std_chip, 0, Qt.AlignVCenter)
        self.sel_chip = QtWidgets.QLabel('已选 0')
        self.sel_chip.setObjectName('countChip')
        self.sel_chip.setProperty('accent', True)
        h.addWidget(self.sel_chip, 0, Qt.AlignVCenter)
        self.std_chip.hide()
        self.sel_chip.hide()
        h.addStretch(1)

        self.center_actions = []
        for text, fn in (('全选', lambda: self.set_all(True)),
                         ('取消全选', lambda: self.set_all(False)),
                         ('只选高置信', lambda: self.set_all(None))):
            b = QtWidgets.QPushButton(text)
            b.setObjectName('ghost')
            b.setFixedHeight(26)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            h.addWidget(b, 0, Qt.AlignVCenter)
            b.hide()
            self.center_actions.append(b)

        self.detail_toggle = QtWidgets.QPushButton('详情')
        self.detail_toggle.setObjectName('ghost')
        self.detail_toggle.setFixedHeight(26)
        self.detail_toggle.setIcon(svg_icon('panel'))
        self.detail_toggle.setIconSize(QtCore.QSize(14, 14))
        self.detail_toggle.setCursor(Qt.PointingHandCursor)
        self.detail_toggle.clicked.connect(lambda: self.toggle_detail())
        h.addWidget(self.detail_toggle, 0, Qt.AlignVCenter)
        self.detail_toggle.hide()
        v.addWidget(head)

        self.unmarked_bar = QtWidgets.QFrame()
        self.unmarked_bar.setObjectName('unmarkedBar')
        self.unmarked_bar.setMinimumHeight(42)
        ub = QtWidgets.QHBoxLayout(self.unmarked_bar)
        ub.setContentsMargins(22, 6, 20, 6)
        ub.setSpacing(8)
        self.unmarked_bar_text = QtWidgets.QLabel()
        self.unmarked_bar_text.setWordWrap(True)
        self.unmarked_bar_text.setTextFormat(Qt.RichText)
        self.unmarked_bar_text.setStyleSheet(
            'color:#92400E;font-size:10.5px;background:transparent;')
        ub.addWidget(self.unmarked_bar_text, 1, Qt.AlignVCenter)
        self.unmarked_jump = QtWidgets.QPushButton('定位')
        self.unmarked_jump.setCursor(Qt.PointingHandCursor)
        self.unmarked_jump.setFixedHeight(24)
        self.unmarked_jump.setToolTip('打开钉钉产品标准色库对应分表，并定位当前标准色号')
        self.unmarked_jump.setStyleSheet(
            'QPushButton{background:#FFFFFF;color:#92400E;border:1px solid #FCD34D;'
            'border-radius:5px;padding:0 9px;font-size:10.5px;font-weight:600;}'
            'QPushButton:hover{background:#FFF7ED;border-color:#F59E0B;}')
        self.unmarked_jump.clicked.connect(self.focus_first_unmarked)
        ub.addWidget(self.unmarked_jump, 0, Qt.AlignVCenter)
        self.unmarked_bar.setStyleSheet(
            'QFrame#unmarkedBar{background:#FFFBEB;border:1px solid #FDE68A;'
            'border-radius:6px;}')
        self.unmarked_bar.hide()
        v.addWidget(self.unmarked_bar)

        self.table_stack = QtWidgets.QStackedWidget()
        self.table = QtWidgets.QTableWidget(0, 8)
        self.table.setObjectName('resultTable')
        self.table.setHorizontalHeaderLabels(
            ['', '#', '预览', '色单 / 面料', '标准色号', '匹配', '类型', '来源'])
        for col in (4, 5, 6):
            item = self.table.horizontalHeaderItem(col)
            if item:
                item.setTextAlignment(Qt.AlignCenter)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.StrongFocus)
        self.table.setAlternatingRowColors(False)
        self.table.verticalHeader().setDefaultSectionSize(74)
        hh = self.table.horizontalHeader()
        hh.setFixedHeight(32)
        hh.setHighlightSections(False)
        hh.setMinimumSectionSize(30)
        # 横向满宽后：序号/预览/匹配/类型固定宽度，色单列自适应换行，
        # 标准色号列按内容自动加宽（组合色号 条纹C026&C402 必须完整显示）。
        for col, w in ((0, 38), (1, 38), (2, 68), (4, 118), (5, 62), (6, 92), (7, 124)):
            self.table.setColumnWidth(col, w)
        hh.setSectionResizeMode(3, QtWidgets.QHeaderView.Stretch)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.currentCellChanged.connect(self.on_table_current)
        self.table.doubleClicked.connect(self.on_table_double)
        self.table_stack.addWidget(self.table)

        empty = QtWidgets.QWidget()
        ev = QtWidgets.QVBoxLayout(empty)
        ev.setContentsMargins(24, 16, 24, 16)
        ev.setSpacing(0)
        ev.addSpacing(6)

        self.empty_art = QtWidgets.QLabel()
        pm_empty = QtGui.QPixmap(EMPTY_ART)
        if not pm_empty.isNull():
            # 上下分区后结果区更矮：插图按可用高度收缩，避免整块被裁掉。
            self.empty_art.setPixmap(pm_empty.scaled(
                200, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.empty_art.setAlignment(Qt.AlignCenter)
        ev.addWidget(self.empty_art, 0, Qt.AlignHCenter)
        ev.addSpacing(10)

        self.empty_title = QtWidgets.QLabel('粘贴色单，开始匹配标准色')
        self.empty_title.setObjectName('emptyTitle')
        self.empty_title.setAlignment(Qt.AlignCenter)
        ev.addWidget(self.empty_title)
        ev.addSpacing(6)
        self.empty_sub = QtWidgets.QLabel(
            '支持 ERP 与钉钉格式。批量查一个品类：先在上方「查询范围」选品类，再贴整张色单一次查完。')
        self.empty_sub.setObjectName('emptySub')
        self.empty_sub.setWordWrap(True)
        self.empty_sub.setMaximumWidth(620)
        self.empty_sub.setAlignment(Qt.AlignCenter)
        ev.addWidget(self.empty_sub)
        ev.addSpacing(16)
        hair = QtWidgets.QFrame()
        hair.setFixedSize(500, 1)
        hair.setStyleSheet(f'background:{BORDER_SOFT};border:none;')
        ev.addWidget(hair, 0, Qt.AlignHCenter)
        ev.addSpacing(12)

        self.empty_steps = QtWidgets.QWidget()
        self.empty_steps.setFixedWidth(620)
        sh = QtWidgets.QHBoxLayout(self.empty_steps)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.setSpacing(24)
        for no, txt in (('01', '粘贴 ERP 色单'), ('02', '核对标准色候选'),
                        ('03', '勾选并复制文件')):
            cell = QtWidgets.QWidget()
            cv = QtWidgets.QVBoxLayout(cell)
            cv.setContentsMargins(0, 0, 0, 0)
            cv.setSpacing(4)
            n = QtWidgets.QLabel(no)
            n.setStyleSheet(f'color:{FAINT};font-family:{FONT_MONO};font-size:9px;')
            cv.addWidget(n)
            lab = QtWidgets.QLabel(txt)
            lab.setObjectName('emptyStep')
            cv.addWidget(lab)
            sh.addWidget(cell, 1)
        ev.addWidget(self.empty_steps, 0, Qt.AlignHCenter)
        ev.addSpacing(18)
        keyrow = QtWidgets.QWidget()
        kh = QtWidgets.QHBoxLayout(keyrow)
        kh.setContentsMargins(0, 0, 0, 0)
        kh.setSpacing(6)
        kh.addStretch(1)
        for cap, desc in (('Ctrl + V', '粘贴'), ('Ctrl + ↵', '查找')):
            c = QtWidgets.QLabel(cap)
            c.setObjectName('keyCap')
            kh.addWidget(c, 0, Qt.AlignVCenter)
            d = QtWidgets.QLabel(desc)
            d.setObjectName('panelHint')
            kh.addWidget(d, 0, Qt.AlignVCenter)
            kh.addSpacing(10)
        kh.addStretch(1)
        ev.addWidget(keyrow)
        ev.addStretch(1)
        self.empty_wrap = empty

        parsed = QtWidgets.QWidget()
        pv = QtWidgets.QVBoxLayout(parsed)
        pv.setContentsMargins(24, 24, 24, 24)
        pv.addStretch(1)
        self.parsed_num = QtWidgets.QLabel('18')
        self.parsed_num.setObjectName('parsedNum')
        self.parsed_num.setAlignment(Qt.AlignCenter)
        pv.addWidget(self.parsed_num)
        self.parsed_title = QtWidgets.QLabel('条色单已解析')
        self.parsed_title.setObjectName('emptyTitle')
        self.parsed_title.setAlignment(Qt.AlignCenter)
        pv.addWidget(self.parsed_title)
        pv.addSpacing(6)
        self.parsed_sub = QtWidgets.QLabel('SF3550 · 6 个颜色 · 测试表优先')
        self.parsed_sub.setObjectName('emptySub')
        self.parsed_sub.setAlignment(Qt.AlignCenter)
        pv.addWidget(self.parsed_sub)
        pv.addSpacing(12)
        self.parsed_meta = QtWidgets.QLabel('18 行 · 6 个颜色 · 正式表兜底')
        self.parsed_meta.setObjectName('panelHint')
        self.parsed_meta.setAlignment(Qt.AlignCenter)
        pv.addWidget(self.parsed_meta)
        pv.addSpacing(20)
        go_row = QtWidgets.QHBoxLayout()
        go_row.setSpacing(6)
        go_row.addStretch(1)
        cap = QtWidgets.QLabel('Ctrl + ↵')
        cap.setObjectName('keyCap')
        go_row.addWidget(cap, 0, Qt.AlignVCenter)
        self.parsed_go = QtWidgets.QPushButton('开始查找标准色')
        self.parsed_go.setObjectName('linkBtn')
        self.parsed_go.setCursor(Qt.PointingHandCursor)
        self.parsed_go.clicked.connect(self.request_search)
        go_row.addWidget(self.parsed_go, 0, Qt.AlignVCenter)
        go_row.addStretch(1)
        pv.addLayout(go_row)
        pv.addStretch(1)
        self.parsed_wrap = parsed
        self.table_stack.addWidget(parsed)
        self.table_stack.addWidget(empty)
        self.table_stack.setCurrentWidget(empty)
        v.addWidget(self.table_stack, 1)
        return panel

    # ---------------- Detail panel ----------------
    def _build_detail_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('panel')
        panel.setMinimumWidth(320)
        panel.setMaximumWidth(780)
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(20, 18, 20, 14)
        v.setSpacing(0)

        head = QtWidgets.QWidget()
        head.setFixedHeight(36)
        hh = QtWidgets.QHBoxLayout(head)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(6)
        t = QtWidgets.QLabel('记录详情')
        t.setObjectName('panelTitle')
        hh.addWidget(t, 0, Qt.AlignVCenter)
        self.d_seq = QtWidgets.QLabel('#—')
        self.d_seq.setStyleSheet(f'color:{FAINT};font-family:{FONT_MONO};font-size:10px;')
        hh.addWidget(self.d_seq, 0, Qt.AlignVCenter)
        hh.addStretch(1)
        self.fix_btn = QtWidgets.QPushButton('改条件')
        self.fix_btn.setFixedHeight(28)
        self.fix_btn.setMinimumWidth(62)
        self.fix_btn.setCursor(Qt.PointingHandCursor)
        self.fix_btn.setIcon(svg_icon('sliders', PRIMARY))
        self.fix_btn.setIconSize(QtCore.QSize(13, 13))
        self.fix_btn.setToolTip('修改当前条目的匹配条件')
        self.fix_btn.setEnabled(False)
        self.fix_btn.setStyleSheet(
            'QPushButton{background:transparent;color:#244CCB;border:none;'
            'border-radius:6px;padding:0 7px;font-size:11px;font-weight:500;}'
            'QPushButton:hover{background:#F2F5FF;color:#1F43B8;}'
            'QPushButton:pressed{background:#E8EEFF;}'
            'QPushButton:disabled{background:transparent;color:#A1A1AA;}')
        self.fix_btn.clicked.connect(self.open_fix_search)
        hh.addWidget(self.fix_btn, 0, Qt.AlignVCenter)
        sep = QtWidgets.QFrame()
        sep.setFixedSize(1, 16)
        sep.setStyleSheet(f'background:{BORDER};border:none;')
        hh.addWidget(sep, 0, Qt.AlignVCenter)
        close = QtWidgets.QPushButton()
        close.setObjectName('iconBtn')
        close.setFixedSize(28, 28)
        close.setIcon(svg_icon('x'))
        close.setIconSize(QtCore.QSize(14, 14))
        close.setCursor(Qt.PointingHandCursor)
        close.setToolTip('收起详情面板')
        close.clicked.connect(lambda: self.toggle_detail(False))
        hh.addWidget(close, 0, Qt.AlignVCenter)
        v.addWidget(head)
        v.addSpacing(10)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            'QScrollArea{background:transparent;border:none;}'
            'QScrollArea>QWidget>QWidget{background:transparent;}')
        inner = QtWidgets.QWidget()
        inner.setStyleSheet('background:transparent;')
        iv = QtWidgets.QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 4, 0)
        iv.setSpacing(0)
        scroll.setWidget(inner)
        v.addWidget(scroll, 1)

        box = QtWidgets.QFrame()
        box.setObjectName('previewBox')
        box.setMinimumHeight(180)
        box.setMaximumHeight(340)
        box.setFixedHeight(280)
        bl = QtWidgets.QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        self.d_preview = ClickLabel('选择一行查看大图')
        self.d_preview.setAlignment(Qt.AlignCenter)
        self.d_preview.setStyleSheet(
            f'color:{FAINT};font-size:11px;background:#F4F4F5;border:none;')
        self.d_preview.setCursor(Qt.PointingHandCursor)
        self.d_preview.setToolTip('点击打开大图预览')
        self.d_preview.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                     QtWidgets.QSizePolicy.Expanding)
        self.d_preview.clicked.connect(self.open_detail_preview)
        self._preview_pm = None
        bl.addWidget(self.d_preview)
        iv.addWidget(box)
        iv.addSpacing(12)

        kicker = QtWidgets.QHBoxLayout()
        kicker.setSpacing(8)
        k = QtWidgets.QLabel('STANDARD COLOR')
        k.setStyleSheet(f'color:{FAINT};font-family:{FONT_MONO};font-size:8.5px;')
        kicker.addWidget(k)
        kicker.addStretch(1)
        iv.addLayout(kicker)
        iv.addSpacing(5)

        self.d_title = QtWidgets.QLabel('未选择记录')
        self.d_title.setObjectName('detailTitle')
        self.d_title.setWordWrap(True)
        self.d_title.setMaximumHeight(34)
        self.d_title.hide()

        code_row = QtWidgets.QHBoxLayout()
        code_row.setSpacing(9)
        self.d_code_key = QtWidgets.QLabel('标准色号')
        self.d_code_key.setObjectName('detailMetaKey')
        self.d_code_key.hide()
        self.d_code = QtWidgets.QLabel('—')
        self.d_code.setObjectName('detailCode')
        self.d_code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.d_code.setMinimumWidth(0)
        self.d_code.setSizePolicy(
            QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        code_row.addWidget(self.d_code, 1, Qt.AlignBaseline)
        iv.addLayout(code_row)

        # 颜色名单独一行：28% 宽的详情栏放不下「色号 + 颜色名」同行，避免被裁掉。
        self.d_color = QtWidgets.QLabel('')
        self.d_color.setObjectName('detailColorName')
        self.d_color.setMinimumWidth(0)
        self.d_color.setWordWrap(True)
        self.d_color.setSizePolicy(
            QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        iv.addWidget(self.d_color, 0, Qt.AlignLeft)

        # 类型单独一行，避免 320px 详情栏把“表内色 · 未标标准”挤到右侧裁掉。
        type_row = QtWidgets.QHBoxLayout()
        type_row.setContentsMargins(0, 2, 0, 0)
        self.d_type = QtWidgets.QLabel('未找到')
        self.d_type.setStyleSheet(f'color:{MUTED};font-size:10.5px;background:transparent;')
        self.d_type.setWordWrap(True)
        type_row.addWidget(self.d_type, 0, Qt.AlignVCenter)
        type_row.addStretch(1)
        iv.addLayout(type_row)
        iv.addSpacing(6)

        self.d_unmarked_tip = QtWidgets.QLabel()
        self.d_unmarked_tip.setWordWrap(True)
        self.d_unmarked_tip.setTextFormat(Qt.RichText)
        self.d_unmarked_tip.setStyleSheet(
            'color:#92400E;font-size:10px;background:#FFFBEB;'
            'border:1px solid #FDE68A;border-radius:5px;padding:6px 8px;')
        self.d_unmarked_tip.hide()
        iv.addWidget(self.d_unmarked_tip)
        iv.addSpacing(6)

        self.d_fname = QtWidgets.QLabel('—')
        self.d_fname.setObjectName('detailFile')
        self.d_fname.setWordWrap(True)
        iv.addWidget(self.d_fname)
        iv.addSpacing(8)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        k1 = QtWidgets.QLabel('标准色号')
        k1.setObjectName('detailMetaKey')
        grid.addWidget(k1, 0, 0)
        k2 = QtWidgets.QLabel('图片品名')
        k2.setObjectName('detailMetaKey')
        grid.addWidget(k2, 0, 1)
        self.d_meta_code = QtWidgets.QLabel('—')
        self.d_meta_code.setObjectName('detailMetaVal')
        grid.addWidget(self.d_meta_code, 1, 0)
        self.d_meta_sku = QtWidgets.QLabel('—')
        self.d_meta_sku.setObjectName('detailMetaVal')
        grid.addWidget(self.d_meta_sku, 1, 1)
        k3 = QtWidgets.QLabel('来源')
        k3.setObjectName('detailMetaKey')
        grid.addWidget(k3, 2, 0, 1, 2)
        self.d_source = QtWidgets.QLabel('—')
        self.d_source.setObjectName('detailMetaVal')
        self.d_source.setWordWrap(True)
        grid.addWidget(self.d_source, 3, 0, 1, 2)
        k4 = QtWidgets.QLabel('文件目录')
        k4.setObjectName('detailMetaKey')
        grid.addWidget(k4, 4, 0, 1, 2)
        self.d_dir = QtWidgets.QLabel('—')
        self.d_dir.setObjectName('detailMetaVal')
        self.d_dir.setWordWrap(True)
        grid.addWidget(self.d_dir, 5, 0, 1, 2)
        self.d_file = QtWidgets.QLabel('—')
        self.d_file.hide()
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        iv.addLayout(grid)
        iv.addSpacing(12)

        self.cand_title = QtWidgets.QLabel('候选记录')
        self.cand_title.setObjectName('sectionLabel')
        iv.addWidget(self.cand_title)
        iv.addSpacing(4)
        self.cand_list = CandidateList()
        self.cand_list.setObjectName('candList')
        self.cand_list.setMinimumHeight(140)
        self.cand_list.setWordWrap(False)
        self.cand_list.itemClicked.connect(self.on_candidate_pick)
        iv.addWidget(self.cand_list, 1)

        btns = QtWidgets.QHBoxLayout()
        btns.setSpacing(2)
        self.prev_btn = QtWidgets.QPushButton()
        self.prev_btn.setObjectName('iconBtn')
        self.prev_btn.setFixedSize(28, 28)
        self.prev_btn.setIcon(svg_icon('chevron-left'))
        self.prev_btn.setIconSize(QtCore.QSize(14, 14))
        self.prev_btn.setToolTip('上一行')
        self.prev_btn.clicked.connect(lambda: self.step_row(-1))
        btns.addWidget(self.prev_btn)
        self.next_btn = QtWidgets.QPushButton()
        self.next_btn.setObjectName('iconBtn')
        self.next_btn.setFixedSize(28, 28)
        self.next_btn.setIcon(svg_icon('chevron-right'))
        self.next_btn.setIconSize(QtCore.QSize(14, 14))
        self.next_btn.setToolTip('下一行')
        self.next_btn.clicked.connect(lambda: self.step_row(1))
        btns.addWidget(self.next_btn)
        self.d_score = QtWidgets.QLabel('')
        self.d_score.setStyleSheet(f'color:{FAINT};font-size:10px;')
        btns.addWidget(self.d_score)
        btns.addStretch(1)
        self.lib_btn = QtWidgets.QPushButton('色库比对')
        self.lib_btn.setObjectName('ghost')
        self.lib_btn.setFixedHeight(26)
        self.lib_btn.setCursor(Qt.PointingHandCursor)
        self.lib_btn.setToolTip('打开钉钉产品标准色库对应分表，并尝试定位当前色号')
        self.lib_btn.clicked.connect(lambda: self.open_color_library())
        self.lib_btn.setEnabled(False)
        btns.addWidget(self.lib_btn, 0, Qt.AlignVCenter)
        iv.addSpacing(4)
        iv.addLayout(btns)
        return panel

    # ---------------- Footer / status ----------------
    def _build_footer(self):
        foot = QtWidgets.QFrame()
        foot.setObjectName('footer')
        foot.setFixedHeight(62)
        h = QtWidgets.QHBoxLayout(foot)
        h.setContentsMargins(22, 12, 22, 12)
        h.setSpacing(8)
        lab = QtWidgets.QLabel('保存到')
        lab.setObjectName('sectionLabel')
        h.addWidget(lab, 0, Qt.AlignVCenter)

        self.dest_edit = QtWidgets.QLineEdit()
        self.dest_edit.setObjectName('destEdit')
        self.dest_edit.setPlaceholderText('选择本地文件夹，例如 D:\\标准色打包')
        self.dest_edit.setFixedHeight(36)
        h.addWidget(self.dest_edit, 1)

        browse = QtWidgets.QPushButton('更改')
        browse.setObjectName('ghost')
        browse.setFixedHeight(32)
        browse.setCursor(Qt.PointingHandCursor)
        browse.setIcon(svg_icon('folder'))
        browse.setIconSize(QtCore.QSize(14, 14))
        browse.setToolTip('更换保存目录')
        browse.clicked.connect(self.pick_dest)
        h.addWidget(browse)

        h.addSpacing(6)
        self.manifest_chk = base.CheckMark()
        self.manifest_chk.setObjectName('footerCheck')
        self.manifest_chk.setChecked(True)
        self.manifest_chk.setToolTip('复制完成后生成「标准色清单.csv」')
        h.addWidget(self.manifest_chk, 0, Qt.AlignVCenter)
        mlab = QtWidgets.QLabel('清单 CSV')
        mlab.setObjectName('meta')
        h.addWidget(mlab)

        h.addSpacing(10)
        self.copy_btn = QtWidgets.QPushButton('复制已选 0')
        self.copy_btn.setObjectName('primary')
        self.copy_btn.setFixedHeight(38)
        self.copy_btn.setMinimumWidth(154)
        self.copy_btn.setEnabled(False)
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.setIcon(svg_icon('copy', '#FFFFFF'))
        self.copy_btn.setIconSize(QtCore.QSize(15, 15))
        self.copy_btn.clicked.connect(self.do_copy)
        h.addWidget(self.copy_btn)
        return foot

    def _build_sync_banner(self):
        bar = QtWidgets.QFrame()
        bar.setObjectName('syncBanner')
        bar.setFixedHeight(42)
        bar.hide()
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(20, 0, 16, 0)
        h.setSpacing(8)
        ic = QtWidgets.QLabel()
        ic.setFixedSize(18, 18)
        ic.setPixmap(svg_pixmap('alert', 16, WARN))
        ic.setStyleSheet('background:transparent;')
        h.addWidget(ic, 0, Qt.AlignVCenter)
        self.sync_banner_text = QtWidgets.QLabel('图片下载被拦截，缩略图可能无法显示')
        self.sync_banner_text.setStyleSheet(
            f'color:{WARN};font-size:11.5px;font-weight:500;background:transparent;')
        h.addWidget(self.sync_banner_text, 0, Qt.AlignVCenter)
        self.sync_banner_hint = QtWidgets.QLabel('· 重新同步钉钉后恢复')
        self.sync_banner_hint.setStyleSheet(
            f'color:{MUTED};font-size:10.5px;background:transparent;')
        h.addWidget(self.sync_banner_hint, 0, Qt.AlignVCenter)
        h.addStretch(1)
        btn = QtWidgets.QPushButton('重新同步钉钉')
        btn.setObjectName('syncBannerBtn')
        btn.setFixedHeight(26)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setIcon(svg_icon('refresh', WARN))
        btn.setIconSize(QtCore.QSize(13, 13))
        btn.clicked.connect(self.sync_dingtalk)
        h.addWidget(btn, 0, Qt.AlignVCenter)
        return bar

    def _build_statusbar(self):
        bar = QtWidgets.QFrame()
        bar.setObjectName('statusbar')
        bar.setFixedHeight(29)
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(22, 0, 22, 0)
        h.setSpacing(10)
        self.status = QtWidgets.QLabel('等待输入色单')
        self.status.setObjectName('statusText')
        h.addWidget(self.status, 1)
        self.prog = QtWidgets.QProgressBar()
        self.prog.setFixedSize(110, 2)
        self.prog.setTextVisible(False)
        self.prog.hide()
        h.addWidget(self.prog, 0, Qt.AlignVCenter)
        self.download_chip = QtWidgets.QPushButton('● 图片下载 点此检测')
        self.download_chip.setObjectName('health')
        self.download_chip.setCursor(Qt.PointingHandCursor)
        self.download_chip.setFlat(True)
        self.download_chip.setFixedHeight(22)
        self.download_chip.setToolTip('点此实测一张钉钉图片；不可下载时会提示同步钉钉')
        self.download_chip.clicked.connect(lambda: self.check_download_status(True))
        h.addWidget(self.download_chip, 0, Qt.AlignVCenter)
        self.status_right = QtWidgets.QLabel('只读复制 · 源文件不改动')
        self.status_right.setObjectName('statusRight')
        h.addWidget(self.status_right)
        return bar

    # ---------------- Table rows ----------------
    def _clear_rows(self):
        self.table.clearContents()
        self.table.setRowCount(0)
        self.rows = []

    def _make_row(self, i, row):
        self.table.setRowCount(i + 1)
        self.table.setRowHeight(i, 74)
        for c in range(8):
            item = QtWidgets.QTableWidgetItem('')
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(i, c, item)
        host = QtWidgets.QWidget()
        host.setStyleSheet('background:transparent;')
        hl = QtWidgets.QHBoxLayout(host)
        hl.setContentsMargins(10, 0, 0, 0)
        chk = base.CheckMark()
        auto = bool(row.cands) and (len(row.cands) == 1 or row.cands[0][0] >= 150) \
            and not same_code_color_mismatch(row.current, row.req)
        chk.setChecked(auto)
        chk.setEnabled(bool(row.cands))
        row.checked = auto
        chk.toggled.connect(lambda checked, r=row: self._on_row_check(r, checked))
        hl.addWidget(chk, 0, Qt.AlignVCenter)
        self.table.setCellWidget(i, 0, host)

        num = QtWidgets.QLabel(f'{i + 1:02d}')
        num.setAlignment(Qt.AlignCenter)
        num.setStyleSheet(f'color:{FAINT};font-family:{FONT_MONO};font-size:9.5px;')
        self.table.setCellWidget(i, 1, num)

        thumb = ClickLabel()
        thumb.setFixedSize(46, 56)
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setCursor(Qt.PointingHandCursor)
        thumb.setToolTip('点击查看大图')
        thumb.clicked.connect(lambda r=row: self.open_preview_for(r))
        wrap = QtWidgets.QWidget()
        wrap.setStyleSheet('background:transparent;')
        wl = QtWidgets.QHBoxLayout(wrap)
        wl.setContentsMargins(10, 7, 8, 7)
        wl.addWidget(thumb)
        self.table.setCellWidget(i, 2, wrap)

        text_host = QtWidgets.QWidget()
        text_host.setStyleSheet('background:transparent;')
        tv = QtWidgets.QVBoxLayout(text_host)
        tv.setContentsMargins(0, 9, 8, 9)
        tv.setSpacing(2)
        title = QtWidgets.QLabel()
        title.setWordWrap(True)
        title.setTextFormat(Qt.PlainText)
        title.setStyleSheet(f'color:{TEXT};font-size:12.5px;font-weight:500;background:transparent;')
        tv.addWidget(title)
        sub = ElideLabel()
        sub.setStyleSheet(f'color:{MUTED};font-size:10.5px;background:transparent;')
        tv.addWidget(sub)
        self.table.setCellWidget(i, 3, text_host)

        code_host = QtWidgets.QWidget()
        code_host.setStyleSheet('background:transparent;')
        cv = QtWidgets.QHBoxLayout(code_host)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        code = QtWidgets.QLabel()
        code.setAlignment(Qt.AlignCenter)
        code.setWordWrap(True)
        code.setMinimumWidth(0)
        code.setStyleSheet(f'color:#3F3F46;font-family:{FONT_MONO};font-size:11px;'
                           'background:transparent;')
        cv.addStretch(1)
        cv.addWidget(code, 0, Qt.AlignCenter)
        cv.addStretch(1)
        self.table.setCellWidget(i, 4, code_host)

        bars = ConfidenceBars()
        lvl_lbl = QtWidgets.QLabel()
        lvl_lbl.setStyleSheet(f'color:{MUTED};font-size:9px;background:transparent;')
        mw = QtWidgets.QWidget()
        mw.setStyleSheet('background:transparent;')
        ml = QtWidgets.QHBoxLayout(mw)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(4)
        ml.addStretch(1)
        ml.addWidget(bars, 0, Qt.AlignVCenter)
        ml.addWidget(lvl_lbl, 0, Qt.AlignVCenter)
        ml.addStretch(1)
        self.table.setCellWidget(i, 5, mw)

        type_cell = TypeCell()
        tw = QtWidgets.QWidget()
        tw.setStyleSheet('background:transparent;')
        tl = QtWidgets.QHBoxLayout(tw)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(type_cell)
        self.table.setCellWidget(i, 6, tw)

        src_host = QtWidgets.QWidget()
        src_host.setStyleSheet('background:transparent;')
        sv = QtWidgets.QVBoxLayout(src_host)
        sv.setContentsMargins(0, 10, 6, 10)
        sv.setSpacing(1)
        src = QtWidgets.QLabel()
        src.setWordWrap(True)
        src.setTextFormat(Qt.PlainText)
        src.setStyleSheet('color:#3F3F46;font-size:10.5px;background:transparent;')
        sv.addWidget(src)
        cnt = QtWidgets.QLabel()
        cnt.setStyleSheet(f'color:{FAINT};font-size:9.5px;background:transparent;')
        sv.addWidget(cnt)
        self.table.setCellWidget(i, 7, src_host)

        row.widgets = dict(chk=chk, thumb=thumb, title=title, sub=sub, code=code,
                           bars=bars, lvl=lvl_lbl, type_cell=type_cell, src=src, cnt=cnt)
        self.fill_row(row)

    def _thumb_pixmap(self, path, w=46, h=56):
        if not path:
            return None
        pm = QtGui.QPixmap(path)
        if pm.isNull():
            return None
        return pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def fill_row(self, row):
        w = row.widgets
        if not w:
            return
        rec = row.current
        w['title'].setText(row.req.display)
        w['title'].setToolTip(row.req.display)
        if rec:
            product = (rec.get('_product') or core.product_label(rec) or '').strip()
            maker = (core.record_maker(rec) or '').strip()
            fabric_name = (core.record_fabric_name(rec) or '').strip()
            parts = []
            if product:
                parts.append(f'品名 {product}')
            if maker:
                parts.append(f'厂家 {maker}')
            if fabric_name and fabric_name != product:
                parts.append(f'面料 {fabric_name}')
            if parts:
                w['sub'].setText(' · '.join(parts))
                w['sub'].setToolTip(
                    '\n'.join([
                        f'品名 {product or "未标"}',
                        f'厂家 {maker or "未标"}',
                        f'面料 {fabric_name or "未标"}',
                        f'色号 {std_label_for(row.req) or "—"}',
                        f'图片记录 {rec.get("fname") or ""}',
                    ]))
            else:
                w['sub'].setText('品名 未标 · 见图片记录')
                w['sub'].setToolTip(
                    '这张图片记录本身没有写产品品名；没有套用色单文字。\n'
                    + (rec.get('fname') or ''))
        else:
            # 没找到标准卡也必须显示色单自己的面料品名，不能显示「品名 —」。
            name_txt = (getattr(row.req, 'fabric_name', '') or
                        row.req.code or row.req.brand or '').strip()
            if self.test_only_chk.isChecked():
                w['sub'].setText(
                    f'品名 {name_txt or "—"} · 测试表无（严格）')
                w['sub'].setToolTip(
                    f'色单面料品名：{name_txt or "未识别"}\n'
                    '严格模式只查测试表，不跨表、不套用色单品名。\n'
                    '测试表确实没有时，取消「只查测试表」再重查其他表。')
            else:
                w['sub'].setText(
                    f'品名 {name_txt or "—"} · 测试表无标准卡')
                w['sub'].setToolTip(
                    f'色单面料品名：{name_txt or "未识别"}\n'
                    '测试表没有这张标准卡；已按兜底规则查过其他表，仍没有可用标准色。')
                code_txt = name_txt or '—'
                kind = '品名' if name_txt else '底布'
                w['sub'].setText(f'{kind} {code_txt} · 未找到')
                w['sub'].setToolTip(row.req.raw)
        std = std_label_for(row.req) or '—'
        w['code'].setText(std or '—')
        self._style_code(w['code'], 'plain')
        w['code'].setToolTip(row.req.raw)
        if not rec:
            w['thumb'].setPixmap(QtGui.QPixmap())
            w['thumb'].setText('无图')
            w['thumb'].setStyleSheet(f'background:#FAFAFA;border:none;'
                                     f'color:{FAINT};font-size:9px;')
            w['bars'].set_level('无')
            w['bars'].setToolTip('没有匹配到标准色卡，不显示置信度')
            w['lvl'].setText('—')
            w['lvl'].setStyleSheet(f'color:{FAINT};font-size:9px;background:transparent;')
            w['type_cell'].set_kind(
                '测试表无' if self.test_only_chk.isChecked() else '未找到',
                DANGER, strong=True)
            w['src'].setText('测试表' if self.test_only_chk.isChecked() else
                             ('钉钉 / 共享盘' if self.use_shared else '钉钉'))
            w['cnt'].setText('严格模式 · 不跨表' if self.test_only_chk.isChecked() else '无可复制图')
            return
        pm = self._thumb_pixmap(rec.get('thumb') or rec.get('path'))
        if pm is None:
            w['thumb'].setPixmap(QtGui.QPixmap())
            w['thumb'].setText('读取失败')
            w['thumb'].setStyleSheet(f'background:#FAFAFA;border:none;'
                                     f'color:{DANGER};font-size:9px;')
        else:
            w['thumb'].setText('')
            w['thumb'].setPixmap(pm)
            w['thumb'].setStyleSheet('background:#F4F4F5;border:none;')
        score = row_score(row)
        test_std = rec.get('src') == 'dd' and core.is_test_table_standard(rec, row.req)
        lvl = '高' if test_std else core.confidence(score)[0]
        w['bars'].set_level(lvl)
        w['bars'].setToolTip(
            '测试表标准色卡 · 色号/厂家/面料已对上' if test_std
            else f'匹配置信度 {lvl} · {score} 分')
        w['lvl'].setText(lvl)
        lvl_color = {'高': SUCCESS, '中': WARN}.get(lvl, DANGER)
        w['lvl'].setStyleSheet(
            f'color:{lvl_color};font-size:9px;background:transparent;')
        is_dd = rec.get('src') == 'dd'
        test_std = is_dd and core.is_test_table_standard(rec, row.req)
        is_std = is_dd and core.is_standard_record(rec)
        mismatch = is_dd and same_code_color_mismatch(rec, row.req)
        unmarked = is_dd and not is_std and std_unmarked_evidence(rec, row.req)
        if is_std and not mismatch:
            self._style_code(w['code'], 'std')
            w['type_cell'].set_kind('标准色', SUCCESS, strong=True, tag=True)
        elif mismatch:
            self._style_code(w['code'], 'warn')
            w['type_cell'].set_kind('同码异色', WARN, strong=True, tag=True)
            w['type_cell'].setToolTip('表里有这个色号，但没有当前颜色的图；候选颜色不是色单颜色')
        elif unmarked:
            self._style_code(w['code'], 'warn')
            w['type_cell'].set_kind('表内未标', WARN, strong=True, tag=True)
            w['type_cell'].setToolTip('表里已有这张同色图，也写着该标准色号，但未勾选「标准色」')
        else:
            self._style_code(w['code'], 'plain')
            if is_dd:
                w['type_cell'].set_kind('无标准色', MUTED)
            else:
                w['type_cell'].set_kind('共享盘', MUTED)
        n = len(row.cands)
        if is_dd:
            w['src'].setText('钉钉')
            second = short_sheet(rec.get('sheet') or '') or '色库'
        else:
            w['src'].setText('共享盘')
            second = '只读兜底'
        if n > 1:
            second += f' · {n} 候选'
        w['cnt'].setText(second)
        w['src'].setToolTip(rec.get('folder') or '')

    _CODE_STYLES = {
        'plain': ('#3F3F46', 'transparent', 400, 11.0, '0px'),
        'std': ('#0B6B47', '#EFF9F4', 600, 13.0, '2px 7px'),
        'warn': ('#B45309', '#FFF7ED', 600, 12.0, '2px 6px'),
    }

    def _style_code(self, lab, kind='plain'):
        """标准色号单元格：完整显示是硬要求。

        组合色号（条纹CA066&CA079&CA105&CA184&CA097）优先单行；
        超长时逐级收字号，只有极端长度才允许换行，绝不省略、绝不截断。
        """
        txt = lab.text() or ''
        color, bg, weight, size, pad = self._CODE_STYLES.get(
            kind, self._CODE_STYLES['plain'])
        limit = 232 if kind != 'plain' else 200
        sizes = [size]
        s = size
        while s > 9.0:
            s -= 0.5
            sizes.append(s)
        chosen = sizes[-1]
        for s in sizes:
            font = QtGui.QFont()
            font.setFamilies(['Cascadia Mono', 'Consolas', 'Microsoft YaHei UI'])
            font.setPixelSize(max(9, int(round(s))))
            if QtGui.QFontMetrics(font).horizontalAdvance(txt) <= limit:
                chosen = s
                break
        lab.setStyleSheet(
            f'color:{color};font-family:{FONT_MONO};font-size:{chosen:g}px;'
            f'font-weight:{weight};background:{bg};border-radius:3px;'
            f'padding:{pad};')
        lab.ensurePolished()
        try:
            need = QtGui.QFontMetrics(lab.font()).horizontalAdvance(txt)
        except Exception:
            need = 0
        # 单行优先；只有极端长（>300 列宽）才允许折行，且折行同样是完整显示。
        lab.setWordWrap(bool(need and need + 22 > 300))
        lab.setProperty('needW', max(int(need), 40))

    def _fit_code_column(self):
        """标准色号列按内容量宽：组合色号（条纹C026&C402）完整显示，不截断。"""
        need = 0
        for row in self.rows:
            w = getattr(row, 'widgets', None)
            if not w or 'code' not in w:
                continue
            need = max(need, int(w['code'].property('needW') or 0))
        width = max(118, min(300, int(need) + 24))
        if self.table.columnWidth(4) != width:
            self.table.setColumnWidth(4, width)

    def refresh_row(self, idx):
        if 0 <= idx < len(self.rows):
            self.fill_row(self.rows[idx])

    def _on_row_check(self, row, checked):
        row.checked = bool(checked)
        self.update_selection()

    def current_row(self):
        r = self.table.currentRow()
        return self.rows[r] if 0 <= r < len(self.rows) else None

    def on_table_current(self, cur_row, cur_col, prev_row, prev_col):
        self._paint_row_selection()
        if 0 <= cur_row < len(self.rows):
            self.refresh_detail()

    def _paint_row_selection(self):
        cur = self.table.currentRow()
        for i in range(self.table.rowCount()):
            color = QtGui.QColor(SELECTED) if i == cur else QtGui.QColor(PANEL)
            for c in range(self.table.columnCount()):
                item = self.table.item(i, c)
                if item:
                    item.setBackground(color)

    def on_table_double(self, index):
        if 0 <= index.row() < len(self.rows):
            self.open_preview_for(self.rows[index.row()])

    def open_preview_for(self, row):
        if row.current:
            base.PreviewDialog(row.current, row.req.display, self).exec()

    def open_detail_preview(self):
        row = self.current_row()
        if row and row.current:
            self.open_preview_for(row)

    # ---------------- Detail refresh ----------------
    def _fit_detail_code(self):
        """详情里的标准色号大字：超长组合色号自动收字号，完整显示不截断。"""
        lab = getattr(self, 'd_code', None)
        if lab is None:
            return
        txt = lab.text() or ''
        panel_w = self.detail_panel.width() if getattr(self, 'detail_panel', None) else 0
        avail = panel_w - 100 if panel_w else 320
        if lab.width() > 80:
            avail = min(avail, lab.width())
        # 颜色名已单独成行，色号可用整行宽度。
        avail = max(140, avail)
        size = 9
        for s in (26, 24, 22, 20, 18, 16, 15, 14, 13, 12, 11, 10, 9):
            f = QtGui.QFont()
            f.setFamilies(['Cascadia Mono', 'Consolas', 'Microsoft YaHei UI'])
            f.setPixelSize(s)
            f.setBold(True)
            if QtGui.QFontMetrics(f).horizontalAdvance(txt) <= avail - 4:
                size = s
                break
        lab.setStyleSheet(
            f'color:{TEXT};font-family:"Cascadia Mono", "Consolas", "Microsoft YaHei UI";'
            f'font-size:{size}px;font-weight:700;background:transparent;')

    def _fit_detail_title(self):
        """详情大标题按可用宽度自动收字号，长品名 / 组合色号不被截断。"""
        lab = getattr(self, 'd_title', None)
        if lab is None:
            return
        txt = lab.text() or ''
        panel_w = self.detail_panel.width() if getattr(self, 'detail_panel', None) else 0
        avail = panel_w - 56 if panel_w else 320
        if lab.width() > 80:
            avail = min(avail, lab.width())
        avail = max(180, avail)
        size = 14
        for s in (25, 22, 20, 18, 16, 14):
            f = QtGui.QFont()
            f.setFamilies(['Microsoft YaHei UI'])
            f.setPixelSize(s)
            f.setBold(True)
            if QtGui.QFontMetrics(f).horizontalAdvance(txt) <= avail:
                size = s
                break
        lab.setMaximumHeight(int(size * 2.6))
        lab.setStyleSheet(
            f'color:{TEXT};font-family:"Microsoft YaHei UI";font-size:{size}px;'
            'font-weight:700;background:transparent;')

    def _rescale_preview(self):
        """大图始终等比缩放填满预览框：不拉伸、不裁切。"""
        lab = getattr(self, 'd_preview', None)
        pm = getattr(self, '_preview_pm', None)
        if lab is None or pm is None or pm.isNull():
            return
        w = max(80, lab.width() - 2)
        h = max(80, lab.height() - 2)
        lab.setPixmap(pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lab.setText('')

    def refresh_detail(self, keep_candidate=False):
        row = self.current_row()
        cur_idx = self.table.currentRow()
        self.d_seq.setText(f'#{cur_idx + 1:02d}' if cur_idx >= 0 else '#—')
        if not row:
            self._preview_pm = None
            self.d_title.setText('未选择记录')
            self.d_code.setText('—')
            self.d_color.setText('')
            self.d_meta_code.setText('—')
            self.d_meta_sku.setText('—')
            self.d_fname.setText('—')
            self.d_preview.setPixmap(QtGui.QPixmap())
            self.d_preview.setText('选择一行查看大图')
            self.d_source.setText('—')
            self.d_dir.setText('—')
            self.d_type.setText('未找到')
            self.d_type.setStyleSheet(f'color:{MUTED};font-size:10.5px;background:transparent;')
            self.d_unmarked_tip.hide()
            self.d_score.setText('')
            self.cand_title.setText('候选记录')
            self.cand_list.clear()
            self.fix_btn.setEnabled(False)
            self.lib_btn.setEnabled(False)
            return

        self.cand_list.blockSignals(True)
        self.cand_list.clear()
        for score, r in row.cands:
            item = QtWidgets.QListWidgetItem()
            item.setToolTip(r.get('fname') or '')
            item.setData(Qt.UserRole, core.rec_key(r))
            item.setSizeHint(QtCore.QSize(0, 44))
            self.cand_list.addItem(item)
            self.cand_list.setItemWidget(item, self._candidate_widget(score, r))
        self.cand_list.blockSignals(False)

        rec = row.current
        std = std_label_for(row.req) or '—'
        self.d_code.setText(std or '—')
        self.d_code.setToolTip(std or '')
        self._fit_detail_code()
        self.d_meta_code.setText(std or '—')
        product = (rec.get('_product') or core.product_label(rec) or '').strip() if rec else ''
        self.d_meta_sku.setText(product or '未标品名')
        if rec:
            self.d_title.setText(product or '未标品名 · 见图片记录')
            self.d_title.setToolTip(
                (product + '\n' if product else '该图片记录没有写产品品名。\n') +
                (rec.get('fname') or ''))
        else:
            self.d_title.setText(row.req.display)
        self._fit_detail_title()
        self._fit_detail_code()
        # 首帧布局尚未定型时再算一次，避免用旧的宽度做判断。
        QtCore.QTimer.singleShot(0, self._fit_detail_title)
        QtCore.QTimer.singleShot(0, self._fit_detail_code)
        self.fix_btn.setEnabled(True)
        self.lib_btn.setEnabled(bool(rec or row.cands))
        if not rec:
            self._preview_pm = None
            self.d_preview.setPixmap(QtGui.QPixmap())
            self.d_preview.setText('该行未匹配到图片\n可点「改条件」再搜')
            self.d_color.setText('')
            self.d_fname.setText('未匹配到图片')
            self.d_type.setText(
                f'<span style="color:{DANGER}">●</span> '
                + ('测试表无（严格）' if self.test_only_chk.isChecked() else '未找到'))
            self.d_type.setStyleSheet(f'color:{DANGER};font-size:10.5px;background:transparent;')
            self.d_source.setText(
                '严格模式：只查测试表，其他表未查；测试表确实没有时再取消勾选'
                if self.test_only_chk.isChecked()
                else ('钉钉 / 共享盘均未匹配' if self.use_shared else '钉钉未匹配；共享盘关闭'))
            self.d_dir.setText('—')
            self.d_unmarked_tip.hide()
            self.d_score.setText('')
            self.cand_title.setText('候选记录 · 0')
            return

        pm = QtGui.QPixmap(rec.get('path') or rec.get('thumb') or '')
        if pm.isNull():
            self._preview_pm = None
            self.d_preview.setPixmap(QtGui.QPixmap())
            self.d_preview.setText('图片读取失败\n' + (rec.get('fname') or ''))
        else:
            self._preview_pm = pm
            self._rescale_preview()

        is_dd = rec.get('src') == 'dd'
        test_std = is_dd and core.is_test_table_standard(rec, row.req)
        is_std = is_dd and core.is_standard_record(rec)
        mismatch = is_dd and same_code_color_mismatch(rec, row.req)
        unmarked = is_dd and not is_std and std_unmarked_evidence(rec, row.req)
        color_name = rec_color_label(rec)
        self.d_color.setText(color_name if color_name and color_name != std else '')
        self.d_fname.setText(rec.get('fname') or '—')
        self.d_fname.setToolTip(rec.get('fname') or '')
        if is_std and not mismatch:
            self.d_type.setText(f'<span style="color:{SUCCESS}">●</span> 标准色')
            self.d_type.setStyleSheet(f'color:{TEXT};font-size:10.5px;background:transparent;')
        elif mismatch:
            self.d_type.setText(f'<span style="color:{WARN}">●</span> 同码异色')
            self.d_type.setStyleSheet(f'color:{WARN};font-size:10.5px;background:transparent;')
            self.d_unmarked_tip.setText(
                '<b>同码异色提醒</b>　表里有这个色号，但没有当前颜色的图；'
                '当前候选颜色和色单不一致。<br>'
                '<span style="color:#B45309">请点「改条件」换颜色，'
                '或确认表格是否漏了这张标准图。</span>')
            self.d_unmarked_tip.show()
        elif unmarked:
            self.d_type.setText(f'<span style="color:{WARN}">●</span> 表内色 · 未标标准')
            self.d_type.setStyleSheet(f'color:{WARN};font-size:10.5px;background:transparent;')
            self.d_unmarked_tip.setText(
                '<b>表内未标提醒</b>　表里已有这张同色图，也写着该标准色号，'
                '但钉钉表没有勾选「标准色」。<br>'
                '<span style="color:#B45309">使用前请以正式标准色为准，'
                '或到表格里补勾标准色。</span>')
            self.d_unmarked_tip.show()
        elif is_dd:
            self.d_type.setText(f'<span style="color:{MUTED}">●</span> 无标准色')
            self.d_type.setStyleSheet(f'color:{MUTED};font-size:10.5px;background:transparent;')
        else:
            self.d_type.setText(f'<span style="color:{MUTED}">●</span> 共享盘')
            self.d_type.setStyleSheet(f'color:{MUTED};font-size:10.5px;background:transparent;')
        if not (unmarked or mismatch):
            self.d_unmarked_tip.hide()
        maker = (core.record_maker(rec) or '').strip()
        fabric_name = (core.record_fabric_name(rec) or '').strip()
        if is_dd:
            src = '钉钉 · ' + dd.sheet_label(rec.get('sheet') or '')
            if rec.get('sheet_id'):
                src += f'<br><span style="color:{FAINT}">{rec.get("sheet_id")}</span>'
            if maker:
                src += f'<br><span style="color:{FAINT}">厂家 {maker}</span>'
            if fabric_name:
                src += f'<br><span style="color:{FAINT}">面料品名 {fabric_name}</span>'
        else:
            src = '共享盘 · 只读兜底'
        self.d_source.setText(src)
        folder = rec.get('folder') or '—'
        self.d_dir.setText(folder)
        self.d_dir.setToolTip(folder)
        score = row_score(row)
        hit_i = next((i for i, (s, r) in enumerate(row.cands)
                      if core.rec_key(r) == core.rec_key(rec)), 0)
        if test_std:
            self.d_score.setText(f'测试表标准色卡 · 置信 高 · {hit_i + 1}/{len(row.cands)}')
        else:
            self.d_score.setText(f'匹配度 {score} · {hit_i + 1}/{len(row.cands)}')
        self.cand_title.setText(f'候选记录 · {len(row.cands)}')
        for i in range(self.cand_list.count()):
            if self.cand_list.item(i).data(Qt.UserRole) == core.rec_key(rec):
                self.cand_list.setCurrentRow(i)
                break

    def _candidate_widget(self, score, rec):
        host = QtWidgets.QWidget()
        host.setAttribute(Qt.WA_TransparentForMouseEvents)
        h = QtWidgets.QHBoxLayout(host)
        h.setContentsMargins(6, 4, 8, 4)
        h.setSpacing(7)
        thumb = QtWidgets.QLabel()
        thumb.setFixedSize(28, 34)
        pm = self._thumb_pixmap(rec.get('thumb') or rec.get('path'), 28, 34)
        if pm is None:
            thumb.setText('无图')
            thumb.setAlignment(Qt.AlignCenter)
            thumb.setStyleSheet(f'color:{FAINT};font-size:8px;background:#F4F4F5;')
        else:
            thumb.setPixmap(pm)
            thumb.setStyleSheet('background:#F4F4F5;')
        h.addWidget(thumb, 0, Qt.AlignVCenter)

        v = QtWidgets.QVBoxLayout()
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        code = (rec.get('std_code') or rec.get('code') or '—').strip()
        name = rec_color_label(rec)
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(4)
        is_std = rec.get('src') == 'dd' and core.is_standard_record(rec)
        if is_std:
            dot = QtWidgets.QLabel('●')
            dot.setStyleSheet(f'color:{SUCCESS};font-size:7px;')
            top.addWidget(dot)
        c = QtWidgets.QLabel(code)
        c.setStyleSheet(f'color:{TEXT};font-family:{FONT_MONO};font-size:10.5px;')
        top.addWidget(c)
        if name and name != code:
            n = QtWidgets.QLabel(name)
            n.setStyleSheet(f'color:{MUTED};font-size:9.5px;')
            top.addWidget(n)
        top.addStretch(1)
        v.addLayout(top)
        sub = QtWidgets.QLabel(
            ('标准色 · ' if is_std else ('钉钉 · ' if rec.get('src') == 'dd' else '共享盘 · '))
            + (short_sheet(rec.get('sheet') or '') or '色库'))
        sub.setStyleSheet(f'color:{FAINT};font-size:8.5px;')
        v.addWidget(sub)
        h.addLayout(v, 1)
        sc = QtWidgets.QLabel(str(score))
        sc.setStyleSheet(f'color:{FAINT};font-family:{FONT_MONO};font-size:9px;')
        h.addWidget(sc, 0, Qt.AlignVCenter)
        return host

    def on_candidate_pick(self, item):
        row = self.current_row()
        if not row:
            return
        key = item.data(Qt.UserRole)
        hit = next((r for s, r in row.cands if core.rec_key(r) == key), None)
        if not hit:
            return
        row.current = hit
        self.fill_row(row)
        self._fit_code_column()
        self.refresh_detail(keep_candidate=True)
        self.update_selection()

    def step_row(self, delta):
        r = self.table.currentRow()
        n = len(self.rows)
        if not n:
            return
        target = max(0, min(n - 1, (r if r >= 0 else 0) + delta))
        self.table.setCurrentCell(target, 3)
        self.table.scrollToItem(self.table.item(target, 3) or
                                self.table.item(target, 0),
                                QtWidgets.QAbstractItemView.PositionAtCenter)

    def open_fix_search(self):
        row = self.current_row()
        if not row:
            return
        dlg = base.FixSearchDialog(row, self)
        dlg.exec()

    def toggle_detail(self, on=None):
        self._detail_pinned = True
        if on is None:
            on = not self.detail_panel.isVisible()
        self._apply_detail(on)

    def _apply_detail(self, on, ratio=None):
        """右侧详情占下方区域约 28%；收起后匹配结果自动铺满。"""
        total = sum(self.body.sizes()) or self.body.width()
        if total <= 0:
            total = max(self.width(), 1200)
        if on:
            self.detail_panel.show()
            if ratio is None:
                ratio = getattr(self, '_detail_ratio', 0) or 0.28
            d = max(340, min(int(total * ratio), 760))
            self.body.setSizes([max(520, total - d - 1), d])
            self.detail_toggle.setText('收起详情')
            self.detail_toggle.setToolTip('收起图片详情，匹配结果自动铺满下方区域')
        else:
            self.detail_toggle.setText('详情')
            self.detail_toggle.setToolTip('展开图片详情（约占下方区域 28%）')
            self.detail_panel.hide()
            self.body.setSizes([max(560, total - 1), 0])
        self._detail_visible = bool(on)

    def _apply_vsplit_ratio(self):
        """按记忆的比例分配色单输入区高度（默认 25%，可拖动）。"""
        if getattr(self, '_applying_split', False) or getattr(self, '_input_collapsed', False):
            return
        h = self.vsplit.height()
        if h <= 0:
            return
        r = max(0.15, min(0.45, float(getattr(self, '_vsplit_ratio', 0.25) or 0.25)))
        top = int(h * r)
        try:
            top = max(top, self.input_panel.minimumSizeHint().height())
        except Exception:
            pass
        top = max(140, min(top, h - 220))
        self._applying_split = True
        self.vsplit.setSizes([top, h - top])
        self._applying_split = False

    def _on_vsplit_moved(self, pos, index):
        if getattr(self, '_applying_split', False):
            return
        sizes = self.vsplit.sizes()
        total = sum(sizes) or 1
        if len(sizes) == 2 and sizes[0] > 0:
            self._vsplit_ratio = max(0.12, min(0.55, sizes[0] / total))

    def _on_body_moved(self, pos, index):
        """用户拖动结果/详情分隔条后，记住比例，窗口缩放时不再跳回默认值。"""
        try:
            sizes = self.body.sizes()
            total = sum(sizes) or 1
            if len(sizes) == 2 and sizes[1] > 0:
                self._detail_ratio = max(0.18, min(0.45, sizes[1] / total))
        except Exception:
            pass

    def _adapt_layout(self):
        if not hasattr(self, 'detail_panel'):
            return
        try:
            # 空态插图 / 步骤条按结果区实际高度取舍，矮窗口优先保证不裁切。
            h = self.center_panel.height()
            if hasattr(self, 'empty_steps'):
                self.empty_steps.setVisible(h >= 360)
            if hasattr(self, 'empty_art'):
                self.empty_art.setVisible(h >= 300)
        except Exception:
            pass
        if not getattr(self, '_split_inited', False):
            self._split_inited = True
            try:
                self.body.splitterMoved.connect(self._on_body_moved)
                self.vsplit.splitterMoved.connect(self._on_vsplit_moved)
            except Exception:
                pass
        self._apply_vsplit_ratio()
        if self._detail_pinned:
            if self.detail_panel.isVisible():
                self._apply_detail(True)
            return
        self._apply_detail(self.width() >= 1200 and bool(self.rows))

    # ---------------- Selection / stats ----------------
    def set_all(self, mode):
        for row in self.rows:
            if not row.current:
                continue
            if mode is True:
                row.widgets['chk'].setChecked(True)
            elif mode is False:
                row.widgets['chk'].setChecked(False)
            else:
                row.widgets['chk'].setChecked(
                    row_score(row) >= 100 and not same_code_color_mismatch(row.current, row.req))
            row.checked = row.widgets['chk'].isChecked()
        self.update_selection()

    def _row_copyable(self, row):
        """是否有可交给复制线程的标准色图；钉钉懒下载记录也算可复制。"""
        rec = row.current
        if not rec:
            return False
        if rec.get('src') == 'dd':
            return True
        path = str(rec.get('path') or '').strip()
        return bool(path and os.path.isfile(path))

    def update_selection(self):
        selected_n = sum(1 for r in self.rows if r.checked)
        copy_n = sum(1 for r in self.rows if r.checked and self._row_copyable(r))
        matched = sum(1 for r in self.rows if r.current)
        std_n = sum(1 for r in self.rows if self._row_std(r))
        total = len(self.rows)
        if selected_n and copy_n < selected_n:
            self.copy_btn.setText(f'复制可复制 {copy_n} · 已选 {selected_n}')
        else:
            self.copy_btn.setText(f'复制已选 {copy_n}')
        self.copy_btn.setEnabled(bool(copy_n))
        self.hit_chip.setText(f'{matched} / {total}' if total else '0 / 0')
        self.std_chip.setText(f'标准色 {std_n}')
        self.std_chip.setProperty('accent', std_n > 0)
        self.std_chip.style().unpolish(self.std_chip)
        self.std_chip.style().polish(self.std_chip)
        self.sel_chip.setText(f'已选 {selected_n}/{matched}' if matched else '已选 0')
        self.update_unmarked_hint()

    def _row_unmarked(self, row):
        rec = row.current
        return bool(rec) and rec.get('src') == 'dd' \
            and not core.is_standard_record(rec) \
            and std_unmarked_evidence(rec, row.req)

    def _row_std(self, row):
        rec = row.current
        return bool(rec) and core.is_standard_record(rec) \
            and not same_code_color_mismatch(rec, row.req)

    def _row_mismatch(self, row):
        return same_code_color_mismatch(row.current, row.req)

    def update_unmarked_hint(self):
        if not hasattr(self, 'unmarked_bar'):
            return
        n = sum(1 for r in self.rows if self._row_unmarked(r))
        if n:
            self.unmarked_bar_text.setText(
                f'<b>{n} 条表内未标</b>　表里有同色图，但钉钉表没勾「标准色」，'
                '不是查不到；点右侧「定位」打开标准色库对照。')
            self.unmarked_bar.show()
        else:
            self.unmarked_bar.hide()

    def focus_first_unmarked(self):
        row = self.current_row()
        if not (row and self._row_unmarked(row)):
            row = next((r for r in self.rows if self._row_unmarked(r)), None)
            if not row:
                return
            i = self.rows.index(row)
            self.table.setCurrentCell(i, 3)
            item = self.table.item(i, 3) or self.table.item(i, 0)
            if item:
                self.table.scrollToItem(
                    item, QtWidgets.QAbstractItemView.PositionAtCenter)
            self.refresh_detail()
        self.open_color_library(row)

    def _library_target(self, row=None):
        row = row or self.current_row()
        if not row:
            return None
        rec = row.current
        if not rec and row.cands:
            rec = row.cands[0][1]
        if not rec or rec.get('src') != 'dd' or not rec.get('sheet_id'):
            return None
        code = (std_label_for(row.req) or rec.get('std_code')
                or rec.get('code') or '').strip()
        return rec, code, row

    def open_color_library(self, row=None):
        """打开钉钉标准色库对应分表，并尝试在页面内定位当前标准色号。"""
        target = self._library_target(row)
        if not target:
            base.dlg_info(self, '没有可定位的标准色',
                          '当前行没有钉钉标准色记录，无法打开色库比对。')
            return
        rec, code, _ = target
        sheet_id = str(rec.get('sheet_id') or '')
        sheet_name = dd.sheet_label(rec.get('sheet') or '')
        from urllib.parse import quote
        inner = f'entrance=data&sheetId={quote(sheet_id, safe="")}'
        url = dd.DOC_URL + '?iframeQuery=' + quote(inner, safe='')
        self._open_library_dialog(url, code, sheet_name, rec)

    def _open_library_dialog(self, url, code, sheet_name, rec):
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
            from PySide6.QtWebEngineCore import QWebEnginePage
        except Exception:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))
            self.status.setText('已用浏览器打开标准色库；请按 Ctrl+F 粘贴色号')
            return

        old = getattr(self, '_library_dialog', None)
        if old is not None:
            try:
                old.close()
            except Exception:
                pass

        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle('标准色库 · ' + (sheet_name or '产品标准色库'))
        dlg.setModal(False)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        avail = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        dlg.resize(min(1220, max(900, avail.width() - 100)),
                   min(820, max(620, avail.height() - 80)))
        dlg.setStyleSheet(
            'QDialog{background:#F5F5F6;}'
            'QFrame#libBar{background:#FFFFFF;border-bottom:1px solid #E4E4E7;}'
            'QLabel#libTitle{font-size:14px;font-weight:600;color:#27272A;}'
            'QLabel#libSub{font-size:10.5px;color:#71717A;}'
            'QPushButton#libAction{background:#FFFFFF;color:#315DE7;border:1px solid #C9D7FF;'
            'border-radius:6px;padding:0 10px;height:28px;font-size:11px;font-weight:600;}'
            'QPushButton#libAction:hover{background:#EEF3FF;border-color:#9FB8FF;}'
            'QPushButton#libAction:disabled{color:#A1A1AA;border-color:#E4E4E7;background:#F4F4F5;}'
        )
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QtWidgets.QFrame()
        bar.setObjectName('libBar')
        bar.setMinimumHeight(54)
        bh = QtWidgets.QHBoxLayout(bar)
        bh.setContentsMargins(16, 8, 14, 8)
        bh.setSpacing(10)
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(2)
        t = QtWidgets.QLabel(sheet_name or '产品标准色库')
        t.setObjectName('libTitle')
        titles.addWidget(t)
        sub = QtWidgets.QLabel(f'目标色号 {code or "—"} · 表内按色号核对')
        sub.setObjectName('libSub')
        titles.addWidget(sub)
        bh.addLayout(titles, 1)

        status = QtWidgets.QLabel('正在打开钉钉标准色库…')
        status.setStyleSheet('color:#71717A;font-size:10.5px;')
        bh.addWidget(status, 0, Qt.AlignVCenter)

        copy_btn = QtWidgets.QPushButton('复制色号')
        copy_btn.setObjectName('libAction')
        copy_btn.setCursor(Qt.PointingHandCursor)
        copy_btn.setEnabled(bool(code))
        bh.addWidget(copy_btn)

        find_btn = QtWidgets.QPushButton('页面内定位')
        find_btn.setObjectName('libAction')
        find_btn.setCursor(Qt.PointingHandCursor)
        find_btn.setEnabled(bool(code))
        find_btn.setToolTip('在已打开的标准色库页面中查找该色号')
        bh.addWidget(find_btn)

        browser_btn = QtWidgets.QPushButton('用浏览器打开')
        browser_btn.setObjectName('libAction')
        browser_btn.setCursor(Qt.PointingHandCursor)
        bh.addWidget(browser_btn)

        close_btn = QtWidgets.QPushButton('关闭')
        close_btn.setObjectName('libAction')
        close_btn.setCursor(Qt.PointingHandCursor)
        bh.addWidget(close_btn)
        lay.addWidget(bar)

        view = QWebEngineView(dlg)
        page = QWebEnginePage(dd.get_profile(), view)
        view.setPage(page)
        lay.addWidget(view, 1)

        # 钉钉表格首次打开会插入“应用模式”升级弹窗和“钉钉电子签”推广卡，
        # 直接挡住要核对的表格。这里只在色库窗口内自动关闭这两类提示，
        # 不触碰表格数据本身。
        dismiss_js = r'''(() => {
          const done = [];
          const all = Array.from(document.querySelectorAll('*'));
          const upgrade = all.find(e => (e.innerText || '').trim() === '应用模式，将 AI 表格升级为业务系统');
          if (upgrade) {
            let box = upgrade;
            for (let i = 0; i < 6 && box.parentElement; i++) box = box.parentElement;
            const close = box.querySelector('svg._closes12') ||
              Array.from(box.querySelectorAll('svg')).find(e => {
                const r = e.getBoundingClientRect();
                return r.width <= 18 && r.y < 130 && r.x > 850;
              });
            if (close) {
              close.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true, view: window}));
              done.push('upgrade');
            }
          }
          const promo = all.find(e => e.tagName === 'BUTTON' && (e.innerText || '').trim() === '下次再说');
          if (promo) {
            promo.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true, view: window}));
            done.push('promo');
          }
          return done.join(',');
        })()'''

        def dismiss_prompts():
            try:
                frames = [page.mainFrame()] + page.mainFrame().children()
                for frame in frames:
                    frame.runJavaScript(dismiss_js)
            except Exception:
                pass

        def do_find():
            if not code:
                return
            try:
                page.findText(code)
            except Exception:
                status.setText('请在页面内按 Ctrl+F 粘贴色号查找')

        def find_finished(result):
            try:
                n = int(result.numberOfMatches())
            except Exception:
                n = 0
            if not code:
                return
            if n > 0:
                status.setText(f'已定位 {code}，页面内黄色高亮')
            else:
                status.setText(f'已打开对应分表；当前视口未显示 {code}，请滚动或按 Ctrl+F')

        def load_finished(ok):
            if ok:
                status.setText(f'已打开 {sheet_name}；正在定位 {code}')
                for delay in (700, 2500, 6000, 11000):
                    QtCore.QTimer.singleShot(delay, dismiss_prompts)
                for delay in (1600, 5000, 9000, 14000):
                    QtCore.QTimer.singleShot(delay, do_find)
            else:
                status.setText('页面加载失败；可点「用浏览器打开」')

        def copy_code():
            if code:
                QtWidgets.QApplication.clipboard().setText(code)
                status.setText(f'已复制 {code}，可直接粘贴到表内搜索框')

        copy_btn.clicked.connect(copy_code)
        find_btn.clicked.connect(do_find)
        browser_btn.clicked.connect(
            lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(url)))
        close_btn.clicked.connect(dlg.close)
        page.loadFinished.connect(load_finished)
        page.findTextFinished.connect(find_finished)
        page.setUrl(QtCore.QUrl(url))

        # 钉钉的推广提示可能晚于表格加载才出现，窗口存在期间持续轻量清理。
        dismiss_timer = QtCore.QTimer(dlg)
        dismiss_timer.timeout.connect(dismiss_prompts)
        dismiss_timer.start(4000)
        dlg.destroyed.connect(dismiss_timer.stop)

        self._library_dialog = dlg
        self._library_page = page
        dlg.destroyed.connect(lambda *_: setattr(self, '_library_dialog', None))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self.status.setText(f'已打开标准色库 · {sheet_name} · 目标 {code or "—"}')

    # ---------------- Load index ----------------
    def load_index(self):
        data = core.load_cache()
        if data and data.get('records'):
            self.records = data['records']
        else:
            self.records = []
        self._paint_shared(bool(self.records))
        self.load_dd_index()

    def load_dd_index(self):
        data = dd.load_index()
        if data and data.get('records'):
            self.dd_records = data['records']
            # 兼容旧索引：测试表厂家/面料品名可能还没写入，先从图片文件名补字段。
            core.heal_test_fields(self.dd_records)
            core.learn_denim_from_records(self.dd_records)
            self._dd_built = data.get('built_at') or 0
            self.lib_chip.setText(f'{len(self.dd_records):,} 标准色')
            # 索引里的 built_at 才是真实的成功同步时刻；旧设置只作为兼容兜底。
            if self._dd_built:
                self._save_sync_ts(self._dd_built)
                self._render_sync_label('ok', self._dd_built)
            elif getattr(self, '_last_sync_ts', 0):
                self._render_sync_label('ok')
            else:
                self._render_sync_label('none')
            self.conn_text.setText('钉钉 已连接')
            self.conn_dot.setStyleSheet(f'color:{SUCCESS};font-size:11px;background:transparent;')
        else:
            self.dd_records = []
            self._dd_built = 0
            self.lib_chip.setText('标准色库 未同步')
            self._render_sync_label('none')
            self.conn_text.setText('钉钉 未同步')
            self.conn_dot.setStyleSheet(f'color:{WARN};font-size:11px;background:transparent;')

    def _paint_shared(self, on):
        self.use_shared = bool(on)
        self.shared_chip.setChecked(self.use_shared)
        self.shared_chip.setText('包含共享盘')
        self.shared_chip.setToolTip(
            '共享盘已参与查询，测试表优先、共享盘只读兜底；再点一次关闭' if on
            else '共享盘已关闭：只查测试表/钉钉库，旧共享盘色卡不参与查询')
        self.rebuild_btn.setEnabled(on)

    def set_info(self, txt):
        # 兼容旧逻辑：共享盘状态不再占用顶部第二行，统一落到状态栏。
        self.status.setText(txt)

    def on_shared_toggle(self, checked):
        self._paint_shared(checked)
        if checked:
            if self.records:
                self.set_info(f'共享盘 {len(self.records)} 张 · 已开启只读兜底')
            else:
                self.start_scan()
        else:
            self.set_info('共享盘已关闭')

    # ---------------- Search ----------------
    def update_parsed(self):
        text = self.editor.toPlainText().strip()
        try:
            reqs = core.parse_requests(text) if text else []
            n = len(reqs)
            lines = len({r.raw for r in reqs})
            raw_lines = len([ln for ln in text.splitlines() if ln.strip()])
            colors = len({getattr(r, 'color', '') for r in reqs if getattr(r, 'color', '')})
            product = (getattr(reqs[0], 'code', '') or getattr(reqs[0], 'brand', '')
                       if reqs else '')
        except Exception:
            reqs, n, lines, colors, product, raw_lines = [], 0, 0, 0, '', 0
        self.parsed_chip.setText(f'{n} 条')
        self.parsed_chip.setProperty('accent', bool(n))
        self.parsed_chip.style().unpolish(self.parsed_chip)
        self.parsed_chip.style().polish(self.parsed_chip)
        self.editor_hint.setVisible(not text)
        if n:
            self.parsed_chip.setToolTip(
                f'原始 {lines} 行，识别 {n} 条；同一行上衣/裤子重复会合并' if n > lines
                else '已识别，点「查找标准色」开始')
        else:
            self.parsed_chip.setToolTip('')
        if not self.rows:
            if n:
                self.parsed_num.setText(str(n))
                self.parsed_sub.setText(
                    f'{product or "ERP"} · {colors} 个颜色 · 测试表优先')
                self.parsed_meta.setText(f'{raw_lines} 行 · {colors} 个颜色 · 正式表兜底')
                self.table_stack.setCurrentWidget(self.parsed_wrap)
                self.hit_chip.setText(f'{n} 条待查找')
                self.std_chip.hide()
                self.sel_chip.hide()
                for b in self.center_actions:
                    b.hide()
                self.detail_toggle.hide()
                if not self._detail_pinned:
                    self._apply_detail(False)
                self.status.setText(f'{n} 条色单已解析 · 待查标准色')
                self.status.setStyleSheet(f'color:{MUTED};')
            else:
                self.table_stack.setCurrentWidget(self.empty_wrap)
                self.hit_chip.setText('等待输入')
                self.std_chip.hide()
                self.sel_chip.hide()
                for b in self.center_actions:
                    b.hide()
                self.detail_toggle.hide()
                self.status.setText('等待输入色单')

    def paste_clipboard(self):
        txt = QtWidgets.QApplication.clipboard().text().strip()
        if not txt:
            base.dlg_info(self, '剪贴板里没有文字', '先在 ERP 里复制色单，再回来点「粘贴」。')
            return
        self.editor.setPlainText(txt)
        QtCore.QTimer.singleShot(0, self.editor.reveal_first_code)
        if self.dd_records or (self.use_shared and self.records):
            self.do_search()

    def fill_sample(self):
        self.editor.setPlainText(base.SAMPLE_TEXT)
        QtCore.QTimer.singleShot(0, self.editor.reveal_first_code)

    def open_print_search(self):
        base.PrintSearchDialog(self, self).exec()

    def on_print_mode_toggle(self, on):
        if on:
            self.search_btn.setText('批量查印花')
            self.cat_combo.setToolTip(
                '印花大类默认搜全部分表；也可只选某个面料分类。\n\n分类包含：\n'
                + dd.CATEGORY_HELP)
            if hasattr(self, 'test_only_chk'):
                self.test_only_chk.setEnabled(False)
        else:
            if (self.cat_combo.currentData() or '') == '__PRINT__':
                self.cat_combo.setCurrentIndex(0)
            self.search_btn.setText('查找标准色')
            self.cat_combo.setToolTip(
                '默认「全品」= 先查测试表；测试表没有标准卡，才查正式分表。\n'
                '共享盘默认关闭，开启后才兜底。\n\n分类包含：\n' + dd.CATEGORY_HELP)
            if hasattr(self, 'test_only_chk'):
                self.test_only_chk.setEnabled(True)
                self.test_only_chk.setToolTip(
                    '默认开启：只在「测试表 · 全品类」里找，正常不跨表。\n'
                    '测试表确实没有这张卡时，才取消勾选；取消后先查测试表，测不到才按上方品类兜底。')
        self.update_scope_hint()

    def _scope_display(self):
        return (self.cat_combo.currentText().strip()
                .replace('　↳ ', '').strip())

    def update_scope_hint(self):
        """默认只查测试表；其他表只在手动放开兜底后才参与。

        横向满宽后标题行空间有限：chip 只放短句，完整解释放进 tooltip。
        """
        if not hasattr(self, 'scope_hint') or not hasattr(self, 'cat_combo'):
            return
        cat = self.cat_combo.currentData() or ''
        if self.print_mode.isChecked():
            short = '印花批量 · 全部分表'
            full = '印花批量：选具体印花品类，一次贴整张花号色单。'
        elif self.test_only_chk.isChecked():
            if cat and cat != dd.TEST_SHEET[0]:
                short = f'只查测试表 · 兜底「{self._scope_display()}」'
                full = f'只查测试表（严格）；「{self._scope_display()}」仅作取消勾选后的兜底范围。'
            else:
                short = '只查测试表（严格）'
                full = '只查测试表（严格）；测试表没有就留空，其他表不参与。'
        elif cat and cat != dd.TEST_SHEET[0]:
            short = f'测试表优先 · 兜底「{self._scope_display()}」'
            full = f'已放开兜底：先查测试表；测不到才回查「{self._scope_display()}」。'
        else:
            short = '测试表优先 · 测不到再查其他分表'
            full = '已放开兜底：先查测试表；测不到再查其他分表（不建议常开）。'
        self.scope_hint.setText(short)
        self.scope_hint.setToolTip(full)

    def on_category_changed(self):
        if not hasattr(self, 'cat_combo') or not hasattr(self, 'test_only_chk'):
            return
        cat = self.cat_combo.currentData() or ''
        if cat != '__PRINT__' and self.print_mode.isChecked():
            # 从「印花批量」切到普通面料品类时，必须退出印花模式，
            # 否则下面仍会按印花大类查，品类选择看起来生效、实际没生效。
            self.print_mode.setChecked(False)
        if cat == '__PRINT__':
            self.print_mode.setChecked(True)
        else:
            self.test_only_chk.setEnabled(not self.print_mode.isChecked())
            self.test_only_chk.setToolTip(
                '默认开启：只在「测试表 · 全品类」里找，正常不跨表。\n'
                '测试表确实没有这张卡时，才取消勾选；取消后先查测试表，测不到才按上方品类兜底。')
        self.update_scope_hint()

    def request_search(self):
        if self._search_thread and self._search_thread.isRunning():
            return
        if not self.confirm_chk.isChecked():
            return self.do_search()
        text = self.editor.toPlainText().strip()
        if not text:
            return self.do_search()
        print_mode = self.print_mode.isChecked()
        reqs = (core.parse_print_requests(text) if print_mode
                else core.parse_requests(text))
        if not reqs:
            return self.do_search()
        dlg = base.ParseConfirmDialog(reqs, self, print_mode=print_mode)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        if dlg.result_reqs:
            self.do_search(reqs=dlg.result_reqs)

    def do_search(self, reqs=None):
        if self._search_thread and self._search_thread.isRunning():
            return
        category = self.cat_combo.currentData() or ''
        if category == '__PRINT__':
            category = ''
            self.print_mode.setChecked(True)
        print_mode = self.print_mode.isChecked()
        # 默认勾选 = 严格只查测试表；只有手动取消勾选，才允许测试表缺卡时兜底。
        test_only = bool(self.test_only_chk.isChecked() and not print_mode)
        allow_fallback = (not test_only) and not print_mode
        if not print_mode and not self.dd_records and not (self.use_shared and self.records):
            base.dlg_info(self, '钉钉色库还未同步',
                          '请先点右上角「同步钉钉」；共享盘默认关闭，需要旧图兜底时再点开。')
            return
        if print_mode and not self.dd_records and not (self.use_shared and self.records):
            base.dlg_info(self, '印花库还未同步',
                          '请先点右上角「同步钉钉」；共享盘默认关闭，需要旧图兜底时再点开。')
            return
        text = self.editor.toPlainText().strip()
        if not text and reqs is None:
            base.dlg_info(self, '还没有色单', '请先把 ERP 色单粘贴到左侧输入框。')
            return
        if reqs is None:
            reqs = (core.parse_print_requests(text) if print_mode
                    else core.parse_requests(text))
        if not reqs:
            base.dlg_warn(self, '没解析出条目',
                          '请检查格式：应为「颜色-[…]」或「颜色 面料款号」，每行一条。')
            return
        # 色单只写“面料编码-中文色名”时（如 HX6002-固色黑），
        # 从共享盘文件名反查数字色号；只补色号，不参与选图。
        if self.records:
            core.fill_missing_std_from_share(reqs, self.records)
        self.search_btn.setEnabled(False)
        self.search_btn.setText('正在匹配…')
        self.hit_chip.setText('正在搜索')
        if hasattr(self, 'unmarked_bar'):
            self.unmarked_bar.hide()
        if print_mode:
            scope = '印花大类 · 全部分表'
        elif category and allow_fallback:
            scope = f'测试表优先 · 测不到再查「{dd.sheet_label(category)}」'
        elif allow_fallback:
            scope = '测试表优先 · 测不到再查其他表'
        else:
            scope = '测试表 · 只查测试表（严格）'
        self.status.setText(f'正在匹配 {len(reqs)} 条 · 范围 {scope}')
        self.status.setStyleSheet(f'color:{PRIMARY};')
        self._review_query_id = uuid.uuid4().hex[:12]
        self._review_scope = scope
        self.prog.setMaximum(0)
        self.prog.show()
        self.table_stack.setCurrentWidget(self.empty_wrap)
        self.empty_art.hide()
        self.empty_steps.hide()
        self.empty_title.setText('正在核对标准色…')
        self.empty_sub.setText(f'{len(self.dd_records):,} 条钉钉色库'
                               + (f' + {len(self.records):,} 张共享盘' if self.use_shared else ''))
        self.std_chip.hide()
        self.sel_chip.hide()
        for b in self.center_actions:
            b.hide()
        self.detail_toggle.hide()
        if not self._detail_pinned:
            self._apply_detail(False)
        self._search_dots = 0
        self._search_timer.start()
        self._search_thread = base.SearchThread(
            reqs, self.records if self.use_shared else [], self.dd_records,
            category, print_mode, test_only)
        self._search_thread.done.connect(self.on_search_done)
        self._search_thread.failed.connect(self.on_search_fail)
        self._search_thread.start()

    def _tick_search(self):
        if not (self._search_thread and self._search_thread.isRunning()):
            self._search_timer.stop()
            return
        self._search_dots = (self._search_dots + 1) % 4
        self.hit_chip.setText('搜索中' + '·' * self._search_dots)

    def on_search_done(self, results):
        self._search_timer.stop()
        self.prog.hide()
        self.prog.setMaximum(100)
        self.search_btn.setEnabled(True)
        self.search_btn.setText('查找标准色')
        self.render(results)
        # 审查按“整次查询”落一个批次：完整原始色单 + 每行解析与结果，
        # 不再只记查不到的色号，旧面板只是历史聚合视图。
        try:
            review2.record_batch(
                self.rows, raw_text=self.editor.toPlainText(),
                scope=self._review_scope, flags=self._review_flags(),
                recs=self.dd_records, version=APP_VERSION)
            self._refresh_review_badge()
        except Exception:
            traceback.print_exc()

    def on_search_fail(self, msg):
        self._search_timer.stop()
        self.prog.hide()
        self.prog.setMaximum(100)
        self.search_btn.setEnabled(True)
        self.search_btn.setText('查找标准色')
        self.status.setText('搜索失败')
        self.status.setStyleSheet(f'color:{DANGER};')
        base.dlg_error(self, '搜索失败', '匹配时出现异常。', msg[:400])

    def render(self, results):
        self._clear_rows()
        matched = sum(1 for it in results if it['cands'])
        self.hit_chip.setText(f'命中 {matched}/{len(results)}')
        self.table_stack.setCurrentWidget(self.table)
        for i, it in enumerate(results):
            row = ResultRow(i, it, self)
            self.rows.append(row)
            self._make_row(i, row)
        if self.rows:
            self.hit_chip.show()
            self.std_chip.show()
            self.sel_chip.show()
            for b in self.center_actions:
                b.show()
            self.detail_toggle.show()
        self.update_selection()
        if self.rows:
            self._fit_code_column()
            self.table.setCurrentCell(0, 3)
            self._paint_row_selection()
            self.refresh_detail()
            if not self._detail_pinned:
                self._apply_detail(self.width() >= 1200)
        else:
            self.table_stack.setCurrentWidget(self.empty_wrap)
            self.empty_art.show()
            self.empty_steps.show()
            self.empty_title.setText('没有匹配结果')
            cat = self.cat_combo.currentData() or ''
            if cat and cat != dd.TEST_SHEET[0] and cat != '__PRINT__':
                self.empty_sub.setText(
                    f'当前只查「{self._scope_display()}」；如果确定是别的品类，切换查询范围再查。')
            else:
                self.empty_sub.setText('检查色单格式，或改用「全品 · 先查测试表」再试')
            self.hit_chip.setText('无匹配')
            self.std_chip.hide()
            self.sel_chip.hide()
            if hasattr(self, 'unmarked_bar'):
                self.unmarked_bar.hide()
            for b in self.center_actions:
                b.hide()
            self.detail_toggle.hide()
            if not self._detail_pinned:
                self._apply_detail(False)
        if self.rows:
            n_sel = sum(1 for r in self.rows if r.current and r.checked)
            std_n = sum(1 for r in self.rows if self._row_std(r))
            u_n = sum(1 for r in self.rows if self._row_unmarked(r))
            m_n = sum(1 for r in self.rows if self._row_mismatch(r))
            line = f'{len(self.rows)} 条 · 标准色 {std_n}'
            if u_n:
                line += f' · 表内未标 {u_n}'
            if m_n:
                line += f' · 同码异色 {m_n}'
            line += f' · 已选 {n_sel}'
            self.status.setText(line)
            self.status.setStyleSheet(f'color:{MUTED};')
        else:
            self.status.setText(f'{len(results)} 条 · 没有匹配结果' if results else '没有匹配结果')
            self.status.setStyleSheet(f'color:{MUTED};')
        self.editor.setFocus()

    # ---------------- Sync / shared ----------------
    def sync_dingtalk(self):
        if self._sync_thread and self._sync_thread.isRunning():
            base.dlg_info(self, '正在同步', '钉钉色库还在同步，请等当前任务完成。')
            return
        self.status.setText('正在连接钉钉…')
        self.status.setStyleSheet(f'color:{MUTED};')
        QtWidgets.QApplication.processEvents()
        cookies = self._dd_cookies or dd.read_cookies()
        if not cookies and '--auto-sync' in sys.argv:
            for _ in range(10):
                QtWidgets.QApplication.processEvents()
                time.sleep(0.5)
                cookies = dd.read_cookies()
                if cookies:
                    break
        logged = False
        if cookies:
            try:
                logged = dd.check_login(cookies)
            except Exception:
                logged = False
        if not logged:
            self.status.setText('等待钉钉登录…')
            QtWidgets.QApplication.processEvents()
            dlg, err = dd.open_login(self)
            if dlg is None:
                base.dlg_error(self, '无法打开登录窗口', str(err))
                return
            if not getattr(dlg, '_ready', False):
                self.status.setText('还没有登录钉钉')
                base.dlg_info(self, '还没有登录',
                              '请在弹出窗口里用手机钉钉扫码并确认登录。')
                return
            dd.clear_cookie_cache()
            cookies = dd.read_cookies()
            try:
                logged = bool(cookies) and dd.check_login(cookies)
            except Exception:
                logged = False
            if not logged:
                self.relaunch_after_login()
                return
        self._dd_cookies = cookies
        self._render_sync_label('syncing')
        self.prog.setMaximum(0)
        self.prog.show()
        items = []
        try:
            version = dd.fetch_version(cookies)
            if not version:
                raise RuntimeError('文档版本为空')
            for name, sid in dd.ALL_SHEETS:
                self.status.setText(f'正在读取「{name}」…')
                self.status.setStyleSheet(f'color:{MUTED};')
                QtWidgets.QApplication.processEvents()
                rows = dd.fetch_sheet_rows(cookies, sid, version)
                items.extend(dd.sheet_items(name, sid, rows))
        except Exception as e:
            self.prog.hide()
            self._render_sync_label('failed')
            head, _, detail = str(e).partition('\n')
            base.dlg_error(self, '钉钉同步失败', head or '读取钉钉色库时出错。',
                           detail.strip()[:400])
            return
        if not items:
            self.prog.hide()
            base.dlg_error(self, '钉钉色库为空', '没有读到任何带图的标准色，请确认文档权限。')
            return
        try:
            data = dd.load_index() or {}
            recs = data.get('records') if isinstance(data, dict) else data
            old = {(x.get('sheet_id'), x.get('rid')): x for x in (recs or [])}
        except Exception:
            old = {}
        for it in items:
            o = old.get((it.get('sheet_id'), it.get('rid')))
            if not o:
                continue
            for k in ('thumb', 'path'):
                p = o.get(k)
                if p and os.path.exists(p):
                    it[k] = p
            if it.get('path') and o.get('size'):
                it['size'] = o['size']
        self._sync_thread = base.SyncThread(items, cookies)
        self._sync_thread.stage.connect(lambda s: self.status.setText(s))
        self._sync_thread.progress.connect(
            lambda i, t, m: (self.prog.setMaximum(t), self.prog.setValue(i),
                             self.status.setText(m or f'下载缩略图 {i}/{t}…')))
        self._sync_thread.done.connect(self.on_dd_done)
        self._sync_thread.failed.connect(self.on_dd_fail)
        self._sync_thread.start()

    def on_dd_done(self, items):
        core.heal_test_fields(items)
        dd.save_index(items)
        # 索引落盘成功即视为一次成功同步：记录此刻，并写入本地设置，重启后仍在。
        self._save_sync_ts(int(time.time()))
        # 索引已经落盘，再在内存里补品名别名；不要把临时字段写进 json。
        core.prepare_fabric_aliases(items)
        self.dd_records = items
        self.prog.hide()
        self.prog.setMaximum(100)
        self.load_dd_index()
        self.status.setText(f'钉钉色库同步完成 · {len(items):,} 条')
        self.status.setStyleSheet(f'color:{SUCCESS};')
        # 这一轮缩略图刚刚全部写盘成功，图片通道确认可用。
        self.set_download_state('ok', '刚刚完成钉钉同步，图片下载通道正常')
        if self.editor.toPlainText().strip():
            self.do_search()

    def on_dd_fail(self, msg):
        self.prog.hide()
        head, _, detail = msg.partition('\n')
        auth_bad = ('401' in head) or ('403' in head) or ('Unauthorized' in head) \
            or ('login' in head.lower()) or ('A-TOKEN' in head)
        if auth_bad:
            dd.clear_cookie_cache()
            self._render_sync_label('failed')
            self.status.setText('登录已失效，请重新登录钉钉')
            self.set_download_state('login', '钉钉登录已失效，图片不能下载')
            base.dlg_info(self, '登录已失效',
                          '钉钉登录状态过期了。点「同步钉钉」重新扫码。')
        else:
            self._render_sync_label('failed')
            self.status.setText('钉钉同步失败')
        self.status.setStyleSheet(f'color:{DANGER};')
        base.dlg_error(self, '钉钉同步失败', head or '读取钉钉色库时出错。',
                       detail.strip()[:400])


    def relaunch_after_login(self):
        try:
            path = os.path.join(dd.APP_DIR, 'resume.json')
            os.makedirs(dd.APP_DIR, exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'text': self.editor.toPlainText(),
                           'dest': self.dest_edit.text().strip()}, f, ensure_ascii=False)
        except Exception:
            path = ''
        args = ['--auto-sync']
        if path:
            args.append('--resume=' + path)
        if getattr(sys, 'frozen', False):
            exe = sys.executable
        else:
            exe = QtWidgets.QApplication.applicationFilePath()
            args = [os.path.abspath(__file__)] + args
        QtCore.QProcess.startDetached(exe, args, os.path.dirname(exe))
        self.status.setText('登录成功，正在重启并继续同步…')
        QtCore.QTimer.singleShot(1200, QtWidgets.QApplication.quit)

    def start_scan(self):
        if self._scan_thread and self._scan_thread.isRunning():
            return
        self.set_info('正在扫描共享盘…')
        self._scan_thread = base.ScanThread()
        self._scan_thread.progress.connect(
            lambda n: self.set_info(f'正在扫描 · 已发现 {n:,} 张'))
        self._scan_thread.done.connect(self.on_scan_done)
        self._scan_thread.failed.connect(self.on_scan_fail)
        self._scan_thread.start()

    def on_scan_done(self, recs):
        self.records = recs
        if self.use_shared:
            self.set_info(f'共享盘 {len(recs):,} 张 · 已开启只读兜底')
        else:
            self.set_info('共享盘已关闭')

    def on_scan_fail(self, msg):
        self.set_info('共享盘不可访问')
        base.dlg_error(self, '共享盘不可访问', f'{core.SHARE_ROOT}\n\n{msg}')

    def rebuild_index(self):
        if base.dlg_confirm(self, '重建索引',
                            '重新扫描共享盘并更新本地缓存？\n（只读取文件名，不改动共享盘文件）',
                            ok='重新扫描'):
            self.start_scan()

    # ---------------- Download health / feedback ----------------
    def set_download_state(self, state, detail=''):
        """state: ok / checking / no_cookie / no_index / login / throttle / network"""
        self._health_state = state
        self._health_detail = detail or ''
        labels = {
            'ok': '● 图片下载正常',
            'checking': '● 图片下载检查中…',
            'no_cookie': '● 图片需登录',
            'no_index': '● 图片待同步',
            'login': '● 登录已失效',
            'throttle': '● 图片下载被挡',
            'network': '● 图片检测失败',
            'unknown': '● 图片下载 点此检测',
        }
        colors = {
            'ok': SUCCESS,
            'checking': PRIMARY,
            'no_cookie': WARN,
            'no_index': WARN,
            'login': WARN,
            'throttle': WARN,
            'network': DANGER,
        }
        color = colors.get(state, MUTED)
        self.download_chip.setText(labels.get(state, labels['unknown']))
        tip = {
            'ok': '实测缩略图可以下载；点击可重新检测',
            'no_cookie': '本机没有钉钉登录态；点击可打开同步并扫码登录',
            'no_index': '钉钉色库还没同步；点击可打开同步',
            'login': '钉钉登录已失效；点击可重新登录',
            'throttle': '钉钉把图片请求挡回了，通常是限流；点击可同步或稍后重试',
            'network': '网络或钉钉接口暂时不可达；点击可重新检测',
            'checking': '正在实测一张钉钉缩略图…',
        }.get(state, '点此实测一张钉钉图片是否可下载')
        if detail:
            tip += '\n' + detail
        self.download_chip.setToolTip(tip)
        self.download_chip.setStyleSheet(
            f'color:{color};background:transparent;border:none;padding:0 2px;'
            'font-size:10.5px;')

        banner = {
            'no_cookie': '钉钉登录失效，图片下载被拦截',
            'login': '钉钉登录已失效，图片下载被拦截',
            'no_index': '钉钉色库尚未同步到本机',
            'throttle': '图片下载被限流拦截，缩略图可能缺失',
        }.get(state)
        if hasattr(self, 'sync_banner'):
            if banner:
                self.sync_banner_text.setText(banner)
                self.sync_banner_hint.setText(
                    '· 重新同步钉钉后恢复' if state != 'no_index' else '· 同步完成后自动恢复')
                self.sync_banner.show()
            else:
                self.sync_banner.hide()

    def check_download_status(self, notify=False):
        if self._health_thread and self._health_thread.isRunning():
            if notify:
                self.status.setText('图片下载检测还在进行，请稍等…')
            return
        self.set_download_state('checking')
        self._health_thread = DownloadHealthThread(self._dd_cookies, self)
        self._health_thread.done.connect(
            lambda ok, reason, cookies: self.on_download_health(ok, reason, cookies, notify))
        self._health_thread.start()

    def on_download_health(self, ok, reason, cookies, notify=False):
        if cookies:
            self._dd_cookies = cookies
        if ok:
            self.set_download_state('ok', '80px 缩略图实测成功')
            if notify:
                self.status.setText('图片下载正常')
                self.status.setStyleSheet(f'color:{SUCCESS};')
            return
        state = reason if reason in ('no_cookie', 'no_index', 'login', 'throttle', 'network') else 'network'
        detail = {
            'no_cookie': '未找到钉钉登录态',
            'no_index': '本地钉钉色库为空或尚未同步',
            'login': '钉钉登录已过期或被拒绝',
            'throttle': '返回了占位图或 429，通常是短时间请求过多',
            'network': '缩略图请求失败',
        }[state]
        self.set_download_state(state, detail)
        if not notify:
            return

        if state == 'network':
            base.dlg_info(self, '图片下载检测失败',
                          '当前访问不了钉钉图片接口。请检查网络、VPN 或代理后，点底部「图片下载检测失败」再试。')
            return
        if state == 'throttle':
            msg = ('钉钉暂时把图片请求挡回了，通常是短时间复制/检测过多。\n\n'
                   '建议先等 1 分钟，再点「图片下载被挡」重试；\n'
                   '如果之后每次都被挡，可能是登录态失效，点「同步钉钉」重新扫码。')
        elif state == 'no_index':
            msg = ('本地还没有可用的钉钉色库，图片无法验证。\n\n'
                   '请先点「同步钉钉」，同步完成后再复制。')
        else:
            msg = ('当前没有可用的钉钉登录态，图片不能下载。\n\n'
                   '点「同步钉钉」用手机钉钉扫码登录；登录成功后会自动继续同步。')
        if base.dlg_confirm(self, '图片暂时不能下载', msg,
                            ok='同步钉钉', cancel='稍后再试'):
            self.sync_dingtalk()

    # ---------------- Update ----------------
    def _reset_update_button(self):
        self.update_btn.setObjectName('topAction')
        self.update_btn.setText('检查更新')
        self.update_btn.setIcon(svg_icon('download'))
        self.update_btn.setToolTip('检查共享盘更新；有新版时点一下即可下载并静默安装')
        self.update_btn.setEnabled(True)
        self.update_btn.style().unpolish(self.update_btn)
        self.update_btn.style().polish(self.update_btn)

    def _show_update_available(self, manifest):
        self._update_manifest = manifest
        self.update_btn.setObjectName('topUpdate')
        self.update_btn.setText(f'更新到 {manifest["version"]}')
        self.update_btn.setIcon(svg_icon('download', PRIMARY))
        notes = (manifest.get('notes') or '').strip()
        tip = f'发现新版本 {manifest["version"]}，点击立即下载并静默安装'
        if notes:
            tip += f'\n{notes[:180]}'
        self.update_btn.setToolTip(tip)
        self.update_btn.setEnabled(True)
        self.update_btn.style().unpolish(self.update_btn)
        self.update_btn.style().polish(self.update_btn)
        self.set_info(f'发现新版本 {manifest["version"]}，点右上角「更新到 {manifest["version"]}」即可自动安装')

    def on_update_clicked(self, *args, auto=False):
        if self._update_manifest:
            self.start_update_download()
            return
        if self._update_check_thread and self._update_check_thread.isRunning():
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText('检查中…')
        th = _UpdateCheckThread(self)
        self._update_check_thread = th
        th.ok.connect(lambda res: self._on_update_checked(res, auto))
        th.failed.connect(lambda msg: self._on_update_failed(msg, auto))
        th.start()

    def _on_update_checked(self, result, auto):
        self._update_state = 'idle'
        if result.get('status') == 'update':
            self._show_update_available(result['manifest'])
            if not auto:
                man = result['manifest']
                notes = (man.get('notes') or '').strip()
                msg = f'发现新版本 {man["version"]}（当前 {APP_VERSION}）。'
                if notes:
                    msg += f'\n\n更新内容：\n{notes[:400]}'
                msg += '\n\n现在下载并安装吗？'
                if QtWidgets.QMessageBox.question(
                        self, '发现新版本', msg,
                        QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                        QtWidgets.QMessageBox.Yes) == QtWidgets.QMessageBox.Yes:
                    self.start_update_download()
            return
        self._update_manifest = None
        self._reset_update_button()
        if not auto:
            QtWidgets.QMessageBox.information(
                self, '检查更新',
                f'当前已是最新版本 {APP_VERSION}。')

    def _on_update_failed(self, message, auto):
        self._update_state = 'idle'
        self._reset_update_button()
        log = wf_logging.update()
        log.error('检查更新失败（auto=%s）：%s', auto, message)
        self.set_info('检查更新失败：' + str(message)[:60])
        if auto:
            return
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle('检查更新失败')
        box.setText('读取不到更新清单，程序可以继续正常使用。')
        box.setInformativeText(
            f'{message}\n\n'
            '请确认已连接公司内网；若更新源有变动，可点「设置更新源」修改。\n'
            f'详细日志：{wf_logging.log_dir()}')
        retry = box.addButton('重试', QtWidgets.QMessageBox.AcceptRole)
        setsrc = box.addButton('设置更新源', QtWidgets.QMessageBox.ActionRole)
        openlog = box.addButton('查看日志', QtWidgets.QMessageBox.ActionRole)
        box.addButton('关闭', QtWidgets.QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is retry:
            self.on_update_clicked(auto=False)
        elif clicked is setsrc:
            self._prompt_update_source()
        elif clicked is openlog:
            wf_logging.open_log_dir()

    def _prompt_update_source(self):
        cur = updater.load_config().get('manifest', '')
        text, ok = QtWidgets.QInputDialog.getText(
            self, '设置更新源',
            '更新清单地址（共享盘路径或 http/https 地址）：',
            text=cur)
        if ok and text.strip():
            try:
                updater.save_config(text.strip())
                wf_logging.update().info('更新源改为：%s', text.strip())
                self.set_info('更新源已保存，正在重新检查…')
                self.on_update_clicked(auto=False)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, '保存失败', str(exc))

    def on_update_clicked(self, *args, auto=False):
        if self._update_state in ('checking', 'downloading', 'installing'):
            return
        if self._update_manifest:
            if self._update_installer and os.path.isfile(self._update_installer):
                self._install_downloaded()
            else:
                self.start_update_download()
            return
        self._update_state = 'checking'
        self.update_btn.setEnabled(False)
        self.update_btn.setText('检查中…')
        th = _UpdateCheckThread(self)
        self._update_check_thread = th
        th.ok.connect(lambda res: self._on_update_checked(res, auto))
        th.failed.connect(lambda msg: self._on_update_failed(msg, auto))
        th.start()

    def start_update_download(self):
        manifest = self._update_manifest
        if not manifest or self._update_state in ('checking', 'downloading', 'installing'):
            return
        self._update_state = 'downloading'
        dlg = QtWidgets.QProgressDialog(
            f'正在下载 {manifest["version"]}…', '取消', 0, 100, self)
        dlg.setWindowTitle('更新标准色查询助手')
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setValue(0)
        self._update_progress = dlg
        th = _UpdateDownloadThread(manifest, self)
        self._update_download_thread = th
        th.progress.connect(lambda p: dlg.setValue(int(p)))
        th.ok.connect(lambda path: self._on_update_downloaded(path, dlg))
        th.failed.connect(lambda msg: self._on_update_download_failed(msg, dlg))
        dlg.canceled.connect(th.cancel)
        th.start()
        dlg.exec()

    def _close_update_progress(self, dlg):
        try:
            dlg.reset()
            dlg.close()
        except Exception:
            pass
        self._update_progress = None

    def _on_update_download_failed(self, message, dlg):
        self._update_state = 'idle'
        self._close_update_progress(dlg)
        wf_logging.update().error('下载更新包失败：%s', message)
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle('更新失败')
        box.setText('更新包下载失败，程序可以继续正常使用。')
        box.setInformativeText(f'{message}\n\n详细日志：{wf_logging.log_dir()}')
        retry = box.addButton('重试', QtWidgets.QMessageBox.AcceptRole)
        openlog = box.addButton('查看日志', QtWidgets.QMessageBox.ActionRole)
        box.addButton('关闭', QtWidgets.QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is retry:
            self.start_update_download()
        elif box.clickedButton() is openlog:
            wf_logging.open_log_dir()
        self.set_info('更新未完成，可稍后重试')

    def _on_update_downloaded(self, installer, dlg):
        self._update_state = 'idle'
        self._close_update_progress(dlg)
        self._update_installer = installer
        man = self._update_manifest or {}
        self.update_btn.setObjectName('topUpdate')
        self.update_btn.setText(f'安装更新 {man.get("version", "")}'.strip())
        self.update_btn.setIcon(svg_icon('download', PRIMARY))
        self.update_btn.setEnabled(True)
        ans = QtWidgets.QMessageBox.question(
            self, '更新包已就绪',
            f'已下载并校验 {man.get("version", "新版本")}。\n\n'
            '现在安装吗？安装时程序会关闭，完成后自动重新打开；'
            '你的色库索引、保存路径等本地设置都会保留。',
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.Yes)
        if ans == QtWidgets.QMessageBox.Yes:
            self._install_downloaded()
        else:
            self.set_info('更新包已下载，随时点右上角「安装更新」完成安装')

    def _install_downloaded(self):
        installer = self._update_installer
        if not installer or not os.path.isfile(installer):
            QtWidgets.QMessageBox.warning(self, '安装更新', '更新包不存在，请重新检查更新。')
            self._update_installer = None
            self._reset_update_button()
            return
        self._update_state = 'installing'
        self.update_btn.setEnabled(False)
        self.update_btn.setText('准备安装…')
        log = wf_logging.update()
        log.info('请求启动更新助手：%s', installer)
        try:
            ok, msg = updater.start_update(installer, self._update_manifest or {})
        except Exception as exc:
            ok, msg = False, '启动更新助手异常：%s' % exc
            log.exception('启动更新助手异常')
        if not ok:
            self._update_state = 'idle'
            self.update_btn.setEnabled(True)
            self.update_btn.setText('重试安装')
            log.error('更新助手未接管，程序继续运行：%s', msg)
            QtWidgets.QMessageBox.warning(
                self, '未能开始安装',
                f'{msg}\n\n程序未被关闭，可以继续使用；稍后可再点一次右上角按钮重试。\n'
                f'详细日志：{wf_logging.log_dir()}')
            self.set_info('更新未开始，程序继续运行')
            return
        log.info('更新助手已接管，主程序准备退出')
        self._really_quit = True
        self.set_info('正在安装更新，完成后会自动重新打开…')
        self._update_state = 'idle'
        QtCore.QTimer.singleShot(600, QtWidgets.QApplication.quit)

    def _review_flags(self):
        out = []
        try:
            if self.confirm_chk.isChecked():
                out.append('先确认色号')
            if self.print_mode.isChecked():
                out.append('有印花')
            if self.test_only_chk.isChecked():
                out.append('只查测试表')
            if self.use_shared:
                out.append('包含共享盘')
        except Exception:
            pass
        return out

    def _review_requery(self, text):
        """从审查面板“重新查询”：把原始色单放回输入框再跑一次。"""
        if not text:
            return
        self.editor.setPlainText(text)
        QtCore.QTimer.singleShot(0, self.editor.reveal_first_code)
        if self.dd_records or (self.use_shared and self.records):
            self.do_search()

    def _refresh_review_badge(self):
        try:
            batches = review2.BatchStore().load(limit=2000)
            n = len(batches)
            pend = sum(1 for b in batches if b.get('status') == 'pending')
            self.review_btn.setText(f'审查 {n:,}' if n else '审查')
            self.review_btn.setToolTip(
                f'已记录 {n} 次查询，其中 {pend} 次含未匹配色单；点开看完整原始色单与未匹配原因'
                if n else '查看色单查询审查：每次查询的完整色单与未匹配原因')
        except Exception:
            self.review_btn.setText('审查')

    def open_review_panel(self):
        try:
            dlg = getattr(self, '_review_dlg', None)
            if dlg is not None:
                dlg.recs = list(self.dd_records or [])
                dlg.reload()
                dlg.raise_()
            else:
                dlg = review2.ReviewDialog(
                    self, self.dd_records, version=APP_VERSION,
                    on_requery=self._review_requery)
                self._review_dlg = dlg
            dlg.exec()
        except Exception as exc:
            base.dlg_error(self, '审查面板打不开',
                           '查询记录已保留，但面板初始化失败。', str(exc))
        self._refresh_review_badge()

    def open_feedback(self):
        checked = sum(1 for r in self.rows if r.checked)
        ctx = {
            '分类': self.cat_combo.currentText(),
            '结果条数': len(self.rows),
            '已勾选': checked,
        }
        dlg = FeedbackDialog(self, ctx)
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            self.status.setText('反馈已保存到本机 · 待同步钉钉反馈表')
            self.status.setStyleSheet(f'color:{SUCCESS};')

    # ---------------- Copy ----------------
    def pick_dest(self):
        start = self.dest_edit.text().strip() or os.path.expanduser('~')
        dest = base.pick_directory(self, start)
        if dest:
            self.dest_edit.setText(dest)

    def do_copy(self):
        selected_rows = [row for row in self.rows if row.checked]
        items = []
        for i, row in enumerate(self.rows, 1):
            if row.checked and self._row_copyable(row):
                # 文件名用用户色单原文里的「颜色 + 厂家/面料/色号」，
                # 例如“黑色撞白色-杰盛毛纱-2_28S高弹包芯纱-E660(WF001).jpg”，
                # 导出后能直接对回色单，不再只留一个颜色词。
                items.append((i, row.req.color or row.req.display, row.current,
                              core.export_name_for_request(row.req)))
        skipped_n = max(0, len(selected_rows) - len(items))
        if not items:
            base.dlg_info(self, '没有可复制的图片',
                          f'已选 {len(selected_rows)} 行，但没有一行匹配到标准色图。\n'
                          '先确认色号/面料品名；测试表确实没有这张卡，再取消「只查测试表」兜底重查。')
            return
        dest = self.dest_edit.text().strip()
        fixed_dest = repair_existing_dir(dest) if dest else ''
        if fixed_dest and fixed_dest != dest:
            dest = fixed_dest
            self.dest_edit.setText(dest)
            self.status.setText('已自动修正保存目录 · 可直接复制')
        if dest and not os.path.isdir(dest):
            parent = os.path.dirname(os.path.normpath(dest))
            if parent and os.path.isdir(parent):
                try:
                    os.makedirs(dest, exist_ok=True)
                    self.status.setText('已创建保存目录 · 可直接复制')
                except OSError:
                    pass
        if not dest or not os.path.isdir(dest):
            self.raise_()
            self.activateWindow()
            base.dlg_info(
                self, '保存目录无效',
                (f'当前保存目录不存在：\n{dest or "（空）"}\n\n'
                 '请在下个窗口重新选择一个本地文件夹；\n'
                 '如果复制前改了 Photoshop 文档名，目录名差一个下划线也会自动找回。'))
            self.pick_dest()
            dest = self.dest_edit.text().strip()
            if not dest or not os.path.isdir(dest):
                self.status.setText('未复制 · 保存目录无效')
                return
        self._copy_lowq = 0
        try:
            core.assert_not_share(dest)
        except Exception as e:
            base.dlg_error(self, '目标目录不可用', str(e))
            return
        u_n = sum(1 for row in self.rows if row.checked and self._row_unmarked(row))
        m_n = sum(1 for row in self.rows if row.checked and self._row_mismatch(row))
        copy_msg = f'将复制 {len(items)} 张标准色到：\n{dest}\n\n共享盘保持只读。'
        if skipped_n:
            copy_msg += (f'\n已选 {len(selected_rows)} 行，其中 {skipped_n} 行'
                         '没有标准色图，本次自动跳过，不会写入空文件。')
        copy_msg += ('\n文件名按用户色单输入命名：颜色-厂家/面料/色号，'
                     '如“黑色撞白色-杰盛毛纱-2_28S高弹包芯纱-E660.jpg”；'
                     '同批或目标目录重名自动加 (2)(3) 区分。')
        if u_n:
            copy_msg += (f'\n\n注意：其中 {u_n} 条是「表内未标」——表里有同色图，'
                         '但钉钉表还没勾标准色，请确认后再使用。')
        if m_n:
            copy_msg += (f'\n\n注意：其中 {m_n} 条是「同码异色」——表里有这个色号，'
                         '但没有当前颜色的图，请确认颜色后再使用。')
        if not base.dlg_confirm(self, '确认复制', copy_msg,
                                ok=f'复制 {len(items)} 张'):
            return
        bad = set()
        errors = []
        lazy = [(i, c, r, hint) for i, c, r, hint in items
                if r.get('src') == 'dd'
                and (not (r.get('path') and os.path.exists(r['path']))
                     or dd.is_placeholder_file(r['path']))]
        if lazy:
            ok_n = 0
            for i, c, r, hint in lazy:
                # 连续原图请求最容易触发钉钉限流；每张留 0.3 秒间隔，
                # 18 张只多约 5 秒，但能显著减少“暂无权限访问”占位图。
                time.sleep(0.3)
                try:
                    dd.ensure_original(r, self._dd_cookies)
                    ok_n += 1
                except Exception as e:
                    bad.add(id(r))
                    errors.append(f'{r.get("fname") or r.get("rid") or "未知图片"}：{e}')
            if ok_n < len(lazy):
                self.status.setText(f'部分原图未下载 · {ok_n}/{len(lazy)}')

        # 复制前再审计一次：拦住“暂无权限访问”占位图，以及不同色号返回同一张占位图。
        # 这一层是兜底，确保即使钉钉又换新版占位图，也不会写进目标目录。
        for rec, reason in dd.audit_placeholder_items(
                [r for _, _, r, _hint in items if r.get('src') == 'dd']):
            if id(rec) in bad:
                continue
            bad.add(id(rec))
            errors.append(f'{rec.get("fname") or rec.get("rid") or "未知图片"}：{reason}')

        if errors:
            blocked = ' '.join(errors)
            throttle = ('占位图' in blocked) or ('限流' in blocked) or ('挡回' in blocked)
            self.set_download_state('throttle' if throttle else 'login',
                                    '复制时原图未能下载')
            msg = (f'共 {len(errors)} 张原图未下载成功，本次不会复制这些占位图：\n\n'
                   + '\n'.join(errors[:3])
                   + ('\n…' if len(errors) > 3 else '')
                   + '\n\n通常是钉钉登录过期，或短时间请求太多被限流。\n'
                     '建议点「同步钉钉」重新登录；如果只是限流，等 1 分钟再试。\n'
                     '点「稍后再试」会只复制其余可用的图片。')
            if base.dlg_confirm(self, '图片暂时不能下载', msg,
                                ok='同步钉钉', cancel='稍后再试'):
                self.sync_dingtalk()
                return
        items = [it for it in items if id(it[2]) not in bad]
        if not items:
            self.status.setText('未复制：原图被钉钉挡回')
            return
        self._copy_lowq = sum(
            1 for _, _, r, _hint in items
            if str(r.get('quality') or '') in ('200px缓存', '200px', '400px')
        )
        self.copy_btn.setEnabled(False)
        self.status.setStyleSheet(f'color:{MUTED};')
        self.prog.setMaximum(len(items))
        self.prog.setValue(0)
        self.prog.show()
        self._copy_thread = base.CopyThread(
            items, dest, self.manifest_chk.isChecked(), filename_mode='color')
        self._copy_thread.progress.connect(
            lambda i, t: (self.prog.setValue(i), self.status.setText(f'正在复制 {i}/{t}…')))
        self._copy_thread.done.connect(lambda n: self.on_copy_done(n, dest))
        self._copy_thread.failed.connect(self.on_copy_fail)
        self._copy_thread.start()

    def on_copy_done(self, n, dest):
        self.update_selection()
        self.prog.hide()
        lowq = int(getattr(self, '_copy_lowq', 0) or 0)
        msg = f'{n} 张标准色已复制到：\n{dest}'
        self.status.setText(f'已完成 · {n} 张已复制到本地')
        self.status.setStyleSheet(f'color:{SUCCESS};')
        self.set_download_state('ok', '刚刚复制原图成功')
        if lowq:
            msg += f'\n\n其中 {lowq} 张只拿到预览图（钉钉原图被限流）。'
        if base.dlg_confirm(self, '复制完成', msg + '\n\n是否打开该文件夹？', ok='打开文件夹'):
            os.startfile(dest)

    def on_copy_fail(self, msg):
        self.update_selection()
        self.prog.hide()
        self.status.setText('复制失败 · 详见弹窗')
        self.status.setStyleSheet(f'color:{DANGER};')
        head, _, detail = msg.partition('\n')
        auth_bad = ('401' in msg) or ('403' in msg) or ('登录' in msg) \
            or ('unauthorized' in msg.lower()) or ('cookie' in msg.lower())
        if auth_bad:
            self.set_download_state('login', '复制线程报告登录态失效')
            if base.dlg_confirm(self, '复制失败 · 图片不能下载',
                                (head or '钉钉登录状态可能已失效。') +
                                '\n\n是否现在同步钉钉、重新扫码后再复制？',
                                ok='同步钉钉', cancel='稍后再试'):
                self.sync_dingtalk()
            return
        base.dlg_error(self, '复制失败', head or '复制过程中出错，请重试。', detail.strip())

    def show_contact_author(self):
        old = getattr(self, '_contact_dlg', None)
        if old is not None:
            try:
                old.showNormal()
                old.raise_()
                old.activateWindow()
                return
            except Exception:
                self._contact_dlg = None
        dlg = ContactAuthorDialog(self)
        self._contact_dlg = dlg
        dlg.destroyed.connect(lambda: setattr(self, '_contact_dlg', None))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def show_video_help(self):
        old = getattr(self, '_video_help_dlg', None)
        if old is not None:
            try:
                old.showNormal()
                old.raise_()
                old.activateWindow()
                return
            except Exception:
                self._video_help_dlg = None
        dlg = VideoHelpDialog(self)
        self._video_help_dlg = dlg
        dlg.destroyed.connect(lambda: setattr(self, '_video_help_dlg', None))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def show_usage_tips(self):
        base.dlg_info(
            self,
            '四步完成一次对色',
            '粘贴色单 → 查找标准色 → 核对绿色标准色卡 → 勾选复制',
            '1. 左侧粘贴 ERP 色单，每行一条；行号与结果表序号对应。\n'
            '2. 黄色高亮 = 系统识别出的标准色号；「先确认色号」可双击修正。\n'
            '3. 中央结果表每行 76px，同屏约 9～10 条；点行看右侧大图与候选来源。\n'
            '4. 绿色「标准色卡」才是该面料标准图；灰色「无标准色」是普通下单记录。\n'
            '5. 勾选后点底部「复制已选」；只复制图片，不改源文件。\n'
            '6. 底部「图片下载正常」表示钉钉图片通道可用；变成黄色提示时，先点它，按提示同步钉钉。\n'
            '7. 提需求、满意度或优化建议，点右上角「反馈建议」；当前先存本机，接入钉钉表后统一同步。\n'
            '8. 详情面板可收起；↑↓ 键在结果表中连续切换核对。')

    # ---------------- Tray / close ----------------
    def _init_tray(self):
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QtGui.QIcon(APP_ICON if os.path.exists(APP_ICON) else base.icon_path())
        self.tray = QtWidgets.QSystemTrayIcon(icon, self)
        self.tray.setToolTip(APP_NAME + ' · 双击打开')
        menu = QtWidgets.QMenu()
        self.tray_menu = menu
        act_open = menu.addAction('打开主界面')
        act_open.triggered.connect(self.restore_from_tray)
        menu.addSeparator()
        act_quit = menu.addAction('退出')
        act_quit.triggered.connect(self.quit_from_tray)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason in (QtWidgets.QSystemTrayIcon.DoubleClick,
                      QtWidgets.QSystemTrayIcon.Trigger):
            self.restore_from_tray()

    def restore_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_from_tray(self):
        self._really_quit = True
        if self.tray:
            self.tray.hide()
        self.close()
        QtWidgets.QApplication.quit()

    def hide_to_tray(self):
        if not self.tray:
            return
        self.hide()
        if not self._tray_tip_shown:
            self._tray_tip_shown = True
            self.tray.showMessage('标准色查询助手',
                                  '程序仍在后台运行。双击托盘图标可重新打开。',
                                  QtWidgets.QSystemTrayIcon.Information, 3500)

    def closeEvent(self, e):
        if not self._really_quit and self.tray:
            self.settings.setValue('geometry', self.saveGeometry())
            self.settings.setValue('split', self.body.saveState())
            self.settings.setValue('vsplitRatio', float(getattr(self, '_vsplit_ratio', 0.25)))
            self.settings.setValue('dest', self.dest_edit.text().strip())
            e.ignore()
            self.hide_to_tray()
            return
        self.settings.setValue('geometry', self.saveGeometry())
        self.settings.setValue('split', self.body.saveState())
        self.settings.setValue('vsplitRatio', float(getattr(self, '_vsplit_ratio', 0.25)))
        self.settings.setValue('dest', self.dest_edit.text().strip())
        for name in ('_sync_thread', '_copy_thread', '_search_thread',
                     '_health_thread'):
            th = getattr(self, name, None)
            try:
                if th and th.isRunning():
                    if hasattr(th, 'stop'):
                        th.stop()
                    th.wait(16000 if name == '_health_thread' else 3000)
            except Exception:
                pass
        super().closeEvent(e)

    def showEvent(self, ev):
        super().showEvent(ev)
        base.dark_title_bar(self, False)
        if not getattr(self, '_input_state_restored', False):
            self._input_state_restored = True
            try:
                if int(self.settings.value('inputCollapsed', 0) or 0):
                    self.toggle_input_panel(True)
            except Exception:
                pass
        self._adapt_layout()
        self._place_hint()
        self._rescale_preview()
        for ms in (200, 600, 1400):
            QtCore.QTimer.singleShot(ms, lambda: base.dark_title_bar(self, False))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._adapt_layout()
        self._place_hint()
        self._fit_detail_title()
        self._fit_detail_code()
        self._rescale_preview()

    def _place_hint(self):
        if not hasattr(self, 'editor_hint'):
            return
        vp = self.editor.viewport()
        self.editor_hint.setGeometry(8, 8, max(0, vp.width() - 16),
                                     max(0, vp.height() - 16))


def main():
    wf_logging.setup(APP_VERSION, APP_UI_LABEL)
    log = wf_logging.get()
    try:
        app = QtWidgets.QApplication(sys.argv)
    except Exception:
        log.exception('QApplication 初始化失败')
        raise
    base.force_light(app)
    base.install_translator(app)
    if os.path.exists(APP_ICON):
        app.setWindowIcon(QtGui.QIcon(APP_ICON))
    app.setStyleSheet(base.QSS + V2_QSS)
    f = app.font()
    f.setFamily('Microsoft YaHei UI')
    f.setPointSize(9)
    app.setFont(f)
    w = MainWindow()
    w.show()
    size = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--v2size=')), None)
    if size:
        try:
            ww, hh = size.lower().split('x')
            w.resize(int(ww), int(hh))
        except Exception:
            pass

    resume = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--resume=')), None)
    if resume and os.path.exists(resume):
        try:
            with open(resume, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if data.get('text'):
                w.editor.setPlainText(data['text'])
            if data.get('dest'):
                fixed_dest = repair_existing_dir(data['dest'])
                if fixed_dest:
                    w.dest_edit.setText(fixed_dest)
        except Exception:
            pass
        try:
            os.remove(resume)
        except OSError:
            pass
    if '--auto-sync' in sys.argv:
        QtCore.QTimer.singleShot(6000, w.sync_dingtalk)
    if '--help-video' in sys.argv:
        QtCore.QTimer.singleShot(800, w.show_video_help)
    if '--contact' in sys.argv:
        QtCore.QTimer.singleShot(800, w.show_contact_author)

    shot = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--v2shot=')), None)
    if shot:
        QtCore.QTimer.singleShot(3000, lambda: (w.grab().save(shot), app.quit()))

    sstd = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--v2shotstd=')), None)
    if sstd:
        def std_take():
            w.print_mode.setChecked(False)
            try:
                with open(sstd, 'r', encoding='utf-8') as f:
                    w.editor.setPlainText(f.read())
                QtCore.QTimer.singleShot(0, w.editor.reveal_first_code)
                app.processEvents()
            except OSError:
                app.quit()
                return
            w.do_search()

            def grab_std():
                if w._search_thread and w._search_thread.isRunning():
                    QtCore.QTimer.singleShot(800, grab_std)
                    return
                sel = next((a.split('=', 1)[1] for a in sys.argv
                            if a.startswith('--v2sel=')), '')
                if sel:
                    try:
                        w.table.setCurrentCell(int(sel), 3)
                    except Exception:
                        pass
                app.processEvents()
                if '--v2detail' in sys.argv:
                    w.detail_toggle.click()
                    app.processEvents()
                if '--v2detailclose' in sys.argv:
                    w.detail_toggle.click()
                    app.processEvents()
                w.grab().save(sstd.rsplit('.', 1)[0] + '.png')
                app.quit()
            QtCore.QTimer.singleShot(1800, grab_std)
        QtCore.QTimer.singleShot(1800, std_take)

    v2fix = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--v2shotfix=')), None)
    if v2fix:
        def fix_take():
            try:
                with open(v2fix, 'r', encoding='utf-8') as f:
                    w.editor.setPlainText(f.read())
            except OSError:
                app.quit()
                return
            w.do_search()

            def grab_fix():
                if (w._search_thread and w._search_thread.isRunning()) or not w.rows:
                    QtCore.QTimer.singleShot(800, grab_fix)
                    return
                dlg = base.FixSearchDialog(w.rows[0], w)
                dlg.show()
                app.processEvents()
                dlg.grab().save(v2fix.rsplit('.', 1)[0] + '_fix.png')
                dlg.close()
                app.quit()
            QtCore.QTimer.singleShot(1800, grab_fix)
        QtCore.QTimer.singleShot(1800, fix_take)

    log.info('进入事件循环')
    code = app.exec()
    log.info('事件循环结束，返回码=%s，really_quit=%s', code, getattr(w, '_really_quit', None))
    return code


if __name__ == '__main__':
    main()






