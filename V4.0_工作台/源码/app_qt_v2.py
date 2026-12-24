# -*- coding: utf-8 -*-
"""标准色查询助手 · 标准色检索工作台（V3.4 交付版）

业务逻辑全部复用 core / dd 与 v70 的搜索、同步、复制线程；
本文件只重做表现层：顶部工具栏 + 左输入面板 + 中央紧凑结果表 +
按需展开的右侧详情面板 + 固定底部操作区。
"""
import csv
import html
from pathlib import Path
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
import studio
import workbench
import workspace_ui
import sync_schedule
import feedback_store
import feedback_ui
import feedback_images
from preferences_ui import SettingsDialog
import review
import review2

# 单文件版启动时后台线程会立即探测钉钉缩略图；先在主线程完成 PIL 插件导入，
# 避免后台线程首次 import 触发 Pillow 懒加载在 Python 3.13 / PyInstaller 下崩溃。
from PIL import Image as _PILImage
_PILImage.init()

# ---------------- Design Tokens / V2.0 ----------------
PRIMARY = '#1956C5'
PRIMARY_HOVER = '#103F9F'
PRIMARY_SOFT = '#EEF3FF'
WORKSPACE = '#F1F5FA'
PANEL = '#FFFFFF'
BORDER = '#D9E1ED'
BORDER_SOFT = '#EFEFF2'
TEXT = '#172B46'
MUTED = '#4C607A'
FAINT = '#60728A'
SUCCESS = '#087353'
SUCCESS_SOFT = '#EDF8F2'
WARN = '#995006'
WARN_SOFT = '#FFF7E8'
DANGER = '#B33240'
DANGER_SOFT = '#FFF0F0'
HOVER = '#F3F7FC'
SELECTED = '#E8F1FF'
BRAND_NAVY = '#001459'
BRAND_BLUE = '#0A6CFF'

FONT_UI = '"Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"'
FONT_MONO = '"Cascadia Mono", "Consolas", "Microsoft YaHei UI"'

APP_NAME = 'WF沃芙 标准色查询助手'
APP_VERSION = 'V4.0.14'
APP_UI_LABEL = APP_VERSION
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
QTextEdit#editor:focus { border: 1px solid #3978DB; }

QLineEdit { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 6px;
            padding: 0 10px; min-height: 34px; color: %(TEXT)s; font-size: 12px; }
QLineEdit:focus { border: 1px solid #3978DB; }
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
QScrollBar::handle:vertical:hover { background: #60728A; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 7px; margin: 1px 2px; }
QScrollBar::handle:horizontal { background: #D4D4D8; border-radius: 4px; min-width: 36px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QSplitter::handle { background: %(BORDER)s; }
QSplitter::handle:horizontal { width: 12px; }
QSplitter::handle:vertical { height: 1px; }
''' % dict(FONT_UI=FONT_UI, FONT_MONO=FONT_MONO, PRIMARY=PRIMARY, PRIMARY_HOVER=PRIMARY_HOVER,
           PRIMARY_SOFT=PRIMARY_SOFT, WORKSPACE=WORKSPACE, PANEL=PANEL, BORDER=BORDER,
           BORDER_SOFT=BORDER_SOFT, TEXT=TEXT, MUTED=MUTED, FAINT=FAINT, SUCCESS=SUCCESS,
           SUCCESS_SOFT=SUCCESS_SOFT, HOVER=HOVER, SELECTED=SELECTED, DANGER=DANGER,
           BRAND_NAVY=BRAND_NAVY, WARN=WARN,
           ARROW=base.asset_path('chevron_down.png').replace('\\', '/'),
           CHECK=base.asset_path('check_white.png').replace('\\', '/'))


V2_QSS += """
QFrame#topbar { border-top: 3px solid #1956C5; }
QLabel#brandTitle { font-size: 16px; }
QLabel#brandSub { font-size: 11px; color: #526580; }
QLabel#panelTitle { font-size: 15px; color: #122C50; }
QLabel#countChip { font-size: 12px; font-weight: 600; }
QLabel#scopeHint { padding: 3px 8px; font-size: 11px; border: none; background: #EAF2FF; }
QTextEdit#editor { font-size: 13px; background: #F8FAFD; border-radius: 5px; }
QTextEdit#editor:focus { background: white; border: 1px solid #1956C5; }
QPushButton:focus, QComboBox:focus, QCheckBox:focus { outline: 2px solid #548BDE; }
QPushButton#filter { color: #425875; background: #EFF3F8; font-size: 12px;
    border-radius: 5px; min-height: 28px; padding: 0 10px; }
QPushButton#filter:hover { background: #DFEAFB; }
QPushButton#filter:checked { color: white; background: #1956C5; font-weight: 600; }
QPushButton#filter:disabled { color: #69798E; background: #F5F7FA; }
QHeaderView::section { background: #EFF4FA; color: #374F70; font-size: 12px; font-weight: 600; }
QTableWidget#resultTable::item { border-bottom: 1px solid #E3EAF3; }
QLineEdit#destEdit { background: #F5F8FC; border: 1px solid #D9E1ED; font-size: 12px; }
QFrame#statusbar { background: #F1F5FA; }
QLabel#statusText, QLabel#statusRight { font-size: 11px; }
QPushButton#primary { border-radius: 6px; font-size: 13px; font-weight: 600; }
QPushButton#primary:disabled { background: #E3EAF3; color: #576C88; }
"""

V2_QSS += studio.QSS

V2_QSS += f"""
QFrame#navigation {{background:{PANEL}; border:none; border-right:1px solid {BORDER};}}
QPushButton#navItem {{text-align:left; padding:0 9px; color:{MUTED}; font-size:13px;}}
QPushButton#navItem[active="true"] {{background:{PRIMARY_SOFT};color:{PRIMARY};font-weight:600;}}
QPushButton#navItem:hover {{background:{HOVER};}}
QListWidget#recentList,QListWidget#settingsCategories {{border:0; background:{PANEL}; outline:0;}}
QListWidget#recentList::item {{padding:0 12px; border-bottom:1px solid {BORDER_SOFT};}}
QListWidget#recentList::item:selected,QListWidget#settingsCategories::item:selected {{
    background:{PRIMARY_SOFT};color:{PRIMARY};border-radius:5px;}}
QListWidget#settingsCategories::item {{padding:8px;}}
QTableView#resultTable {{background:{PANEL};border:0;selection-background-color:{SELECTED};
    selection-color:{TEXT};gridline-color:{BORDER_SOFT};}}
QTableView#resultTable::item {{padding:0 7px;border-bottom:1px solid {BORDER_SOFT};}}
QTableView#resultTable::item:selected {{background:{SELECTED};color:{TEXT};}}
QTableView#resultTable::indicator {{width:15px;height:15px;}}
QLineEdit:focus,QSpinBox:focus {{border:1px solid {PRIMARY};}}
QSpinBox {{border:1px solid {BORDER};border-radius:6px;padding:6px;background:{PANEL};}}
"""

V2_QSS += f"""
QFrame#resultWorkspace {{background:transparent;border:0;}}
QWidget#resultHeader {{background:{PANEL};border:0;border-radius:7px;}}
QFrame#resultsTools {{background:{PANEL};border:0;}}
QLabel#queryTitle {{font-size:20px;font-weight:600;color:{TEXT};}}
QPushButton#filter {{background:transparent;color:{MUTED};border-radius:0;
    padding:0 10px;font-weight:500;border-bottom:2px solid transparent;}}
QPushButton#filter:checked {{background:transparent;color:{PRIMARY};border-bottom:2px solid {PRIMARY};}}
QPushButton#filter:hover {{background:{HOVER};}}
QTableView#resultTable {{background:{PANEL};alternate-background-color:{HOVER};
    border-bottom:1px solid {BORDER};}}
QHeaderView::section {{font-weight:500;}}
"""

V2_QSS += f"""
QListView#reviewGallery {{background:{WORKSPACE};border:0;outline:0;}}
QLabel#footerSummary {{color:{TEXT};font-size:12px;font-weight:600;}}
QLabel#meta {{color:{MUTED};font-size:12px;}}
QLabel#detailMetaKey {{font-size:11px;}}
QLabel#detailFile {{font-size:11px;}}
QLabel#statusText,QLabel#statusRight {{font-size:11.5px;}}
QPushButton#ghost {{font-size:12px;}}
"""

V2_QSS += workspace_ui.STYLE


class ElideLabel(QtWidgets.QLabel):
    def __init__(self, text='', parent=None, mode=Qt.ElideRight):
        super().__init__(parent)
        self._full = text or ''
        self._mode = mode
        self.setWordWrap(False)
        QtWidgets.QLabel.setText(self, self._full)

    def setText(self, text):
        self._full = text or ''
        self.setToolTip(self._full)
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
    'filter': '<path d="M3 5h18l-7 8v5l-4 2v-7z"/>',
    'sort': '<path d="M6 4v16m-4-4 4 4 4-4M12 5h10m-10 6h7m-7 6h4"/>',
    'group': '<rect x="3" y="4" width="18" height="6" rx="1"/><rect x="3" y="14" width="18" height="6" rx="1"/>',
    'fields': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m6-16v16"/>',
    'chevron-right': '<path d="m9 18 6-6-6-6"/>',
    'panel': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
    'image': '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-4.5-4.5L9 18"/>',
    'alert': '<path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.7 2.4 17.1A2 2 0 0 0 4.1 20h15.8a2 2 0 0 0 1.7-2.9L13.7 3.7a2 2 0 0 0-3.4 0z"/>',
    'download': '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
    'sliders': '<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M1 14h6"/><path d="M9 8h6"/><path d="M17 16h6"/>',
}


def svg_pixmap(name, size=16, color='#4C607A'):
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


def svg_icon(name, color='#4C607A'):
    return QtGui.QIcon(svg_pixmap(name, 16, color))


class PreviewLabel(ClickLabel):
    """通知外层以新的可见尺寸重新缩放原图。"""
    resized = QtCore.Signal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()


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
            p.setBrush(color if i < filled else QtGui.QColor('#D9E1ED'))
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
        self.text.setStyleSheet(f'color:{TEXT};font-size:12px;background:transparent;')
        h.addWidget(self.text, 0, Qt.AlignVCenter)
        h.addStretch(1)

    def set_kind(self, text, color=MUTED, strong=False, tag=False):
        self.dot.setStyleSheet(f'color:{color};font-size:8px;background:transparent;')
        self.text.setText(text)
        if tag:
            self.dot.hide()
            self.text.setStyleSheet(
                f'color:{color};font-size:12px;font-weight:600;'
                f'background:{WARN_SOFT if color == WARN else SUCCESS_SOFT};border:none;'

                'border-radius:4px;padding:3px 8px;')
        else:
            self.dot.show()
            self.text.setStyleSheet(
                f'color:{TEXT if strong else "#52525B"};font-size:11px;'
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
            'QScrollBar::handle:horizontal:hover{background:#60728A;}'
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

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.document().isEmpty():
            workspace_ui.paint_swatches(self.viewport())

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
        self.gutter.setVisible(bool(self.toPlainText().strip()))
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
        return '标准色集合'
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
    # 标准色集合里已勾「标准色」且色号精确对上的，是产品侧权威卡；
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


class FeedbackDialog(feedback_ui.WorkDialog):
    """提交新反馈，不读取或上传旧版仅保存在本机的记录。"""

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
        workspace_ui.fit_window(self, 640, 654)
        self.setMinimumSize(500, 420)
        self.setObjectName('feedbackDialog')
        self.record = None
        self.delivery_warning = ''

        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(8)

        title = QtWidgets.QLabel('反馈与建议')
        title.setObjectName('panelTitle')
        v.addWidget(title)

        sub = QtWidgets.QLabel('反馈将加密提交到公司共享盘，仅供反馈管理员查看。断网时先保存在本机。')
        sub.setObjectName('meta')
        sub.setWordWrap(True)
        v.addWidget(sub)

        form = QtWidgets.QGridLayout()
        form.setColumnStretch(1, 1)
        form.setRowStretch(2, 1)
        form.setContentsMargins(0, 4, 0, 0)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        self.type_combo = QtWidgets.QComboBox()
        self.type_combo.addItems(self.TYPES)
        self.type_combo.setFixedHeight(34)
        form.addWidget(QtWidgets.QLabel('类型'), 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
        form.addWidget(self.type_combo, 0, 1)

        self.sat_combo = QtWidgets.QComboBox()
        for label, value in self.SATISFACTION:
            self.sat_combo.addItem(label, value)
        self.sat_combo.setFixedHeight(34)
        form.addWidget(QtWidgets.QLabel('满意度（可选）'), 1, 0, Qt.AlignLeft | Qt.AlignVCenter)
        form.addWidget(self.sat_combo, 1, 1)

        self.attachments = feedback_images.Attachments(self)
        self.editor = feedback_images.FeedbackEditor(self.attachments)
        self.editor.setPlaceholderText(
            '写下问题或建议，也可以直接粘贴截图。')
        self.editor.setMinimumHeight(86)
        self.editor.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        form.addWidget(QtWidgets.QLabel('内容'), 2, 0, Qt.AlignLeft | Qt.AlignTop)
        form.addWidget(self.editor, 2, 1)

        form.addWidget(QtWidgets.QLabel('截图（可选）'), 3, 0, Qt.AlignLeft | Qt.AlignVCenter)
        form.addWidget(self.attachments, 3, 1)
        self.contact = QtWidgets.QLineEdit()
        self.contact.setPlaceholderText('姓名 / 部门 / 手机号（可不填）')
        self.contact.setFixedHeight(34)
        form.addWidget(QtWidgets.QLabel('联系方式'), 4, 0, Qt.AlignLeft | Qt.AlignVCenter)
        form.addWidget(self.contact, 4, 1)

        self.allow_contact = QtWidgets.QCheckBox('可以联系我进一步了解这条反馈')
        self.contact.setEnabled(False)
        self.allow_contact.toggled.connect(self.contact.setEnabled)
        self.allow_contact.toggled.connect(lambda on: None if on else self.contact.clear())
        form.addWidget(self.allow_contact, 5, 1)
        v.addLayout(form, 1)

        self.copy_chk = QtWidgets.QCheckBox('提交后复制反馈文字（不含截图）')
        v.addWidget(self.copy_chk)

        self.notice = QtWidgets.QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setObjectName('statusRight')
        self.notice.setWordWrap(True)
        v.addWidget(self.notice)

        contact_link = QtWidgets.QPushButton('也可以直接找作者小彻 · 钉钉扫码')
        contact_link.setObjectName('linkBtn')
        contact_link.setCursor(Qt.PointingHandCursor)
        contact_link.setStyleSheet('text-align:left;padding:0;')
        contact_link.clicked.connect(self.open_contact)
        v.addWidget(contact_link)

        btns = QtWidgets.QHBoxLayout()
        self.retry_btn = QtWidgets.QPushButton('补传')
        self.retry_btn.clicked.connect(self.retry_pending)
        btns.addWidget(self.retry_btn)
        self.show_pending()
        btns.addStretch(1)
        cancel = QtWidgets.QPushButton('取消')
        cancel.setObjectName('secondary')
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        save = QtWidgets.QPushButton('提交反馈')
        save.setObjectName('primary')
        save.clicked.connect(self.on_save)
        btns.addWidget(save)
        v.addLayout(btns)

        self.setAcceptDrops(True)
        self.contact.setAcceptDrops(False)
        for widget in [self, *self.findChildren(QtWidgets.QWidget)]:
            widget.installEventFilter(self)
        self.type_combo.currentTextChanged.connect(self.on_type_changed)
        self.on_type_changed(self.type_combo.currentText())

    def eventFilter(self, watched, event):
        if (event.type() == QtCore.QEvent.KeyPress and not self.busy
                and event.matches(QtGui.QKeySequence.Paste)):
            mime = QtWidgets.QApplication.clipboard().mimeData()
            if self.attachments.accepts(mime):
                self.attachments.add_mime(mime)
                return True
        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event):
        self.attachments.dragEnterEvent(event)

    def dropEvent(self, event):
        self.attachments.dropEvent(event)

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
        if not content and not self.attachments.images:
            base.dlg_info(self, '还差内容', '请填写反馈内容或添加截图。')
            self.editor.setFocus()
            return
        rec = {
            'feedback_id': uuid.uuid4().hex,
            'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'type': self.type_combo.currentText(),
            'satisfaction': self.sat_combo.currentData() or '',
            'content': content,
            'images': tuple(self.attachments.images),
            'contact': self.contact.text().strip() if self.allow_contact.isChecked() else '',
            'allow_contact': bool(self.allow_contact.isChecked()),
            'app_version': APP_VERSION,
        }
        self.record = rec
        self.start_job(lambda: feedback_store.submit(rec), '正在加密并提交反馈…')

    def show_pending(self):
        pending = feedback_store.has_pending()
        self.retry_btn.setVisible(pending)
        self.notice.setText('有反馈尚未发送，连接公司内网后可补传。' if pending else
                            '截图将随反馈加密提交，请先遮挡敏感信息。')

    def retry_pending(self):
        self.record = None
        self.start_job(feedback_store.retry, '正在补传本机反馈…')

    def completed(self, result):
        count, warning = result
        self.show_pending()
        rec = self.record
        if rec is None:
            self.notice.setText(warning or f'已补传 {count} 条反馈')
            return
        self.delivery_warning = warning
        if warning:
            QtWidgets.QMessageBox.warning(self, '反馈已暂存，尚未全部送达', warning)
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
        workspace_ui.fit_window(self, 800, 640)
        self.setMinimumSize(720, 508)
        self.setStyleSheet(
            'QDialog{background:#F3F5F9;}'
            'QFrame#caHead{background:#FFFFFF;border-bottom:1px solid #E5E7EB;}'
            'QLabel#caKicker{color:#1956C5;font-size:12px;font-weight:700;}'
            'QLabel#caTitle{color:#111827;font-size:23px;font-weight:700;}'
            'QLabel#caSub{color:#6B7280;font-size:11px;}'
            'QFrame#caCard{background:#FFFFFF;border:1px solid #E5E7EB;border-radius:14px;}'
            'QLabel#caName{color:#111827;font-size:16px;font-weight:700;}'
            'QLabel#caRole{color:#4C607A;font-size:11px;}'
            'QLabel#caSection{color:#111827;font-size:12px;font-weight:700;}'
            'QLabel#caBody{color:#3F3F46;font-size:11px;}'
            'QLabel#caNote{background:#EDF8F2;color:#166534;border-radius:9px;'
            'padding:10px 12px;font-size:12px;}'
            'QPushButton#caPrimary{background:#1956C5;color:#FFFFFF;border:0;'
            'border-radius:7px;height:34px;padding:0 16px;font-size:11px;font-weight:700;}'
            'QPushButton#caPrimary:hover{background:#103F9F;}'
            'QPushButton#caGhost{background:#FFFFFF;color:#1956C5;border:1px solid #C9D7FF;'
            'border-radius:7px;height:32px;padding:0 12px;font-size:12px;font-weight:600;}'
            'QPushButton#caGhost:hover{background:#EEF3FF;}'
            'QPushButton#caQuiet{background:#FFFFFF;color:#52525B;border:1px solid #D9E1ED;'
            'border-radius:7px;height:32px;padding:0 12px;font-size:11px;}'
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
        avatar.setStyleSheet('background:#1956C5;color:#FFFFFF;border-radius:16px;'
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
        self.qr_label = workspace_ui.FitImage()
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setStyleSheet("border:none;background:white;")
        if not self.qr_pixmap.isNull():
            self.qr_label.setPixmap(self.qr_pixmap)
        else:
            self.qr_label.setText('二维码未随包\n请重新安装完整安装包')
            self.qr_label.setStyleSheet('color:#60728A;font-size:12px;')
        qv.addWidget(self.qr_label, 1)
        tip = QtWidgets.QLabel('用钉钉「扫一扫」，加小彻好友')
        tip.setAlignment(Qt.AlignCenter)
        tip.setStyleSheet('color:#4C607A;font-size:12px;border:0;background:transparent;')
        qv.addWidget(tip)
        lv.addWidget(qr_box, 1)
        bh.addWidget(left, 0)

        right = QtWidgets.QVBoxLayout()
        right.setSpacing(10)
        section = QtWidgets.QLabel('这些问题都可以找我')
        section.setObjectName('caSection')
        right.addWidget(section)
        topics = [
            ('使用问题', '色单贴了查不到、下载失败、帮助视频打不开'),
            ('色号 / 品名', '新品名或新厂家没有显示、标准色集合与结果对不上'),
            ('同步异常', '钉钉登录失效、同步报错、图片下载失败'),
            ('提意见', '界面不顺手、流程想简化、希望增加的新功能'),
        ]
        for topic, text in topics:
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(8)
            dot = QtWidgets.QLabel('●')
            dot.setFixedWidth(10)
            dot.setStyleSheet('color:#1956C5;font-size:8px;')
            row.addWidget(dot, 0, Qt.AlignTop)
            lab = QtWidgets.QLabel(f'<b>{topic}</b><br><span style="color:#4C607A">{text}</span>')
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
        feedback_btn = QtWidgets.QPushButton('填写反馈')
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
            base.dlg_info(self, '反馈入口', '请从主界面右上角「反馈」填写反馈。')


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
            'QLabel#vhKicker{color:#1956C5;font-size:12px;font-weight:700;}'
            'QLabel#vhTitle{color:#111827;font-size:22px;font-weight:700;}'
            'QLabel#vhSub{color:#6B7280;font-size:11px;}'
            'QLabel#vhBadge{background:#EEF3FF;color:#1956C5;border-radius:9px;'
            'padding:4px 9px;font-size:12px;font-weight:700;}'
            'QFrame#vhVideoCard{background:#0B1020;border-radius:12px;}'
            'QFrame#vhControls{background:#FFFFFF;border:1px solid #E5E7EB;border-radius:9px;}'
            'QFrame#vhCard{background:#FFFFFF;border:1px solid #E5E7EB;border-radius:12px;}'
            'QLabel#vhCardTitle{color:#111827;font-size:13px;font-weight:700;}'
            'QLabel#vhStep{color:#3F3F46;font-size:11px;}'
            'QLabel#vhNote{background:#EDF8F2;color:#166534;border-radius:8px;'
            'padding:9px 11px;font-size:12px;}'
            'QPushButton#vhPrimary{background:#1956C5;color:#FFFFFF;border:0;'
            'border-radius:7px;height:34px;padding:0 15px;font-size:11px;font-weight:700;}'
            'QPushButton#vhPrimary:hover{background:#103F9F;}'
            'QPushButton#vhGhost{background:#FFFFFF;color:#1956C5;border:1px solid #C9D7FF;'
            'border-radius:7px;height:32px;padding:0 11px;font-size:12px;font-weight:600;}'
            'QPushButton#vhGhost:hover{background:#EEF3FF;}'
            'QPushButton#vhQuiet{background:#FFFFFF;color:#52525B;border:1px solid #D9E1ED;'
            'border-radius:7px;height:32px;padding:0 11px;font-size:11px;}'
            'QPushButton#vhQuiet:hover{background:#F4F4F5;}'
            'QSlider::groove:horizontal{height:4px;background:#E5E7EB;border-radius:2px;}'
            'QSlider::sub-page:horizontal{background:#1956C5;border-radius:2px;}'
            'QSlider::handle:horizontal{width:12px;margin:-4px 0;'
            'background:#1956C5;border-radius:6px;}'
            'QLabel#vhTime{color:#4C607A;font-size:12px;}'
            'QFrame#vhFoot{background:#FFFFFF;border-top:1px solid #E5E7EB;}'
            'QLabel#vhFootNote{color:#4C607A;font-size:12px;}'
        )
        workspace_ui.fit_window(self, 1240, 800)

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
        title = QtWidgets.QLabel('30 秒看懂：贴色单 → 查标准色 → 下载')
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
            ('05', '勾绿色行 → 下载', 'N 是图片数，不是勾选行数'),
        ]
        for no, name, hint in steps:
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(9)
            num = QtWidgets.QLabel(no)
            num.setFixedWidth(22)
            num.setStyleSheet('color:#1956C5;font-size:12px;font-weight:700;')
            row.addWidget(num, 0, Qt.AlignTop)
            txt = QtWidgets.QLabel(f'<b>{name}</b><br><span style="color:#4C607A">{hint}</span>')
            txt.setObjectName('vhStep')
            txt.setWordWrap(True)
            row.addWidget(txt, 1)
            sv.addLayout(row)
        sv.addStretch(1)
        note = QtWidgets.QLabel('默认勾选「只查标准色集合」。标准色集合确实没有，才取消勾选兜底。')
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
            '粘贴色单 → 查找标准色 → 核对绿色标准色卡 → 勾选下载',
            '1. 整张色单贴左侧，一行一条；行号与结果表序号对应。\n'
            '2. 默认只查标准色集合；标准色集合确实没有，才取消勾选兜底。\n'
            '3. 绿色「标准色卡」才是标准图；蓝色只是最近色。\n'
            '4. 勾选绿色行后点「下载已选 N」，N 是可下载图片数。')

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


def review_reason(req, cands, selected=None):
    """只影响勾选与核对提示，绝不删除候选。"""
    if not cands:
        return '未找到'
    score, rec = cands[0]
    if core.fabric_weight_conflict(req, selected or rec):
        return '克重待核'
    if rec.get('_manufacturer_review'):
        return '厂家待核'
    if selected is not None and selected is not rec:
        return '手动换卡'
    # 只使用色库明示的颜色证据。缺少标签的卡仍沿用基线判定。
    card_color = str(rec.get('color') or rec.get('pic_color') or '').strip()
    if (card_color and core.is_color_text(card_color)
            and core.request_is_pattern(req) and not core.record_is_combo(rec)):
        return '花型待核'
    if same_code_color_mismatch(rec, req):
        return '同码异色'
    if not getattr(req, 'is_print', False):
        if rec.get('src') == 'dd':
            if not core.is_standard_record(rec):
                return '表内未标'
            std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip('# ')
            if std and not core.test_table_code_exact(rec, std):
                return '色号待核'
        elif score < 150:
            return '来源待核'
    if len(cands) > 1:
        if any(s == score and core.rec_key(r) != core.rec_key(rec) for s, r in cands[1:]):
            return '多卡同分'
        if score < 150:
            return '分值偏低'
    return ''


def can_auto_select(req, cands):
    return not review_reason(req, cands)


class OriginalWorker(QtCore.QThread):
    progress = QtCore.Signal(int)

    def __init__(self, records, cookies):
        super().__init__()
        self.records = records
        self.cookies = cookies
        self.errors = []

    def run(self):
        for i, rec in enumerate(self.records, 1):
            if self.isInterruptionRequested():
                return
            try:
                if not dd.cached_original(rec):
                    if i > 1:
                        self.msleep(300)
                    self.cookies = self.cookies or dd.read_cookies()
                    dd.ensure_original(rec, self.cookies)
            except Exception as exc:
                reason = str(exc) if isinstance(exc, (dd.PlaceholderError, ValueError)) else type(exc).__name__
                self.errors.append((rec, reason))
            self.progress.emit(i)
        self.errors.extend(dd.audit_placeholder_items([r for r in self.records if dd.cached_original(r)]))


class OriginalProgress(QtWidgets.QDialog):
    """取消时等当前请求结束，防止后台线程随窗口销毁。"""
    def __init__(self, records, cookies, parent):
        super().__init__(parent)
        self.setWindowTitle('正在获取标准色原图')
        self.setMinimumWidth(380)
        layout = QtWidgets.QVBoxLayout(self)
        self.note = QtWidgets.QLabel('仅获取原图，无法下载时不会用缩略图替代。')
        layout.addWidget(self.note)
        bar = QtWidgets.QProgressBar()
        bar.setRange(0, len(records))
        bar.setValue(0)
        bar.setFormat('%v / %m')
        layout.addWidget(bar)
        self.cancel = QtWidgets.QPushButton('取消')
        self.cancel.clicked.connect(self.reject)
        layout.addWidget(self.cancel, 0, Qt.AlignRight)
        self.cancel.setAutoDefault(False)
        self.worker = OriginalWorker(records, cookies)
        self.worker.progress.connect(bar.setValue)
        self.worker.finished.connect(self.accept)
        self.cancelled = False

    def reject(self):
        self.cancelled = True
        self.worker.requestInterruption()
        self.cancel.setEnabled(False)
        self.note.setText('正在取消，等待当前请求结束…')

    def fetch(self):
        self.worker.start()
        self.exec()
        self.worker.wait()
        errors = self.worker.errors
        self.deleteLater()
        return None if self.cancelled else errors


class ResultRow:
    def __init__(self, idx, item, win):
        self.app = win
        self.idx = idx
        self.req = item['req']
        self.cands = item['cands']
        self.current = self.cands[0][1] if self.cands else None
        self.checked = False
        self.reason = review_reason(self.req, self.cands)

    def apply_cands(self, req, cands, selected=None):
        self.req = req
        self.cands = cands or []
        self.current = selected or (self.cands[0][1] if self.cands else None)
        self.reason = review_reason(req, self.cands, self.current)
        self.checked = bool(self.current and not self.reason and self.app.prefs['auto_select'] == '可靠候选')
        self.app.refresh_row(self.idx)
        if self.app.filters.checkedId() > 0:
            self.app.filter_buttons[0].click()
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
        # 首屏尺寸按「可用桌面区域」留出边距，保证 1366×768 笔电上标题栏、底部状态栏都在屏内。
        first_w = max(900, min(int(avail.width() * 0.94), 1440, avail.width() - 48))
        first_h = max(628, min(int(avail.height() * 0.94), 900, avail.height() - 64))
        self.resize(first_w, first_h)
        self.setMinimumSize(900, 600)
        self.records = []
        self.dd_records = []
        self.use_shared = False
        self.rows = []
        self.dest = ''
        self._scan_thread = None
        self._sync_thread = None
        self._sync_lock = QtCore.QLockFile(os.path.join(dd.APP_DIR, 'library-sync.lock'))
        self._sync_lock.setStaleLockTime(0)
        QtWidgets.QApplication.instance().aboutToQuit.connect(self._stop_library_sync)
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
        self.settings = QtCore.QSettings('标准色助手', '标准色查询助手 V4.0')
        self.prefs = workbench.preferences(self.settings)
        if self.prefs['scope'] in dd.LEGACY_SHEET_NAMES:
            self.prefs['scope'] = dd.TEST_SHEET[0]
        self.palette_tokens = dict(primary=PRIMARY, warn=WARN, success=SUCCESS, danger=DANGER, highlight=PRIMARY_SOFT, panel=PANEL, muted=MUTED,
                                   border=BORDER, success_soft=SUCCESS_SOFT,
                                   warn_soft=WARN_SOFT, danger_soft=DANGER_SOFT,
                                   text=TEXT, workspace=WORKSPACE)
        self.table_font_size = 14
        self._sidebar_open = self.prefs['sidebar_open']
        self._editing = True
        self._review_mode = 'table'
        self._result_time = ''
        self._code_widths = {}
        self._user_input_height = max(145, min(550, self.settings.value('inputHeight', 208, type=int)))
        self._really_quit = False
        self._tray_tip_shown = False
        self.tray = None
        self._detail_visible = True
        self._detail_ratio = max(.18, min(.45, self.settings.value('detailRatio', .34, type=float)))
        self._detail_pinned = False
        self._dd_built = 0
        self._review_query_id = ''
        self._review_scope = ''
        # 顶部同步状态：ok / syncing / failed / none；时间戳只记录「最后一次成功」。
        self._last_sync_ts = 0
        self._sync_state = 'none'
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

        work = QtWidgets.QWidget()
        out = QtWidgets.QVBoxLayout(work)
        self.work_layout = out
        out.setContentsMargins(18, 14, 18, 0)
        out.setSpacing(8)
        shell = QtWidgets.QWidget()
        shell_layout = QtWidgets.QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        self.sidebar = self._build_sidebar()
        shell_layout.addWidget(self.sidebar)
        shell_layout.addWidget(work, 1)
        lay.addWidget(shell, 1)
        self.work_split = QtWidgets.QSplitter(Qt.Vertical)
        self.work_split.setChildrenCollapsible(False)
        self.work_split.setHandleWidth(10)
        self.work_split.setStyleSheet("QSplitter::handle:vertical {height:10px;background:#F1F5FA;}")
        self.entry = self._build_input_panel()
        self.input_area = workbench.ActiveStack()
        self.input_area.addWidget(self.entry)
        self.summary = self._build_summary()
        self.summary.setMinimumHeight(66)
        self.input_area.addWidget(self.summary)
        self.work_split.addWidget(self.input_area)
        self.body = QtWidgets.QSplitter(Qt.Horizontal)
        self.body.setObjectName('body')
        self.body.setChildrenCollapsible(False)
        self.body.setHandleWidth(12)
        self.body.setStyleSheet('QSplitter::handle:horizontal {width:12px;background:#F1F5FA;}')
        self.center_panel = self._build_center_panel()
        self.detail_panel = self._build_detail_panel()
        self.body.addWidget(self.work_split)
        self.body.addWidget(self.detail_panel)
        self.body.handle(1).setFixedWidth(12)
        self.body.setStretchFactor(0, 1)
        self.body.setStretchFactor(1, 0)
        self.body.setSizes([72, 28])
        self.work_split.addWidget(self.center_panel)
        self.work_split.setStretchFactor(0, 0)
        self.work_split.setStretchFactor(1, 1)
        self.work_split.setSizes([202, 510])
        out.addWidget(self.body, 1)
        self.recent_panel = self._build_recent_panel()
        out.addWidget(self.recent_panel, 1)
        self.footer = self._build_footer()
        out.addWidget(self.footer)
        self.work_split.splitterMoved.connect(self._remember_input_height)
        self.body.splitterMoved.connect(self._on_body_moved)
        lay.addWidget(self._build_statusbar())

        self.load_index()
        self.update_parsed()
        self._refresh_review_badge()
        self.restore_window()
        header_state = self.settings.value('header')
        if header_state:
            self.table.horizontalHeader().restoreState(header_state)
        header = self.table.horizontalHeader()
        if all(header.visualIndex(column) == column for column in range(len(workbench.COLUMNS))):
            self._order_default_columns()
        for column in workbench.REQUIRED:
            self.table.setColumnHidden(column, False)
        self.apply_preferences(initial=True)
        self._resume_sync = '--auto-sync' in sys.argv
        self._sync_timer = QtCore.QTimer(self)
        self._sync_timer.timeout.connect(self._automatic_sync)
        self._configure_sync_timer()
        self._refresh_recent()
        self._update_workspace()

        sc = QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Return'), self)
        sc.activated.connect(self.request_search)
        QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Shift+V'), self, activated=self.paste_clipboard)
        QtGui.QShortcut(QtGui.QKeySequence('Ctrl+L'), self, activated=self.edit_order)
        self._init_tray()
        self.editor.setFocus()
        self.download_chip.hide()
        self.install_workbench_shortcuts()
        # 共享盘上的更新清单仅手动检查，启动时只自动检查网络地址。
        if updater.load_config().get('manifest', '').lower().startswith(('https://', 'http://')):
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
        bar.setFixedHeight(58)
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(20, 0, 18, 0)
        h.setSpacing(0)

        h.setContentsMargins(22,0,22,0)
        h.setSpacing(10)
        brand = QtWidgets.QWidget()
        bh = QtWidgets.QHBoxLayout(brand)
        bh.setContentsMargins(0, 0, 0, 0)
        bh.setSpacing(10)
        mark = QtWidgets.QLabel()
        mark.setObjectName('originalBrandMark')
        mark.setFixedSize(32, 32)
        pm = QtGui.QPixmap(BRAND_MARK)
        if not pm.isNull():
            mark.setPixmap(pm.scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        mark.setStyleSheet('background:transparent;')
        bh.addWidget(mark, 0, Qt.AlignVCenter)

        bc = QtWidgets.QHBoxLayout()
        bc.setContentsMargins(0, 0, 0, 0)
        bc.setSpacing(10)
        title = QtWidgets.QLabel('沃芙 · 标准色查询')
        title.setObjectName('brandTitle')
        title.setAccessibleName('沃芙标准色查询')
        bc.addWidget(title)
        sub = QtWidgets.QLabel(APP_VERSION)
        sub.setFixedHeight(22)
        sub.setObjectName('brandSub')
        bc.addWidget(sub)
        bh.addLayout(bc)
        h.addWidget(brand, 0, Qt.AlignVCenter)

        h.addStretch()
        self.sync_lbl = QtWidgets.QLabel('暂未同步')
        self.sync_lbl.setObjectName('topStatus')
        self.sync_lbl.setTextFormat(Qt.RichText)
        h.addWidget(self.sync_lbl)
        h.addSpacing(6)
        self.sync_btn = studio.button('同步色库',self.sync_dingtalk,svg_icon('refresh', PRIMARY),'outline')
        self.sync_btn.setToolTip('立即同步钉钉标准色库')
        h.addWidget(self.sync_btn)
        h.addSpacing(4)
        h.addWidget(self._vline(20))
        _ICON_PATHS['history'] = '<path d="M3 11a9 9 0 1 1 2.4 7M3 5v6h6M12 7v5l3 2"/>'
        self.review_btn = studio.button('查询记录',self.open_review_panel,svg_icon('history'))
        self.review_btn.hide()
        self.update_btn = studio.button('检查更新',self.on_update_clicked,svg_icon('download'),'topAction')
        h.addWidget(self.update_btn)
        self.update_btn.hide()
        _ICON_PATHS['chevron-down'] = '<path d="m6 9 6 6 6-6"/>'
        more = studio.button('更多',self.more_actions,svg_icon('chevron-down'))
        more.setLayoutDirection(Qt.RightToLeft)
        h.addWidget(more)
        self.more_btn = more
        self._update_manifest = None
        self._update_check_thread = None
        self._update_download_thread = None
        self._update_progress = None
        self._update_state = 'idle'
        self._update_installer = None

        return bar

    def more_actions(self):
        menu = QtWidgets.QMenu(self)
        for text, icon, fn in [('使用帮助','help',self.show_video_help),
                               ('意见反馈','message',self.open_feedback),
                               ('查看反馈','message',self.open_inbox),
                               ('联系小彻','contact',self.show_contact_author),
                               (self.update_btn.text(),'download',self.update_btn.click)]:
            if fn == self.open_inbox and not feedback_store.ADMIN_FILE.is_file():
                continue
            action = menu.addAction(svg_icon(icon),text)
            action.triggered.connect(fn)
        action.setEnabled(self.update_btn.isEnabled())
        menu.exec(self.more_btn.mapToGlobal(QtCore.QPoint(self.more_btn.width()-menu.sizeHint().width(),40)))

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
        self.sync_lbl.setToolTip(f'{tip}\n本地色库 {len(self.dd_records):,} 条')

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
    def edit_order(self):
        self._editing = True
        self._update_workspace()
        self.editor.setFocus()

    def show_results(self):
        self._adapt_layout()
        self.table.setFocus()

    def _build_input_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('entryPanel')
        box = QtWidgets.QVBoxLayout(panel)
        box.setContentsMargins(20, 12, 20, 14)
        box.setSpacing(6)
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(8)
        box.addLayout(head)
        title = QtWidgets.QLabel('输入色单')
        title.setObjectName('sectionName')
        head.addWidget(title)
        self.parsed_chip = QtWidgets.QLabel('已识别 0 条')
        self.parsed_chip.setObjectName('countChip')
        head.addWidget(self.parsed_chip)
        head.addStretch()
        self.sample_btn = studio.button('填入示例',self.fill_sample,svg_icon('copy'),'quiet',32)
        self.paste_btn = studio.button('粘贴', self.paste_clipboard, svg_icon('clipboard'), 'outline', 32)
        head.addWidget(self.paste_btn)
        head.addWidget(self.sample_btn)
        self.clear_btn = studio.button('清空',lambda:self.editor.clear(),svg_icon('x'),'quiet',32)
        self.clear_btn.setEnabled(False)
        head.addWidget(self.clear_btn)
        self.editor = V2TextEdit(wrap=True)
        self.editor.setObjectName('editor')
        self.editor.setAccessibleName('ERP 色单，每行一条')
        self.editor.setAcceptRichText(False)
        self.editor.setMinimumHeight(70)
        box.addWidget(self.editor,1)
        self.dye_hint = QtWidgets.QLabel()
        self.dye_hint.setStyleSheet('color:#92400E;font-size:12px;font-weight:600;')
        self.dye_hint.setWordWrap(True)
        self.dye_hint.hide()
        box.addWidget(self.dye_hint)
        self.editor.setPlaceholderText('在这里粘贴 ERP 或钉钉色单，每行一条')
        box.addWidget(self._build_query_bar())
        self.editor.textChanged.connect(self.update_parsed)
        self.update_scope_hint()
        return panel

    def _build_query_bar(self):
        panel = QtWidgets.QWidget()
        v = QtWidgets.QHBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.cat_combo = base.CategoryCombo()
        self.cat_combo.setObjectName('catCombo')
        self.cat_combo.setFixedHeight(34)
        self.cat_combo.setFixedWidth(204)
        self.cat_combo.setStyleSheet("QComboBox#catCombo {min-height:32px;max-height:32px;}")
        self.cat_combo.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
        self.cat_combo.setToolTip('选择面料分表后先查标准色集合，缺卡时再查所选分表。')
        self.cat_combo.addItem('全品 · 只查标准色集合','')
        for name,sid in dd.ALL_SHEETS:
            self.cat_combo.addItem(dd.sheet_label(name),name)
            self.cat_combo.setItemData(self.cat_combo.count()-1,dd.sheet_tip(name,sid),Qt.ToolTipRole)
        self.cat_combo.addItem('印花大类 · 全部分表','__PRINT__')
        v.addWidget(self.cat_combo, 0, Qt.AlignVCenter)
        self.scope_hint = ElideLabel('')
        self.scope_hint.setObjectName('muted')
        self.scope_hint.setMinimumWidth(0)
        self.scope_hint.setSizePolicy(QtWidgets.QSizePolicy.Ignored,QtWidgets.QSizePolicy.Preferred)
        self.scope_hint.hide()
        self.confirm_chk = QtWidgets.QCheckBox('先确认色号')
        self.confirm_chk.setChecked(True)
        self.test_only_chk = QtWidgets.QCheckBox('只查标准色集合')
        self.test_only_chk.setChecked(True)
        self.print_mode = QtWidgets.QCheckBox('印花模式')
        self.shared_chip = QtWidgets.QCheckBox('共享盘')
        # 选项仍通过原有控件更新查询范围和业务状态。
        for option in (self.confirm_chk, self.test_only_chk, self.print_mode, self.shared_chip):
            option.setParent(panel)
            option.hide()
        self.shared_chip.clicked.connect(self.on_shared_toggle)
        self.cat_combo.currentIndexChanged.connect(self.on_category_changed)
        self.print_mode.toggled.connect(self.on_print_mode_toggle)
        self.test_only_chk.toggled.connect(self.update_scope_hint)
        self.rebuild_btn = QtGui.QAction('重建共享盘索引', panel)
        self.rebuild_btn.triggered.connect(self.rebuild_index)
        self.query_options = studio.button('查询选项', self._show_query_options,
                                           svg_icon('sliders'), 'outline', 34)
        v.addWidget(self.query_options)
        v.addStretch(1)
        self.search_btn = studio.button('查找标准色',self.request_search,svg_icon('search','#FFFFFF'),'primary',36)
        self.search_btn.setMinimumWidth(148)
        hint = QtWidgets.QLabel('Ctrl + Enter')
        hint.setObjectName('keyHint')
        v.addWidget(hint)
        self.search_btn.setToolTip('Ctrl + Enter 查询')
        v.addWidget(self.search_btn)
        return panel

    def _show_query_options(self):
        menu = QtWidgets.QMenu(self)
        for option in (self.confirm_chk, self.test_only_chk, self.print_mode, self.shared_chip):
            action = menu.addAction(option.text())
            action.setCheckable(True)
            action.setChecked(option.isChecked())
            action.setEnabled(option.isEnabled())
            action.triggered.connect(option.click)
        menu.addSeparator()
        menu.addAction(self.rebuild_btn)
        menu.addAction('印花批量查找', self.open_print_search)
        menu.exec(self.query_options.mapToGlobal(QtCore.QPoint(0, self.query_options.height())))

    # ---------------- Center panel ----------------
    def _build_center_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('resultWorkspace')
        panel.setMinimumWidth(460)
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        head = QtWidgets.QWidget()
        head.setObjectName('resultHeader')
        head.setFixedHeight(44)
        h = QtWidgets.QHBoxLayout(head)
        h.setContentsMargins(12, 4, 10, 4)
        h.setSpacing(4)
        self.hit_chip = QtWidgets.QLabel('等待查询')
        self.hit_chip.hide()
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
        self.filters = QtWidgets.QButtonGroup(self)
        self.filter_buttons = []
        for i, text in enumerate(('全部', '已匹配', '待确认', '未找到')):
            b = QtWidgets.QPushButton(text)
            b.setObjectName('filter')
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedHeight(34)
            b.setChecked(i == 0)
            self.filters.addButton(b, i)
            self.filter_buttons.append(b)
            h.addWidget(b)
            b.hide()
        self.filters.idClicked.connect(self.apply_filter)
        self.center_actions = list(self.filter_buttons)
        h.addStretch(1)
        self.view_switch = studio.button('看图', self._toggle_result_view,
                                         svg_icon('image'), 'outline', 30)
        self.view_switch.hide()
        h.addWidget(self.view_switch)
        self.center_actions.append(self.view_switch)
        self.selection_button = studio.button('批量', self._show_selection_menu,
                                              role='outline', height=30)
        h.addWidget(self.selection_button)
        self.selection_button.hide()
        self.center_actions.append(self.selection_button)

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
            'color:#92400E;font-size:12px;background:transparent;')
        ub.addWidget(self.unmarked_bar_text, 1, Qt.AlignVCenter)
        self.unmarked_jump = QtWidgets.QPushButton('定位')
        self.unmarked_jump.setCursor(Qt.PointingHandCursor)
        self.unmarked_jump.setFixedHeight(24)
        self.unmarked_jump.setToolTip('打开钉钉产品标准色库对应分表，并定位当前标准色号')
        self.unmarked_jump.setStyleSheet(
            'QPushButton{background:#FFFFFF;color:#92400E;border:1px solid #FCD34D;'
            'border-radius:5px;padding:0 9px;font-size:12px;font-weight:600;}'
            'QPushButton:hover{background:#FFF7ED;border-color:#F59E0B;}')
        self.unmarked_jump.clicked.connect(self.focus_first_unmarked)
        ub.addWidget(self.unmarked_jump, 0, Qt.AlignVCenter)
        self.unmarked_bar.setStyleSheet(
            'QFrame#unmarkedBar{background:#FFFBEB;border:1px solid #FDE68A;'
            'border-radius:6px;}')
        self.unmarked_bar.hide()
        v.addWidget(self.unmarked_bar)

        self.table_stack = QtWidgets.QStackedWidget()
        self.results_tools = self._build_results_tools()
        v.addWidget(self.results_tools)
        self.table = QtWidgets.QTableView()
        self.table.setObjectName('resultTable')
        self.result_model = workbench.ResultModel(self)
        self.result_proxy = workbench.ResultProxy(self)
        self.result_proxy.setSourceModel(self.result_model)
        self.table.setModel(self.result_proxy)
        self.table.setItemDelegate(workbench.ResultDelegate(self.table, self.palette_tokens))
        self.table.itemDelegate().requestPreview.connect(self._preview_index)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setSortingEnabled(False)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._results_context)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        header = self.table.horizontalHeader()
        header.setFixedHeight(36)
        header.setSectionsMovable(True)
        header.setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        header.sectionDoubleClicked.connect(self._auto_column)
        header.sectionResized.connect(self._keep_code_width)
        for column, width in enumerate(workbench.WIDTHS):
            self.table.setColumnWidth(column, width)
        self.table.selectionModel().currentChanged.connect(self._current_result_changed)
        self.table.clicked.connect(self._activate_result)
        self.table.verticalScrollBar().rangeChanged.connect(
            lambda *_: QtCore.QTimer.singleShot(0, self._fit_table_columns))
        self.table_page = self._build_frozen_table()
        self.table_stack.addWidget(self.table_page)
        self.gallery = workbench.ReviewGallery(self)
        self.gallery.requestDetails.connect(self._open_gallery_detail)
        self.gallery.requestPreview.connect(self._preview_index)
        self.gallery.selectionModel().currentChanged.connect(self._gallery_current_changed)
        self.table_stack.addWidget(self.gallery)

        self.no_matches = QtWidgets.QWidget()
        message = QtWidgets.QVBoxLayout(self.no_matches)
        message.setAlignment(Qt.AlignCenter)
        message.setSpacing(12)
        message.addWidget(QtWidgets.QLabel('没有符合当前搜索或筛选条件的色单'))
        reset = studio.button('清除搜索和筛选', self._reset_filters, None, 'quiet', 32)
        message.addWidget(reset, 0, Qt.AlignCenter)
        self.table_stack.addWidget(self.no_matches)

        empty = QtWidgets.QWidget()
        ev = QtWidgets.QVBoxLayout(empty)
        ev.setContentsMargins(24, 16, 24, 16)
        ev.setSpacing(0)
        ev.addStretch(1)

        self.empty_title = QtWidgets.QLabel('正在查询…')
        self.empty_title.setObjectName('emptyTitle')
        self.empty_sub = QtWidgets.QLabel()
        self.empty_sub.setObjectName('muted')
        ev.addWidget(self.empty_title,0,Qt.AlignCenter)
        ev.addSpacing(10)
        ev.addWidget(self.empty_sub,0,Qt.AlignCenter)
        ev.addStretch()
        self.empty_wrap = empty
        self.table_stack.addWidget(empty)
        self.table_stack.setCurrentWidget(empty)
        v.addWidget(self.table_stack, 1)
        v.addStretch()
        return panel

    # ---------------- Detail panel ----------------
    def _show_selection_menu(self):
        menu = QtWidgets.QMenu(self)
        menu.addAction('勾选当前列表', lambda: self.set_all(True))
        menu.addAction('取消当前列表勾选', lambda: self.set_all(False))
        menu.addAction('只勾选可靠候选', lambda: self.set_all(None))
        menu.addAction('清空全部勾选', self.clear_selection)
        menu.exec(self.selection_button.mapToGlobal(QtCore.QPoint(0, self.selection_button.height())))

    def _build_detail_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('panel')
        panel.setMinimumWidth(320)
        panel.setMaximumWidth(780)
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(0)

        head = QtWidgets.QWidget()
        head.setFixedHeight(36)
        hh = QtWidgets.QHBoxLayout(head)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(6)
        t = QtWidgets.QLabel('色卡预览')
        t.setObjectName('panelTitle')
        hh.addWidget(t, 0, Qt.AlignVCenter)
        self.d_seq = QtWidgets.QLabel('#—')
        self.d_seq.setStyleSheet(f'color:{MUTED};font-family:{FONT_MONO};font-size:12px;')
        hh.addWidget(self.d_seq, 0, Qt.AlignVCenter)
        self.reason_label = ElideLabel()
        self.reason_label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.reason_label.setStyleSheet(f'color:{WARN};font-size:12px;font-weight:600;')
        hh.addWidget(self.reason_label, 1)
        self.fix_btn = QtWidgets.QPushButton('改条件')
        self.fix_btn.setFixedHeight(28)
        self.fix_btn.setMinimumWidth(62)
        self.fix_btn.setCursor(Qt.PointingHandCursor)
        self.fix_btn.setIcon(svg_icon('sliders', PRIMARY))
        self.fix_btn.setIconSize(QtCore.QSize(13, 13))
        self.fix_btn.setToolTip('修改当前条目的匹配条件')
        self.fix_btn.setEnabled(False)
        self.fix_btn.setStyleSheet(
            'QPushButton{background:transparent;color:#103F9F;border:none;'
            'border-radius:6px;padding:0 7px;font-size:11px;font-weight:500;}'
            'QPushButton:hover{background:#F2F5FF;color:#1F43B8;}'
            'QPushButton:pressed{background:#E8EEFF;}'
            'QPushButton:disabled{background:transparent;color:#60728A;}')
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


        box = QtWidgets.QFrame()
        box.setObjectName('previewBox')
        box.setMinimumHeight(132)
        self.preview_frame = box
        bl = QtWidgets.QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        self.d_preview = PreviewLabel('选择一行查看大图')
        self.d_preview.setAlignment(Qt.AlignCenter)
        self.d_preview.setStyleSheet(
            f'color:{FAINT};font-size:11px;background:#F4F4F5;border:none;')
        self.d_preview.setCursor(Qt.PointingHandCursor)
        self.d_preview.setToolTip('点击打开大图预览')
        self.d_preview.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                     QtWidgets.QSizePolicy.Expanding)
        self.d_preview.clicked.connect(self.open_detail_preview)
        self.d_preview.resized.connect(self._rescale_preview)
        self.d_preview.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                     QtWidgets.QSizePolicy.Ignored)
        self._preview_pm = None
        bl.addWidget(self.d_preview)
        v.addWidget(box, 2)
        v.addSpacing(10)
        v.addWidget(scroll, 2)

        kicker = QtWidgets.QHBoxLayout()
        kicker.setSpacing(8)
        k = QtWidgets.QLabel('标准色号')
        k.setStyleSheet(f'color:{FAINT};font-size:12px;')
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
        self.d_raw = ElideLabel()
        self.d_raw.setObjectName('detailMetaVal')
        self.d_raw.setMinimumWidth(0)
        self.d_raw.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.d_color.setSizePolicy(
            QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        iv.addWidget(self.d_color)

        # 类型单独一行，避免 320px 详情栏把“表内色 · 未标标准”挤到右侧裁掉。
        type_row = QtWidgets.QHBoxLayout()
        type_row.setContentsMargins(0, 2, 0, 0)
        self.d_type = QtWidgets.QLabel('未找到')
        self.d_type.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
        self.d_type.setWordWrap(True)
        type_row.addWidget(self.d_type, 0, Qt.AlignVCenter)
        type_row.addStretch(1)
        iv.addLayout(type_row)
        iv.addSpacing(6)

        self.d_unmarked_tip = QtWidgets.QLabel()
        self.d_unmarked_tip.setWordWrap(True)
        self.d_unmarked_tip.setTextFormat(Qt.RichText)
        self.d_unmarked_tip.setStyleSheet(
            'color:#92400E;font-size:12px;background:#FFFBEB;'
            'border:1px solid #FDE68A;border-radius:5px;padding:6px 8px;')
        self.d_unmarked_tip.hide()
        iv.addWidget(self.d_unmarked_tip)
        iv.addSpacing(6)

        self.d_fname = QtWidgets.QLabel('—')
        self.d_fname.setObjectName('detailFile')
        self.d_fname.setWordWrap(True)
        self.d_fname.hide()
        self.d_fname.setStyleSheet('color:#60728A;font-size:12px;')
        iv.addWidget(self.d_fname)
        iv.addSpacing(8)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        k1 = QtWidgets.QLabel('厂家')
        k1.setObjectName('detailMetaKey')
        grid.addWidget(k1, 0, 0)
        k2 = QtWidgets.QLabel('图片品名')
        k2.setObjectName('detailMetaKey')
        grid.addWidget(k2, 0, 1)
        self.d_meta_code = QtWidgets.QLabel('—')
        self.d_meta_code.setWordWrap(True)
        self.d_meta_code.setObjectName('detailMetaVal')
        grid.addWidget(self.d_meta_code, 1, 0)
        self.d_meta_sku = QtWidgets.QLabel('—')
        self.d_meta_sku.setWordWrap(True)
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
        k4.hide()
        self.d_dir = QtWidgets.QLabel('—')
        self.d_dir.setObjectName('detailMetaVal')
        self.d_dir.setWordWrap(True)
        self.d_dir.hide()
        self.d_file = QtWidgets.QLabel('—')
        self.d_file.hide()
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        iv.addWidget(studio.separator())
        iv.addSpacing(12)
        iv.addLayout(grid)
        iv.addSpacing(8)
        raw_label = QtWidgets.QLabel('ERP 原始行')
        raw_label.setObjectName('detailMetaKey')
        iv.addWidget(raw_label)
        iv.addWidget(self.d_raw)
        self.d_dye = QtWidgets.QLabel()
        self.d_dye.setWordWrap(True)
        self.d_dye.setStyleSheet('color:#92400E;')
        self.d_dye.hide()
        iv.addWidget(self.d_dye)
        iv.addSpacing(12)

        self.cand_title = QtWidgets.QLabel('候选记录')
        self.cand_title.setObjectName('sectionLabel')
        iv.addWidget(self.cand_title)
        iv.addSpacing(4)
        self.cand_list = CandidateList()
        self.cand_list.setObjectName('candList')
        self.cand_list.setFixedHeight(108)
        self.cand_list.setWordWrap(False)
        self.cand_list.hide()
        self.cand_title.hide()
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
        self.d_score = ElideLabel()
        self.d_score.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.d_score.setStyleSheet(f'color:{FAINT};font-size:12px;')
        btns.addWidget(self.d_score, 1)
        self.lib_btn = QtWidgets.QPushButton('色库比对')
        self.lib_btn.setObjectName('ghost')
        self.lib_btn.setFixedHeight(26)
        self.lib_btn.setCursor(Qt.PointingHandCursor)
        self.lib_btn.setToolTip('打开钉钉产品标准色库对应分表，并尝试定位当前色号')
        self.lib_btn.clicked.connect(lambda: self.open_color_library())
        self.lib_btn.setEnabled(False)
        btns.addWidget(self.lib_btn, 0, Qt.AlignVCenter)
        iv.addSpacing(4)
        v.addLayout(btns)
        return panel

    # ---------------- Footer / status ----------------
    def _build_footer(self):
        foot = QtWidgets.QFrame()
        foot.setObjectName('footer')
        foot.setFixedHeight(56)
        h = QtWidgets.QHBoxLayout(foot)
        h.setContentsMargins(14, 8, 14, 8)
        h.setSpacing(6)
        self.footer_summary = QtWidgets.QLabel('0 条 · 已勾选 0')
        self.footer_summary.setObjectName('footerSummary')
        h.addWidget(self.footer_summary)
        h.addWidget(self._vline(18))
        self.footer_quick = []
        select_all = studio.button('选中匹配', lambda: self.set_all(None), height=30)
        clear_all = studio.button('清空选择', self.clear_selection, height=30)
        for button, label in ((select_all, '选中匹配'), (clear_all, '清空选择')):
            button.setObjectName('ghost')
            button.setMinimumWidth(30)
            self.footer_quick.append((button, label))
            h.addWidget(button)
        h.addStretch(1)
        self.dest_edit = QtWidgets.QLineEdit(foot)
        self.dest_edit.hide()
        self.destination = studio.button('保存位置', self.pick_dest, svg_icon('folder'), 'outline', 32)
        self.destination.setMaximumWidth(178)
        self.dest_edit.textChanged.connect(self._update_destination_label)
        h.addWidget(self.destination)
        self.export_btn = studio.button('导出清单', self.export_manifest, height=32)
        h.addWidget(self.export_btn)
        h.addSpacing(6)
        self.manifest_chk = base.CheckMark()
        self.manifest_chk.setObjectName('footerCheck')
        self.manifest_chk.setChecked(True)
        self.manifest_chk.setToolTip('下载完成后生成「标准色清单.csv」')
        h.addWidget(self.manifest_chk, 0, Qt.AlignVCenter)
        mlab = QtWidgets.QLabel('清单 CSV')
        mlab.setObjectName('meta')
        self.manifest_label = mlab
        h.addWidget(mlab)

        h.addSpacing(4)
        h.addWidget(self._vline(18))
        self.copy_btn = QtWidgets.QPushButton('下载已选 0')
        self.copy_btn.setObjectName('primary')
        self.copy_btn.setFixedHeight(36)
        self.copy_btn.setMinimumWidth(140)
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
            f'color:{MUTED};font-size:12px;background:transparent;')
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
        bar.setFixedHeight(34)
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(18, 0, 18, 0)
        h.setSpacing(10)
        self.conn_dot = QtWidgets.QLabel('●')
        self.conn_text = QtWidgets.QLabel('本地色库')
        self.lib_chip = QtWidgets.QLabel('等待载入')
        self.conn_text.setObjectName('statusText')
        self.lib_chip.setObjectName('statusText')
        h.addWidget(self.conn_dot)
        h.addWidget(self.conn_text)
        h.addWidget(self.lib_chip)
        h.addWidget(self._vline(13))
        self.status = ElideLabel('Ctrl + Enter  查询')
        self.status.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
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
        self.status_right = QtWidgets.QLabel('Ctrl + Enter  查询')
        self.status_right.setObjectName('statusRight')
        h.addWidget(self.status_right)
        return bar

    # ---------------- Table rows ----------------
    def _clear_rows(self):
        self.rows = []
        self.result_model.reset(self.rows)
        self.filter_buttons[0].setChecked(True)
        self.result_proxy.mode = 0

    def result_fields(self, row):
        rec = row.current or {}
        return ('', str(row.idx + 1), std_label_for(row.req) or '—',
                row.req.color or '—', '', self._card_code(row),
                str(rec.get('std_name') or rec.get('color') or rec.get('pic_color') or '—'),
                str(core.record_maker(rec) or '—'), str(rec.get('sheet') or ('共享盘' if rec else '—')),
                row.reason or ('标准色' if self._row_std(row) else '已匹配'),
                '选卡' if len(row.cands) > 1 else ('详情' if row.current else '改条件'))

    def _card_code(self, row):
        rec = row.current or {}
        return str(rec.get('std_code') or rec.get('code') or '—')

    def _auto_column(self, column):
        self.table.resizeColumnToContents(column)
        self._fit_code_column()

    def _fit_code_column(self):
        font = QtGui.QFont('Consolas')
        font.setPixelSize(self.table_font_size)
        font.setBold(True)
        fm = QtGui.QFontMetrics(font)
        for column in (2, 5):
            needed = max((fm.horizontalAdvance(self.result_model.values(row)[column])
                          for row in self.rows), default=0) + 26
            self._code_widths[column] = max(workbench.WIDTHS[column], needed)
            if not self.table.isColumnHidden(column) and self.table.columnWidth(column) < self._code_widths[column]:
                self.table.setColumnWidth(column, self._code_widths[column])
        if hasattr(self, "frozen_table") and self.prefs["freeze"]:
            self._size_frozen_table()

    def _keep_code_width(self, column, old, width):
        minimum = getattr(self, '_code_widths', {}).get(column, 0)
        if 0 < width < minimum:
            self.table.setColumnWidth(column, minimum)

    def refresh_row(self, idx):
        self.result_model.refresh(idx)
        if hasattr(self, 'gallery'):
            self.gallery.viewport().update()

    def current_row(self):
        index = self.result_proxy.mapToSource(self.table.currentIndex())
        return self.rows[index.row()] if index.isValid() else None

    def _current_result_changed(self, current, previous):
        if current.isValid() and self.detail_panel.isVisible():
            self.refresh_detail()

    def _activate_result(self, index):
        if not index.isValid() or index.column() not in (9, 10):
            return
        row = self.rows[self.result_proxy.mapToSource(index).row()]
        if index.column() == 9 and len(row.cands) < 2:
            return
        if self.current_row() is not row:
            self.table.setCurrentIndex(index.siblingAtColumn(3))
        if not row.current:
            self.open_fix_search()
        elif len(row.cands) > 1:
            self._choose_card(row)
        else:
            self.toggle_detail(True)
            self.refresh_detail()

    def _preview_index(self, index):
        source = self.result_proxy.mapToSource(index)
        if source.isValid():
            self.open_preview_for(self.rows[source.row()])

    def _thumb_pixmap(self, path, w=46, h=56):
        if not path:
            return None
        pm = QtGui.QPixmap(path)
        if pm.isNull():
            return None
        return pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def _originals(self, records, parent=None):
        unique = {id(r): r for r in records if r.get('src') == 'dd'}
        if not unique:
            return []
        return OriginalProgress(list(unique.values()), self._dd_cookies, parent or self).fetch()

    def _preview_record(self, rec, title, parent):
        if rec.get('src') == 'dd':
            path = dd.cached_original(rec)
            if self.prefs['prefetch_original'] and not path:
                errors = self._originals([rec], parent)
                if errors is None:
                    return
                path = dd.cached_original(rec)
                if errors or not path:
                    base.dlg_info(parent, '原图暂不可用', '请检查钉钉登录状态或稍后重试。不会用缩略图代替原图。')
                    return
            rec = dict(rec, path=path, thumb='' if path else rec.get('thumb'))
        base.PreviewDialog(rec, title, parent).exec()

    def open_preview_for(self, row):
        if row.current:
            self._preview_record(row.current, row.req.display, self)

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
        w = max(1, lab.width() - 24)
        h = max(1, lab.height() - 24)
        lab.setPixmap(pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def refresh_detail(self, keep_candidate=False):
        row = self.current_row()
        cur_idx = row.idx if row else -1
        self.reason_label.setText(row.reason if row else '')
        self.reason_label.setToolTip(self.reason_label.full_text())
        tips = core.dye_tips(row.req.raw) if row and not row.req.is_print else []
        self.d_dye.setText('\n'.join(tips))
        self.d_dye.setVisible(bool(tips))
        self.d_raw.setText(row.req.raw if row else '—')
        self.d_raw.setToolTip(row.req.raw if row else '')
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
            self.d_type.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
            self.d_unmarked_tip.hide()
            self.d_score.setText('')
            self.cand_title.setText('候选记录')
            self.cand_list.clear()
            self.cand_list.hide()
            self.cand_title.hide()
            self.fix_btn.setEnabled(False)
            self.lib_btn.setEnabled(False)
            return

        self.cand_list.blockSignals(True)
        self.cand_list.clear()
        for score, r in row.cands:
            item = QtWidgets.QListWidgetItem()
            item.setToolTip(r.get('fname') or '')
            item.setData(Qt.UserRole, core.rec_key(r))
            item.setSizeHint(QtCore.QSize(0, 52))
            self.cand_list.addItem(item)
            self.cand_list.setItemWidget(item, self._candidate_widget(score, r))
        self.cand_list.blockSignals(False)
        show_candidates = len(row.cands) > 1
        self.cand_title.setVisible(show_candidates)
        self.cand_list.setVisible(show_candidates)

        rec = row.current
        std = std_label_for(row.req) or '—'
        self.d_code.setText(std or '—')
        self.d_code.setToolTip((rec or {}).get('fname') or std)
        self._fit_detail_code()
        self.d_meta_code.setText('—')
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
                + ('标准色集合无（严格）' if self.test_only_chk.isChecked() else '未找到'))
            self.d_type.setStyleSheet(f'color:{DANGER};font-size:12px;background:transparent;')
            self.d_source.setText(
                '严格模式：只查标准色集合，其他表未查；标准色集合确实没有时再取消勾选'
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
        color_name = (rec.get('color') or rec.get('pic_color') or '').strip()
        self.d_color.setText('色单颜色  ' + (getattr(row.req, 'color', '') or '—') +
                             ('    色卡  ' + color_name if color_name and color_name != std else ''))
        self.d_fname.setText(rec.get('fname') or '—')
        self.d_fname.setToolTip(rec.get('fname') or '')
        if is_std and not mismatch:
            self.d_type.setText(f'<span style="color:{SUCCESS}">●</span> 标准色')
            self.d_type.setStyleSheet(f'color:{TEXT};font-size:12px;background:transparent;')
        elif mismatch:
            self.d_type.setText(f'<span style="color:{WARN}">●</span> 同码异色')
            self.d_type.setStyleSheet(f'color:{WARN};font-size:12px;background:transparent;')
            self.d_unmarked_tip.setText(
                '<b>同码异色提醒</b>　表里有这个色号，但没有当前颜色的图；'
                '当前候选颜色和色单不一致。<br>'
                '<span style="color:#B45309">请点「改条件」换颜色，'
                '或确认表格是否漏了这张标准图。</span>')
            self.d_unmarked_tip.show()
        elif unmarked:
            self.d_type.setText(f'<span style="color:{WARN}">●</span> 表内色 · 未标标准')
            self.d_type.setStyleSheet(f'color:{WARN};font-size:12px;background:transparent;')
            self.d_unmarked_tip.setText(
                '<b>表内未标提醒</b>　表里已有这张同色图，也写着该标准色号，'
                '但钉钉表没有勾选「标准色」。<br>'
                '<span style="color:#B45309">使用前请以正式标准色为准，'
                '或到表格里补勾标准色。</span>')
            self.d_unmarked_tip.show()
        elif is_dd:
            self.d_type.setText(f'<span style="color:{MUTED}">●</span> 无标准色')
            self.d_type.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
        else:
            self.d_type.setText(f'<span style="color:{MUTED}">●</span> 共享盘')
            self.d_type.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
        if not (unmarked or mismatch):
            self.d_unmarked_tip.hide()
        maker = (core.record_maker(rec) or '').strip()
        fabric_name = (core.record_fabric_name(rec) or '').strip()
        if is_dd:
            src = '钉钉 · ' + dd.sheet_label(rec.get('sheet') or '')
            self.d_source.setToolTip(str(rec.get('folder') or rec.get('sheet_id') or ''))
        else:
            src = '共享盘 · 只读兜底'
        self.d_meta_code.setText(maker or '未标')
        self.d_source.setText(src)
        folder = rec.get('folder') or '—'
        self.d_dir.setText(folder)
        self.d_dir.setToolTip(folder)
        score = row_score(row)
        hit_i = next((i for i, (s, r) in enumerate(row.cands)
                      if core.rec_key(r) == core.rec_key(rec)), 0)
        if row.reason:
            if row.reason == '克重待核':
                requested, actual = core.fabric_weight_conflict(row.req, rec)
                self.d_unmarked_tip.setText(
                    f'色单为 {requested}g，色卡备注为 {actual}g。请确认克重后再选择。')
                self.d_unmarked_tip.show()
            elif row.reason == '花型待核':
                self.d_unmarked_tip.setText('色单是组合花型，色库记录写的是纯色。请查看原图后确认。')
                self.d_unmarked_tip.show()
            elif rec.get('_manufacturer_review'):
                requested = html.escape(row.req.vendor or row.req.brand)
                self.d_unmarked_tip.setText(
                    f'色单厂家为 {requested}，色库登记为 {html.escape(maker)}。')
                self.d_unmarked_tip.show()
            self.d_type.setText(row.reason + ' · 请核对')
            self.d_type.setStyleSheet(f'color:{WARN};font-weight:600;')
            self.d_score.setText(f'{row.reason} · {hit_i + 1}/{len(row.cands)}')
        elif test_std:
            self.d_score.setText(f'标准色集合 · 高置信 · {hit_i + 1}/{len(row.cands)}')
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
            thumb.setStyleSheet(f'color:{FAINT};font-size:11px;background:#F4F4F5;')
        else:
            thumb.setPixmap(pm)
            thumb.setStyleSheet('background:#F4F4F5;')
        h.addWidget(thumb, 0, Qt.AlignVCenter)

        v = QtWidgets.QVBoxLayout()
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        code = (rec.get('std_code') or rec.get('code') or '—').strip()
        name = rec_color_label(rec)
        is_std = rec.get('src') == 'dd' and core.is_standard_record(rec)
        title = ElideLabel('  ·  '.join(dict.fromkeys(part for part in (code, name) if part)))
        title.setStyleSheet(f'color:{TEXT};font-size:13px;font-weight:600;')
        source = ('标准色' if is_std else ('钉钉' if rec.get('src') == 'dd' else '共享盘'))
        sub = ElideLabel(source + '  ·  ' + (rec.get('fname') or short_sheet(rec.get('sheet') or '') or '色库'),
                         mode=Qt.ElideMiddle)
        sub.setStyleSheet(f'color:{MUTED};font-size:12px;')
        for line in (title, sub):
            line.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
            v.addWidget(line)
        h.addLayout(v, 1)
        sc = QtWidgets.QLabel(str(score))
        sc.setStyleSheet(f'color:{MUTED};font-family:{FONT_MONO};font-size:12px;')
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
        self._apply_card(row, hit, False)

    def _choose_card(self, row):
        dialog = workspace_ui.CardPicker(self, row)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self._apply_card(row, dialog.selected_record(), True)

    def _apply_card(self, row, hit, check):
        if self.current_row() is not row:
            return
        if hit is not row.current:
            row.checked = False
        row.current = hit
        row.reason = review_reason(row.req, row.cands, hit)
        if check:
            row.checked = True
            if row.reason in ('多卡同分', '手动换卡'):
                row.reason = '手动选卡'
            self.status.setText(f'第 {row.idx + 1} 条已选卡并勾选 · {hit.get("fname") or row.req.color}')
        self.refresh_row(row.idx)
        self._fit_code_column()
        if self.detail_panel.isVisible():
            self.refresh_detail(keep_candidate=True)
        self.update_selection()

    def step_row(self, delta):
        target = self.table.currentIndex().row() + delta
        if 0 <= target < self.result_proxy.rowCount():
            index = self.result_proxy.index(target, 3)
            self.table.setCurrentIndex(index)
            self.table.scrollTo(index)

    def open_fix_search(self):
        row = self.current_row()
        if not row:
            return
        dlg = base.FixSearchDialog(row, self)
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            self._filter_results()
            self.status.setText(f'第 {row.idx + 1} 条已更新 · 其余色单未更改')

    def toggle_detail(self, on=None):
        if on is None:
            on = not self.detail_panel.isVisible()
        # 窄窗 / 小屏不再把详情硬塞进右栏：改用同类核对窗，保住表格与工具条的可读宽度。
        if on and self.width() < 1440:
            row = self.current_row()
            self._detail_pinned = False
            self._detail_preference = False
            self._apply_detail(False)
            self.detail_toggle.setToolTip('查看记录或选择候选色卡')
            if row and row.current:
                self._choose_card(row)
            elif row:
                self.open_fix_search()
            return
        self._detail_pinned = True
        self._detail_preference = bool(on)
        fade = on and not self.detail_panel.isVisible() and self.prefs['animation'] and not self.prefs['low_performance']
        self._apply_detail(on)
        if fade:
            effect = QtWidgets.QGraphicsOpacityEffect(self.detail_panel)
            self.detail_panel.setGraphicsEffect(effect)
            animation = QtCore.QPropertyAnimation(effect, b'opacity', self.detail_panel)
            animation.setDuration(110)
            animation.setStartValue(0.65)
            animation.setEndValue(1.0)
            animation.finished.connect(lambda: self.detail_panel.setGraphicsEffect(None))
            animation.start(QtCore.QAbstractAnimation.DeleteWhenStopped)

    def _apply_detail(self, on, ratio=None):
        """右侧详情宽度固定收敛在 320–430px，不再随大屏放任到 760px 挤占结果区。"""
        total = sum(self.body.sizes()) or self.body.width()
        if total <= 0:
            total = max(self.width(), 1200)
        if on and self.width() < 1440:
            on = False
        if on:
            self.detail_panel.show()
            if ratio is None:
                ratio = getattr(self, '_detail_ratio', 0) or 0.30
            d = max(340, min(int(total * ratio), total - 700, 440))
            self.body.setSizes([max(560, total - d - 12), d])
            self.detail_toggle.setText('收起')
            self.detail_toggle.setToolTip('收起图片详情，匹配结果自动铺满下方区域')
        else:
            self.detail_toggle.setText('详情')
            self.detail_toggle.setToolTip('查看记录或选择候选色卡')
            self.detail_panel.hide()
            self.body.setSizes([max(560, total - 1), 0])
        self._detail_visible = bool(on)
        self._tune_chrome(self.width())
        if hasattr(self, 'gallery'):
            QtCore.QTimer.singleShot(0, self.gallery.layout_cards)
        QtCore.QTimer.singleShot(0, self._tune_table_fields)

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
        self._tune_chrome(self.width())
        if self._detail_pinned:
            self._apply_detail(bool(getattr(self, '_detail_preference', True))
                               and self.width() >= 1440)
            if self.detail_panel.isVisible():
                self.refresh_detail()
            return
        show = self._review_mode == 'table' and self.width() >= 1440 and 0 < len(self.rows) <= 10
        self._apply_detail(show)
        if show:
            self.refresh_detail()

    # ---------------- Selection / stats ----------------
    def apply_filter(self, mode):
        self.result_proxy.mode = mode
        self._filter_results()

    def set_all(self, mode):
        for index in range(self.result_proxy.rowCount()):
            source = self.result_proxy.mapToSource(self.result_proxy.index(index, 0))
            row = self.rows[source.row()]
            if row.current:
                row.checked = mode if mode is not None else not row.reason
        if self.rows:
            self.result_model.dataChanged.emit(self.result_model.index(0, 0),
                self.result_model.index(len(self.rows)-1, 0), [Qt.CheckStateRole])
        self.update_selection()

    def _row_copyable(self, row):
        """是否有可交给下载线程的标准色图；钉钉懒下载记录也算可下载。"""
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
            self.copy_btn.setText(f'下载已选 {copy_n}/{selected_n}')
        else:
            self.copy_btn.setText(f'下载已选 {copy_n}')
        self.copy_btn.setEnabled(bool(copy_n) and not (self._copy_thread and self._copy_thread.isRunning()))
        self.hit_chip.setText(f'匹配 {matched}/{total}' if total else '等待输入')
        self._size_result_list()
        pending = sum(bool(r.current and r.reason) for r in self.rows)
        for b, name, n in zip(self.filter_buttons, ('全部', '已匹配', '待确认', '未找到'),
                              (total, matched-pending, pending, total-matched)):
            b.setText(f'{name} {n}')
            b.setEnabled(n > 0 or b.isChecked())
        self.std_chip.setText(f'标准色 {std_n}')
        self.std_chip.hide()
        self.std_chip.setProperty('accent', std_n > 0)
        self.std_chip.style().unpolish(self.std_chip)
        self.std_chip.style().polish(self.std_chip)
        self.sel_chip.setText(f'已选 {selected_n}')
        self.copy_btn.setToolTip('只保存原图，包含其他筛选下的已选行')
        self.update_unmarked_hint()
        self.footer_summary.setText(f'已选 {selected_n} / {total}')
        if hasattr(self, 'gallery') and self._review_mode == 'gallery':
            self.gallery.viewport().update()

    def _row_unmarked(self, row):
        rec = row.current
        return bool(rec) and rec.get('src') == 'dd' \
            and not core.is_standard_record(rec) \
            and std_unmarked_evidence(rec, row.req)

    def _row_std(self, row):
        rec = row.current
        return bool(rec) and not rec.get('_manufacturer_review') and core.is_standard_record(rec) \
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
        for row in self.rows:
            if self._row_unmarked(row):
                self.filter_buttons[0].click()
                idx = self.result_proxy.mapFromSource(self.result_model.index(row.idx, 3))
                self.table.setCurrentIndex(idx)
                self.open_color_library(row)
                break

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
        workspace_ui.fit_window(dlg, 1220, 820)
        dlg.setStyleSheet(
            'QDialog{background:#F1F5FA;}'
            'QFrame#libBar{background:#FFFFFF;border-bottom:1px solid #D9E1ED;}'
            'QLabel#libTitle{font-size:14px;font-weight:600;color:#172B46;}'
            'QLabel#libSub{font-size:11px;color:#4C607A;}'
            'QPushButton#libAction{background:#FFFFFF;color:#1956C5;border:1px solid #C9D7FF;'
            'border-radius:6px;padding:0 10px;height:28px;font-size:12px;font-weight:600;}'
            'QPushButton#libAction:hover{background:#EEF3FF;border-color:#9FB8FF;}'
            'QPushButton#libAction:disabled{color:#60728A;border-color:#D9E1ED;background:#F4F4F5;}'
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
        status.setStyleSheet('color:#4C607A;font-size:11px;')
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
        self.records = []
        self._paint_shared(False)
        self.load_dd_index()

    def load_dd_index(self):
        data = dd.load_index()
        if data and data.get('records'):
            self.dd_records = data['records']
            # 兼容旧索引：标准色集合厂家/面料品名可能还没写入，先从图片文件名补字段。
            core.heal_test_fields(self.dd_records)
            core.learn_denim_from_records(self.dd_records)
            self._dd_built = data.get('built_at') or 0
            self.lib_chip.setText(f'{len(self.dd_records):,} 条记录')
            # 索引里的 built_at 才是真实的成功同步时刻；旧设置只作为兼容兜底。
            if self._dd_built:
                self._save_sync_ts(self._dd_built)
                self._render_sync_label('ok', self._dd_built)
            elif getattr(self, '_last_sync_ts', 0):
                self._render_sync_label('ok')
            else:
                self._render_sync_label('none')
            self.conn_text.setText('本地色库')
            self.conn_dot.setStyleSheet(f'color:{SUCCESS};font-size:12px;background:transparent;')
        else:
            self.dd_records = []
            self._dd_built = 0
            self.lib_chip.setText('标准色库 未同步')
            self._render_sync_label('none')
            self.conn_text.setText('钉钉 未同步')
            self.conn_dot.setStyleSheet(f'color:{WARN};font-size:12px;background:transparent;')

    def _paint_shared(self, on):
        self.use_shared = bool(on)
        self.shared_chip.setChecked(self.use_shared)
        self.shared_chip.setText('共享盘')
        self.shared_chip.setToolTip(
            '共享盘已参与查询，标准色集合优先、共享盘只读兜底；再点一次关闭' if on
            else '共享盘已关闭：只查标准色集合/钉钉库，旧共享盘色卡不参与查询')
        self.rebuild_btn.setEnabled(on)

    def set_info(self, txt):
        # 兼容旧逻辑：共享盘状态不再占用顶部第二行，统一落到状态栏。
        self.status.setText(txt)

    def on_shared_toggle(self, checked):
        self._paint_shared(checked)
        self.update_scope_hint()
        if checked:
            if not self.records:
                self.records = (core.load_cache() or {}).get('records') or []
            if self.records:
                self.set_info(f'共享盘 {len(self.records)} 张 · 已开启只读兜底')
            else:
                self.start_scan()
        else:
            self.set_info('共享盘已关闭')

    # ---------------- Search ----------------
    def update_parsed(self):
        if self.rows and self.editor.toPlainText() != getattr(self, '_query_text', ''):
            self._clear_rows()
            self.copy_btn.setEnabled(False)
            self.copy_btn.setText('下载已选 0')
            self.unmarked_bar.hide()
            self._apply_detail(False)
        text = self.editor.toPlainText().strip()
        try:
            reqs = (core.parse_print_requests(text) if self.print_mode.isChecked() else core.parse_requests(text)) if text else []
            n = len(reqs)
            lines = len({r.raw for r in reqs})
            raw_lines = len([ln for ln in text.splitlines() if ln.strip()])
            colors = len({getattr(r, 'color', '') for r in reqs if getattr(r, 'color', '')})
            product = (getattr(reqs[0], 'code', '') or getattr(reqs[0], 'brand', '')
                       if reqs else '')
        except Exception:
            reqs, n, lines, colors, product, raw_lines = [], 0, 0, 0, '', 0
        tips = [] if self.print_mode.isChecked() else core.dye_tips(text)
        self.dye_hint.setVisible(bool(tips))
        hint = '  ·  '.join(tips[:2])
        if len(tips) > 2:
            hint = f'共 {len(tips)} 组打色色号，按 # 前的标准色号查询。悬停查看明细。'
        self.dye_hint.setText(hint)
        self.dye_hint.setToolTip('\n'.join(tips))
        self.parsed_chip.setVisible(bool(text))
        self.parsed_chip.setText(f'已识别 {n} 条' + (f'   ·   {colors} 个颜色' if colors else ''))
        self.clear_btn.setEnabled(bool(text))
        self.editor.gutter.setVisible(bool(text))
        self._update_workspace()
        self._fit_input_height()
        if not self.rows and hasattr(self, 'table_stack') and self.search_btn.isEnabled():
            self.table_stack.setCurrentWidget(self.empty_wrap)
            self.empty_title.setText('等待查询')
            self.empty_sub.setText('Ctrl + Enter 查询已输入的色单' if n else '在上方粘贴色单或填入示例')
            self.hit_chip.setText('等待查询')
            self.sel_chip.hide()
            self.detail_toggle.hide()
            for action in self.center_actions:
                action.hide()
            self.status.setText('Ctrl + Enter  查询' if n or not text else '暂未识别到色单，请检查格式')
            self.status.setStyleSheet(f'color:{MUTED if n or not text else WARN};')

    def paste_clipboard(self):
        text = QtWidgets.QApplication.clipboard().text().strip()
        if not text:
            self.status.setText('剪贴板没有文字，请先复制色单')
            self.editor.setFocus()
            return
        self.edit_order()
        self.editor.setPlainText(text)
        QtCore.QTimer.singleShot(0, self.editor.reveal_first_code)

    def fill_sample(self):
        self.editor.setFocus()
        self.editor.setPlainText(
            '棕色-[大身:宏兴纺织-HX6002-27棕色]\n'
            '深蓝-[大身:宏兴纺织-HX6002-52深蓝]\n'
            '薄荷绿-[大身:宏兴纺织-HX6002-79薄荷绿]\n'
            '奶黄-[大身:宏兴纺织-HX6002-82奶黄]\n'
            '浅灰-[大身:宏兴纺织-HX6002-9999]')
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
            self.search_btn.setText('批量查印花' if self.print_mode.isChecked() else '查找标准色')
            self.cat_combo.setToolTip(
                '默认「全品」= 先查标准色集合；标准色集合没有标准卡，才查正式分表。\n'
                '共享盘默认关闭，开启后才兜底。\n\n分类包含：\n' + dd.CATEGORY_HELP)
            if hasattr(self, 'test_only_chk'):
                self.test_only_chk.setEnabled(True)
                self.test_only_chk.setToolTip(
                    '默认开启：只在「标准色集合」里找，正常不跨表。\n'
                    '标准色集合确实没有这张卡时，才取消勾选；取消后先查标准色集合，未命中才按上方品类兜底。')
        self.update_scope_hint()
        self.update_parsed()

    def _scope_key(self):
        return (self.cat_combo.currentData(), self.test_only_chk.isChecked(),
                self.print_mode.isChecked(), self.use_shared)

    def _scope_display(self):
        return (self.cat_combo.currentText().strip()
                .replace('　↳ ', '').strip())

    def update_scope_hint(self):
        """默认只查标准色集合；其他表只在手动放开兜底后才参与。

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
                short = f'只查标准色集合 · 兜底「{self._scope_display()}」'
                full = f'只查标准色集合（严格）；「{self._scope_display()}」仅作取消勾选后的兜底范围。'
            else:
                short = '只查标准色集合（严格）'
                full = '只查标准色集合（严格）；标准色集合没有就留空，其他表不参与。'
        elif cat and cat != dd.TEST_SHEET[0]:
            short = f'标准色集合优先 · 兜底「{self._scope_display()}」'
            full = f'已放开兜底：先查标准色集合；未命中才回查「{self._scope_display()}」。'
        else:
            short = '标准色集合优先 · 未命中再查其他分表'
            full = '已放开兜底：先查标准色集合；未命中再查其他分表（不建议常开）。'
        if self.test_only_chk.isChecked() and not self.print_mode.isChecked():
            short = '未匹配时留空，不查询其他分表'
        self.scope_hint.setText(short)
        self.scope_hint.setToolTip(full)
        self.cat_combo.setItemText(0, '全品类 · 标准色集合' if self.test_only_chk.isChecked() and not self.print_mode.isChecked() else ('印花 · 全部分表' if self.print_mode.isChecked() else '全品 · 标准色集合优先'))
        self.cat_combo.setToolTip(full)
        if self.rows and getattr(self, '_query_scope', None) != self._scope_key():
            self._clear_rows()
            self._apply_detail(False)
            self.copy_btn.setEnabled(False)
            self.copy_btn.setText('下载已选 0')
            self.unmarked_bar.hide()
            self.update_parsed()
        elif hasattr(self, 'entry') and not self.rows and self.search_btn.isEnabled():
            self.update_parsed()

    def on_category_changed(self):
        if not hasattr(self, 'cat_combo') or not hasattr(self, 'test_only_chk'):
            return
        cat = self.cat_combo.currentData() or ''
        if cat not in ('__PRINT__', dd.PRINT_SHEET[0]) and self.print_mode.isChecked():
            # 从「印花批量」切到普通面料品类时，必须退出印花模式，
            # 否则下面仍会按印花大类查，品类选择看起来生效、实际没生效。
            self.print_mode.setChecked(False)
        if cat in ('__PRINT__', dd.PRINT_SHEET[0]):
            self.print_mode.setChecked(True)
        else:
            if cat:
                self.test_only_chk.setChecked(cat == dd.TEST_SHEET[0])
            self.test_only_chk.setEnabled(not self.print_mode.isChecked())
            self.test_only_chk.setToolTip(
                '默认开启：只在「标准色集合」里找，正常不跨表。\n'
                '标准色集合确实没有这张卡时，才取消勾选；取消后先查标准色集合，未命中才按上方品类兜底。')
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
        # 默认勾选 = 严格只查标准色集合；只有手动取消勾选，才允许标准色集合缺卡时兜底。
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
            base.dlg_info(self, '还没有色单', '请先把 ERP 色单粘贴到上方输入框。')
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
        if self.use_shared and self.records:
            core.fill_missing_std_from_share(reqs, self.records)
        self._query_scope = self._scope_key()
        self._query_text = self.editor.toPlainText()
        self._clear_rows()
        self.copy_btn.setText('下载已选 0')
        self.copy_btn.setEnabled(False)
        if not self._detail_pinned:
            self._apply_detail(False)
        self.search_btn.setEnabled(False)
        self._update_workspace()
        self.search_btn.setText('正在匹配…')
        self.hit_chip.setText('正在搜索')
        if hasattr(self, 'unmarked_bar'):
            self.unmarked_bar.hide()
        if print_mode:
            scope = f'印花 · {dd.sheet_label(category)}' if category else '印花大类 · 全部分表'
        elif category and allow_fallback:
            scope = f'标准色集合优先 · 未命中再查「{dd.sheet_label(category)}」'
        elif allow_fallback:
            scope = '标准色集合优先 · 未命中再查其他表'
        else:
            scope = '只查标准色集合（严格）'
        self.status.setText(f'正在匹配 {len(reqs)} 条 · 范围 {scope}')
        self.status.setStyleSheet(f'color:{PRIMARY};')
        self._review_query_id = uuid.uuid4().hex[:12]
        self._review_scope = scope
        self.prog.setMaximum(0)
        self.prog.show()
        self.table_stack.setCurrentWidget(self.empty_wrap)
        self.show_results()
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
        self.search_btn.setText('批量查印花' if self.print_mode.isChecked() else '查找标准色')
        if self.editor.toPlainText() != self._query_text or self._query_scope != self._scope_key():
            self.update_parsed()
            self.status.setText('色单或查询范围已更改，请重新查询')
            return
        warning = ''
        if self.prefs['prefetch_original']:
            errors = self._originals(x['cands'][0][1] for x in results if x.get('cands'))
            if errors is None:
                warning = '已取消原图预下载'
            elif errors:
                warning = f'{len(errors)} 张原图未下载，点击预览可重试'
        self.render(results)
        if warning:
            self.status.setText(self.status.text() + ' · ' + warning)
        # 审查按“整次查询”落一个批次：完整原始色单 + 每行解析与结果，
        # 不再只记查不到的色号，旧面板只是历史聚合视图。
        try:
            review2.record_batch(
                self.rows, raw_text=self.editor.toPlainText(),
                scope=self._review_scope, flags=self._review_flags(),
                recs=self.dd_records, version=APP_VERSION)
            self._refresh_review_badge()
            self._refresh_recent()
        except Exception:
            traceback.print_exc()

    def on_search_fail(self, msg):
        self._search_timer.stop()
        self.prog.hide()
        self.prog.setMaximum(100)
        self.search_btn.setEnabled(True)
        self.search_btn.setText('批量查印花' if self.print_mode.isChecked() else '查找标准色')
        self.update_parsed()
        self.status.setText('搜索失败')
        self.status.setStyleSheet(f'color:{DANGER};')
        base.dlg_error(self, '搜索失败', '匹配时出现异常。', msg[:400])

    def render(self, results):
        self._query_text = self.editor.toPlainText()
        self._query_scope = self._scope_key()
        self._result_time = time.strftime('%H:%M')
        self._clear_rows()
        rows = [ResultRow(index, item, self) for index, item in enumerate(results)]
        for row in rows:
            row.checked = bool(row.current and not row.reason and self.prefs['auto_select'] == '可靠候选')
        self.rows = rows
        self.result_model.reset(rows)
        self._review_mode = ('gallery' if 0 < len(rows) <= 10
                             and self.prefs.get('short_view') == '看图' else 'table')
        self.empty_title.setText('没有可显示的结果')
        self.empty_sub.setText('检查色单格式和查询范围后重试。')
        self._fill_filter_choices()
        self.result_proxy.invalidate()
        self.result_proxy.sort(0)
        self._show_result_view()
        self._fit_code_column()
        for button in self.center_actions:
            button.setVisible(bool(rows))
        self.detail_toggle.setVisible(bool(rows))
        self._editing = not (rows and self.prefs['collapse_input'])
        if not self._detail_pinned:
            self._apply_detail(False)
        self._update_workspace()
        self.update_selection()
        hits = sum(bool(row.current) for row in rows)
        self.status.setText(f'查询完成 · {hits} / {len(rows)} 条有候选')
        self.status.setStyleSheet(f'color:{MUTED};')
        if rows and self.result_proxy.rowCount():
            target = 0
            if self.prefs['jump_review']:
                for pos in range(self.result_proxy.rowCount()):
                    idx = self.result_proxy.mapToSource(self.result_proxy.index(pos, 3))
                    if rows[idx.row()].reason:
                        target = pos
                        break
            self.table.setCurrentIndex(self.result_proxy.index(target, 3))
            self.table.setFocus()
            if self._review_mode == 'gallery':
                self.gallery.setCurrentIndex(self.result_proxy.index(target, 3))
                self.gallery.setFocus()
                self.gallery.layout_cards()
            self._adapt_layout()

    # ---------------- Sync / shared ----------------
    def sync_dingtalk(self, *, scheduled=False):
        slot = sync_schedule.current_slot()
        if scheduled and (not slot or not self.prefs['sync_daily']):
            return
        if self._sync_lock.isLocked():
            if not scheduled:
                base.dlg_info(self, '正在同步', '钉钉色库还在同步，请等当前任务完成。')
            return
        try:
            os.makedirs(dd.APP_DIR, exist_ok=True)
        except OSError:
            if scheduled:
                self._daily_sync_failed('本机色库目录不可写')
            else:
                base.dlg_error(self, '无法开始同步', '本机色库目录不可写')
            return
        if not self._sync_lock.tryLock(0):
            if scheduled and self._sync_lock.error() != QtCore.QLockFile.LockFailedError:
                self._daily_sync_failed('无法锁定本机色库，请检查目录权限')
            elif not scheduled:
                base.dlg_info(self, '无法开始同步', '请检查其他窗口是否正在同步，或本机色库目录是否可写。')
            return
        try:
            if slot:
                self.settings.sync()
                if scheduled and self.settings.value('lastDailySyncSlot') == slot:
                    return
                self.settings.setValue('lastDailySyncSlot', slot)
                self.settings.sync()
            cookies = (self._dd_cookies or dd.read_cookies()) if scheduled else self._manual_sync_login()
            if not cookies:
                if scheduled:
                    self._daily_sync_failed('尚未登录钉钉，请手动同步并扫码登录')
                return
            self._dd_cookies = cookies
            self._render_sync_label('syncing')
            self.prog.setMaximum(0)
            self.prog.show()
            thread = sync_schedule.LibrarySync(cookies, scheduled, self)
            thread.stage.connect(self.status.setText)
            thread.progress.connect(self._sync_progress)
            thread.finished.connect(self._sync_finished)
            thread.start()
            self._sync_thread = thread
        finally:
            if self._sync_thread is None:
                self._sync_lock.unlock()

    def _manual_sync_login(self):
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
        return cookies

    def _stop_library_sync(self):
        self._sync_timer.stop()
        if self._sync_thread is not None:
            self._sync_thread.stop()
            self._sync_thread.wait()

    def _sync_progress(self, i, total, message):
        self.prog.setMaximum(total)
        self.prog.setValue(i)
        self.status.setText(message or f'下载缩略图 {i}/{total}…')

    def _daily_sync_failed(self, reason):
        self._render_sync_label('failed')
        self.status.setText('定时同步失败 · ' + reason)
        self.status.setStyleSheet(f'color:{DANGER};')
        self.sync_lbl.setToolTip(self.sync_lbl.toolTip() + '\n' + reason)
        wf_logging.get().warning('定时同步失败：%s', reason)

    def _sync_finished(self):
        thread = self._sync_thread
        self._sync_thread = None
        self._sync_lock.unlock()
        thread.deleteLater()
        self.prog.hide()
        self.prog.setMaximum(100)
        if thread.error:
            if thread.scheduled:
                self._daily_sync_failed(thread.failure_hint)
            else:
                self.on_dd_fail(thread.error)
            return
        if not thread.count:
            self._render_sync_label('failed')
            return
        self.load_dd_index()
        if not self.dd_records:
            if thread.scheduled:
                self._daily_sync_failed('无法读取本地索引，请手动重试')
            else:
                self.on_dd_fail('无法读取本地索引，请手动重试')
            return
        label = '定时同步' if thread.scheduled else '同步'
        message = f'钉钉色库{label}完成 · {thread.count:,} 条'
        if thread.missing:
            message += f' · {thread.missing} 张缩略图待补'
        else:
            self.set_download_state('ok', '刚刚完成钉钉同步，图片下载通道正常')
        self.status.setText(message)
        self.status.setStyleSheet(f'color:{WARN if thread.missing else SUCCESS};')
        wf_logging.get().info(message)
        # 定时更新不重查正在核对的色单，保留勾选与手动选卡。
        if not thread.scheduled and self.editor.toPlainText().strip():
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
            'font-size:11px;')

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
            msg = ('钉钉暂时把图片请求挡回了，通常是短时间下载/检测过多。\n\n'
                   '建议先等 1 分钟，再点「图片下载被挡」重试；\n'
                   '如果之后每次都被挡，可能是登录态失效，点「同步钉钉」重新扫码。')
        elif state == 'no_index':
            msg = ('本地还没有可用的钉钉色库，图片无法验证。\n\n'
                   '请先点「同步钉钉」，同步完成后再下载。')
        else:
            msg = ('当前没有可用的钉钉登录态，图片不能下载。\n\n'
                   '点「同步钉钉」用手机钉钉扫码登录；登录成功后会自动继续同步。')
        if base.dlg_confirm(self, '图片暂时不能下载', msg,
                            ok='同步钉钉', cancel='稍后再试'):
            self.sync_dingtalk()

    # ---------------- Update ----------------
    def _reset_update_button(self):
        self.update_btn.hide()
        self.update_btn.setObjectName('topAction')
        self.update_btn.setText('检查更新')
        self.update_btn.setIcon(svg_icon('download'))
        self.update_btn.setToolTip('检查共享盘更新；有新版时点一下即可下载并静默安装')
        self.update_btn.setEnabled(True)
        self.update_btn.style().unpolish(self.update_btn)
        self.update_btn.style().polish(self.update_btn)

    def _show_update_available(self, manifest):
        self._update_manifest = manifest
        self.update_btn.show()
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
            '可粘贴公司更新目录，或填写完整的 update.json 路径或网址。',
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
        self.update_btn.show()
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
                out.append('只查标准色集合')
            if self.use_shared:
                out.append('包含共享盘')
        except Exception:
            pass
        return out

    def _review_requery(self, text):
        """从审查面板“重新查询”：把原始色单放回输入框再跑一次。"""
        if not text:
            return
        self.edit_order()
        self.editor.setPlainText(text)
        QtCore.QTimer.singleShot(0, self.editor.reveal_first_code)
        if self.dd_records or (self.use_shared and self.records):
            self.do_search()

    def _refresh_review_badge(self):
        try:
            batches = review2.BatchStore().load(limit=2000)
            n = len(batches)
            pend = sum(1 for b in batches if b.get('status') == 'pending')
            self.review_btn.setText('查询记录')
            self.review_btn.setToolTip(
                f'已记录 {n} 次查询，其中 {pend} 次含待核对或未匹配色单；点开看完整原始色单与未匹配原因'
                if n else '查看色单查询审查：每次查询的完整色单与未匹配原因')
        except Exception:
            self.review_btn.setText('查询记录')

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
        dlg = FeedbackDialog(self)
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            pending = bool(dlg.delivery_warning)
            self.status.setText('反馈已暂存 · 请在「意见反馈」中补传' if pending else '反馈已提交到共享盘')
            self.status.setStyleSheet(f'color:{WARN if pending else SUCCESS};')

    def open_inbox(self):
        feedback_ui.Inbox(self, FeedbackDialog.TYPES).exec()

    # ---------------- Copy ----------------
    def pick_dest(self):
        start = self.dest_edit.text().strip() or os.path.expanduser('~')
        dest = base.pick_directory(self, start)
        if dest:
            self.dest_edit.setText(dest)

    def do_copy(self):
        if self._copy_thread and self._copy_thread.isRunning():
            return
        selected_rows = [row for row in self.rows if row.checked]
        risky = [str(r.idx + 1) for r in selected_rows if r.reason and self._row_copyable(r)]
        if risky and not base.dlg_confirm(self, '请核对手动选择的图片',
                f'已选图片中有 {len(risky)} 条需要核对，涉及第 {", ".join(risky[:10])} 行'
                + ('等' if len(risky)>10 else '') + '。确认继续下载全部已选图片？', ok='确认下载'):
            return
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
            base.dlg_info(self, '没有可下载的图片',
                          f'已选 {len(selected_rows)} 行，但没有一行匹配到标准色图。\n'
                          '先确认色号/面料品名；标准色集合确实没有这张卡，再取消「只查标准色集合」兜底重查。')
            return
        if self.prefs['ask_dest']:
            chosen = base.pick_directory(self, self.dest_edit.text().strip() or os.path.expanduser('~'))
            if not chosen:
                return
            self.dest_edit.setText(chosen)
        dest = self.dest_edit.text().strip()
        fixed_dest = repair_existing_dir(dest) if dest else ''
        if fixed_dest and fixed_dest != dest:
            dest = fixed_dest
            self.dest_edit.setText(dest)
            self.status.setText('已自动修正保存目录 · 可直接下载')
        if dest and not os.path.isdir(dest):
            parent = os.path.dirname(os.path.normpath(dest))
            if parent and os.path.isdir(parent):
                try:
                    os.makedirs(dest, exist_ok=True)
                    self.status.setText('已创建保存目录 · 可直接下载')
                except OSError:
                    pass
        if not dest or not os.path.isdir(dest):
            self.raise_()
            self.activateWindow()
            base.dlg_info(
                self, '保存目录无效',
                (f'当前保存目录不存在：\n{dest or "（空）"}\n\n'
                 '请在下个窗口重新选择一个本地文件夹；\n'
                 '如果下载前改了 Photoshop 文档名，目录名差一个下划线也会自动找回。'))
            self.pick_dest()
            dest = self.dest_edit.text().strip()
            if not dest or not os.path.isdir(dest):
                self.status.setText('未下载 · 保存目录无效')
                return
        try:
            core.assert_not_share(dest)
        except Exception as e:
            base.dlg_error(self, '目标目录不可用', str(e))
            return
        u_n = sum(1 for row in self.rows if row.checked and self._row_unmarked(row))
        m_n = sum(1 for row in self.rows if row.checked and self._row_mismatch(row))
        copy_msg = f'将下载 {len(items)} 张标准色原图到：\n{dest}\n\n共享盘保持只读。'
        if self.prefs['duplicate'] == '跳过同名':
            copy_msg += '\n目标目录已有同名图片时跳过。'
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
        if not base.dlg_confirm(self, '确认下载', copy_msg,
                                ok=f'下载 {len(items)} 张'):
            return
        errors = self._originals(it[2] for it in items)
        if errors is None:
            self.status.setText('已取消下载，未写入目标目录')
            return
        if errors:
            bad = {id(rec) for rec, _ in errors}
            items = [it for it in items if id(it[2]) not in bad]
            details = '\n'.join(f'{rec.get("fname") or "色卡"}：{why}' for rec, why in errors[:4])
            msg = (f'{len(bad)} 张原图获取失败，不会保存缩略图。\n{details}\n'
                   '请检查网络或钉钉登录状态，稍后重试。')
            self.status.setText(f'{len(bad)} 张原图获取失败')
            if not items:
                base.dlg_info(self, '未下载任何图片', msg)
                return
            if not base.dlg_confirm(self, '部分原图获取失败', msg,
                                    ok=f'仅保存其余 {len(items)} 张', cancel='取消'):
                return
        self.copy_btn.setEnabled(False)
        self.status.setStyleSheet(f'color:{MUTED};')
        self.prog.setMaximum(len(items))
        self.prog.setValue(0)
        self.prog.show()
        self._copy_thread = base.CopyThread(
            items, dest, self.manifest_chk.isChecked(),
            filename_mode='color' if self.prefs['filename']=='色单命名' else 'stem',
            duplicate_mode='skip' if self.prefs['duplicate']=='跳过同名' else 'number')
        self._copy_thread.progress.connect(
            lambda i, t: (self.prog.setValue(i), self.status.setText(f'正在下载 {i}/{t}…')))
        self._copy_thread.done.connect(lambda n: self.on_copy_done(n, dest))
        self._copy_thread.failed.connect(self.on_copy_fail)
        self._copy_thread.finished.connect(self.update_selection)
        self._copy_thread.start()

    def on_copy_done(self, n, dest):
        self.update_selection()
        self.prog.hide()
        msg = f'{n} 张标准色已下载到：\n{dest}'
        self.status.setText(f'已完成 · {n} 张已下载到本地')
        self.status.setStyleSheet(f'color:{SUCCESS};')
        if n:
            self.set_download_state('ok', '刚刚下载原图成功')
        if self.prefs['open_after_copy'] or (self.prefs['copy_notice'] and base.dlg_confirm(
                self, '下载完成', msg + '\n\n是否打开该文件夹？', ok='打开文件夹')):
            os.startfile(dest)

    def on_copy_fail(self, msg):
        self.update_selection()
        self.prog.hide()
        self.status.setText('下载失败 · 详见弹窗')
        self.status.setStyleSheet(f'color:{DANGER};')
        head, _, detail = msg.partition('\n')
        auth_bad = ('401' in msg) or ('403' in msg) or ('登录' in msg) \
            or ('unauthorized' in msg.lower()) or ('cookie' in msg.lower())
        if auth_bad:
            self.set_download_state('login', '下载线程报告登录态失效')
            if base.dlg_confirm(self, '下载失败 · 图片不能下载',
                                (head or '钉钉登录状态可能已失效。') +
                                '\n\n是否现在同步钉钉、重新扫码后再下载？',
                                ok='同步钉钉', cancel='稍后再试'):
                self.sync_dingtalk()
            return
        base.dlg_error(self, '下载失败', head or '下载过程中出错，请重试。', detail.strip())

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
            '粘贴色单 → 查找标准色 → 核对绿色标准色卡 → 勾选下载',
            '1. 左侧粘贴 ERP 色单，每行一条；行号与结果表序号对应。\n'
            '2. 黄色高亮 = 系统识别出的标准色号；「先确认色号」可双击修正。\n'
            '3. 中央结果表每行 76px，同屏约 9～10 条；点行看右侧大图与候选来源。\n'
            '4. 绿色「标准色卡」才是该面料标准图；灰色「无标准色」是普通下单记录。\n'
            '5. 勾选后点底部「下载已选」；仅保存原图，不使用缩略图。\n'
            '6. 底部「图片下载正常」表示钉钉图片通道可用；变成黄色提示时，先点它，按提示同步钉钉。\n'
            '7. 提需求、满意度或优化建议，点右上角「更多 → 意见反馈」；加密提交到共享盘，断网后可补传。\n'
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
            self.save_workspace()
            e.ignore()
            self.hide_to_tray()
            return
        self.save_workspace()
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
        self.editor.setFocus()
        self._adapt_layout()
        self._rescale_preview()
        for ms in (200, 600, 1400):
            QtCore.QTimer.singleShot(ms, lambda: base.dark_title_bar(self, False))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._update_sidebar()
        self._adapt_layout()
        self._fit_detail_title()
        self._fit_detail_code()
        self._rescale_preview()

    def _build_sidebar(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('navigation')
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(8, 12, 8, 12)
        layout.setSpacing(6)
        self.nav_items = []
        links = (
            ('收起导航', 'panel', self.toggle_sidebar),
            ('标准色查询', 'search', self.edit_order),
            ('标准色库', 'image', self.browse_library),
            ('审查中心', 'alert', lambda: self.open_review_section(2)),
            ('查询历史', 'history', lambda: self.open_review_section(0)),
            ('最近查询', 'clipboard', self.open_recent),
            ('设置', 'sliders', self.open_settings),
        )
        for name, icon, callback in links:
            if name == '设置':
                layout.addStretch()
            button = QtWidgets.QToolButton()
            button.setObjectName('rail')
            active = name == '标准色查询'
            button.setProperty('active', active)
            button.setIcon(QtGui.QIcon(svg_pixmap(icon, 20, '#FFFFFF' if active else '#CBD7ED')))
            button.setIconSize(QtCore.QSize(20,20))
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.StrongFocus)
            button.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            button.clicked.connect(callback)
            layout.addWidget(button)
            self.nav_items.append((button, name))
        return panel

    def toggle_sidebar(self):
        self._sidebar_open = not self._sidebar_open
        if self.prefs['remember_sidebar']:
            self.settings.setValue('sidebarOpen', self._sidebar_open)
        self._update_sidebar()
        self._tune_chrome(self.width())

    def _update_sidebar(self):
        if not hasattr(self, 'sidebar'):
            return
        expanded = self._sidebar_open and self.width() >= 1080
        compact = self.width() < 1080 or bool(self.rows) or not self.search_btn.isEnabled()
        self.sidebar.setFixedWidth(184 if expanded else (52 if compact else 82))
        for button, label in self.nav_items:
            toggle = label == '收起导航'
            text = ('收起导航' if expanded else '展开导航') if toggle else label
            if label == '审查中心' and getattr(self, '_pending_count', 0):
                text += f'  {self._pending_count}'
            short = {'标准色查询':'查询', '标准色库':'色库', '审查中心':'审查',
                     '查询历史':'历史', '最近查询':'最近'}.get(label, label)
            button.setVisible(not toggle or self.width() >= 1080)
            button.setFixedHeight(42 if expanded else (36 if compact or toggle else 60))
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if expanded else
                                      Qt.ToolButtonIconOnly if compact or toggle else Qt.ToolButtonTextUnderIcon)
            button.setText('  ' + text if expanded else short)
            button.setAccessibleName(text)
            button.setToolTip(text)
            if button.property('wide') != expanded:
                button.setProperty('wide', expanded)
                button.style().unpolish(button)
                button.style().polish(button)

    def open_review_section(self, tab):
        dialog = review2.ReviewDialog(self, self.dd_records, version=APP_VERSION,
                                      on_requery=self._review_requery)
        dialog.tabs.setCurrentIndex(tab)
        dialog.exec()
        self._refresh_recent()

    def _build_recent_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('recentPanel')
        box = QtWidgets.QVBoxLayout(panel)
        box.setContentsMargins(20, 12, 20, 8)
        box.setSpacing(8)
        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel('最近查询')
        title.setObjectName('sectionName')
        header.addWidget(title)
        header.addStretch()
        header.addWidget(studio.button('全部历史', lambda: self.open_review_section(0),
                                       svg_icon('history'), height=30))
        box.addLayout(header)
        self.recent_head = workspace_ui.recent_row(ElideLabel)
        box.addWidget(self.recent_head)
        self.recent_list = QtWidgets.QListWidget()
        self.recent_list.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.recent_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent_list.verticalScrollBar().rangeChanged.connect(self._align_recent_header)
        self.recent_list.setObjectName('recentList')
        self.recent_list.itemActivated.connect(self._restore_recent)
        box.addWidget(self.recent_list, 1)
        return panel

    def _align_recent_header(self, low, high):
        bar = self.recent_list.verticalScrollBar()
        self.recent_head.layout().setContentsMargins(14,0,10 + (bar.sizeHint().width() if high > low else 0),0)

    def _refresh_recent(self):
        batches = review2.BatchStore().load(limit=120)
        self._pending_count = sum(batch.get('status') == 'pending' for batch in batches)
        self._update_sidebar()
        self.recent_list.clear()
        self.recent_head.setVisible(bool(batches))
        for batch in batches[:8]:
            raw = batch.get('raw_text') or ''
            lines = raw.splitlines()
            colors = ''
            label = ''
            try:
                parsed = core.parse_requests(raw)
                if parsed:
                    colors = '、'.join(dict.fromkeys(r.color for r in parsed if r.color))
                    first = parsed[0]
                    vendor = str(getattr(first, 'vendor', '') or '').strip()
                    fabric = str(getattr(first, 'fabric_name', '') or '').strip()
                    label = (vendor + ' · ' + fabric).strip(' ·') if (vendor or fabric) else str(first.display or '').strip()
            except Exception:
                label = ''
            if not label:
                label = lines[0].strip()[:36] if lines else '色单'
            stamp = str(batch.get('ts') or '')[:16]
            total = (batch.get('stat') or {}).get('total', len(lines))
            item = QtWidgets.QListWidgetItem()
            item.setData(Qt.AccessibleTextRole, f'{label}     {stamp}  ·  {total} 条')
            item.setData(Qt.UserRole, raw)
            item.setToolTip('双击恢复色单：' + (lines[0].strip() if lines else '色单'))
            item.setSizeHint(QtCore.QSize(0, 43))
            self.recent_list.addItem(item)
            row = workspace_ui.recent_row(ElideLabel, (label, colors or '—', str(total), stamp, '载入'),
                                          lambda _, it=item: self._restore_recent(it))
            self.recent_list.setItemWidget(item, row)
        if not self.recent_list.count():
            item = QtWidgets.QListWidgetItem('完成一次查询后，色单会出现在这里。')
            item.setFlags(Qt.NoItemFlags)
            item.setTextAlignment(Qt.AlignCenter)
            item.setSizeHint(QtCore.QSize(0, 88))
            self.recent_list.addItem(item)

    def _restore_recent(self, item):
        raw = item.data(Qt.UserRole)
        if raw:
            self.edit_order()
            self.editor.setPlainText(raw)

    def open_recent(self):
        if self.recent_panel.isVisible():
            self.recent_list.setFocus()
            return
        choices = [self.recent_list.item(i) for i in range(self.recent_list.count())
                   if self.recent_list.item(i).data(Qt.UserRole)]
        if not choices:
            return
        menu = QtWidgets.QMenu(self)
        for item in choices:
            menu.addAction(item.data(Qt.AccessibleTextRole), lambda checked=False, it=item: self._restore_recent(it))
        menu.exec(QtGui.QCursor.pos())

    def browse_library(self):
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle('本地标准色库')
        workspace_ui.fit_window(dialog, 980, 640)
        dialog.setObjectName('library')
        box = QtWidgets.QVBoxLayout(dialog)
        box.setContentsMargins(18, 16, 18, 14)
        box.setSpacing(12)
        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel('本地标准色库')
        title.setObjectName('sectionName')
        header.addWidget(title)
        header.addStretch(1)
        search = QtWidgets.QLineEdit()
        search.setClearButtonEnabled(True)
        search.setMinimumWidth(348)
        search.setPlaceholderText('搜索标准色号、厂家、面料或分表')
        header.addWidget(search)
        box.addLayout(header)
        columns = ('标准色号', '厂家', '面料品名', '来源分表', '颜色')
        listing = QtWidgets.QTableWidget(0, len(columns))
        listing.setHorizontalHeaderLabels(columns)
        listing.verticalHeader().hide()
        listing.verticalHeader().setDefaultSectionSize(40)
        listing.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        listing.horizontalHeader().setFixedHeight(36)
        listing.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        listing.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        listing.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        listing.setWordWrap(False)
        listing.setShowGrid(False)
        listing.setAlternatingRowColors(True)
        box.addWidget(listing, 1)
        stat = QtWidgets.QLabel()
        stat.setObjectName('recordMeta')
        box.addWidget(stat)

        def refresh(text=''):
            token = text.strip().casefold()
            listing.setRowCount(0)
            count = 0
            for number, rec in enumerate(self.dd_records):
                if not core.is_standard_record(rec):
                    continue
                fields = [str(rec.get(key) or '') for key in
                          ('std_code', 'manufacturer', 'fabric_name', 'sheet', 'color')]
                if token not in ' '.join(fields).casefold():
                    continue
                if count < 200:
                    listing.insertRow(count)
                    for col, value in enumerate(fields):
                        item = QtWidgets.QTableWidgetItem(value or '—')
                        item.setTextAlignment(Qt.AlignCenter)
                        item.setData(Qt.UserRole, number)
                        item.setToolTip(value)
                        listing.setItem(count, col, item)
                count += 1
            stat.setText(f'共 {count:,} 条，显示前 {min(count, 200)} 条。双击或按回车预览。'
                         if count else '没有符合条件的标准色，请修改搜索词或清除搜索。')

        def preview(item):
            rec = self.dd_records[item.data(Qt.UserRole)]
            self._preview_record(rec, rec.get('color') or '', dialog)

        search.textChanged.connect(refresh)
        listing.itemActivated.connect(preview)
        refresh()
        dialog.exec()

    def _build_summary(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('surface')
        box = QtWidgets.QHBoxLayout(panel)
        box.setContentsMargins(14, 6, 12, 6)
        labels = QtWidgets.QVBoxLayout()
        labels.setSpacing(3)
        self.summary_text = ElideLabel()
        self.summary_text.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.summary_text.setObjectName('queryTitle')
        self.summary_meta = ElideLabel()
        self.summary_meta.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.summary_meta.setObjectName('muted')
        labels.addWidget(self.summary_text)
        labels.addWidget(self.summary_meta)
        box.addLayout(labels, 1)
        box.addWidget(studio.button('编辑色单', self.edit_order, svg_icon('sliders'), 'outline', 30))
        box.addWidget(studio.button('重新查询', self.request_search, svg_icon('refresh'), height=30))
        return panel

    def _update_workspace(self):
        if not hasattr(self, 'recent_panel') or not hasattr(self, 'footer'):
            return
        has_rows = bool(self.rows)
        searching = not self.search_btn.isEnabled()
        compact = has_rows and not self._editing
        self.center_panel.setVisible(has_rows or searching)
        self.results_tools.setVisible(has_rows)
        self.footer.setVisible(has_rows)
        home = not has_rows and not searching
        self.recent_panel.setVisible(home)
        self._update_sidebar()
        margins = (24, 20, 24, 16) if home else (18, 14, 18, 0)
        self.work_layout.setContentsMargins(*margins)
        self.work_layout.setSpacing(16 if home else 8)
        self.entry.layout().setSpacing(12 if home else 6)
        if hasattr(self, 'status_right'):
            self.status_right.setText('Ctrl + F 搜索结果 · Ctrl + L 编辑色单' if has_rows else 'Ctrl + N 新建查询')
        self.input_area.setCurrentWidget(self.summary if compact else self.entry)
        summary_h = max(68, self.summary.minimumSizeHint().height() + 4)
        self.input_area.setMaximumHeight(summary_h if compact else 16777215)
        self.input_area.setMinimumHeight(summary_h if compact else 0)
        self.input_area.updateGeometry()
        if compact:
            self.work_split.setSizes([summary_h, max(150, self.body.height()-summary_h)])
        if compact:
            first = self.rows[0].req
            label = str(first.fabric_name or first.display or '色单')
            if first.vendor or first.brand:
                label = f'{first.vendor or first.brand} · {label}'
            info = f'{len(self.rows)} 条  ·  {self._scope_display()}  ·  {self._result_time}'
            self.summary_text.setText(label)
            self.summary_meta.setText(info)
            self.summary_meta.setToolTip(info)
            self.summary_text.setToolTip(f'{label}\n{info}')
        elif has_rows or searching:
            self.work_split.setSizes([self._user_input_height, max(180, self.body.height() - self._user_input_height)])
        if not has_rows and hasattr(self, 'detail_panel'):
            self._apply_detail(False)
        if home:
            self._fit_input_height()

    def _remember_input_height(self, position, index):
        if self.input_area.currentWidget() is self.entry and self.rows:
            self._user_input_height = max(145, self.input_area.height())

    def _fit_input_height(self):
        if not hasattr(self, 'input_area') or self.input_area.currentWidget() is not self.entry:
            return
        mode = self.prefs['input_mode']
        if mode == '自动':
            lines = self.editor.document().blockCount()
            height = 148 + min(9, max(5, lines)) * self.editor.fontMetrics().lineSpacing()
        else:
            height = self.prefs['input_height'] if mode == '自定义' else 218
        if not self.rows and self.search_btn.isEnabled():
            self.input_area.setMaximumHeight(height)
        elif self.rows and self._editing and mode != '自动':
            self.work_split.setSizes([height, max(160, self.body.height() - height)])

    def _gallery_current_changed(self, index, previous):
        if index.isValid() and self.table_stack.currentWidget() is self.gallery:
            self.table.setCurrentIndex(index)

    def _open_gallery_detail(self, index):
        if index.isValid():
            self.table.setCurrentIndex(self.result_proxy.index(index.row(), 3))
            self._activate_result(index.siblingAtColumn(10))

    def _toggle_result_view(self):
        self._review_mode = 'table' if self._review_mode == 'gallery' else 'gallery'
        self._show_result_view()
        current = self.table.currentIndex()
        if current.isValid():
            view = self.gallery if self._review_mode == 'gallery' else self.table
            if view is self.gallery:
                view.setCurrentIndex(current.siblingAtColumn(3))
            view.setFocus()
            view.scrollTo(view.currentIndex())

    def _result_page(self):
        if not self.result_proxy.rowCount():
            return self.no_matches
        return self.gallery if self._review_mode == 'gallery' else self.table_page

    def _show_result_view(self):
        if not self.rows:
            self.table_stack.setCurrentWidget(self.empty_wrap)
            return
        gallery = self._review_mode == 'gallery'
        self.table_stack.setCurrentWidget(self._result_page())
        for button in self.table_only_buttons:
            button.setVisible(not gallery)
        self.view_switch.setText('切到表格' if gallery else '切到看图')
        self.view_switch.setToolTip('切换结果显示，保留筛选和已勾选记录')
        if gallery and not self._detail_pinned:
            self._apply_detail(False)
        self._size_result_list()
        if gallery:
            QtCore.QTimer.singleShot(0, self.gallery.layout_cards)
        else:
            QtCore.QTimer.singleShot(0, self._tune_table_fields)

    def _order_default_columns(self):
        header = self.table.horizontalHeader()
        # Keep the request and review status in the initial viewport, even with the inspector open.
        for position, column in enumerate((0, 4, 3, 2, 5, 9, 10, 7, 6, 8, 1)):
            header.moveSection(header.visualIndex(column), position)

    def _size_result_list(self):
        if not hasattr(self, 'table_stack') or not hasattr(self, 'result_proxy'):
            return
        if self._review_mode == 'gallery':
            self.table_stack.setMaximumHeight(16777215)
            if hasattr(self, 'gallery'):
                self.gallery.layout_cards()
            return
        count = self.result_proxy.rowCount()
        if 0 < count <= 10:
            row_height = self.table.verticalHeader().defaultSectionSize()
            header_height = self.table.horizontalHeader().height() or 36
            self.table_stack.setMaximumHeight(header_height + row_height * count + 18)
        else:
            self.table_stack.setMaximumHeight(16777215)

    def _build_frozen_table(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        frozen = QtWidgets.QTableView()
        self.frozen_table = frozen
        frozen.setObjectName('resultTable')
        frozen.setModel(self.result_proxy)
        frozen.setAlternatingRowColors(True)
        frozen.setItemDelegate(workbench.ResultDelegate(frozen, self.palette_tokens))
        frozen.setSelectionModel(self.table.selectionModel())
        frozen.setFocusPolicy(Qt.NoFocus)
        frozen.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        frozen.setShowGrid(False)
        frozen.verticalHeader().hide()
        frozen.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        frozen.horizontalHeader().setFixedHeight(36)
        frozen.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        frozen.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        frozen.horizontalScrollBar().setEnabled(False)
        frozen.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        for col in range(len(workbench.COLUMNS)):
            frozen.setColumnHidden(col, col not in (0, 2))
        for first, second in ((frozen, self.table), (self.table, frozen)):
            first.verticalScrollBar().valueChanged.connect(second.verticalScrollBar().setValue)
        layout.addWidget(frozen)
        layout.addWidget(self.table, 1)
        frozen.hide()
        return page

    def _size_frozen_table(self):
        column_width = self._code_widths.get(2, workbench.WIDTHS[2])
        self.frozen_table.setColumnWidth(0, workbench.WIDTHS[0])
        self.frozen_table.setColumnWidth(2, column_width)
        self.frozen_table.setFixedWidth(workbench.WIDTHS[0] + column_width + 2)

    def _freeze_table(self, enabled):
        self.prefs['freeze'] = enabled
        for column in (0, 2):
            self.table.setColumnHidden(column, enabled)
        self.frozen_table.setVisible(enabled)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._size_frozen_table()
        self.settings.setValue('preferences', json.dumps(self.prefs, ensure_ascii=False))

    def _build_results_tools(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('resultsTools')
        box = QtWidgets.QHBoxLayout(panel)
        box.setContentsMargins(12, 2, 10, 8)
        box.setSpacing(7)
        self.result_search = QtWidgets.QLineEdit()
        self.result_search.setPlaceholderText('搜索结果   Ctrl + F')
        self.result_search.setClearButtonEnabled(True)
        self.result_search.setMinimumWidth(115)
        self.result_search.setFixedHeight(32)
        self.result_search.textChanged.connect(self._filter_results)
        box.addWidget(self.result_search, 1)
        tools = (
            ('筛选', self._show_result_filters, 'filter'),
            ('排序', self._show_sort, 'sort'),
            ('分组', self._show_group, 'group'),
            ('字段', self._show_fields, 'fields'),
            ('密度', self._show_density, 'sliders'),
        )
        self.table_only_buttons = []
        self.result_tools = []
        for name, callback, icon in tools:
            b = studio.button(name, callback, svg_icon(icon), 'quiet', 30)
            if name in ('字段', '密度'):
                self.table_only_buttons.append(b)
            b.setProperty('toolIcon', b.icon())
            self.result_tools.append((b, name))
            box.addWidget(b)
        panel.hide()
        return panel

    def _tune_chrome(self, width):
        """窄屏保留工具名称，次要勾选操作收进批量菜单。"""
        compact = width < 1024 or (self.detail_panel.isVisible() and width < 1520)
        for button, label in getattr(self, 'result_tools', []):
            button.setText(label)
            button.setIcon(QtGui.QIcon() if compact else button.property('toolIcon'))
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setMinimumWidth(30 if compact else 0)
        if hasattr(self, 'result_search'):
            self.result_search.setPlaceholderText(
                '搜索  Ctrl + F' if width < 1120 else '搜索结果   Ctrl + F')
        if hasattr(self, 'footer'):
            tight = width - self.sidebar.width() < 940 or (width < 1240 and self.table_font_size >= 17)
            for button, label in self.footer_quick:
                button.setVisible(not tight)
                button.setToolTip(label)
            self.manifest_label.setText('CSV' if tight else '清单 CSV')
            self.destination.setMaximumWidth(132 if tight else 178)
            self._update_destination_label(self.dest_edit.text())
            self.export_btn.setText('导出' if tight else '导出清单')
            self.export_btn.setToolTip('导出查询清单  Ctrl + E')
            self.status_right.setVisible(width >= 1060)
        self._tune_table_fields()

    def _tune_table_fields(self):
        """结果表随中栏宽度自动收起冗余列，避免 1366 屏出现被切断的最后一列。"""
        if not hasattr(self, 'table'):
            return
        try:
            room = self.center_panel.width()
        except Exception:
            return
        auto = getattr(self, '_auto_hidden_cols', set())
        fixed = getattr(self, '_user_field_cols', set())
        narrow = room < 960
        very_narrow = room < 880
        for column, need_narrow, need_very in ((1, narrow, True), (6, narrow, True), (8, very_narrow, True)):
            if column in fixed:
                continue
            if need_narrow and self.table.columnWidth(column) >= 0 and not self.table.isColumnHidden(column):
                self.table.setColumnHidden(column, True)
                auto.add(column)
            elif not need_narrow and column in auto:
                self.table.setColumnHidden(column, False)
                auto.discard(column)
        self._auto_hidden_cols = auto
        QtCore.QTimer.singleShot(0, self._fit_table_columns)

    def _fit_table_columns(self):
        """按当前可视宽度等比收列（以标准列宽为基准），避免横向滚动条与最后一列被切。"""
        if not hasattr(self, 'table') or not self.table.isVisible():
            return
        model = self.table.model()
        if model is None:
            return
        visible = [c for c in range(model.columnCount()) if not self.table.isColumnHidden(c)]
        if not visible:
            return
        room = self.table.viewport().width()
        if room <= 0:
            return
        action_width = max(68, self.table.fontMetrics().horizontalAdvance('改条件') + 20)
        maker_width = max(106, self.table.fontMetrics().horizontalAdvance('厂' * 5) + 26)
        color_width = max(116, self.table.fontMetrics().horizontalAdvance('棕底白波点') + 30)
        mins = (30, 38, 84, color_width, 52, 86, 84, maker_width, 92, 90, action_width)
        for column in visible:
            floor_w = mins[column] if column < len(mins) else 64
            if self.table.columnWidth(column) < floor_w:
                self.table.setColumnWidth(column, floor_w)
        current = sum(self.table.columnWidth(c) for c in visible)
        if current <= room:
            # 有富余宽度时把空白补给内容列，表格右侧不再出现大片留白。
            slack = room - 6 - current
            if slack > 24:
                weight = {3: 1.0, 7: 1.4, 8: 1.6}
                flexible = [c for c in visible if c in weight] or [visible[-1]]
                total = sum(weight.get(c, 1.0) for c in flexible) or 1.0
                for column in flexible:
                    extra = int(slack * weight.get(column, 1.0) / total)
                    self.table.setColumnWidth(column, self.table.columnWidth(column) + extra)
            return
        base = [workbench.WIDTHS[c] if c < len(workbench.WIDTHS) else 92 for c in visible]
        floor_widths = [mins[c] if c < len(mins) else 64 for c in visible]
        scale = max(0.55, (room - 6) / float(sum(base)))
        widths = [max(m, int(w * scale)) for w, m in zip(base, floor_widths)]
        extra = room - 6 - sum(widths)
        if extra < 0:
            for i in sorted(range(len(widths)), key=lambda i: widths[i] - floor_widths[i], reverse=True):
                shrink = min(-extra, widths[i] - floor_widths[i])
                widths[i] -= shrink
                extra += shrink
                if not extra:
                    break
        if extra > 0:
            weight = {2: 1.0, 3: 1.1, 6: 1.0, 7: 1.2, 8: 1.6}
            flexible = [i for i, c in enumerate(visible) if c in weight]
            total_weight = sum(weight[visible[i]] for i in flexible) or 1.0
            for i in flexible:
                widths[i] += int(extra * weight[visible[i]] / total_weight)
        for column, width in zip(visible, widths):
            if self.table.columnWidth(column) != width:
                self.table.setColumnWidth(column, width)

    def _filter_results(self, *_):
        if not hasattr(self, 'result_proxy'):
            return
        selected = self.current_row()
        proxy = self.result_proxy
        proxy.keyword = self.result_search.text().strip().casefold()
        proxy.invalidate()
        if self.rows:
            self.table_stack.setCurrentWidget(self._result_page())
        self._size_result_list()
        self.table.viewport().update()
        self.gallery.viewport().update()
        if selected:
            view = proxy.mapFromSource(self.result_model.index(selected.idx, 3))
            if view.isValid():
                self.table.setCurrentIndex(view)
                self.gallery.setCurrentIndex(view)
                return
        if proxy.rowCount():
            self.table.setCurrentIndex(proxy.index(0, 3))
            self.gallery.setCurrentIndex(proxy.index(0, 3))
        elif self.detail_panel.isVisible():
            self.refresh_detail()

    def _show_result_filters(self):
        menu = QtWidgets.QMenu(self)
        for index, field, title in ((7, 'maker', '厂家'), (8, 'source', '来源分表')):
            submenu = menu.addMenu(title)
            values = sorted({self.result_model.values(row)[index] for row in self.rows})
            for label in ['全部', *values]:
                value = '' if label == '全部' else label
                action = submenu.addAction(label)
                action.setCheckable(True)
                action.setChecked(getattr(self.result_proxy, field) == value)
                action.triggered.connect(lambda _, k=field, v=value: self._set_filter(k, v))
        menu.addAction('清除筛选', self._reset_filters)
        menu.exec(QtGui.QCursor.pos())

    def _show_sort(self):
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle('结果排序')
        dialog.setObjectName('sortDialog')
        dialog.setMinimumWidth(344)
        form = QtWidgets.QFormLayout(dialog)
        form.setContentsMargins(20, 18, 20, 16)
        form.setSpacing(12)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        first, second = QtWidgets.QComboBox(), QtWidgets.QComboBox()
        first.addItems(('原始顺序', '标准色号', '厂家', '状态'))
        second.addItems(('无', '标准色号', '厂家', '状态'))
        first.setCurrentIndex(self.result_proxy.order)
        second.setCurrentIndex(self.result_proxy.secondary)
        descending = QtWidgets.QCheckBox('主字段降序')
        descending.setChecked(self.result_proxy.descending)
        form.addRow('主排序', first)
        form.addRow('同值时按', second)
        form.addRow(descending)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText('应用排序')
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setObjectName('primary')
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText('取消')
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self.result_proxy.secondary = second.currentIndex()
            self.result_proxy.descending = descending.isChecked()
            self._set_order('order', first.currentIndex())

    def _show_group(self):
        self._sort_options('group', ('不分组', '按状态排列', '按厂家排列', '按来源排列'))

    def _show_density(self):
        menu = QtWidgets.QMenu(self)
        for name in workbench.DENSITIES:
            item = menu.addAction(name)
            item.setCheckable(True)
            item.setChecked(self.prefs['density'] == name)
            item.triggered.connect(lambda _, d=name: self._set_density(d))
        menu.exec(QtGui.QCursor.pos())

    def _show_fields(self):
        menu = QtWidgets.QMenu(self)
        for col, label in enumerate(workbench.COLUMNS):
            if col in workbench.REQUIRED:
                continue
            a = menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(not self.table.isColumnHidden(col))
            a.triggered.connect(lambda checked, c=col: self._set_field_visible(c, checked))
        menu.addSeparator()
        freeze = menu.addAction('固定勾选框与原始色号')
        freeze.setCheckable(True)
        freeze.setChecked(self.prefs['freeze'])
        freeze.triggered.connect(self._freeze_table)
        menu.addAction('恢复默认字段布局', self.reset_columns)
        menu.exec(QtGui.QCursor.pos())

    def _fill_filter_choices(self):
        proxy = self.result_proxy
        proxy.maker = ''
        proxy.source = ''
        self.result_search.clear()

    def _set_filter(self, key, value):
        setattr(self.result_proxy, key, value)
        self._filter_results()

    def _reset_filters(self):
        self._fill_filter_choices()
        self.filter_buttons[0].click()

    def _sort_options(self, kind, titles):
        menu = QtWidgets.QMenu(self)
        for index, label in enumerate(titles):
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(getattr(self.result_proxy, kind) == index)
            action.triggered.connect(lambda _, ix=index: self._set_order(kind, ix))
        menu.exec(QtGui.QCursor.pos())

    def _set_order(self, kind, index):
        setattr(self.result_proxy, kind, index)
        self.result_proxy.invalidate()
        self.result_proxy.sort(0)

    def _set_density(self, name):
        self.prefs['density'] = name
        self.table.verticalHeader().setDefaultSectionSize(workbench.DENSITIES[name])
        self.frozen_table.verticalHeader().setDefaultSectionSize(workbench.DENSITIES[name])
        self.table.viewport().update()
        self._size_result_list()
        self.settings.setValue('preferences', json.dumps(self.prefs, ensure_ascii=False))

    def _set_field_visible(self, column, visible):
        """手动开关字段后不再参与宽度自适应，尊重用户当次选择。"""
        self._user_field_cols = getattr(self, '_user_field_cols', set())
        self._user_field_cols.add(column)
        getattr(self, '_auto_hidden_cols', set()).discard(column)
        self.table.setColumnHidden(column, not visible)

    def reset_columns(self):
        self._user_field_cols = set()
        self._auto_hidden_cols = set()
        self._freeze_table(False)
        header = self.table.horizontalHeader()
        for col, size in enumerate(workbench.WIDTHS):
            self.table.setColumnHidden(col, False)
            header.moveSection(header.visualIndex(col), col)
            self.table.setColumnWidth(col, size)
        self._order_default_columns()
        self._fit_code_column()

    def _results_context(self, position):
        index = self.table.indexAt(position)
        if index.isValid():
            self.table.setCurrentIndex(index)
        menu = QtWidgets.QMenu(self)
        if self.current_row():
            menu.addAction('改条件重查这一条', self.open_fix_search)
            if self.current_row().current:
                menu.addAction('查看详情', lambda: self.toggle_detail(True))
        menu.addAction('复制选中行', self.copy_table_text)
        menu.addAction('勾选当前列表', lambda: self.set_all(True))
        menu.addAction('清空勾选', self.clear_selection)
        menu.exec(self.table.viewport().mapToGlobal(position))

    def clear_selection(self):
        for row in self.rows:
            row.checked = False
        if self.rows:
            self.result_model.dataChanged.emit(self.result_model.index(0, 0),
                self.result_model.index(len(self.rows)-1, 0), [Qt.CheckStateRole])
        self.update_selection()

    def copy_table_text(self):
        view = self.gallery if self._review_mode == 'gallery' else self.table
        selected = view.selectionModel().selectedRows(3) if view is self.table else view.selectionModel().selectedIndexes()
        rows = [self.result_proxy.mapToSource(index).row() for index in selected]
        if rows:
            content = '\n'.join('\t'.join(self.result_model.values(self.rows[index])[1:-1])
                                for index in rows)
            QtWidgets.QApplication.clipboard().setText(content)

    def export_manifest(self):
        if not self.rows:
            return
        folder = self.dest_edit.text() or str(Path.home())
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, '导出查询清单', os.path.join(folder, '标准色查询清单.csv'), 'CSV (*.csv)')
        if not path:
            return
        try:
            core.assert_not_share(os.path.dirname(os.path.abspath(path)))
            with open(path, 'w', encoding='utf-8-sig', newline='') as stream:
                writer = csv.writer(stream)
                writer.writerow(('序号', '原始色号', '原始色名', '标准色号', '标准色名称', '厂家', '来源分表', '匹配状态'))
                for row in [r for r in self.rows if r.checked] or self.rows:
                    values = self.result_model.values(row)
                    writer.writerow((*values[1:4], *values[5:10]))
        except (OSError, ValueError, RuntimeError) as exc:
            base.dlg_error(self, '导出清单失败', str(exc))
            return
        self.status.setText('查询清单已导出')

    def _update_destination_label(self, path):
        name = Path(path).name if path else ''
        label = name or path or '保存位置'
        self.destination.setText(self.destination.fontMetrics().elidedText(label, Qt.ElideMiddle, self.destination.maximumWidth() - 42))
        self.destination.setToolTip(path or '选择保存目录')

    def new_order(self):
        if self._search_thread and self._search_thread.isRunning():
            return
        self.editor.clear()
        self.edit_order()

    def install_workbench_shortcuts(self):
        for keys, callback in (
            ('Ctrl+N', self.new_order), ('Ctrl+F', self.result_search.setFocus),
            ('Ctrl+E', self.export_manifest), ('Ctrl+,', self.open_settings),
            ('Escape', lambda: self.toggle_detail(False) if self.detail_panel.isVisible() else None),
        ):
            QtGui.QShortcut(QtGui.QKeySequence(keys), self, activated=callback)
        for view in (self.table, self.gallery):
            for keys, callback in (('Ctrl+A', lambda: self.set_all(True)), ('Ctrl+C', self.copy_table_text),
                                   ('F2', self.open_fix_search)):
                shortcut = QtGui.QShortcut(QtGui.QKeySequence(keys), view)
                shortcut.setContext(Qt.WidgetShortcut)
                shortcut.activated.connect(callback)

    def restore_window(self):
        mode = self.prefs['window_mode']
        saved = self.settings.value('geometry')
        if mode == '记住上次窗口' and saved:
            self.restoreGeometry(saved)
        else:
            self.resize(self.prefs['width'], self.prefs['height'])
        self._fit_window_to_screen()
        app = QtWidgets.QApplication
        target = self.frameGeometry().center()
        visible_screen = app.screenAt(target)
        screen = visible_screen or app.primaryScreen()
        if screen:
            available = screen.availableGeometry()
            self.resize(min(self.width(), available.width()), min(self.height(), available.height()))
            if not visible_screen or not self.prefs['remember_position'] or not saved or mode != '记住上次窗口':
                self.move(available.center() - self.rect().center())
            elif not available.contains(self.frameGeometry()):
                self.move(available.center() - self.rect().center())
        if mode == '最大化':
            self.setWindowState(Qt.WindowMaximized)

    def _fit_window_to_screen(self):
        """窗口尺寸不越过可用桌面：1366×768 与 150% 缩放时也不压到任务栏。"""
        app = QtWidgets.QApplication
        screen = app.screenAt(self.frameGeometry().center()) or app.primaryScreen()
        if not screen:
            return
        av = screen.availableGeometry()
        width = min(max(900, self.width()), max(900, av.width() - 16))
        height = min(max(600, self.height()), max(600, av.height() - 16))
        if (width, height) != (self.width(), self.height()):
            self.resize(width, height)

    def save_workspace(self):
        if not self.isMinimized():
            self.settings.setValue('geometry', self.saveGeometry())
        self.settings.setValue('header', self.table.horizontalHeader().saveState())
        self.settings.setValue('detailRatio', getattr(self, '_detail_ratio', 0.34))
        self.settings.setValue('inputHeight', self._user_input_height)
        if self.prefs['remember_dest']:
            self.settings.setValue('dest', self.dest_edit.text().strip())
        else:
            self.settings.remove('dest')
        if self.prefs['remember_query']:
            self.settings.setValue('queryCategory', self.cat_combo.currentData())
            self.settings.setValue('queryTestOnly', self.test_only_chk.isChecked())
        else:
            self.settings.remove('queryCategory')
            self.settings.remove('queryTestOnly')
        self.settings.sync()

    def open_settings(self):
        dialog = SettingsDialog(self)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            old = self.prefs
            self.prefs = dialog.values()
            self.settings.setValue('preferences', json.dumps(self.prefs, ensure_ascii=False))
            self.apply_preferences(previous=old)
            self._configure_sync_timer()
            self.save_workspace()

    def apply_preferences(self, initial=False, previous=None):
        previous = previous or {}
        if initial or self.prefs['always_on_top'] != previous.get('always_on_top'):
            visible = self.isVisible()
            self.setWindowFlag(Qt.WindowStaysOnTopHint, self.prefs['always_on_top'])
            if visible:
                self.show()
        if initial or previous.get('sidebar_open') != self.prefs['sidebar_open']:
            self._sidebar_open = self.prefs['sidebar_open']
            if initial and self.prefs['remember_sidebar']:
                self._sidebar_open = self.settings.value('sidebarOpen',self._sidebar_open,type=bool)
            self._update_sidebar()
        scale = {'90%': .9, '100%': 1, '110%': 1.1, '125%': 1.25}.get(self.prefs['scale'], 1)
        nominal = {'小': 13, '标准': 14, '大': 16}.get(self.prefs['font_size'], 14)
        typography_scale = scale * nominal / 14
        self.table_font_size = round(14 * typography_scale)
        font = self.table.font()
        font.setPixelSize(self.table_font_size)
        self.table.setFont(font)
        self.frozen_table.setFont(font)
        styles = re.sub(r'font-size:\s*(\d+(?:\.\d+)?)px',
                        lambda match: f'font-size:{round(float(match[1])*typography_scale)}px', V2_QSS)
        self.setStyleSheet(styles + f'QTableView#resultTable {{font-size:{self.table_font_size}px;}}')
        if not initial and self.rows and len(self.rows)<=10 and self.prefs['short_view'] != previous.get('short_view'):
            self._review_mode = 'gallery' if self.prefs['short_view'] == '看图' else 'table'
            self._show_result_view()
        self._set_density(self.prefs['density'] if self.prefs['density'] in workbench.DENSITIES else '标准')
        self._freeze_table(self.prefs['freeze'])
        self._fit_code_column()
        if initial or any(previous.get(k) != self.prefs[k] for k in ('scope', 'test_only', 'remember_query')):
            scope, strict = self.prefs['scope'], self.prefs['test_only']
            if initial and self.prefs['remember_query']:
                scope = self.settings.value('queryCategory', scope)
                strict = self.settings.value('queryTestOnly', strict, type=bool)
            if scope in dd.LEGACY_SHEET_NAMES:
                scope = dd.TEST_SHEET[0]
            self.cat_combo.setCurrentIndex(max(0, self.cat_combo.findData(scope)))
            self.test_only_chk.setChecked(strict)
        if initial or previous.get('csv') != self.prefs['csv']:
            self.manifest_chk.setChecked(self.prefs['csv'])
        dest = self.prefs['dest_default']
        if initial and self.prefs['remember_dest']:
            dest = self.settings.value('dest', dest) or dest
        if initial or dest != previous.get('dest_default'):
            self.dest_edit.setText(dest)
        sort = ('原始顺序', '标准色号', '厂家', '状态')
        self._tune_chrome(self.width())
        self._set_order('order', sort.index(self.prefs['default_order']) if self.prefs['default_order'] in sort else 0)
        if not initial and any(self.prefs[k] != previous.get(k) for k in ('width','height','window_mode')):
            self.restore_window()
        if not initial and 'collapse_input' in previous and self.prefs['collapse_input'] != previous['collapse_input']:
            self._editing = not self.prefs['collapse_input']
        self._update_workspace()
        self._fit_input_height()

    def _configure_sync_timer(self):
        self._sync_timer.stop()
        enabled = self.prefs['sync_daily']
        tip = f'每天 {sync_schedule.TIMES} 自动同步' if enabled else '定时同步已关闭'
        self.sync_btn.setToolTip(f'立即同步钉钉标准色库 · {tip}')
        if enabled and not any(arg.startswith('--v2shot') for arg in sys.argv):
            # 定时器只检查本地时间。唤醒、系统校时后不会在其他时刻补跑。
            self._sync_timer.start(15000)
            QtCore.QTimer.singleShot(0, self._automatic_sync)

    def _automatic_sync(self):
        slot = sync_schedule.current_slot()
        if self._resume_sync or not slot or not self.prefs['sync_daily']:
            return
        if self.settings.value('lastDailySyncSlot') == slot:
            return
        if self._sync_lock.isLocked():
            # 正在进行的手动同步覆盖当前时点。
            self.settings.setValue('lastDailySyncSlot', slot)
            self.settings.sync()
            return
        self.sync_dingtalk(scheduled=True)

    def clear_thumbnail_cache(self):
        self.result_model.thumbs.clear()
        self.gallery.photos.clear()
        self.gallery.viewport().update()
        self.table.viewport().update()
        self.status.setText('内存缩略图缓存已清空')

    def open_sync_log(self):
        if not wf_logging.open_log_dir():
            base.dlg_info(self, '运行日志', '日志目录尚未生成。')

    def show_sync_details(self):
        time_text = self._fmt_sync_time(self._last_sync_ts) or '尚无成功同步记录'
        schedule = f'每天 {sync_schedule.TIMES}' if self.prefs['sync_daily'] else '已关闭'
        base.dlg_info(self, '色库同步', f'定时同步 {schedule}\n{self._sync_state_cn()}\n最后成功同步 {time_text}\n本地色库 {len(self.dd_records):,} 条')

    def _sync_state_cn(self):
        return {'ok':'已同步', 'syncing':'正在同步', 'failed':'同步失败'}.get(self._sync_state, '暂未同步')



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
        def continue_manual_sync():
            w._resume_sync = False
            w.sync_dingtalk()
        QtCore.QTimer.singleShot(6000, continue_manual_sync)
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
                        w.table.setCurrentIndex(w.result_proxy.index(int(sel), 3))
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






