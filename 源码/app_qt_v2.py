# -*- coding: utf-8 -*-
"""标准色查询助手 · 标准色检索工作台（V3.4 交付版）

业务逻辑全部复用 core / dd 与 v70 的搜索、同步、复制线程；
本文件只重做表现层：顶部工具栏 + 左输入面板 + 中央紧凑结果表 +
按需展开的右侧详情面板 + 固定底部操作区。
"""
import json
import csv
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

# V4.1 预览版：数据目录与生产版隔离，避免同步 / 审查 / 复制配置污染 V3.8.28。
APP_VERSION = 'V4.1.0-preview4'
IS_PREVIEW = 'preview' in APP_VERSION.lower()
if IS_PREVIEW:
    os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')

import core
import dd
import app_qt as base
import review
import request_ids

# Preview 3：插件只读索引（可选）。失败不影响启动，只是不做字段补全与诊断。
try:
    import plugin_index
except Exception:  # pragma: no cover - 只读增强模块缺失时降级
    plugin_index = None

def default_engine_mode():
    """Preview 版默认走 V4 引擎；WF_MATCH_ENGINE=legacy 可随时回滚。"""
    val = str(os.environ.get('WF_MATCH_ENGINE', '') or '').strip().lower()
    if val in ('v2', 'legacy'):
        return val
    return 'v2' if IS_PREVIEW else 'legacy'


# P0-05：V4 引擎只通过 WF_MATCH_ENGINE=v2 在本地测试版接入；
# 找不到 V4.0 时保持 legacy，不让启动因为可选引擎失败。
V4_DIR = ''
_here = os.path.dirname(os.path.abspath(__file__))
for _root in (_here, os.path.dirname(_here), getattr(sys, '_MEIPASS', '')):
    _cand = os.path.join(_root, 'V4.0') if _root else ''
    if _cand and os.path.isdir(os.path.join(_cand, 'matching')):
        V4_DIR = _cand
        break
if V4_DIR:
    sys.path.insert(0, V4_DIR)


# 单文件版启动时后台线程会立即探测钉钉缩略图；先在主线程完成 PIL 插件导入，
# 避免后台线程首次 import 触发 Pillow 懒加载在 Python 3.13 / PyInstaller 下崩溃。
from PIL import Image as _PILImage
_PILImage.init()

# ---------------- Design Tokens / V4.1 Preview 2 ----------------
# 所有颜色、字号、间距、控件高度与断点统一来自 ui_tokens.py，不在页面里零散定义。
import ui_tokens as T

PRIMARY = T.C['primary']
PRIMARY_HOVER = T.C['primaryHover']
PRIMARY_PRESSED = T.C['primaryPressed']
PRIMARY_SOFT = T.C['primarySoft']
PRIMARY_BORDER = T.C['primaryBorder']
WORKSPACE = T.C['workspace']
SIDEBAR = T.C['sidebar']
SECONDARY_BG = T.C['secondary']
PANEL = '#FFFFFF'
BORDER = T.C['border']
BORDER_SOFT = T.C['borderSoft']
TEXT = T.C['text']
MUTED = T.C['textSecondary']
FAINT = T.C['textMuted']
SUCCESS = T.C['success']
SUCCESS_SOFT = T.C['successSoft']
SUCCESS_BORDER = T.C['successBorder']
WARN = T.C['pending']
WARN_SOFT = T.C['pendingSoft']
WARN_BORDER = T.C['pendingBorder']
DANGER = T.C['danger']
DANGER_SOFT = T.C['dangerSoft']
DANGER_BORDER = T.C['dangerBorder']
HOVER = T.C['hover']
SELECTED = T.C['selected']
BRAND_NAVY = T.C['text']
BRAND_BLUE = T.C['primary']

FONT_UI = T.FONT_UI
FONT_MONO = T.FONT_MONO
FS = T.FS
SP = T.SP
CTRL = T.CTRL
ICON = T.ICON
MODE_SPEC = T.MODE_SPEC
LAYOUT_BREAKS = (T.BREAK_WIDE, T.BREAK_STANDARD, T.BREAK_COMPACT, T.BREAK_SMALL)
layout_mode_for = T.layout_mode_for
APP_MIN_W, APP_MIN_H = T.MIN_WINDOW_W, T.MIN_WINDOW_H

APP_NAME = 'WF 标准色查询助手'
VIDEO_HELP_NAME = '使用视频_30秒.mp4'
USAGE_PDF_NAME = '使用说明_V3.8.28.pdf'

class V2SearchThread(QtCore.QThread):
    """V4 新引擎的 Qt 线程；只替换请求→候选→自动勾选决策。"""
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def __init__(self, reqs, shared, dd_recs, category='', test_only=False):
        super().__init__()
        self.reqs = list(reqs or [])
        self.shared = list(shared or [])
        self.dd_recs = list(dd_recs or [])
        self.category = category or ''
        self.test_only = bool(test_only)

    def run(self):
        try:
            records = list(self.dd_recs)
            if self.test_only:
                records = [r for r in records
                           if r.get('sheet') == dd.TEST_SHEET[0]]
            else:
                records.extend(self.shared)
            # Legacy First（监工 P0）：默认直接跑 V3.8.28 的完整查询引擎，
            # 原始解析/召回/评分/排序/收窄逻辑一行不改，界面仍是新版。
            # 需要对照 V4.2 时设环境变量 WF_ENGINE=v42。
            mode = (os.environ.get('WF_ENGINE') or 'legacy').strip().lower()
            if mode != 'v42':
                from matching.legacy_adapter import run_legacy_requests
                try:
                    from matching import legacy_accel
                    legacy_accel.install_deep()
                except Exception:
                    pass
                self.done.emit(run_legacy_requests(
                    self.reqs, records, category=self.category))
                return

            from matching.ui_adapter import run_v2_requests
            from matching.engine import EngineConfig
            # V4.2：选择决策层改为分层放行（T0 精确 / T1 身份完整 / T3 记录缺色但身份唯一），
            # 颜色相似层、色号不可信层仍需人工，避免放宽成「看着像就自动」。
            from matching.policy_v42 import Policy42Config
            cfg = EngineConfig(
                allow_color_missing_identity_auto=False,
                policy='v42',
                dual_pool=True,
                policy42=Policy42Config(allow_t1=True, allow_t2=False, allow_t3=True,
                                        allow_t4=False, allow_t5=False,
                                        allow_t6=False, allow_t7=False),
            )
            self.done.emit(run_v2_requests(
                self.reqs, records, snapshot_version=APP_VERSION, config=cfg))
        except Exception as e:
            self.failed.emit(str(e) + '\n' + traceback.format_exc())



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


class _UpdateCheckThread(QtCore.QThread):
    ok = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def run(self):
        try:
            self.ok.emit(updater.check_for_update(APP_VERSION))
        except Exception as exc:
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
            path = updater.download_installer(
                self.manifest, progress=self.progress.emit, cancelled=lambda: self._cancel)
            self.ok.emit(path)
        except Exception as exc:
            self.failed.emit(str(exc))


V2_QSS = T.build_qss(base.asset_path('chevron_down.png'))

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
        gf = QtGui.QFont('Segoe UI'); gf.setPixelSize(12); p.setFont(gf)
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
                p.setPen(QtGui.QColor('#71717A'))
                p.drawText(QtCore.QRectF(0, r.top(), self.width() - 7, r.height()),
                           Qt.AlignRight | Qt.AlignVCenter,
                           str(block.blockNumber() + 1))
            block = block.next()
        p.end()


class V2TextEdit(QtWidgets.QTextEdit):
    """固定面板内自适应高度的色单输入框；行号 1/2/3 + 标准色号高亮。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gutter_w = 30
        self.setViewportMargins(self._gutter_w, 0, 0, 0)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.horizontalScrollBar().setStyleSheet(
            'QScrollBar:horizontal{background:transparent;height:10px;margin:2px;}'
            'QScrollBar::handle:horizontal{background:#C9CDD4;border-radius:5px;min-width:40px;}'
            'QScrollBar::handle:horizontal:hover{background:#A1A1AA;}'
            'QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0;}')
        self.setLineWrapMode(QtWidgets.QTextEdit.WidgetWidth)
        self.setWordWrapMode(QtGui.QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.document().blockCountChanged.connect(self._sync_gutter)
        self.textChanged.connect(self._sync_gutter)
        self.verticalScrollBar().valueChanged.connect(lambda *_: self.gutter.update())
        self._highlighter = base.StandardCodeHighlighter(self.document())
        self.gutter = V2Gutter(self)
        self._apply_line_height()
        self.gutter.show()
        QtCore.QTimer.singleShot(0, self._sync_gutter)

    def _apply_line_height(self):
        """行距固定 150%（13px 字 → 约 20px 行高）：长色单逐行扫读不粘连。"""
        bf = QtGui.QTextBlockFormat()
        bf.setLineHeight(150.0, 1)  # 1 = ProportionalHeight（PySide6 枚举不能直接转 int）
        cur = QtGui.QTextCursor(self.document())
        cur.select(QtGui.QTextCursor.Document)
        cur.mergeBlockFormat(bf)

    def setPlainText(self, text):
        super().setPlainText(text)
        self._apply_line_height()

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
        if not hasattr(self, 'gutter'):
            return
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
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('candList')
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, ev):
        # 候选列表必须能独立滚动；旧版 ignore() 让滚轮穿透到详情，
        # 1280 下 12 条候选只能看到 3 条，实际无法核对。
        bar = self.verticalScrollBar()
        if bar.maximum() > bar.minimum():
            super().wheelEvent(ev)
            ev.accept()
        else:
            ev.ignore()


class StatusBadge(QtWidgets.QLabel):
    """固定语义的状态徽标；颜色不作为唯一信息，文字始终可读。"""

    TONES = {
        'success': (SUCCESS, SUCCESS_SOFT, SUCCESS_BORDER),
        'warn': (WARN, WARN_SOFT, WARN_BORDER),
        'danger': (DANGER, DANGER_SOFT, DANGER_BORDER),
        'muted': (MUTED, '#F8F9FB', BORDER),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(24)
        self.setSizePolicy(QtWidgets.QSizePolicy.Maximum,
                           QtWidgets.QSizePolicy.Fixed)
        self.set_state('待核对', 'warn')

    def set_state(self, text, tone='muted'):
        fg, bg, border = self.TONES.get(tone, self.TONES['muted'])
        self.setText(str(text or ''))
        self.setStyleSheet(
            f'color:{fg};background:{bg};border:1px solid {border};'
            'border-radius:12px;padding:0 9px;font-size:12px;font-weight:600;'
            'letter-spacing:0.2px;')


class StatusCell(QtWidgets.QWidget):
    """状态 + 候选数；结果行只保留这一个语义列。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        # 单行横排：徽标 + 说明同一基线，避免两行内容把徽标顶高、导致整列错位。
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(4, 0, 8, 0)
        h.setSpacing(6)
        h.addStretch(0)
        self.badge = StatusBadge()
        h.addWidget(self.badge, 0, Qt.AlignLeft | Qt.AlignVCenter)
        self.sub = QtWidgets.QLabel('')
        self.sub.setObjectName('candCount')
        self.sub.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.sub.setStyleSheet(
            f'color:{MUTED};background:transparent;font-size:12px;font-weight:500;')
        h.addWidget(self.sub, 0, Qt.AlignLeft | Qt.AlignVCenter)
        h.addStretch(1)
        self._click = None

    def set_click(self, fn):
        """用户模式下点状态列 = 直接进入选择，不用先找「详情」按钮。"""
        self._click = fn
        self.setCursor(Qt.PointingHandCursor if callable(fn) else Qt.ArrowCursor)

    def mousePressEvent(self, e):
        if callable(self._click):
            try:
                self._click()
            except Exception:
                traceback.print_exc()
            return
        super().mousePressEvent(e)

    def set_state(self, text, tone, sub=''):
        self.badge.set_state(text, tone)
        self.sub.setText(sub or '')
        # 始终占位，保证同一列所有行高度一致、徽标同一条基线
        self.sub.setVisible(True)
        self.setToolTip(f'{text} · {sub}' if sub else text)



V2_STATUS_META = {
    'exact_match': ('精确', 'success', 'exact', '厂家 / 面料 / 色号 / 颜色一致'),
    'approved_alias_match': ('精确', 'success', 'exact', '已审核别名一致'),
    'color_missing_identity_candidate': ('待核对', 'warn', 'pending', '颜色证据缺失'),
    'ambiguous_color_missing_identity': ('待核对', 'warn', 'pending', '颜色缺失 · 多候选'),
    'similar_candidate': ('待核对', 'warn', 'pending', '仅有相似颜色'),
    'single_candidate_insufficient': ('待核对', 'warn', 'pending', '身份证据不足'),
    'ambiguous_exact': ('待核对', 'warn', 'pending', '同证据多候选'),
    'std_code_conflict': ('缺失', 'danger', 'missing', '标准色号冲突'),
    'manufacturer_conflict': ('缺失', 'danger', 'missing', '厂家冲突'),
    'code_conflict': ('缺失', 'danger', 'missing', '色号冲突'),
    'fabric_conflict': ('缺失', 'danger', 'missing', '面料冲突'),
    'pattern_conflict': ('缺失', 'danger', 'missing', '花型冲突'),
    'no_card': ('缺失', 'danger', 'missing', '无标准卡'),
    'identified_no_std': ('已识别·缺标准图', 'warn', 'pending', '色库有这条记录，但没有标准色原图'),
    'coverage_gap': ('缺失', 'danger', 'missing', '色库覆盖缺口'),
}

V2_REASON_LABELS = {
    'candidate_color_missing_identity': '颜色证据缺失',
    'color_similar_only': '仅相似颜色',
    'color_conflict': '颜色冲突',
    'fabric_unverified': '面料未验证',
    'manufacturer_unverified': '厂家未验证',
    'product_unverified': '款号未验证',
    'std_code_unverified': '标准色号未验证',
    'pattern_unverified': '花型未验证',
    'source_unverified': '来源不可靠',
    'no_records_in_category': '当前分类无记录',
    'no_candidate_with_any_evidence': '没有任何候选证据',
}


def v2_status_meta(status, reasons=None):
    meta = V2_STATUS_META.get(str(status or ''))
    if not meta:
        return ('待核对', 'warn', 'pending', V2_REASON_LABELS.get(str(status or ''), '缺少判定'))
    return meta


def v2_reason_text(status, reasons=None):
    reason = v2_status_meta(status, reasons)[3]
    extra = [V2_REASON_LABELS.get(str(r), str(r)) for r in (reasons or [])
             if str(r) not in V2_STATUS_META and str(r) in V2_REASON_LABELS]
    unique = []
    for item in extra:
        if item and item != reason and item not in unique:
            unique.append(item)
    return ' · '.join(([reason] if reason else []) + unique[:2])


# ---------------- Preview 4：普通用户模式 / 开发者模式 ----------------
# 用户端只需要三个答案：能不能用、要不要选、有没有图。
# 引擎状态、索引哈希、RecordID、抽样验收入口一律放进开发者模式。
UI_MODE_FILE = os.path.join(core.APP_DIR, 'ui_mode.json')


def current_ui_mode():
    """默认普通用户模式；只有显式切过才是 dev。"""
    try:
        with open(UI_MODE_FILE, encoding='utf-8') as f:
            mode = str(json.load(f).get('mode') or '').strip().lower()
        if mode in ('user', 'dev'):
            return mode
    except Exception:
        pass
    return 'user'


def save_ui_mode(mode):
    mode = 'dev' if str(mode).lower() == 'dev' else 'user'
    try:
        os.makedirs(core.APP_DIR, exist_ok=True)
        with open(UI_MODE_FILE, 'w', encoding='utf-8') as f:
            json.dump({'mode': mode}, f, ensure_ascii=False)
    except Exception:
        traceback.print_exc()
    return mode


# 引擎状态 → 业务状态。用户看到的只有「可直接使用 / 请选择色卡 / 暂无标准色」。
BIZ_STATUS = {
    'exact_match': ('direct', '可直接使用'),
    'approved_alias_match': ('direct', '可直接使用'),
    'similar_candidate': ('choose', '请选择色卡'),
    'ambiguous_exact': ('choose', '请选择色卡'),
    'color_missing_identity_candidate': ('choose', '请选择色卡'),
    'ambiguous_color_missing_identity': ('choose', '请选择色卡'),
    'single_candidate_insufficient': ('choose', '请选择色卡'),
    'std_code_conflict': ('none', '暂无标准色'),
    'manufacturer_conflict': ('none', '暂无标准色'),
    'code_conflict': ('none', '暂无标准色'),
    'fabric_conflict': ('none', '暂无标准色'),
    'pattern_conflict': ('none', '暂无标准色'),
    'no_card': ('none', '暂无标准色'),
    'coverage_gap': ('none', '暂无标准色'),
    'identified_no_std': ('none', '暂无标准色'),
}


def rec_is_audited_std(rec):
    """图片来源是否属于公司已对色审核的标准色表（当前只有测试表）。"""
    if not rec:
        return False
    return str(rec.get('sheet') or '') == dd.TEST_SHEET[0]


def has_std_image(rec):
    """是否是可用于调色的标准色原图；产品成图一律不算。"""
    if not rec or rec.get('src') != 'dd':
        return False
    if rec.get('has_std_image'):
        return True
    try:
        return bool(core.is_standard_record(rec))
    except Exception:
        return False


def biz_status(row):
    """把引擎判定翻成三态业务语言，返回 (bucket, label, tone, sub, hint)。

    只有「颜色相符 + 至少一项身份佐证（标准色号或厂家）」的标准色原图才给选择入口；
    产品成图、异色卡、身份全无的记录一律不给选项。
    """
    status = str(getattr(row, 'v2_status', '') or '')
    bucket, label = BIZ_STATUS.get(status, ('none', '暂无标准色'))
    cands = list(getattr(row, 'cands', []) or [])
    req = getattr(row, 'req', None)
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip()
    vendor = (getattr(req, 'vendor', '') or getattr(req, 'brand', '') or '').strip()
    std_recs, color_ok, close = [], [], []
    for _, rec in cands:
        if not has_std_image(rec):
            continue
        std_recs.append(rec)
        try:
            score = rec_color_score(rec, req)
        except Exception:
            score = None
        if score is None or score < 95:
            continue
        color_ok.append(rec)
        try:
            code_ok = bool(std) and core.std_code_in_rec(rec, std, include_text=True)
        except Exception:
            code_ok = False
        maker = ''
        try:
            maker = (core.record_maker(rec) or '').strip()
        except Exception:
            maker = ''
        vendor_ok = bool(vendor and maker) and (maker in vendor or vendor in maker)
        if code_ok or vendor_ok:
            close.append(rec)
    if status == 'identified_no_std':
        return ('none', '暂无标准色', 'muted', '有记录 · 缺标准图',
                '色库里有这条色卡，但没有标准色原图，不能用于调色')
    if not status:
        # Legacy 行没有 v2 判定，直接沿用旧版自动勾选判据给出三态：
        # 候选唯一或首位分>=150 且非同码异色 → 可直接使用。
        try:
            auto_ok = bool(cands) and (len(cands) == 1 or (cands[0][0] or 0) >= 150) \
                and not same_code_color_mismatch(cands[0][1], req)
        except Exception:
            auto_ok = False
        if auto_ok and (close or color_ok):
            audited = rec_is_audited_std(cands[0][1]) if cands else False
            if audited:
                return ('direct', '可直接使用', 'success', '标准色 · 已审核',
                        '旧版引擎判定：厂家 / 面料 / 色号 / 颜色已对上，可直接下载调色')
            return ('direct', '可直接使用', 'warn', '分表来源 · 待确认',
                    '这张图来自分表，审核状态尚未确认；旧版规则匹配通过，颜色请自行核对后使用')
        if close:
            return ('choose', '请选择色卡', 'warn', f'{len(close)} 张颜色相符',
                    '色库里有颜色相符、且色号或厂家对得上的标准色原图；点这里挑一张')
        if color_ok:
            return ('none', '暂无标准色', 'muted', '身份对不上',
                    '颜色相符，但厂家和标准色号都没对上，不能确认是同一张卡')
        if std_recs:
            return ('none', '暂无标准色', 'muted', '颜色对不上',
                    '色库里有标准色原图，但颜色和色单不一致，不能直接拿来调色')
        if cands:
            return ('none', '暂无标准色', 'muted', '只有产品图',
                    '找到的记录只有产品成图，不是标准色原图，不能直接拿来调色')
        return ('none', '暂无标准色', 'muted', '色库无此颜色',
                '当前查询范围里没有这条色卡的记录')
    if bucket == 'direct':
        return ('direct', label, 'success', '标准色原图',
                '厂家 / 面料 / 色号 / 颜色已确认，可直接下载调色')
    if close:
        return ('choose', '请选择色卡', 'warn', f'{len(close)} 张颜色相符',
                '色库里有颜色相符、且色号或厂家对得上的标准色原图；点这里挑一张')
    if color_ok:
        return ('none', '暂无标准色', 'muted', '身份对不上',
                '颜色相符，但厂家和标准色号都没对上，不能确认是同一张卡')
    if std_recs:
        return ('none', '暂无标准色', 'muted', '颜色对不上',
                '色库里有标准色原图，但颜色和色单不一致，不能直接拿来调色')
    if cands:
        return ('none', '暂无标准色', 'muted', '只有产品图',
                '找到的记录只有产品成图，不是标准色原图，不能直接拿来调色')
    return ('none', '暂无标准色', 'muted', '色库无此颜色',
            '当前查询范围里没有这条色卡的记录')


def biz_bucket(row):
    try:
        return biz_status(row)[0]
    except Exception:
        return 'none'


class CandidateDrawer(QtWidgets.QDialog):
    """独立候选检视抽屉；不挤占详情，也不把 12 条候选堆在美工面前。"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setObjectName('candDrawer')
        self.setWindowTitle('候选检视')
        self.setStyleSheet(V2_QSS)
        self.setAutoFillBackground(True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setMinimumSize(360, 420)
        self.resize(380, 520)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        head = QtWidgets.QFrame()
        head.setObjectName('drawerHead')
        h = QtWidgets.QHBoxLayout(head)
        h.setContentsMargins(16, 12, 12, 12)
        h.setSpacing(8)
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(2)
        self.title = QtWidgets.QLabel('全部候选')
        self.title.setObjectName('drawerTitle')
        titles.addWidget(self.title)
        self.sub = QtWidgets.QLabel('')
        self.sub.setObjectName('drawerSub')
        titles.addWidget(self.sub)
        h.addLayout(titles, 1)
        close = QtWidgets.QPushButton('关闭')
        close.setObjectName('ghost')
        close.setFixedHeight(28)
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.close)
        h.addWidget(close)
        v.addWidget(head)

        self.list = CandidateList()
        self.list.currentItemChanged.connect(self._on_pick)
        v.addWidget(self.list, 1)

        self.note = QtWidgets.QLabel(
            '按 ESC 关闭 · 点击候选可切换当前图片')
        self.note.setObjectName('engineNote')
        self.note.setContentsMargins(16, 8, 16, 12)
        v.addWidget(self.note)

    def refresh(self, row):
        self.list.blockSignals(True)
        self.list.clear()
        if not row:
            self.title.setText('全部候选')
            self.sub.setText('未选择结果行')
        else:
            self.title.setText(f'全部候选 · {len(row.cands)}')
            if current_ui_mode() == 'dev':
                status = v2_status_meta(getattr(row, 'v2_status', ''))[0]
            else:
                status = biz_status(row)[1]
            self.sub.setText(f'{row.req.display} · {status}')
            for score, rec in row.cands:
                item = QtWidgets.QListWidgetItem()
                item.setToolTip((rec.get('fname') or '') + f'\n得分 {score}')
                item.setData(Qt.UserRole, core.rec_key(rec))
                item.setSizeHint(QtCore.QSize(0, 56))
                self.list.addItem(item)
                self.list.setItemWidget(item, self.win._candidate_widget(score, rec))
                if core.rec_key(rec) == core.rec_key(row.current or {}):
                    self.list.setCurrentItem(item)
        self.list.blockSignals(False)

    def _on_pick(self, item, prev=None):
        if item is None:
            return
        self.win.on_candidate_pick(item, keep_open=True)

    def show_for(self, row):
        self.refresh(row)
        if self.isVisible():
            self.raise_()
            self.activateWindow()
            return
        # 以主窗口所在屏幕的可用区域为界：高 DPI / 小屏时抽屉不会跑出屏幕
        scr = self.win.screen() or QtGui.QGuiApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else QtCore.QRect(0, 0, 1920, 1080)
        parent = self.win.frameGeometry()
        w = 380
        h = max(420, min(560, min(self.win.height() - 120, avail.height() - 80)))
        self.resize(w, h)
        x = min(parent.x() + 80, parent.right() - w - 16)
        x = max(avail.left() + 8, min(x, avail.right() - w - 8))
        y = parent.y() + 84
        y = max(avail.top() + 8, min(y, avail.bottom() - h - 8))
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()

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
            'QDialog{background:#F8FAFC;}'
            'QFrame#caHead{background:#FFFFFF;border-bottom:1px solid #E2E8F0;}'
            'QLabel#caKicker{color:#2563EB;font-size:10px;font-weight:700;}'
            'QLabel#caTitle{color:#0F172A;font-size:23px;font-weight:700;}'
            'QLabel#caSub{color:#64748B;font-size:11px;}'
            'QFrame#caCard{background:#FFFFFF;border:1px solid #E2E8F0;border-radius:8px;}'
            'QLabel#caName{color:#0F172A;font-size:16px;font-weight:700;}'
            'QLabel#caRole{color:#64748B;font-size:10.5px;}'
            'QLabel#caSection{color:#0F172A;font-size:12px;font-weight:700;}'
            'QLabel#caBody{color:#475569;font-size:10.5px;}'
            'QLabel#caNote{background:#F0FDF4;color:#15803D;border-radius:8px;'
            'padding:10px 12px;font-size:10px;}'
            'QPushButton#caPrimary{background:#2563EB;color:#FFFFFF;border:0;'
            'border-radius:6px;height:34px;padding:0 16px;font-size:11px;font-weight:700;}'
            'QPushButton#caPrimary:hover{background:#1D4ED8;}'
            'QPushButton#caGhost{background:#FFFFFF;color:#2563EB;border:1px solid #BFDBFE;'
            'border-radius:6px;height:32px;padding:0 12px;font-size:10.5px;font-weight:600;}'
            'QPushButton#caGhost:hover{background:#EFF6FF;}'
            'QPushButton#caQuiet{background:#FFFFFF;color:#475569;border:1px solid #E2E8F0;'
            'border-radius:6px;height:32px;padding:0 12px;font-size:10.5px;}'
            'QPushButton#caQuiet:hover{background:#F1F5F9;}'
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
        avatar.setStyleSheet('background:#2563EB;color:#FFFFFF;border-radius:16px;'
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
        qr_box.setStyleSheet('QFrame{background:#FFFFFF;border:1px solid #E2E8F0;'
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
        tip.setStyleSheet('color:#64748B;font-size:10px;border:0;background:transparent;')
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
            dot.setStyleSheet('color:#2563EB;font-size:8px;')
            row.addWidget(dot, 0, Qt.AlignTop)
            lab = QtWidgets.QLabel(f'<b>{topic}</b><br><span style="color:#64748B">{text}</span>')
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
        foot.setStyleSheet('QFrame{background:#FFFFFF;border-top:1px solid #E2E8F0;}')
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
            'QDialog{background:#F8FAFC;}'
            'QFrame#vhHead{background:#FFFFFF;border-bottom:1px solid #E2E8F0;}'
            'QLabel#vhKicker{color:#2563EB;font-size:10px;font-weight:700;}'
            'QLabel#vhTitle{color:#0F172A;font-size:22px;font-weight:700;}'
            'QLabel#vhSub{color:#64748B;font-size:11px;}'
            'QLabel#vhBadge{background:#EFF6FF;color:#2563EB;border-radius:8px;'
            'padding:4px 9px;font-size:10px;font-weight:700;}'
            'QFrame#vhVideoCard{background:#0B1020;border-radius:12px;}'
            'QFrame#vhControls{background:#FFFFFF;border:1px solid #E2E8F0;border-radius:8px;}'
            'QFrame#vhCard{background:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;}'
            'QLabel#vhCardTitle{color:#0F172A;font-size:13px;font-weight:700;}'
            'QLabel#vhStep{color:#475569;font-size:10.5px;}'
            'QLabel#vhNote{background:#F0FDF4;color:#15803D;border-radius:8px;'
            'padding:9px 11px;font-size:10px;}'
            'QPushButton#vhPrimary{background:#2563EB;color:#FFFFFF;border:0;'
            'border-radius:6px;height:34px;padding:0 15px;font-size:11px;font-weight:700;}'
            'QPushButton#vhPrimary:hover{background:#1D4ED8;}'
            'QPushButton#vhGhost{background:#FFFFFF;color:#2563EB;border:1px solid #BFDBFE;'
            'border-radius:6px;height:32px;padding:0 11px;font-size:10.5px;font-weight:600;}'
            'QPushButton#vhGhost:hover{background:#EFF6FF;}'
            'QPushButton#vhQuiet{background:#FFFFFF;color:#475569;border:1px solid #E2E8F0;'
            'border-radius:6px;height:32px;padding:0 11px;font-size:10.5px;}'
            'QPushButton#vhQuiet:hover{background:#F1F5F9;}'
            'QSlider::groove:horizontal{height:4px;background:#E2E8F0;border-radius:2px;}'
            'QSlider::sub-page:horizontal{background:#2563EB;border-radius:2px;}'
            'QSlider::handle:horizontal{width:12px;margin:-4px 0;'
            'background:#2563EB;border-radius:6px;}'
            'QLabel#vhTime{color:#64748B;font-size:10px;}'
            'QFrame#vhFoot{background:#FFFFFF;border-top:1px solid #E2E8F0;}'
            'QLabel#vhFootNote{color:#64748B;font-size:10px;}'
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
            num.setStyleSheet('color:#2563EB;font-size:10px;font-weight:700;')
            row.addWidget(num, 0, Qt.AlignTop)
            txt = QtWidgets.QLabel(f'<b>{name}</b><br><span style="color:#64748B">{hint}</span>')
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
        self.engine_mode = item.get('engine', 'legacy')
        self.v2_status = item.get('v2_status', '')
        self.v2_reason_codes = list(item.get('v2_reason_codes') or [])
        self.v2_auto_selected = bool(item.get('v2_auto_selected', False))
        self.v2_selected_rid = item.get('v2_selected_rid', '')
        self.v2_candidate_count = int(item.get('v2_candidate_count', 0) or 0)
        self.v2_decision_reason = item.get('v2_decision_reason', '')
        self.v2_elapsed_ms = float(item.get('v2_elapsed_ms', 0) or 0)
        self.plugin_hits = list(item.get('plugin_hits') or [])
        self.current = self.cands[0][1] if self.cands else None
        # V4 exact 自动时直接展示被选中的卡；未自动时保持按证据分排序。
        if self.v2_selected_rid:
            for _, rec in self.cands:
                if str(rec.get('rid') or '') == self.v2_selected_rid:
                    self.current = rec
                    break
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


class SettingsPopover(QtWidgets.QFrame):
    """查询设置浮层：Qt.Popup 独立窗口，打开/关闭都不参与主窗口布局。"""

    closed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('settingsPopover')
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setFocusPolicy(Qt.StrongFocus)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.closed.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(e)


class SampleReviewDialog(QtWidgets.QDialog):
    """50 条抽样复核：在桌面端逐条勾，不要求用户去改 CSV。"""

    ANSWER_GROUPS = (
        ('identity', '① 身份是否正确', ('对', '错', '无法判断')),
        ('std_image', '② 权威标准色图', ('有', '仅成品图', '无')),
        ('usable', '③ 可否用于调色', ('可', '不可', '需人工看')),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('抽样复核 · V4.1 数据增强')
        self.setStyleSheet(V2_QSS)
        self.setModal(False)
        self.resize(560, 470)
        self.rows = self._load_rows()
        self.answers = self._load_answers()
        self.idx = 0
        self.radios = {}
        self._build()
        self._paint()

    # ---------- 数据 ----------
    def _csv_path(self):
        cands = [os.environ.get('WF_SAMPLE_CSV', '')]
        roots = []
        if getattr(sys, '_MEIPASS', ''):
            roots.append(sys._MEIPASS)
        if getattr(sys, 'frozen', False):
            roots.append(os.path.dirname(sys.executable))
        here = os.path.dirname(os.path.abspath(__file__))
        roots.extend([here, os.path.dirname(here)])
        for root in roots:
            if root:
                cands.append(os.path.join(root, 'data', 'review', 'v4x-50-sample.csv'))
                cands.append(os.path.join(root, 'review', 'v4x-50-sample.csv'))
        cands.append(r'E:\美工助手\WF-Color-Inspector\data\review\v4x-50-sample.csv')
        for c in cands:
            if c and os.path.isfile(c):
                return c
        return ''

    def _load_rows(self):
        path = self._csv_path()
        if not path:
            return []
        out = []
        try:
            with open(path, 'r', encoding='utf-8-sig', newline='') as fh:
                for row in csv.DictReader(fh):
                    out.append(row)
        except Exception:
            traceback.print_exc()
        return out

    def _answer_path(self):
        return os.path.join(core.APP_DIR, 'review', 'sample_review.jsonl')

    def _load_answers(self):
        data = {}
        path = self._answer_path()
        if not os.path.isfile(path):
            return data
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    obj = json.loads(line)
                    data[str(obj.get('record_id') or '')] = obj
        except Exception:
            traceback.print_exc()
        return data

    def _key(self, row):
        return f"{row.get('RecordID', '')}|{row.get('请求色号', '')}"

    # ---------- UI ----------
    def _build(self):
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(SP['lg'], SP['lg'], SP['lg'], SP['md'])
        v.setSpacing(SP['sm'])

        head = QtWidgets.QHBoxLayout()
        self.progress_lbl = QtWidgets.QLabel('')
        self.progress_lbl.setObjectName('sectionLabel')
        head.addWidget(self.progress_lbl, 0, Qt.AlignVCenter)
        head.addStretch(1)
        close = QtWidgets.QPushButton('关闭')
        close.setObjectName('secondary')
        close.setFixedHeight(28)
        close.clicked.connect(self.close)
        head.addWidget(close, 0, Qt.AlignVCenter)
        v.addLayout(head)

        card = QtWidgets.QFrame()
        card.setObjectName('optCard')
        cv = QtWidgets.QVBoxLayout(card)
        cv.setContentsMargins(SP['md'], SP['md'], SP['md'], SP['md'])
        cv.setSpacing(6)
        self.title_lbl = QtWidgets.QLabel('')
        self.title_lbl.setObjectName('sectionLabel')
        self.title_lbl.setWordWrap(True)
        cv.addWidget(self.title_lbl)
        self.meta_lbl = QtWidgets.QLabel('')
        self.meta_lbl.setWordWrap(True)
        self.meta_lbl.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
        cv.addWidget(self.meta_lbl)
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(SP['sm'])
        self.thumb = QtWidgets.QLabel('')
        self.thumb.setFixedSize(96, 96)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet(
            f'border:1px solid {BORDER_SOFT};border-radius:6px;'
            f'color:{FAINT};font-size:11px;background:{WORKSPACE};')
        body.addWidget(self.thumb, 0, Qt.AlignTop)
        self.evidence_lbl = QtWidgets.QLabel('')
        self.evidence_lbl.setWordWrap(True)
        self.evidence_lbl.setStyleSheet(f'color:{FAINT};font-size:11px;background:transparent;')
        body.addWidget(self.evidence_lbl, 1)
        cv.addLayout(body)
        v.addWidget(card)

        for key, label, opts in self.ANSWER_GROUPS:
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(SP['sm'])
            lab = QtWidgets.QLabel(label)
            lab.setFixedWidth(112)
            lab.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
            row.addWidget(lab, 0, Qt.AlignVCenter)
            group = QtWidgets.QButtonGroup(self)
            self.radios[key] = (group, {})
            for opt in opts:
                rb = QtWidgets.QRadioButton(opt)
                rb.setObjectName('optionChk')
                rb.setCursor(Qt.PointingHandCursor)
                group.addButton(rb)
                self.radios[key][1][opt] = rb
                row.addWidget(rb, 0, Qt.AlignVCenter)
            row.addStretch(1)
            v.addLayout(row)

        self.note_edit = QtWidgets.QLineEdit()
        self.note_edit.setPlaceholderText('备注（可留空）')
        self.note_edit.setFixedHeight(CTRL['input'])
        v.addWidget(self.note_edit)

        foot = QtWidgets.QHBoxLayout()
        foot.setSpacing(SP['sm'])
        self.prev_btn = QtWidgets.QPushButton('上一条')
        self.prev_btn.setObjectName('secondary')
        self.prev_btn.setFixedHeight(CTRL['btnPrimary'])
        self.prev_btn.clicked.connect(lambda: self._step(-1))
        foot.addWidget(self.prev_btn, 0)
        foot.addStretch(1)
        self.state_lbl = QtWidgets.QLabel('')
        self.state_lbl.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
        foot.addWidget(self.state_lbl, 0, Qt.AlignVCenter)
        self.next_btn = QtWidgets.QPushButton('保存并下一条')
        self.next_btn.setObjectName('primary')
        self.next_btn.setFixedHeight(CTRL['btnPrimary'])
        self.next_btn.clicked.connect(lambda: self._save(next_=True))
        foot.addWidget(self.next_btn, 0)
        v.addLayout(foot)

    def _paint(self):
        if not self.rows:
            self.progress_lbl.setText('未找到抽样文件')
            self.title_lbl.setText('抽样清单缺失')
            self.meta_lbl.setText('请确认 data/review/v4x-50-sample.csv 是否存在。')
            self.next_btn.setEnabled(False)
            return
        self.idx = max(0, min(self.idx, len(self.rows) - 1))
        row = self.rows[self.idx]
        done = len(self.answers)
        self.progress_lbl.setText(f'抽样复核 · 第 {self.idx + 1} / {len(self.rows)} 条 · 已完成 {done}')
        self.title_lbl.setText(
            f"{row.get('品类', '')} · 色号 {row.get('请求色号', '')} → {row.get('命中表', '')}")
        self.meta_lbl.setText(
            f"RecordID {row.get('RecordID', '')} · {row.get('厂家(索引)', '')} / "
            f"{row.get('面料(索引)', '')} / {row.get('色号(索引)', '')} · 颜色 {row.get('颜色', '') or '—'}")
        self.evidence_lbl.setText(
            f"证据 {row.get('证据强度', '')} · 来源 {row.get('来源分级', '')} · "
            f"标准图 {row.get('标准色原图数', '0')} 张 · 产品图 {row.get('产品图数', '0')} 张")
        ans = self.answers.get(self._key(row), {})
        for key, _label, _opts in self.ANSWER_GROUPS:
            group, opts = self.radios[key]
            for rb in opts.values():
                rb.setAutoExclusive(False)
                rb.setChecked(False)
                rb.setAutoExclusive(True)
            val = ans.get(key, '')
            if val in opts:
                opts[val].setChecked(True)
        self.note_edit.setText(str(ans.get('note') or ''))
        self._paint_thumb(row)
        self.state_lbl.setText(f"已记录 {done} 条" if done else '')
        self.prev_btn.setEnabled(self.idx > 0)
        self.next_btn.setText('保存并下一条' if self.idx < len(self.rows) - 1 else '保存')

    def _paint_thumb(self, row):
        """用本地已同步缩略图给个视觉参照；找不到就明确写“缩略图未缓存”。"""
        self.thumb.setPixmap(QtGui.QPixmap())
        self.thumb.setText('缩略图未缓存')
        rid = str(row.get('RecordID') or '')
        sheet = str(row.get('命中表') or '')
        win = self.parent()
        recs = getattr(win, 'dd_records', None) or []
        for rec in recs:
            if str(rec.get('rid') or '') != rid:
                continue
            if sheet and str(rec.get('sheet') or '') and sheet not in str(rec.get('sheet')):
                continue
            path = str(rec.get('thumb') or '')
            if path and os.path.isfile(path):
                pm = QtGui.QPixmap(path)
                if not pm.isNull():
                    self.thumb.setPixmap(pm.scaled(
                        92, 92, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                    self.thumb.setText('')
                    return
            break

    def _current_answer(self):
        row = self.rows[self.idx]
        ans = {'record_id': self._key(row), 'index': self.idx + 1}
        for key, _label, _opts in self.ANSWER_GROUPS:
            group, opts = self.radios[key]
            picked = ''
            for name, rb in opts.items():
                if rb.isChecked():
                    picked = name
                    break
            ans[key] = picked
        ans['note'] = self.note_edit.text().strip()
        ans['category'] = row.get('品类', '')
        ans['code'] = row.get('请求色号', '')
        ans['sheet'] = row.get('命中表', '')
        ans['rid'] = row.get('RecordID', '')
        ans['at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        return ans

    def _save(self, next_=False):
        if not self.rows:
            return
        ans = self._current_answer()
        if not any(ans.get(k) for k, _l, _o in self.ANSWER_GROUPS):
            self.state_lbl.setText('至少勾一项再保存')
            return
        self.answers[ans['record_id']] = ans
        path = self._answer_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # 覆盖写入：同一 RecordID 只保留最后一次，避免重复行
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            for obj in self.answers.values():
                fh.write(json.dumps(obj, ensure_ascii=False) + '\n')
        os.replace(tmp, path)
        self.state_lbl.setText(f"已记录 {len(self.answers)} 条")
        if next_ and self.idx < len(self.rows) - 1:
            self.idx += 1
            self._paint()
        else:
            self._paint()


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        if os.path.exists(APP_ICON):
            self.setWindowIcon(QtGui.QIcon(APP_ICON))
        self.setMinimumSize(APP_MIN_W, APP_MIN_H)
        scr = QtWidgets.QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else QtCore.QRect(0, 0, 1500, 940)
        # 默认按可用逻辑区域取约 94%×92%；不写死任何单一分辨率尺寸。
        self.resize(max(APP_MIN_W, min(avail.width(), int(avail.width() * 0.94))),
                    max(APP_MIN_H, min(avail.height(), int(avail.height() * 0.92))))
        self.records = []
        self.dd_records = []
        self._plugin_fill = {}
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
        if IS_PREVIEW:
            self.settings = QtCore.QSettings('WFV41Preview2', '标准色查询助手 V4.1 Preview 2')
        else:
            self.settings = QtCore.QSettings('标准色助手', '标准色查询助手 V2')
        self._really_quit = False
        self._tray_tip_shown = False
        self.tray = None
        # ---- 响应式 / 交互状态 ----
        self._mode = None
        self._in_layout = False
        self._detail_open = False          # 右侧详情当前是否展开（与布局模式无关）
        self._left_collapsed = False       # 左侧色单面板是否折叠
        self._detail_is_drawer = False     # 当前详情是停靠三栏还是浮层抽屉
        self._narrow_chips = False         # 紧凑模式下隐藏工具栏里的重复统计 chip
        self._saved_left_w = 0
        self._saved_detail_w = 0
        self._ev_expanded = False
        try:
            self._saved_left_w = int(self.settings.value('leftW', 0) or 0)
            self._saved_detail_w = int(self.settings.value('detailW', 0) or 0)
        except Exception:
            self._saved_left_w = 0
            self._saved_detail_w = 0
        # ---- 查询 / 结果同步状态 ----
        self._results_stale = False        # 输入已改，但表格仍是上一次查询的结果
        self._last_query_text = None       # 上一次查询发起时的输入原文
        self._last_query_count = 0
        self._query_text_snapshot = ''
        self._search_in_progress = False
        self._search_started_at = 0.0
        self.filter_mode = 'all'
        self._filter_buttons = {}
        self._candidate_drawer = None
        self._dd_built = 0
        self._review_query_id = ''
        self._review_scope = ''

        root = QtWidgets.QWidget()
        root.setObjectName('root')
        self.root = root
        self.setCentralWidget(root)
        lay = QtWidgets.QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        lay.addWidget(self._build_topbar())
        self.sync_banner = self._build_sync_banner()
        lay.addWidget(self.sync_banner)

        self.body = QtWidgets.QSplitter(Qt.Horizontal)
        self.body.setObjectName('body')
        self.body.setChildrenCollapsible(True)
        self.body.setHandleWidth(1)
        self.left_panel = self._build_left_panel()
        self.center_panel = self._build_center_panel()
        self.detail_panel = self._build_detail_panel()
        self.body.addWidget(self.left_panel)
        self.body.addWidget(self.center_panel)
        self.body.addWidget(self.detail_panel)
        self.body.setStretchFactor(0, 0)
        self.body.setStretchFactor(1, 1)
        self.body.setStretchFactor(2, 0)
        lay.addWidget(self.body, 1)

        lay.addWidget(self._build_footer())
        lay.addWidget(self._build_statusbar())

        self._detail_shadow = QtWidgets.QGraphicsDropShadowEffect(self.detail_panel)
        self._detail_shadow.setBlurRadius(24)
        self._detail_shadow.setOffset(-4, 0)
        self._detail_shadow.setColor(QtGui.QColor(24, 24, 27, 46))

        self._settings_open = False
        self._resize_timer = QtCore.QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(36)
        self._resize_timer.timeout.connect(self._on_resize_settled)
        self._drawer_timer = QtCore.QTimer(self)
        self._drawer_timer.setSingleShot(True)
        self._drawer_timer.setInterval(12)
        self._drawer_timer.timeout.connect(self._reposition_detail_drawer)

        self.load_index()
        self._refresh_review_badge()
        self._refresh_more_info()

        geo = self.settings.value('geometry')
        if geo and self.restoreGeometry(geo):
            self._clamp_window_to_screen(avail)
        dest = self.settings.value('dest')
        if dest:
            fixed_dest = repair_existing_dir(str(dest))
            if fixed_dest:
                self.dest_edit.setText(fixed_dest)
        self._apply_detail(False)

        sc = QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Return'), self)
        sc.activated.connect(self.request_search)
        sc2 = QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Shift+V'), self)
        sc2.activated.connect(self.paste_clipboard)
        sc3 = QtGui.QShortcut(QtGui.QKeySequence('Ctrl+F'), self)
        sc3.activated.connect(lambda: (self.setFocus(Qt.OtherFocusReason), self.editor.setFocus()))
        self._init_tray()
        self.apply_ui_mode(initial=True)
        QtCore.QTimer.singleShot(1800, lambda: self.check_download_status(False))
        if not IS_PREVIEW:
            QtCore.QTimer.singleShot(7000, lambda: self.on_update_clicked(auto=True))

    def _clamp_window_to_screen(self, avail):
        """恢复上次窗口位置后，保证整个窗口仍在当前屏幕可用区域内。"""
        try:
            w = min(self.width(), avail.width())
            h = min(self.height(), avail.height())
            if w != self.width() or h != self.height():
                self.resize(w, h)
            fg = self.frameGeometry()
            x, y = fg.x(), fg.y()
            x = max(avail.left(), min(x, avail.right() - w))
            y = max(avail.top(), min(y, avail.bottom() - h))
            if (x, y) != (fg.x(), fg.y()):
                self.move(x, y)
        except Exception:
            pass

    def _save_panel_widths(self):
        try:
            # 只记宽屏/标准停靠态下的宽度；紧凑/小窗的抽屉态不覆盖用户偏好
            if (self._mode in ('wide', 'standard') and not self._left_collapsed
                    and hasattr(self, 'left_panel') and self.left_panel.isVisible()):
                self._saved_left_w = self.left_panel.width()
            if (hasattr(self, 'detail_panel') and self._detail_open
                    and not self._detail_is_drawer and self.detail_panel.isVisible()):
                self._saved_detail_w = self.detail_panel.width()
            self.settings.setValue('leftW', int(self._saved_left_w or 0))
            self.settings.setValue('detailW', int(self._saved_detail_w or 0))
        except Exception:
            pass

    # ---------------- Top bar ----------------
    def _vline(self, h=16):
        line = QtWidgets.QFrame()
        line.setObjectName('topDivider')
        line.setFixedSize(1, h)
        line.setStyleSheet(f'background:{BORDER};border:none;')
        return line

    def _build_topbar(self):
        bar = QtWidgets.QFrame()
        bar.setObjectName('topbar')
        bar.setFixedHeight(CTRL['topbar'])
        self.topbar = bar
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(SP['lg'], 0, SP['lg'], 0)
        h.setSpacing(0)

        mark = QtWidgets.QLabel('WF')
        mark.setObjectName('brandMark')
        mark.setFixedSize(30, 30)
        mark.setAlignment(Qt.AlignCenter)
        pm = QtGui.QPixmap(BRAND_MARK)
        if not pm.isNull():
            mark.setPixmap(pm.scaled(30, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        h.addWidget(mark, 0, Qt.AlignVCenter)
        h.addSpacing(SP['sm'])

        title = QtWidgets.QLabel('WF 标准色查询助手')
        title.setObjectName('brandTitle')
        h.addWidget(title, 0, Qt.AlignVCenter)
        h.addSpacing(SP['xl'])

        self.nav_query = QtWidgets.QPushButton('标准色查询')
        self.nav_query.setObjectName('topNav')
        self.nav_query.setCheckable(True)
        self.nav_query.setChecked(True)
        self.nav_query.setCursor(Qt.PointingHandCursor)
        self.nav_query.setFixedHeight(CTRL['topbar'] - 1)
        self.nav_query.setToolTip('当前工作台：输入色单并核对标准色')
        self.nav_query.clicked.connect(lambda: self.nav_query.setChecked(True))
        h.addWidget(self.nav_query, 0, Qt.AlignBottom)

        self.review_btn = QtWidgets.QPushButton('异常审查')
        self.review_btn.setObjectName('topNav')
        self.review_btn.setCursor(Qt.PointingHandCursor)
        self.review_btn.setFixedHeight(CTRL['topbar'] - 1)
        self.review_btn.setIcon(svg_icon('alert', MUTED))
        self.review_btn.setIconSize(QtCore.QSize(16, 16))
        self.review_btn.setToolTip('查看查不到的色号：按色号、面料品名和厂家记录查询次数')
        self.review_btn.clicked.connect(self.open_review_panel)
        h.addWidget(self.review_btn, 0, Qt.AlignBottom)

        h.addStretch(1)

        # 当前引擎状态
        engine = default_engine_mode()
        self.engine_chip = QtWidgets.QLabel()
        self.engine_chip.setObjectName('engineChip')
        self.engine_chip.setAlignment(Qt.AlignCenter)
        self.engine_chip.setFixedHeight(26)
        if engine == 'v2':
            self.engine_chip.setText('V4 新引擎 · 本地测试')
            self.engine_chip.setProperty('v2', True)
            self.engine_chip.setToolTip('本次运行使用 V4 匹配引擎，仅供本地验收；颜色缺失补偿仍关闭。')
        else:
            self.engine_chip.setText('Legacy 生产引擎')
            self.engine_chip.setProperty('v2', False)
            self.engine_chip.setToolTip('默认生产引擎；V4 新引擎需显式设置 WF_MATCH_ENGINE=v2。')
        h.addWidget(self.engine_chip, 0, Qt.AlignVCenter)
        h.addSpacing(SP['md'])

        # 钉钉连接状态（低频的色库数量/同步时间收进「更多」菜单）
        self.conn_dot = QtWidgets.QLabel('●')
        self.conn_dot.setObjectName('connDot')
        self.conn_dot.setAlignment(Qt.AlignCenter)
        self.conn_dot.setFixedWidth(12)
        self.conn_dot.setStyleSheet(f'color:{SUCCESS};font-size:10px;background:transparent;')
        h.addWidget(self.conn_dot, 0, Qt.AlignVCenter)
        self.conn_text = QtWidgets.QLabel('钉钉 已连接')
        self.conn_text.setObjectName('topStatus')
        h.addWidget(self.conn_text, 0, Qt.AlignVCenter)
        h.addSpacing(SP['md'])

        # 兼容字段：不放进工具栏，只在「更多」菜单里显示
        self.lib_chip = QtWidgets.QLabel('标准色库 未同步')
        self.lib_chip.setObjectName('topStatus')
        self.lib_chip.setParent(self)
        self.lib_chip.hide()
        self.sync_lbl = QtWidgets.QLabel('未同步')
        self.sync_lbl.setObjectName('topStatus')
        self.sync_lbl.setParent(self)
        self.sync_lbl.hide()

        self.update_btn = QtWidgets.QPushButton('检查更新')
        self.update_btn.setObjectName('topAction')
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.setFixedHeight(CTRL['btn'])
        self.update_btn.setIcon(svg_icon('download'))
        self.update_btn.setIconSize(QtCore.QSize(16, 16))
        self.update_btn.setToolTip('检查共享盘更新；有新版时点一下即可下载并静默安装')
        self.update_btn.clicked.connect(self.on_update_clicked)
        self.update_btn.hide()
        h.addWidget(self.update_btn, 0, Qt.AlignVCenter)
        self._update_manifest = None
        self._update_check_thread = None
        self._update_download_thread = None
        self._update_progress = None

        self.sync_btn = QtWidgets.QPushButton('同步')
        self.sync_btn.setObjectName('topSync')
        self.sync_btn.setFixedHeight(CTRL['btn'])
        self.sync_btn.setCursor(Qt.PointingHandCursor)
        self.sync_btn.setIcon(svg_icon('refresh', PRIMARY))
        self.sync_btn.setIconSize(QtCore.QSize(16, 16))
        self.sync_btn.setToolTip('更新钉钉色库；未登录时会先弹出扫码登录')
        self.sync_btn.clicked.connect(self.sync_dingtalk)
        h.addWidget(self.sync_btn, 0, Qt.AlignVCenter)
        h.addSpacing(SP['sm'])

        self.more_btn = QtWidgets.QToolButton()
        self.more_btn.setObjectName('topMore')
        self.more_btn.setText('更多')
        self.more_btn.setCursor(Qt.PointingHandCursor)
        self.more_btn.setFixedHeight(CTRL['btn'])
        self.more_btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        menu = QtWidgets.QMenu(self.more_btn)
        menu.addSection('状态')
        self.more_info_lib = menu.addAction('标准色库：—')
        self.more_info_sync = menu.addAction('钉钉同步：—')
        self.more_info_ver = menu.addAction('版本：—')
        for a in (self.more_info_lib, self.more_info_sync, self.more_info_ver):
            a.setEnabled(False)
        menu.addSeparator()
        act_help = menu.addAction('使用说明')
        act_help.triggered.connect(self.show_usage_tips)
        act_video = menu.addAction('视频教程（30 秒）')
        act_video.triggered.connect(self.show_video_help)
        act_feedback = menu.addAction('反馈与建议')
        act_feedback.triggered.connect(self.open_feedback)
        act_contact = menu.addAction('联系作者')
        act_contact.triggered.connect(self.show_contact_author)
        menu.addSeparator()
        self.update_action = menu.addAction('检查更新')
        self.update_action.triggered.connect(self.on_update_clicked)
        if IS_PREVIEW:
            # 本地预览版不接入正式自动更新，避免误触生产版本。
            self.update_action.setVisible(False)
        self.more_menu = menu
        self.more_btn.setMenu(menu)
        menu.aboutToShow.connect(self._refresh_more_info)
        h.addWidget(self.more_btn, 0, Qt.AlignVCenter)
        return bar

    def _refresh_more_info(self):
        try:
            lib = self.lib_chip.text() if hasattr(self, 'lib_chip') else '—'
            sync = self.sync_lbl.text() if hasattr(self, 'sync_lbl') else '—'
            self.more_info_lib.setText(f'标准色库：{lib}')
            self.more_info_sync.setText(f'钉钉同步：{sync}')
            eng = ('V4 新引擎（本地测试）'
                   if default_engine_mode() == 'v2'
                   else 'Legacy 生产引擎')
            if current_ui_mode() == 'dev':
                self.more_info_ver.setText(f'版本：{APP_VERSION} · {eng}')
            else:
                self.more_info_ver.setText(f'版本：{APP_VERSION}')
        except Exception:
            pass

    # ---------------- Preview 3：插件索引状态 / 抽样复核 ----------------
    def _refresh_plugin_card(self):
        """设置浮层里的插件状态卡：连接、版本、最后同步、补全量、缓存。"""
        lbl = getattr(self, 'plugin_state_lbl', None)
        if lbl is None:
            return
        if current_ui_mode() == 'user':
            # 普通用户只需要知道「色库什么时候更新的」，不需要连接状态和哈希。
            try:
                st = plugin_index.meta() if plugin_index is not None else {}
            except Exception:
                st = {}
            gen = str(st.get('generated_at') or '')
            try:
                gen = time.strftime('%m-%d %H:%M', time.strptime(gen[:19], '%Y-%m-%dT%H:%M:%S')) if gen else ''
            except Exception:
                gen = gen[:16].replace('T', ' ')
            stats = {}
            try:
                stats = plugin_index.stats() if plugin_index is not None else {}
            except Exception:
                stats = {}
            cnt = stats.get('records') or stats.get('total') or 0
            txt = '色库已就绪'
            if gen:
                txt = f'色库更新于 {gen}'
            if cnt:
                txt += f' · {cnt:,} 条标准色'
            lbl.setText(txt)
            lbl.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
            self.plugin_detail_lbl.setText('')
            return
        if plugin_index is None:
            lbl.setText('插件 未安装（不影响查询）')
            self.plugin_detail_lbl.setText('缺少 plugin_index 模块，仅使用原有钉钉数据。')
            self.sample_btn.setEnabled(False)
            return
        try:
            st = plugin_index.meta()
            stats = plugin_index.stats()
        except Exception:
            lbl.setText('插件 读取失败')
            lbl.setStyleSheet(f'color:{DANGER};font-size:12px;background:transparent;')
            self.plugin_detail_lbl.setText('索引文件无法解析，已降级为原有数据。')
            self.sample_btn.setEnabled(False)
            return
        tone = {'success': SUCCESS, 'warn': WARN, 'danger': DANGER}.get(
            st.get('state_tone'), MUTED)
        if st.get('loaded'):
            lbl.setText(f"插件 {plugin_index.health_text()}")
            lbl.setStyleSheet(f'color:{tone};font-size:12px;background:transparent;')
            gen = st.get('generated_at') or ''
            if gen:
                try:
                    gen = time.strftime('%m-%d %H:%M', time.strptime(gen[:19], '%Y-%m-%dT%H:%M:%S'))
                except Exception:
                    gen = gen[:16].replace('T', ' ')
            filled = self._plugin_fill or st.get('filled') or {}
            fill_txt = (f"补全 厂家 {filled.get('manufacturer', 0):,} · "
                        f"面料 {filled.get('fabric_name', 0):,} · "
                        f"色号 {filled.get('code', 0):,}")
            cache_txt = {
                'connected': '本地缓存已写入',
                'cache': '缓存可用（非最新）',
                'stale': '缓存已过期',
            }.get(st.get('state'), '缓存可用')
            self.plugin_detail_lbl.setText(
                f"{plugin_index.detail_text()}\n"
                f"版本 {st.get('version') or '—'} · 同步 {gen or '—'}\n"
                f"{fill_txt}\n"
                f"标准色原图 {stats['with_std_image']:,} 条 · 载入 {stats['load_ms']} ms · {cache_txt}")
            self.sample_btn.setEnabled(True)
        else:
            err = st.get('error') or ''
            lbl.setText('插件 未连接 · 无可用索引')
            lbl.setStyleSheet(f'color:{DANGER};font-size:12px;background:transparent;')
            self.plugin_detail_lbl.setText(
                ('索引文件缺失' if err == 'index_missing' else f'读取异常：{err}')
                + '\n' + plugin_index.detail_text())
            self.sample_btn.setEnabled(False)

    def refresh_plugin_state(self):
        if plugin_index is not None:
            try:
                plugin_index.load(force=True)
                if self.dd_records:
                    self._plugin_fill = plugin_index.enrich(self.dd_records)
            except Exception:
                traceback.print_exc()
        self._refresh_plugin_card()
        self.set_info('插件状态已刷新')

    def open_sample_review(self):
        dlg = getattr(self, '_sample_dlg', None)
        if dlg is None:
            dlg = SampleReviewDialog(self)
            self._sample_dlg = dlg
        else:
            dlg.rows = dlg._load_rows()
            dlg.answers = dlg._load_answers()
            dlg._paint()
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    # ---------------- Left panel (V2) ----------------
    def _panel_head(self, no, title, hint=''):
        host = QtWidgets.QWidget()
        host.setFixedHeight(CTRL['panelHead'])
        h = QtWidgets.QHBoxLayout(host)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(SP['sm'])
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

    def _icon_button(self, icon_name, tip, size=28, icon_size=16, color=None):
        b = QtWidgets.QPushButton()
        b.setObjectName('iconBtn')
        b.setFixedSize(size, size)
        b.setProperty('isz', str(int(size)))
        b.setIcon(svg_icon(icon_name, color or MUTED))
        b.setIconSize(QtCore.QSize(icon_size, icon_size))
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(tip)
        return b

    def _build_left_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('panelLeft')
        panel.setMinimumWidth(MODE_SPEC['small']['left_min'])
        panel.setMaximumWidth(MODE_SPEC['wide']['left_max'])
        panel.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                            QtWidgets.QSizePolicy.Expanding)
        self.left_panel = panel
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(SP['lg'], 0, SP['lg'], SP['lg'])
        v.setSpacing(SP['sm'])
        self._left_lay = v

        head = QtWidgets.QWidget()
        head.setFixedHeight(CTRL['panelHead'])
        hh = QtWidgets.QHBoxLayout(head)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(SP['sm'])
        t = QtWidgets.QLabel('色单输入')
        t.setObjectName('panelTitle')
        hh.addWidget(t, 0, Qt.AlignVCenter)
        self.parsed_chip = QtWidgets.QLabel('0 条')
        self.parsed_chip.setObjectName('countChip')
        self.parsed_chip.setAlignment(Qt.AlignCenter)
        hh.addWidget(self.parsed_chip, 0, Qt.AlignVCenter)
        hh.addStretch(1)
        b_paste = self._icon_button('clipboard', '粘贴剪贴板里的色单（Ctrl+Shift+V）')
        b_clear = self._icon_button('x', '清空当前色单')
        b_collapse = self._icon_button('chevron-left', '收起色单输入面板')
        hh.addWidget(b_paste, 0, Qt.AlignVCenter)
        hh.addWidget(b_clear, 0, Qt.AlignVCenter)
        hh.addWidget(b_collapse, 0, Qt.AlignVCenter)
        v.addWidget(head)

        self.editor = V2TextEdit()
        self.editor.setObjectName('editor')
        self.editor.setMinimumHeight(110)
        self.editor.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                  QtWidgets.QSizePolicy.Expanding)
        self.editor.setToolTip(
            '每行一条色单；左侧 1/2/3 与结果表行号对应。\n'
            '黄色高亮 = 自动识别出的标准色号。')
        self.editor.textChanged.connect(self.update_parsed)
        b_clear.clicked.connect(self.editor.clear)
        b_collapse.clicked.connect(lambda: self.toggle_left_panel(False))
        v.addWidget(self.editor, 1)

        self.editor_hint = QtWidgets.QLabel(self.editor.viewport())
        self.editor_hint.setWordWrap(True)
        self.editor_hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.editor_hint.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.editor_hint.setStyleSheet(
            'color:#A1A1AA; font-size:12px; background:transparent; '
            'font-family:"Segoe UI","Microsoft YaHei UI"; line-height:20px;')
        self.editor_hint.setText(
            '粘贴色单，每行一条。\n'
            '保留原始行号、标准色号与面料。')
        self.editor_hint.show()

        hint_row = QtWidgets.QHBoxLayout()
        hint_row.setContentsMargins(0, 0, 0, 0)
        hint_row.setSpacing(SP['sm'])
        b_sample = QtWidgets.QPushButton('填入示例')
        b_sample.setObjectName('ghost')
        b_sample.setFixedHeight(28)
        b_sample.setCursor(Qt.PointingHandCursor)
        b_sample.clicked.connect(self.fill_sample)
        hint_row.addWidget(b_sample, 0, Qt.AlignVCenter)
        hint_row.addStretch(1)
        key = QtWidgets.QLabel('Ctrl + Enter')
        key.setObjectName('keyCap')
        key.setAlignment(Qt.AlignCenter)
        key.setFixedHeight(20)
        hint_row.addWidget(key, 0, Qt.AlignVCenter)
        key2 = QtWidgets.QLabel('查找')
        key2.setObjectName('panelHint')
        hint_row.addWidget(key2, 0, Qt.AlignVCenter)
        # 普通用户不需要「示例 / 快捷键」这排辅助信息，整排可隐藏。
        self.input_aux_row = QtWidgets.QWidget()
        self.input_aux_row.setLayout(hint_row)
        self.sample_fill_btn = b_sample
        v.addWidget(self.input_aux_row)

        # 查询范围：常驻显示，不再随「设置」一起消失
        scope_row = QtWidgets.QHBoxLayout()
        scope_row.setContentsMargins(0, 4, 0, 0)
        scope_row.setSpacing(SP['sm'])
        sl = QtWidgets.QLabel('查询范围')
        sl.setObjectName('sectionLabel')
        scope_row.addWidget(sl, 0, Qt.AlignVCenter)
        self.cat_combo = base.CategoryCombo()
        self.cat_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cat_combo.setMinimumContentsLength(4)
        self.cat_combo.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.cat_combo.setObjectName('catCombo')
        self.cat_combo.setFixedHeight(CTRL['input'])
        self.cat_combo.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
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
        scope_row.addWidget(self.cat_combo, 1)
        v.addLayout(scope_row)
        self.scope_brief = ElideLabel('范围：只查测试表（严格）')
        self.scope_brief.setObjectName('scopeBrief')
        v.addWidget(self.scope_brief)

        # 固定可见操作区：查找按钮 + 查询设置（设置是独立浮层，不影响这里的布局）
        act = QtWidgets.QHBoxLayout()
        act.setContentsMargins(0, 4, 0, 0)
        act.setSpacing(SP['sm'])
        self.search_btn = QtWidgets.QPushButton('查找标准色')
        self.search_btn.setObjectName('primary')
        self.search_btn.setFixedHeight(CTRL['btnPrimary'])
        self.search_btn.setMinimumWidth(120)
        self.search_btn.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                      QtWidgets.QSizePolicy.Fixed)
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.setIcon(svg_icon('search', '#FFFFFF'))
        self.search_btn.setIconSize(QtCore.QSize(ICON['md'], ICON['md']))
        self.search_btn.setToolTip('查找标准色（Ctrl + Enter）')
        self.search_btn.clicked.connect(self.request_search)
        act.addWidget(self.search_btn, 1)
        self.left_opts_toggle = QtWidgets.QPushButton('查询设置')
        self.left_opts_toggle.setProperty('lg', 'true')
        self.left_opts_toggle.setObjectName('secondary')
        self.left_opts_toggle.setFixedHeight(CTRL['btnPrimary'])
        self.left_opts_toggle.setMinimumWidth(92)
        self.left_opts_toggle.setIcon(svg_icon('sliders', MUTED))
        self.left_opts_toggle.setIconSize(QtCore.QSize(ICON['sm'], ICON['sm']))
        self.left_opts_toggle.setCursor(Qt.PointingHandCursor)
        self.left_opts_toggle.setToolTip('打开查询设置浮层：确认色号、印花规则、严格模式、共享盘等')
        self.left_opts_toggle.clicked.connect(lambda: self.toggle_left_options())
        act.addWidget(self.left_opts_toggle, 0)
        v.addLayout(act)

        self._build_left_options()
        self.update_scope_hint()
        return panel

    def _build_left_options(self):
        """查询设置浮层内容（原左栏 opts 容器）；独立 Popup，打开/关闭不改变主界面布局。"""
        pop = SettingsPopover(self)
        self._settings_pop = pop
        pop.closed.connect(self._on_settings_closed)
        outer = QtWidgets.QVBoxLayout(pop)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QtWidgets.QFrame()
        head.setObjectName('settingsHead')
        head.setFixedHeight(48)
        hh = QtWidgets.QHBoxLayout(head)
        hh.setContentsMargins(SP['lg'], 0, 10, 0)
        hh.setSpacing(SP['sm'])
        ht = QtWidgets.QLabel('查询设置')
        ht.setObjectName('settingsTitle')
        hh.addWidget(ht, 0, Qt.AlignVCenter)
        hh.addStretch(1)
        close = self._icon_button('x', '关闭查询设置')
        close.clicked.connect(pop.hide)
        hh.addWidget(close, 0, Qt.AlignVCenter)
        outer.addWidget(head)

        opts = QtWidgets.QWidget()
        self.left_opts = opts
        ob = QtWidgets.QVBoxLayout(opts)
        ob.setContentsMargins(SP['lg'], SP['md'], SP['lg'], SP['lg'])
        ob.setSpacing(SP['sm'])

        lab = QtWidgets.QLabel('查询选项')
        lab.setObjectName('sectionLabel')
        ob.addWidget(lab)

        self.confirm_chk = QtWidgets.QCheckBox('查找前先确认标准色号')
        self.confirm_chk.setObjectName('optionChk')
        self.confirm_chk.setChecked(True)
        self.confirm_chk.setCursor(Qt.PointingHandCursor)
        self.confirm_chk.setToolTip('查找前先弹出识别结果，可双击修正标准色号')
        ob.addWidget(self.confirm_chk)

        self.print_mode = QtWidgets.QCheckBox('按印花规则解析（印花批量）')
        self.print_mode.setObjectName('optionChk')
        self.print_mode.setCursor(Qt.PointingHandCursor)
        self.print_mode.setToolTip('按印花规则拆分印花编号 / 花号 / 颜色')
        self.print_mode.toggled.connect(self.on_print_mode_toggle)
        ob.addWidget(self.print_mode)

        self.test_only_chk = QtWidgets.QCheckBox('只查测试表（严格，不跨表兜底）')
        self.test_only_chk.setObjectName('optionChk')
        self.test_only_chk.setCursor(Qt.PointingHandCursor)
        self.test_only_chk.setToolTip(
            '默认开启：只在「测试表 · 全品类」里找，正常不跨表。\n'
            '测试表确实没有这张卡时，才取消勾选，按“测不到再查其他表”兜底。')
        self.test_only_chk.setChecked(True)
        self.test_only_chk.toggled.connect(self.update_scope_hint)
        ob.addWidget(self.test_only_chk)

        card = QtWidgets.QFrame()
        card.setObjectName('optCard')
        cv = QtWidgets.QVBoxLayout(card)
        cv.setContentsMargins(SP['md'], 10, SP['md'], 10)
        cv.setSpacing(SP['sm'])
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(SP['sm'])
        self.shared_chip = QtWidgets.QPushButton('包含共享盘')
        self.shared_chip.setObjectName('toggle')
        self.shared_chip.setCheckable(True)
        self.shared_chip.setCursor(Qt.PointingHandCursor)
        self.shared_chip.setFixedHeight(30)
        self.shared_chip.setToolTip('默认关闭：只查测试表/钉钉库；开启后共享盘只读兜底')
        self.shared_chip.clicked.connect(self.on_shared_toggle)
        row.addWidget(self.shared_chip, 0, Qt.AlignVCenter)
        self.rebuild_btn = QtWidgets.QPushButton('重建索引')
        self.rebuild_btn.setObjectName('secondary')
        self.rebuild_btn.setFixedHeight(30)
        self.rebuild_btn.setCursor(Qt.PointingHandCursor)
        self.rebuild_btn.setEnabled(False)
        self.rebuild_btn.setToolTip('共享盘关闭时不可用；先勾选「包含共享盘」')
        self.rebuild_btn.clicked.connect(self.rebuild_index)
        row.addWidget(self.rebuild_btn, 0, Qt.AlignVCenter)
        row.addStretch(1)
        cv.addLayout(row)
        self.print_btn = QtWidgets.QPushButton('印花批量查找')
        self.print_btn.setObjectName('linkBtn')
        self.print_btn.setFixedHeight(24)
        self.print_btn.setCursor(Qt.PointingHandCursor)
        self.print_btn.setToolTip('按印花编号 / 花号 / 颜色 / 文件名，查全部分表')
        self.print_btn.setIcon(svg_icon('search', PRIMARY))
        self.print_btn.setIconSize(QtCore.QSize(ICON['sm'], ICON['sm']))
        self.print_btn.clicked.connect(self.open_print_search)
        cv.addWidget(self.print_btn, 0, Qt.AlignLeft)
        ob.addWidget(card)

        self.scope_hint = QtWidgets.QLabel('只查测试表（严格）；测试表没有就留空，其他表不参与。')
        self.scope_hint.setObjectName('scopeHint')
        self.scope_hint.setWordWrap(True)
        ob.addWidget(self.scope_hint)

        # Preview 3：插件只读索引状态（只展示，不提供任何查询入口）
        pcard = QtWidgets.QFrame()
        pcard.setObjectName('optCard')
        pv = QtWidgets.QVBoxLayout(pcard)
        pv.setContentsMargins(SP['md'], 10, SP['md'], 10)
        pv.setSpacing(4)
        ptitle = QtWidgets.QLabel('数据增强 · 插件索引')
        ptitle.setObjectName('sectionLabel')
        self.plugin_card_title = ptitle
        pv.addWidget(ptitle)
        self.plugin_state_lbl = QtWidgets.QLabel('插件 检测中…')
        self.plugin_state_lbl.setWordWrap(True)
        self.plugin_state_lbl.setStyleSheet(
            f'color:{MUTED};font-size:12px;background:transparent;')
        pv.addWidget(self.plugin_state_lbl)
        self.plugin_detail_lbl = QtWidgets.QLabel('')
        self.plugin_detail_lbl.setWordWrap(True)
        self.plugin_detail_lbl.setStyleSheet(
            f'color:{FAINT};font-size:11px;background:transparent;')
        pv.addWidget(self.plugin_detail_lbl)
        prow = QtWidgets.QHBoxLayout()
        prow.setSpacing(SP['sm'])
        self.sample_btn = QtWidgets.QPushButton('抽样复核（50 条）')
        self.sample_btn.setObjectName('secondary')
        self.sample_btn.setFixedHeight(28)
        self.sample_btn.setCursor(Qt.PointingHandCursor)
        self.sample_btn.setToolTip('在桌面端逐条确认身份与标准色图可用性，结果写本地 JSONL')
        self.sample_btn.clicked.connect(self.open_sample_review)
        prow.addWidget(self.sample_btn, 0, Qt.AlignVCenter)
        self.plugin_refresh_btn = QtWidgets.QPushButton('刷新状态')
        self.plugin_refresh_btn.setObjectName('linkBtn')
        self.plugin_refresh_btn.setFixedHeight(24)
        self.plugin_refresh_btn.setCursor(Qt.PointingHandCursor)
        self.plugin_refresh_btn.clicked.connect(self.refresh_plugin_state)
        prow.addWidget(self.plugin_refresh_btn, 0, Qt.AlignVCenter)
        prow.addStretch(1)
        pv.addLayout(prow)
        ob.addWidget(pcard)

        # Preview 4：普通用户 / 开发者模式（默认普通用户，重启后保持）
        mcard = QtWidgets.QFrame()
        mcard.setObjectName('optCard')
        mv = QtWidgets.QVBoxLayout(mcard)
        mv.setContentsMargins(SP['md'], 10, SP['md'], 10)
        mv.setSpacing(4)
        mtitle = QtWidgets.QLabel('使用模式')
        mtitle.setObjectName('sectionLabel')
        mv.addWidget(mtitle)
        self.dev_mode_chk = QtWidgets.QCheckBox('开发者模式（技术信息与验收）')
        self.dev_mode_chk.setObjectName('optionChk')
        self.dev_mode_chk.setCursor(Qt.PointingHandCursor)
        self.dev_mode_chk.setToolTip(
            '默认关闭：只显示「可直接使用 / 请选择色卡 / 暂无标准色」。\n'
            '开启后额外显示引擎版本、索引哈希、RecordID、匹配证据与抽样复核入口。')
        self.dev_mode_chk.toggled.connect(self.on_mode_toggle)
        mv.addWidget(self.dev_mode_chk)
        mode_note = QtWidgets.QLabel(
            '普通用户模式下，技术状态全部收起，不影响匹配与安全规则。')
        mode_note.setWordWrap(True)
        mode_note.setStyleSheet(f'color:{FAINT};font-size:11px;background:transparent;')
        mv.addWidget(mode_note)
        ob.addWidget(mcard)

        # 设置内容放进滚动区：窗口矮或 DPI 放大时不会溢出屏幕，也不挤压主工作区。
        opts_scroll = QtWidgets.QScrollArea()
        opts_scroll.setObjectName('settingsScroll')
        opts_scroll.setWidgetResizable(True)
        opts_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        opts_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        opts_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        opts_scroll.setWidget(opts)
        self._settings_scroll = opts_scroll
        outer.addWidget(opts_scroll, 1)
        self._refresh_plugin_card()

    def _on_settings_closed(self):
        self._settings_open = False
        self._set_btn_active(self.left_opts_toggle, False)

    def _set_btn_active(self, btn, on):
        try:
            btn.setProperty('active', 'true' if on else 'false')
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.update()
        except Exception:
            pass

    def toggle_left_options(self, force=None):
        pop = getattr(self, '_settings_pop', None)
        if pop is None:
            return
        open_ = (not pop.isVisible()) if force is None else bool(force)
        if not open_:
            pop.hide()
            return
        pop.adjustSize()
        scr = self.screen() or QtGui.QGuiApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else QtCore.QRect(0, 0, 1920, 1080)
        hint = pop.sizeHint()
        w = max(348, min(392, hint.width()))
        # 高度按「固定宽度下的真实内容高度」算：QScrollArea 的 sizeHint 会按窄宽度折行，
        # 直接用它会得到偏小的值，导致底部卡片被裁掉。内容过高时交给内部滚动。
        lay = self.left_opts.layout()
        need_h = self.left_opts.sizeHint().height()
        if lay is not None and lay.hasHeightForWidth():
            need_h = max(need_h, lay.heightForWidth(w))
        # QVBoxLayout 的 sizeHint 只按子控件 sizeHint 相加，标签折行后不受约束，
        # 这里按「固定宽度下每个子控件各自需要的高度」重新累加一遍，避免底部卡片被切一半。
        if lay is not None:
            inner = max(200, w - 2 * SP['lg'] - 10)
            mg = lay.contentsMargins()
            total = mg.top() + mg.bottom()
            for i in range(lay.count()):
                wd = lay.itemAt(i).widget()
                if wd is None or not wd.isVisible():
                    continue
                if wd.hasHeightForWidth():
                    total += max(wd.heightForWidth(inner), wd.sizeHint().height())
                else:
                    total += wd.sizeHint().height()
                total += lay.spacing()
            need_h = max(need_h, total - lay.spacing())
        self.left_opts.setMinimumHeight(max(0, need_h))
        max_h = max(320, avail.height() - 96)
        h = min(48 + need_h + 16, max_h)
        pop.resize(w, h)
        btn = self.left_opts_toggle
        pos = btn.mapToGlobal(QtCore.QPoint(0, btn.height() + 6))
        x = min(max(avail.left() + 8, pos.x()), avail.right() - w - 8)
        y = pos.y()
        if y + h > avail.bottom() - 8:
            top = btn.mapToGlobal(QtCore.QPoint(0, 0))
            y = max(avail.top() + 8, top.y() - h - 6)
        pop.move(x, y)
        pop.show()
        pop.raise_()
        # 两次校正：QScrollArea 内部的折行只在真正布局后才确定，
        # 这里读一次滚动余量把浮层补高，避免底部「使用模式」卡片被切一半。
        app = QtWidgets.QApplication.instance()
        for _ in range(2):
            if app is not None:
                app.processEvents()
            sb = getattr(self, '_settings_scroll', None)
            if sb is None:
                break
            over = sb.verticalScrollBar().maximum()
            if over <= 0 or pop.height() >= max_h:
                break
            nh = min(pop.height() + over + 6, max_h)
            if nh <= pop.height():
                break
            pop.resize(w, nh)
            if y + nh > avail.bottom() - 8:
                top = btn.mapToGlobal(QtCore.QPoint(0, 0))
                y = max(avail.top() + 8, top.y() - nh - 6)
            pop.move(x, y)
        self._settings_open = True
        self._set_btn_active(btn, True)

# ---------------- Center panel ----------------
    def _build_center_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('panelCenter')
        panel.setMinimumWidth(MODE_SPEC['compact']['center_min'])
        panel.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                            QtWidgets.QSizePolicy.Expanding)
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self._center_lay = v

        head = QtWidgets.QFrame()
        head.setObjectName('centerHead')
        hv = QtWidgets.QVBoxLayout(head)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(0)

        row1 = QtWidgets.QWidget()
        row1.setFixedHeight(CTRL['panelHead'])
        h = QtWidgets.QHBoxLayout(row1)
        h.setContentsMargins(SP['lg'], 0, SP['lg'], 0)
        h.setSpacing(SP['sm'])

        self.left_toggle = QtWidgets.QPushButton('收起色单')
        self.left_toggle.setObjectName('ghost')
        self.left_toggle.setFixedHeight(28)
        self.left_toggle.setIcon(svg_icon('panel'))
        self.left_toggle.setIconSize(QtCore.QSize(ICON['sm'], ICON['sm']))
        self.left_toggle.setCursor(Qt.PointingHandCursor)
        self.left_toggle.setToolTip('收起 / 展开左侧色单输入面板')
        self.left_toggle.clicked.connect(lambda: self.toggle_left_panel())
        h.addWidget(self.left_toggle, 0, Qt.AlignVCenter)

        t = QtWidgets.QLabel('查询结果')
        t.setObjectName('panelTitle')
        h.addWidget(t, 0, Qt.AlignVCenter)

        self.hit_chip = QtWidgets.QLabel('等待输入')
        self.hit_chip.setObjectName('countChip')
        self.hit_chip.setAlignment(Qt.AlignCenter)
        h.addWidget(self.hit_chip, 0, Qt.AlignVCenter)
        self.std_chip = QtWidgets.QLabel('标准色 0')
        self.std_chip.setObjectName('countChip')
        self.std_chip.setProperty('accent', 'true')
        self.std_chip.setAlignment(Qt.AlignCenter)
        h.addWidget(self.std_chip, 0, Qt.AlignVCenter)
        self.sel_chip = QtWidgets.QLabel('已选 0')
        self.sel_chip.setObjectName('countChip')
        self.sel_chip.setProperty('accent', 'true')
        self.sel_chip.setAlignment(Qt.AlignCenter)
        h.addWidget(self.sel_chip, 0, Qt.AlignVCenter)
        self.std_chip.hide()
        self.sel_chip.hide()
        h.addStretch(1)

        self.center_actions = []
        for text, fn in (('全选', lambda: self.set_all(True)),
                         ('取消', lambda: self.set_all(False)),
                         ('只选精确', lambda: self.set_all(None))):
            b = QtWidgets.QPushButton(text)
            b.setObjectName('ghost')
            b.setFixedHeight(28)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            h.addWidget(b, 0, Qt.AlignVCenter)
            b.hide()
            self.center_actions.append(b)
        self.only_auto_btn = self.center_actions[-1]

        self.detail_toggle = QtWidgets.QPushButton('详情')
        self.detail_toggle.setObjectName('ghost')
        self.detail_toggle.setFixedHeight(28)
        self.detail_toggle.setIcon(svg_icon('panel'))
        self.detail_toggle.setIconSize(QtCore.QSize(ICON['sm'], ICON['sm']))
        self.detail_toggle.setCursor(Qt.PointingHandCursor)
        self.detail_toggle.setToolTip('展开 / 收起标准色详情')
        self.detail_toggle.clicked.connect(lambda: self.toggle_detail())
        h.addWidget(self.detail_toggle, 0, Qt.AlignVCenter)
        self.detail_toggle.hide()
        hv.addWidget(row1)

        row2 = QtWidgets.QFrame()
        row2.setObjectName('filterStrip')
        row2.setFixedHeight(CTRL['filterStrip'])
        fh = QtWidgets.QHBoxLayout(row2)
        fh.setContentsMargins(SP['lg'], 0, SP['lg'], 0)
        fh.setSpacing(SP['xs'])
        for key, text in (('all', '全部'), ('exact', '精确'),
                          ('pending', '待核对'), ('missing', '缺失')):
            b = QtWidgets.QPushButton(text)
            b.setObjectName('filterChip')
            b.setCheckable(True)
            b.setFixedHeight(26)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.set_filter(k))
            fh.addWidget(b, 0, Qt.AlignVCenter)
            self._filter_buttons[key] = b
        self._filter_buttons['all'].setChecked(True)
        fh.addStretch(1)
        self.filter_note = QtWidgets.QLabel('')
        self.filter_note.setObjectName('engineNote')
        fh.addWidget(self.filter_note, 0, Qt.AlignVCenter)
        hv.addWidget(row2)
        self.center_head = head
        v.addWidget(head)

        # 输入已改但结果仍是上一次查询时显示的提示条（会禁用复制按钮，防止误复制旧结果）
        self.stale_bar = QtWidgets.QFrame()
        self.stale_bar.setObjectName('staleBar')
        sb = QtWidgets.QHBoxLayout(self.stale_bar)
        sb.setContentsMargins(SP['lg'], SP['sm'], SP['md'], SP['sm'])
        sb.setSpacing(SP['sm'])
        sic = QtWidgets.QLabel()
        sic.setPixmap(svg_pixmap('alert', ICON['sm'], WARN))
        sic.setStyleSheet('background:transparent;')
        sb.addWidget(sic, 0, Qt.AlignVCenter)
        self.stale_text = ElideLabel('色单已修改，下方结果仍属于上一次查询')
        self.stale_text.setObjectName('staleText')
        self.stale_text.setMinimumWidth(0)
        sb.addWidget(self.stale_text, 1, Qt.AlignVCenter)
        self.stale_btn = QtWidgets.QPushButton('重新查找')
        self.stale_btn.setObjectName('staleBtn')
        self.stale_btn.setFixedHeight(28)
        self.stale_btn.setCursor(Qt.PointingHandCursor)
        self.stale_btn.setToolTip('按当前色单重新查找（Ctrl + Enter）')
        self.stale_btn.clicked.connect(self.request_search)
        sb.addWidget(self.stale_btn, 0, Qt.AlignVCenter)
        self.stale_bar.hide()
        v.addWidget(self.stale_bar)

        self.unmarked_bar = QtWidgets.QFrame()
        self.unmarked_bar.setObjectName('unmarkedBar')
        ub = QtWidgets.QHBoxLayout(self.unmarked_bar)
        ub.setContentsMargins(SP['lg'], SP['sm'], SP['md'], SP['sm'])
        ub.setSpacing(SP['sm'])
        self.unmarked_bar_text = QtWidgets.QLabel()
        self.unmarked_bar_text.setWordWrap(True)
        self.unmarked_bar_text.setTextFormat(Qt.RichText)
        self.unmarked_bar_text.setStyleSheet(
            'color:#92400E;font-size:12px;background:transparent;')
        ub.addWidget(self.unmarked_bar_text, 1, Qt.AlignVCenter)
        self.unmarked_jump = QtWidgets.QPushButton('定位')
        self.unmarked_jump.setCursor(Qt.PointingHandCursor)
        self.unmarked_jump.setFixedHeight(28)
        self.unmarked_jump.setToolTip('打开钉钉产品标准色库对应分表，并定位当前标准色号')
        self.unmarked_jump.setStyleSheet(
            'QPushButton{background:#FFFFFF;color:#92400E;border:1px solid #FCD34D;'
            'border-radius:5px;padding:0 10px;font-size:12px;font-weight:600;}'
            'QPushButton:hover{background:#FEF3C7;border-color:#F59E0B;}')
        self.unmarked_jump.clicked.connect(self.focus_first_unmarked)
        ub.addWidget(self.unmarked_jump, 0, Qt.AlignVCenter)
        self.unmarked_bar.hide()
        v.addWidget(self.unmarked_bar)

        self.table_stack = QtWidgets.QStackedWidget()
        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setObjectName('resultTable')
        self.table.setHorizontalHeaderLabels(
            ['', '#', '预览', '色单 / 面料 / 来源', '标准色号', '状态'])
        for col in (1, 2, 4, 5):
            item = self.table.horizontalHeaderItem(col)
            if item:
                item.setTextAlignment(Qt.AlignCenter)
        name_head = self.table.horizontalHeaderItem(3)
        if name_head:
            name_head.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.StrongFocus)
        self.table.setAlternatingRowColors(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.table.verticalHeader().setDefaultSectionSize(CTRL['row'])
        hh = self.table.horizontalHeader()
        hh.setFixedHeight(CTRL['tableHead'])
        hh.setHighlightSections(False)
        hh.setMinimumSectionSize(28)
        hh.setDefaultAlignment(Qt.AlignCenter)
        hh.setStretchLastSection(False)
        for col, w in ((0, 44), (1, 40), (2, 68), (4, 96), (5, 158)):
            self.table.setColumnWidth(col, w)
        hh.setSectionResizeMode(3, QtWidgets.QHeaderView.Stretch)
        self.table.currentCellChanged.connect(self.on_table_current)
        self.table.doubleClicked.connect(self.on_table_double)
        self.table_stack.addWidget(self.table)

        # 空态：简洁图标 + 标题 + 一行操作提示（不用大面积插画）
        empty = QtWidgets.QWidget()
        ev = QtWidgets.QVBoxLayout(empty)
        ev.setContentsMargins(SP['xl'], SP['xl'], SP['xl'], SP['xl'])
        ev.setSpacing(0)
        ev.addStretch(1)
        self.empty_icon = QtWidgets.QLabel()
        self.empty_icon.setObjectName('emptyIcon')
        self.empty_icon.setFixedSize(56, 56)
        self.empty_icon.setAlignment(Qt.AlignCenter)
        self.empty_icon.setPixmap(svg_pixmap('search', 26, PRIMARY))
        ev.addWidget(self.empty_icon, 0, Qt.AlignHCenter)
        ev.addSpacing(SP['lg'])
        self.empty_title = QtWidgets.QLabel('粘贴色单，开始匹配标准色')
        self.empty_title.setObjectName('emptyTitle')
        self.empty_title.setAlignment(Qt.AlignCenter)
        ev.addWidget(self.empty_title)
        ev.addSpacing(SP['sm'])
        self.empty_sub = QtWidgets.QLabel('每行一条色单，点左侧按钮开始。')
        self.empty_sub.setObjectName('emptySub')
        self.empty_sub.setWordWrap(True)
        self.empty_sub.setMaximumWidth(520)
        self.empty_sub.setMinimumWidth(360)
        self.empty_sub.setMinimumHeight(42)
        self.empty_sub.setAlignment(Qt.AlignCenter)
        ev.addWidget(self.empty_sub, 0, Qt.AlignHCenter)
        ev.addSpacing(SP['lg'])
        keyrow = QtWidgets.QWidget()
        kh = QtWidgets.QHBoxLayout(keyrow)
        kh.setContentsMargins(0, 0, 0, 0)
        kh.setSpacing(6)
        kh.addStretch(1)
        for cap, desc in (('Ctrl + V', '粘贴'), ('Ctrl + Enter', '查找')):
            c = QtWidgets.QLabel(cap)
            c.setObjectName('keyCap')
            c.setAlignment(Qt.AlignCenter)
            c.setFixedHeight(20)
            kh.addWidget(c, 0, Qt.AlignVCenter)
            d = QtWidgets.QLabel(desc)
            d.setObjectName('panelHint')
            kh.addWidget(d, 0, Qt.AlignVCenter)
            kh.addSpacing(SP['md'])
        kh.addStretch(1)
        ev.addWidget(keyrow)
        self.empty_keyrow = keyrow
        ev.addStretch(1)
        self.empty_wrap = empty
        self.table_stack.addWidget(empty)

        # 查询中状态页：显示真实进度（已用时 + 当前状态），避免界面像假死
        searching = QtWidgets.QWidget()
        sv = QtWidgets.QVBoxLayout(searching)
        sv.setContentsMargins(SP['xl'], SP['xl'], SP['xl'], SP['xl'])
        sv.setSpacing(0)
        sv.addStretch(1)
        s_icon = QtWidgets.QLabel()
        s_icon.setObjectName('emptyIcon')
        s_icon.setFixedSize(56, 56)
        s_icon.setAlignment(Qt.AlignCenter)
        s_icon.setPixmap(svg_pixmap('search', 26, PRIMARY))
        sv.addWidget(s_icon, 0, Qt.AlignHCenter)
        sv.addSpacing(SP['lg'])
        s_title = QtWidgets.QLabel('正在匹配标准色…')
        s_title.setObjectName('emptyTitle')
        s_title.setAlignment(Qt.AlignCenter)
        sv.addWidget(s_title)
        sv.addSpacing(SP['sm'])
        self.searching_sub = QtWidgets.QLabel('正在检索钉钉色库，请稍候…')
        self.searching_sub.setObjectName('emptySub')
        self.searching_sub.setAlignment(Qt.AlignCenter)
        sv.addWidget(self.searching_sub)
        sv.addSpacing(SP['lg'])
        self.searching_bar = QtWidgets.QProgressBar()
        self.searching_bar.setFixedSize(240, 4)
        self.searching_bar.setTextVisible(False)
        self.searching_bar.setRange(0, 0)
        sv.addWidget(self.searching_bar, 0, Qt.AlignHCenter)
        sv.addSpacing(SP['sm'])
        self.searching_time = QtWidgets.QLabel('已用时 0.0 秒')
        self.searching_time.setObjectName('panelHint')
        self.searching_time.setAlignment(Qt.AlignCenter)
        sv.addWidget(self.searching_time)
        sv.addStretch(1)
        self.searching_wrap = searching
        self.table_stack.addWidget(searching)
        self.table_stack.setCurrentWidget(empty)
        v.addWidget(self.table_stack, 1)
        return panel

# ---------------- Detail panel ----------------
    def _build_detail_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName('panelRight')
        panel.setMinimumWidth(MODE_SPEC['wide']['detail_min'])
        panel.setMaximumWidth(MODE_SPEC['wide']['detail_max'])
        panel.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                            QtWidgets.QSizePolicy.Expanding)
        self.detail_panel = panel
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(SP['lg'], 0, SP['lg'], SP['md'])
        v.setSpacing(SP['sm'])
        self._detail_v = v

        head = QtWidgets.QWidget()
        head.setFixedHeight(CTRL['panelHead'])
        hh = QtWidgets.QHBoxLayout(head)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(6)
        t = QtWidgets.QLabel('标准色详情')
        t.setObjectName('panelTitle')
        hh.addWidget(t, 0, Qt.AlignVCenter)
        self.d_seq = QtWidgets.QLabel('#—')
        self.d_seq.setStyleSheet(
            f'color:{FAINT};font-family:{FONT_MONO};font-size:12px;background:transparent;')
        hh.addWidget(self.d_seq, 0, Qt.AlignVCenter)
        hh.addStretch(1)
        self.d_engine = QtWidgets.QLabel('—')
        self.d_engine.setStyleSheet(
            f'color:{FAINT};font-size:12px;background:transparent;')
        hh.addWidget(self.d_engine, 0, Qt.AlignVCenter)
        self.fix_btn = QtWidgets.QPushButton('改条件')
        self.fix_btn.setObjectName('linkBtn')
        self.fix_btn.setFixedHeight(26)
        self.fix_btn.setCursor(Qt.PointingHandCursor)
        self.fix_btn.setToolTip('定位到色单对应行，修改后重新查询')
        self.fix_btn.setEnabled(False)
        self.fix_btn.clicked.connect(self.focus_edit_current_line)
        self.fix_btn.clicked.connect(self.open_fix_search)
        hh.addWidget(self.fix_btn, 0, Qt.AlignVCenter)
        self.detail_close_btn = self._icon_button('x', '收起标准色详情', 28, 16)
        self.detail_close_btn.clicked.connect(lambda: self.toggle_detail(False))
        hh.addWidget(self.detail_close_btn, 0, Qt.AlignVCenter)
        v.addWidget(head)

        self.detail_scroll = QtWidgets.QScrollArea()
        self.detail_scroll.setWidgetResizable(True)
        self.detail_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.detail_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        inner = QtWidgets.QWidget()
        inner.setStyleSheet('background:transparent;')
        self.detail_inner = inner
        iv = QtWidgets.QVBoxLayout(inner)
        iv.setContentsMargins(0, SP['sm'], 2, SP['sm'])
        iv.setSpacing(0)
        self._detail_iv = iv
        self.detail_scroll.setWidget(inner)
        v.addWidget(self.detail_scroll, 1)

        # ---- 详情空态：没有任何记录可看时只留一句话，不摆空徽标/空证据/空候选 ----
        self.detail_empty = QtWidgets.QWidget()
        de = QtWidgets.QVBoxLayout(self.detail_empty)
        de.setContentsMargins(SP['xl'], SP['xl'], SP['xl'], SP['xl'])
        de.setSpacing(0)
        de.addStretch(1)
        de_icon = QtWidgets.QLabel()
        de_icon.setObjectName('emptyIcon')
        de_icon.setFixedSize(56, 56)
        de_icon.setAlignment(Qt.AlignCenter)
        de_icon.setPixmap(svg_pixmap('panel', 24, PRIMARY))
        de.addWidget(de_icon, 0, Qt.AlignHCenter)
        de.addSpacing(SP['lg'])
        de_title = QtWidgets.QLabel('还没有选中结果')
        de_title.setObjectName('emptyTitle')
        de_title.setAlignment(Qt.AlignCenter)
        de.addWidget(de_title)
        de.addSpacing(SP['sm'])
        de_sub = QtWidgets.QLabel('点左侧结果表中的任意一行，这里显示色号、厂家与标准色大图。')
        de_sub.setObjectName('emptySub')
        de_sub.setWordWrap(True)
        de_sub.setAlignment(Qt.AlignCenter)
        de.addWidget(de_sub)
        de.addStretch(1)
        self.detail_empty.hide()
        v.addWidget(self.detail_empty, 1)

        # ---- 标准色大图（不做任何滤镜/蒙版/覆盖，只等比缩放）----
        box = QtWidgets.QFrame()
        box.setObjectName('previewBox')
        box.setFixedHeight(220)
        self.d_preview_box = box
        bl = QtWidgets.QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        self.d_preview = ClickLabel('选择一行查看大图')
        self.d_preview.setAlignment(Qt.AlignCenter)
        self.d_preview.setStyleSheet(
            f'color:{FAINT};font-size:12px;background:transparent;border:none;')
        self.d_preview.setCursor(Qt.PointingHandCursor)
        self.d_preview.setToolTip('点击打开大图预览')
        self.d_preview.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                     QtWidgets.QSizePolicy.Expanding)
        self.d_preview.clicked.connect(self.open_detail_preview)
        bl.addWidget(self.d_preview)
        iv.addWidget(box)
        iv.addSpacing(SP['md'])

        # ---- 核心信息 ----
        self.d_title = QtWidgets.QLabel('未选择记录')
        self.d_title.setObjectName('detailTitle')
        self.d_title.setWordWrap(True)
        self.d_title.setMaximumHeight(46)
        iv.addWidget(self.d_title)

        code_row = QtWidgets.QHBoxLayout()
        code_row.setContentsMargins(0, 4, 0, 0)
        code_row.setSpacing(SP['sm'])
        self.d_code = QtWidgets.QLabel('—')
        self.d_code.setObjectName('detailCode')
        self.d_code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.d_code.setMinimumWidth(0)
        self.d_code.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                  QtWidgets.QSizePolicy.Preferred)
        code_row.addWidget(self.d_code, 1, Qt.AlignBaseline)
        self.d_color = QtWidgets.QLabel('')
        self.d_color.setObjectName('detailColorName')
        self.d_color.setMinimumWidth(0)
        self.d_color.setSizePolicy(QtWidgets.QSizePolicy.Minimum,
                                   QtWidgets.QSizePolicy.Preferred)
        code_row.addWidget(self.d_color, 0, Qt.AlignBaseline)
        iv.addLayout(code_row)

        status_row = QtWidgets.QHBoxLayout()
        status_row.setContentsMargins(0, 6, 0, 0)
        status_row.setSpacing(SP['sm'])
        self.d_status = StatusBadge()
        status_row.addWidget(self.d_status, 0, Qt.AlignVCenter)
        self.d_engine_note = QtWidgets.QLabel('')
        self.d_engine_note.setObjectName('engineNote')
        self.d_engine_note.setWordWrap(True)
        status_row.addWidget(self.d_engine_note, 1, Qt.AlignVCenter)
        self.d_cand_open = QtWidgets.QPushButton('全部候选')
        self.d_cand_open.setObjectName('candMore')
        self.d_cand_open.setFixedHeight(28)
        self.d_cand_open.setCursor(Qt.PointingHandCursor)
        self.d_cand_open.setToolTip('打开独立候选抽屉，可滚轮逐条核对')
        self.d_cand_open.clicked.connect(self.show_candidates)
        self.d_cand_open.hide()
        status_row.addWidget(self.d_cand_open, 0, Qt.AlignVCenter)
        iv.addLayout(status_row)

        self.d_unmarked_tip = QtWidgets.QLabel()
        self.d_unmarked_tip.setWordWrap(True)
        self.d_unmarked_tip.setTextFormat(Qt.RichText)
        self.d_unmarked_tip.setStyleSheet(
            'color:#92400E;font-size:12px;background:#FFFBEB;'
            'border:1px solid #FDE68A;border-radius:6px;padding:8px 10px;')
        self.d_unmarked_tip.hide()
        iv.addSpacing(SP['sm'])
        iv.addWidget(self.d_unmarked_tip)

        # ---- 匹配证据（可折叠，默认收起；摘要常显）----
        self.ev_head = QtWidgets.QWidget()
        eh = QtWidgets.QHBoxLayout(self.ev_head)
        eh.setContentsMargins(0, SP['md'], 0, 0)
        eh.setSpacing(6)
        self.ev_toggle = QtWidgets.QToolButton()
        self.ev_toggle.setObjectName('sectionToggle')
        self.ev_toggle.setCheckable(True)
        self.ev_toggle.setChecked(False)
        self.ev_toggle.setText('▸  匹配证据')
        self.ev_toggle.setCursor(Qt.PointingHandCursor)
        self.ev_toggle.setFixedHeight(28)
        self.ev_toggle.setToolTip('展开 / 收起匹配证据')
        self.ev_toggle.clicked.connect(lambda: self.toggle_evidence())
        eh.addWidget(self.ev_toggle, 0, Qt.AlignVCenter)
        self.ev_summary = ElideLabel('—')
        self.ev_summary.setObjectName('engineNote')
        self.ev_summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.ev_summary.setMinimumWidth(0)
        self.ev_summary.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                      QtWidgets.QSizePolicy.Preferred)
        eh.addWidget(self.ev_summary, 1, Qt.AlignVCenter)
        iv.addWidget(self.ev_head)

        self.ev_body = QtWidgets.QWidget()
        evb = QtWidgets.QVBoxLayout(self.ev_body)
        evb.setContentsMargins(0, 4, 0, 0)
        evb.setSpacing(0)
        self.d_ev = {}
        for key, title in (('maker', '厂家身份'), ('fabric', '面料身份'),
                           ('std', '标准色号'), ('color', '颜色证据')):
            rowf = QtWidgets.QFrame()
            rowf.setObjectName('evidenceRow')
            rowf.setFixedHeight(32)
            rh = QtWidgets.QHBoxLayout(rowf)
            rh.setContentsMargins(0, 0, 0, 0)
            rh.setSpacing(SP['sm'])
            k = QtWidgets.QLabel(title)
            k.setObjectName('evidenceKey')
            k.setFixedWidth(58)
            rh.addWidget(k, 0, Qt.AlignVCenter)
            val = ElideLabel('—')
            val.setObjectName('evidenceVal')
            val.setMinimumWidth(0)
            rh.addWidget(val, 1, Qt.AlignVCenter)
            state = QtWidgets.QLabel('—')
            state.setObjectName('evidenceState')
            state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            state.setMinimumWidth(40)
            rh.addWidget(state, 0, Qt.AlignVCenter)
            evb.addWidget(rowf)
            self.d_ev[key] = (val, state)
        self.ev_body.hide()
        iv.addWidget(self.ev_body)

        self.d_meta_code = QtWidgets.QLabel('—')
        self.d_meta_sku = QtWidgets.QLabel('—')
        self.d_meta_code.hide()
        self.d_meta_sku.hide()

        meta_row = QtWidgets.QHBoxLayout()
        meta_row.setContentsMargins(0, SP['md'], 0, 0)
        meta_row.setSpacing(SP['sm'])
        self.d_fname = QtWidgets.QLabel('—')
        self.d_fname.setObjectName('detailFile')
        self.d_fname.setWordWrap(False)
        self.d_fname.setMinimumWidth(0)
        self.d_fname.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                   QtWidgets.QSizePolicy.Preferred)
        meta_row.addWidget(self.d_fname, 1, Qt.AlignVCenter)
        self.d_dir = QtWidgets.QLabel('—')
        self.d_dir.setObjectName('detailFile')
        self.d_dir.setWordWrap(False)
        self.d_dir.setMaximumWidth(120)
        self.d_dir.setAlignment(Qt.AlignRight)
        meta_row.addWidget(self.d_dir, 0, Qt.AlignVCenter)
        iv.addLayout(meta_row)

        self.d_source = QtWidgets.QLabel('—')
        self.d_source.setObjectName('engineNote')
        self.d_source.setWordWrap(True)
        self.d_source.setMinimumWidth(0)
        self.d_source.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                    QtWidgets.QSizePolicy.Preferred)
        iv.addSpacing(2)
        iv.addWidget(self.d_source)
        self.d_file = QtWidgets.QLabel('—')
        self.d_file.hide()

        # ---- 候选（唯一候选给摘要卡；多候选进独立滚动区域，不挤压主图/证据）----
        self.cand_section = QtWidgets.QWidget()
        cs = QtWidgets.QVBoxLayout(self.cand_section)
        cs.setContentsMargins(0, SP['md'], 0, 0)
        cs.setSpacing(6)
        self.cand_title = QtWidgets.QLabel('首选候选')
        self.cand_title.setObjectName('sectionLabel')
        cs.addWidget(self.cand_title)
        cand = QtWidgets.QFrame()
        cand.setStyleSheet(
            'QFrame{background:#F7F8FA;border:1px solid #F1F1F3;border-radius:6px;}')
        ch = QtWidgets.QHBoxLayout(cand)
        ch.setContentsMargins(10, 8, 10, 8)
        ch.setSpacing(SP['sm'])
        self.cand_thumb = QtWidgets.QLabel()
        self.cand_thumb.setFixedSize(40, 48)
        self.cand_thumb.setAlignment(Qt.AlignCenter)
        self.cand_thumb.setStyleSheet(
            'background:#FFFFFF;border:1px solid #E4E4E7;border-radius:4px;')
        ch.addWidget(self.cand_thumb, 0, Qt.AlignVCenter)
        cv = QtWidgets.QVBoxLayout()
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(2)
        self.cand_name = ElideLabel('—')
        self.cand_name.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.cand_name.setStyleSheet(
            f'color:{TEXT};font-size:13px;font-weight:600;background:transparent;')
        self.cand_name.setWordWrap(False)
        cv.addWidget(self.cand_name)
        self.cand_meta = ElideLabel('—')
        self.cand_meta.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.cand_meta.setStyleSheet(
            f'color:{MUTED};font-size:12px;background:transparent;')
        self.cand_meta.setWordWrap(False)
        cv.addWidget(self.cand_meta)
        ch.addLayout(cv, 1)
        self.cand_more_btn = QtWidgets.QPushButton('候选')
        self.cand_more_btn.setObjectName('candMore')
        self.cand_more_btn.setFixedHeight(28)
        self.cand_more_btn.setCursor(Qt.PointingHandCursor)
        self.cand_more_btn.setToolTip('打开独立候选抽屉，逐张核对')
        self.cand_more_btn.clicked.connect(self.show_candidates)
        ch.addWidget(self.cand_more_btn, 0, Qt.AlignVCenter)
        cs.addWidget(cand)

        self.cand_list = CandidateList()
        # 5 行 × 32px：整数行高，滚动时不会露出半条被裁切的候选
        self.cand_list.setFixedHeight(32 * 5)
        self.cand_list.itemClicked.connect(self.on_candidate_pick)
        self.cand_list.hide()
        cs.addWidget(self.cand_list)
        iv.addWidget(self.cand_section)

        btns = QtWidgets.QHBoxLayout()
        btns.setContentsMargins(0, SP['sm'], 0, 0)
        btns.setSpacing(SP['xs'])
        self.prev_btn = self._icon_button('chevron-left', '上一行（↑）', 32, 16)
        self.prev_btn.clicked.connect(lambda: self.step_row(-1))
        btns.addWidget(self.prev_btn)
        self.next_btn = self._icon_button('chevron-right', '下一行（↓）', 32, 16)
        self.next_btn.clicked.connect(lambda: self.step_row(1))
        btns.addWidget(self.next_btn)
        self.d_score = ElideLabel('')
        self.d_score.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.d_score.setStyleSheet(
            f'color:{FAINT};font-size:12px;background:transparent;')
        self.d_score.setMinimumWidth(0)
        btns.addWidget(self.d_score, 1, Qt.AlignVCenter)
        self.lib_btn = QtWidgets.QPushButton('色库比对')
        self.lib_btn.setObjectName('ghost')
        self.lib_btn.setFixedHeight(28)
        self.lib_btn.setCursor(Qt.PointingHandCursor)
        self.lib_btn.setToolTip('打开钉钉产品标准色库对应分表，并尝试定位当前色号')
        self.lib_btn.clicked.connect(lambda: self.open_color_library())
        self.lib_btn.setEnabled(False)
        btns.addWidget(self.lib_btn, 0, Qt.AlignVCenter)
        iv.addLayout(btns)
        iv.addStretch(1)
        return panel

    def toggle_evidence(self, checked=None):
        if checked is None:
            checked = not self._ev_expanded
        self._ev_expanded = bool(checked)
        self.ev_toggle.setChecked(self._ev_expanded)
        self.ev_toggle.setText('▾  匹配证据' if self._ev_expanded else '▸  匹配证据')
        self.ev_body.setVisible(self._ev_expanded)

    # ---------------- Footer / status ----------------
    def _build_footer(self):
        foot = QtWidgets.QFrame()
        foot.setObjectName('footer')
        foot.setFixedHeight(CTRL['footer'])
        self.footer = foot
        h = QtWidgets.QHBoxLayout(foot)
        h.setContentsMargins(SP['lg'], 0, SP['lg'], 0)
        h.setSpacing(SP['sm'])
        self._footer_lay = h
        lab = QtWidgets.QLabel('保存到')
        lab.setObjectName('sectionLabel')
        h.addWidget(lab, 0, Qt.AlignVCenter)

        self.dest_edit = QtWidgets.QLineEdit()
        self.dest_edit.setObjectName('destEdit')
        self.dest_edit.setPlaceholderText('选择本地文件夹，例如 D:\\标准色打包')
        self.dest_edit.setFixedHeight(CTRL['input'])
        self.dest_edit.setMinimumWidth(80)
        self.dest_edit.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                     QtWidgets.QSizePolicy.Fixed)
        self.dest_edit.setClearButtonEnabled(True)
        self.dest_edit.textChanged.connect(
            lambda t: self.dest_edit.setToolTip(t or '保存目录：尚未选择'))
        h.addWidget(self.dest_edit, 1)

        self.browse_btn = QtWidgets.QPushButton('更改')
        self.browse_btn.setObjectName('secondary')
        self.browse_btn.setFixedHeight(CTRL['input'])
        self.browse_btn.setCursor(Qt.PointingHandCursor)
        self.browse_btn.setIcon(svg_icon('folder'))
        self.browse_btn.setIconSize(QtCore.QSize(ICON['sm'], ICON['sm']))
        self.browse_btn.setToolTip('更换保存目录')
        self.browse_btn.clicked.connect(self.pick_dest)
        h.addWidget(self.browse_btn, 0, Qt.AlignVCenter)

        self.manifest_chk = base.CheckMark()
        self.manifest_chk.setObjectName('footerCheck')
        self.manifest_chk.setChecked(True)
        self.manifest_chk.setFixedSize(20, 20)
        self.manifest_chk.setToolTip('复制完成后生成「标准色清单.csv」')
        h.addWidget(self.manifest_chk, 0, Qt.AlignVCenter)
        self.mlab = QtWidgets.QLabel('清单 CSV')
        self.mlab.setObjectName('meta')
        h.addWidget(self.mlab, 0, Qt.AlignVCenter)

        h.addSpacing(SP['xs'])
        self.copy_btn = QtWidgets.QPushButton('复制已选 0')
        self.copy_btn.setObjectName('primary')
        self.copy_btn.setFixedHeight(CTRL['btnPrimary'])
        self.copy_btn.setMinimumWidth(148)
        self.copy_btn.setSizePolicy(QtWidgets.QSizePolicy.Minimum,
                                    QtWidgets.QSizePolicy.Fixed)
        self.copy_btn.setEnabled(False)
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.setIcon(svg_icon('copy', '#FFFFFF'))
        self.copy_btn.setIconSize(QtCore.QSize(ICON['sm'], ICON['sm']))
        self.copy_btn.setToolTip('把已勾选的标准色原图复制到保存目录')
        self.copy_btn.clicked.connect(self.do_copy)
        h.addWidget(self.copy_btn, 0, Qt.AlignVCenter)
        return foot

    def _build_sync_banner(self):
        bar = QtWidgets.QFrame()
        bar.setObjectName('syncBanner')
        bar.setFixedHeight(40)
        bar.hide()
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(SP['lg'], 0, SP['lg'], 0)
        h.setSpacing(SP['sm'])
        ic = QtWidgets.QLabel()
        ic.setFixedSize(16, 16)
        ic.setPixmap(svg_pixmap('alert', 16, WARN))
        ic.setStyleSheet('background:transparent;')
        h.addWidget(ic, 0, Qt.AlignVCenter)
        self.sync_banner_text = QtWidgets.QLabel('图片下载被拦截，缩略图可能无法显示')
        self.sync_banner_text.setObjectName('syncBannerText')
        h.addWidget(self.sync_banner_text, 0, Qt.AlignVCenter)
        self.sync_banner_hint = QtWidgets.QLabel('· 重新同步钉钉后恢复')
        self.sync_banner_hint.setObjectName('engineNote')
        h.addWidget(self.sync_banner_hint, 0, Qt.AlignVCenter)
        h.addStretch(1)
        btn = QtWidgets.QPushButton('重新同步钉钉')
        btn.setObjectName('syncBannerBtn')
        btn.setFixedHeight(28)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self.sync_dingtalk)
        h.addWidget(btn, 0, Qt.AlignVCenter)
        return bar

    def _build_statusbar(self):
        bar = QtWidgets.QFrame()
        bar.setObjectName('statusbar')
        bar.setFixedHeight(CTRL['statusbar'])
        self.statusbar_w = bar
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(SP['lg'], 0, SP['lg'], 0)
        h.setSpacing(SP['md'])
        self.status = QtWidgets.QLabel('等待输入色单')
        self.status.setObjectName('statusText')
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                  QtWidgets.QSizePolicy.Preferred)
        h.addWidget(self.status, 1)
        self.prog = QtWidgets.QProgressBar()
        self.prog.setFixedSize(120, 4)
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
        h.addWidget(self.status_right, 0, Qt.AlignVCenter)
        return bar

    # ---------------- Table rows ----------------
    def _clear_rows(self):
        self.table.clearContents()
        self.table.setRowCount(0)
        self.rows = []

    def _make_row(self, i, row):
        self.table.setRowCount(i + 1)
        self.table.setRowHeight(i, self._spec()['row'])
        for c in range(6):
            item = QtWidgets.QTableWidgetItem('')
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(i, c, item)
        host = QtWidgets.QWidget()
        host.setStyleSheet('background:transparent;')
        hl = QtWidgets.QHBoxLayout(host)
        hl.setContentsMargins(8, 0, 0, 0)
        chk = base.CheckMark()
        if getattr(row, 'engine_mode', 'legacy') == 'v2':
            auto = bool(row.cands) and row.v2_auto_selected
        else:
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
        num.setStyleSheet(f'color:{FAINT};font-family:{FONT_MONO};font-size:11px;')
        self.table.setCellWidget(i, 1, num)

        thumb = ClickLabel()
        tw, th_ = self._spec()['thumb_px']
        thumb.setFixedSize(tw, th_)
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setCursor(Qt.PointingHandCursor)
        thumb.setToolTip('点击查看大图')
        thumb.clicked.connect(lambda r=row: self.open_preview_for(r))
        wrap = QtWidgets.QWidget()
        wrap.setStyleSheet('background:transparent;')
        wl = QtWidgets.QHBoxLayout(wrap)
        wl.setContentsMargins(2, 5, 4, 5)
        wl.addWidget(thumb)
        self.table.setCellWidget(i, 2, wrap)

        text_host = QtWidgets.QWidget()
        text_host.setStyleSheet('background:transparent;')
        tv = QtWidgets.QVBoxLayout(text_host)
        tv.setContentsMargins(0, 8, 8, 8)
        tv.setSpacing(1)
        title = ElideLabel()
        title.setStyleSheet(
            f'color:{TEXT};font-size:13px;font-weight:600;background:transparent;')
        tv.addWidget(title)
        sub = ElideLabel()
        sub.setStyleSheet(f'color:{MUTED};font-size:12px;background:transparent;')
        tv.addWidget(sub)
        self.table.setCellWidget(i, 3, text_host)

        code_host = QtWidgets.QWidget()
        code_host.setStyleSheet('background:transparent;')
        cv = QtWidgets.QHBoxLayout(code_host)
        cv.setContentsMargins(4, 4, 4, 4)
        cv.setSpacing(0)
        code = QtWidgets.QLabel()
        code.setAlignment(Qt.AlignCenter)
        code.setWordWrap(True)
        code.setTextFormat(Qt.PlainText)
        code.setMinimumWidth(0)
        code.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Expanding)
        cv.addWidget(code, 1, Qt.AlignCenter)
        self.table.setCellWidget(i, 4, code_host)

        status = StatusCell()
        self.table.setCellWidget(i, 5, status)

        row.widgets = dict(chk=chk, thumb=thumb, title=title, sub=sub, code=code,
                           status=status)
        self.fill_row(row)

    def _thumb_pixmap(self, path, w=None, h=None):
        if not path:
            return None
        pm = QtGui.QPixmap(path)
        if pm.isNull():
            return None
        if w is None or h is None:
            sw, sh = self._spec().get('thumb_px', (44, 50))
            w = w or sw
            h = h or sh
        return pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def _code_style(self, tone):
        base_f = f'font-family:{FONT_MONO};font-size:12px;font-weight:600;'
        if tone == 'success':
            return (f'color:{SUCCESS};{base_f}'
                    'background:#ECFDF5;border:1px solid #A7F3D0;border-radius:4px;padding:2px 6px;')
        if tone == 'warn':
            return (f'color:{WARN};{base_f}'
                    'background:#FFFBEB;border:1px solid #FDE68A;border-radius:4px;padding:2px 6px;')
        if tone == 'danger':
            return (f'color:{DANGER};{base_f}'
                    'background:#FEF2F2;border:1px solid #FECACA;border-radius:4px;padding:2px 6px;')
        return (f'color:{MUTED};font-family:{FONT_MONO};font-size:12px;'
                'background:transparent;')

    def fill_row(self, row):
        w = row.widgets
        if not w:
            return
        rec = row.current
        w['title'].setText(row.req.display)
        w['title'].setToolTip(row.req.display)
        engine_v2 = getattr(row, 'engine_mode', 'legacy') == 'v2'
        is_dd = bool(rec) and rec.get('src') == 'dd'
        test_std = is_dd and core.is_test_table_standard(rec, row.req)
        is_std = is_dd and core.is_standard_record(rec)
        mismatch = is_dd and same_code_color_mismatch(rec, row.req)
        unmarked = is_dd and not is_std and std_unmarked_evidence(rec, row.req)
        n = len(row.cands)

        if rec:
            product = (rec.get('_product') or core.product_label(rec) or '').strip()
            maker = (core.record_maker(rec) or '').strip()
            fabric_name = (core.record_fabric_name(rec) or '').strip()
            parts = []
            if product:
                parts.append(product)
            if maker:
                parts.append(maker)
            if fabric_name and fabric_name != product:
                parts.append(fabric_name)
            source = (short_sheet(rec.get('sheet') or '') if is_dd else '共享盘') or ''
            if source:
                parts.append(source)
            if parts:
                w['sub'].setText(' · '.join(parts))
            else:
                w['sub'].setText('品名 未标 · 见图片记录')
            w['sub'].setToolTip(
                '\n'.join([
                    f'色单：{row.req.raw}',
                    f'品名：{product or "未标"}',
                    f'厂家：{maker or "未标"}',
                    f'面料：{fabric_name or "未标"}',
                    f'来源：{"钉钉 · " + (short_sheet(rec.get("sheet") or "") or "色库") if is_dd else "共享盘"}',
                    f'文件：{rec.get("fname") or ""}',
                ]))
        else:
            name_txt = (getattr(row.req, 'fabric_name', '') or
                        row.req.code or row.req.brand or '').strip()
            w['sub'].setText(
                f'品名 {name_txt or "—"} · '
                + ('测试表无（严格）' if self.test_only_chk.isChecked() else '未找到标准卡'))
            w['sub'].setToolTip(
                f'色单：{row.req.raw}\n'
                f'色单面料品名：{name_txt or "未识别"}\n'
                + ('严格模式只查测试表，不跨表。\n' if self.test_only_chk.isChecked()
                   else '已按兜底规则查过其他表，仍没有可用标准色。'))

        std = std_label_for(row.req) or '—'
        # 长标准色号（如 C297&AC014&AC242）不在窄列里硬裁；
        # 在 & 后插入零宽空格，让 QLabel 按色号边界换行，完整内容仍保留。
        display_std = std.replace('&', '&\u200b') if len(std) > 14 else std
        w['code'].setText(display_std or '—')
        w['code'].setToolTip(
            f'{std or "—"}\n{row.req.raw}\n'
            + (f'记录：{rec.get("fname") or ""}' if rec else '无匹配图'))

        if not rec:
            w['thumb'].setPixmap(QtGui.QPixmap())
            w['thumb'].setText('无图')
            w['thumb'].setStyleSheet(
                f'background:#F7F8FA;border:1px solid {BORDER_SOFT};border-radius:4px;'
                f'color:{FAINT};font-size:11px;')
            w['code'].setStyleSheet(self._code_style('danger' if engine_v2 else 'muted'))
            if engine_v2:
                meta = v2_status_meta(row.v2_status, row.v2_reason_codes)
                label, tone, _, reason = meta
                sub = f'{n} 候选' if n else '严格模式'
                if current_ui_mode() == 'user':
                    w['status'].set_state('暂无标准色', 'muted', '色库无此颜色')
                    w['status'].setToolTip(
                        f'暂无标准色 · 当前查询范围里没有这条色卡的记录\n{row.req.raw}\n'
                        + ('严格模式只查测试表。' if self.test_only_chk.isChecked()
                           else '钉钉/共享盘均未匹配。'))
                else:
                    w['status'].set_state(label, tone, sub)
                    w['status'].setToolTip(
                        f'{label} · {reason}\n{row.req.raw}\n'
                        + ('严格模式只查测试表。' if self.test_only_chk.isChecked()
                           else '钉钉/共享盘均未匹配。'))
            else:
                w['status'].set_state(
                    '未找到', 'danger',
                    '严格模式' if self.test_only_chk.isChecked() else '无匹配图')
                w['status'].setToolTip(
                    f'未找到\n{row.req.raw}\n'
                    + ('严格模式只查测试表。' if self.test_only_chk.isChecked()
                       else '钉钉/共享盘均未匹配。'))
            return

        # 普通用户模式：只有能用的行才显示图。「请选择色卡」显示颜色相符的标准色原图，
        # 「暂无标准色」一律留空，避免产品成图或异色卡被当成可用标准色。
        disp_rec = rec
        if current_ui_mode() != 'dev':
            b = biz_bucket(row)
            if b == 'choose':
                disp_rec = next(
                    (r for _, r in row.cands
                     if has_std_image(r)
                     and (rec_color_score(r, row.req) or 0) >= 95), None)
            elif b == 'none':
                disp_rec = None
        pm = self._thumb_pixmap((disp_rec or {}).get('thumb') or (disp_rec or {}).get('path')) \
            if disp_rec else None
        if pm is None:
            w['thumb'].setPixmap(QtGui.QPixmap())
            w['thumb'].setText('无标准图' if disp_rec is None else '读取失败')
            w['thumb'].setStyleSheet(
                f'background:#F7F8FA;border:1px solid {BORDER_SOFT};border-radius:4px;'
                f'color:{FAINT};font-size:10px;')
        else:
            w['thumb'].setText('')
            w['thumb'].setPixmap(pm)
            w['thumb'].setStyleSheet(
                'background:#F7F8FA;border:1px solid #F1F1F3;border-radius:4px;')

        if engine_v2:
            if current_ui_mode() == 'user':
                bucket, blabel, btone, bsub, bhint = biz_status(row)
                w['status'].set_state(blabel, btone, bsub)
                w['status'].setToolTip(f'{blabel} · {bhint}\n{row.req.raw}')
                w['status'].set_click(
                    (lambda r=row: self.open_candidate_for(r))
                    if (bucket != 'direct' and len(row.cands) > 0) else None)
                w['code'].setStyleSheet(self._code_style(btone))
            else:
                meta = v2_status_meta(row.v2_status, row.v2_reason_codes)
                label, tone, _, reason = meta
                sub = f'{n} 候选' if n > 1 else '1 候选'
                w['status'].set_state(label, tone, sub)
                w['status'].setToolTip(
                    f'{label} · {reason}\n'
                    f'{row.req.raw}\n'
                    f'引擎：V4 本地测试 · {n} 个候选\n'
                    + ('颜色缺失补偿关闭' if tone == 'warn' else ''))
                w['status'].set_click(None)
                w['code'].setStyleSheet(self._code_style(tone))
        else:
            if is_std and not mismatch:
                w['status'].set_state('标准色', 'success', f'{n} 候选' if n > 1 else '')
                w['status'].setToolTip('旧引擎判定：钉钉已勾选标准色，且色号/颜色一致')
                w['code'].setStyleSheet(self._code_style('success'))
            elif mismatch:
                w['status'].set_state('同码异色', 'warn', f'{n} 候选')
                w['status'].setToolTip(
                    '表里有这个色号，但没有当前颜色的图；候选颜色和色单不一致。')
                w['code'].setStyleSheet(self._code_style('warn'))
            elif unmarked:
                w['status'].set_state('表内未标', 'warn', f'{n} 候选')
                w['status'].setToolTip(
                    '表里已有同色图并写着该标准色号，但钉钉表没有勾选「标准色」。')
                w['code'].setStyleSheet(self._code_style('warn'))
            elif is_dd:
                w['status'].set_state('无标准色', 'muted', f'{n} 候选' if n > 1 else '')
                w['status'].setToolTip('钉钉记录未勾选标准色；按旧引擎展示。')
                w['code'].setStyleSheet(self._code_style('muted'))
            else:
                w['status'].set_state('共享盘', 'muted', '只读兜底')
                w['status'].setToolTip('共享盘只读兜底记录，不是钉钉标准色。')
                w['code'].setStyleSheet(self._code_style('muted'))
        if test_std:
            w['status'].setToolTip(w['status'].toolTip() + '\n测试表标准色卡')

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
            # 宽屏/标准：详情停靠时随行刷新；紧凑/小窗：不自动弹抽屉，由「详情」按钮打开
            if getattr(self, '_detail_open', False):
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

    def open_candidate_for(self, row):
        """用户模式：点状态列 → 定位该行 → 打开详情 + 候选抽屉，一步进入选择。"""
        try:
            i = self.rows.index(row)
            self.table.setCurrentCell(i, 3)
            self._paint_row_selection()
        except Exception:
            pass
        if not getattr(self, '_detail_open', False):
            self._apply_detail(True)
        self.refresh_detail()
        if len(getattr(row, 'cands', []) or []) > 1:
            if self._candidate_drawer is None:
                self._candidate_drawer = CandidateDrawer(self)
            self._candidate_drawer.show_for(row)

    # ---------------- Preview 4：模式切换 ----------------
    def apply_ui_mode(self, initial=False):
        """普通用户模式隐藏技术信息；开发者模式全量展示。切换即时生效。"""
        dev = current_ui_mode() == 'dev'
        pairs = (
            ('engine_chip', dev),
            ('review_btn', dev),
            ('sample_btn', dev),
            ('plugin_refresh_btn', dev),
            ('plugin_detail_lbl', dev),
            # 钉钉连接状态 / 手动同步：普通用户不需要判断数据源是否在线，
            # 色库更新时间只在设置里出现一次，避免"连接状态"变成使用负担。
            ('conn_dot', dev),
            ('conn_text', dev),
            ('sync_btn', dev),
            # 「已命中 3/4」是引擎口径；用户模式下数量已经在筛选按钮上。
            ('hit_chip', dev),
            # 重建索引是维护动作，普通用户不需要也不应该误触。
            ('rebuild_btn', dev),
            # 示例按钮、快捷键提示、范围冗余说明：普通用户主流程不需要。
            ('input_aux_row', dev),
            ('scope_brief', dev),
            # 空态不摆快捷键说明，少一层噪音。
            ('empty_keyrow', dev),
        )
        only = getattr(self, 'only_auto_btn', None)
        if only is not None:
            only.setText('只选精确' if dev else '只选可直接使用的')
        for name, visible in pairs:
            w = getattr(self, name, None)
            if w is not None:
                w.setVisible(bool(visible))
        labels = (('all', '全部'), ('exact', '可直接使用' if not dev else '精确'),
                  ('pending', '请选择色卡' if not dev else '待核对'),
                  ('missing', '暂无标准色' if not dev else '缺失'))
        for key, text in labels:
            btn = self._filter_buttons.get(key)
            if btn is not None:
                btn.setText(text)
        chk = getattr(self, 'dev_mode_chk', None)
        if chk is not None:
            chk.blockSignals(True)
            chk.setChecked(dev)
            chk.blockSignals(False)
        title = getattr(self, 'plugin_card_title', None)
        if title is not None:
            title.setText('数据增强 · 插件索引' if dev else '色库数据')
        # 下载健康指示灯：dev 常显；user 只在异常时显示（见 set_download_state）。
        chip = getattr(self, 'download_chip', None)
        if chip is not None and dev:
            chip.setVisible(True)
        self._refresh_plugin_card()
        for row in self.rows:
            self.fill_row(row)
        self.set_filter(getattr(self, 'filter_mode', 'all'))
        self.update_selection()
        if self.rows:
            self.refresh_detail(keep_candidate=True)
        if not initial:
            self.set_info('已切换到开发者模式' if dev else '已切换到普通用户模式')
            self.update_selection()

    def on_mode_toggle(self, checked):
        save_ui_mode('dev' if checked else 'user')
        self.apply_ui_mode()

    def open_detail_preview(self):
        row = self.current_row()
        if row and row.current:
            self.open_preview_for(row)

    # ---------------- Detail refresh ----------------
    def _set_evidence(self, key, value, state, tone='muted'):
        if key not in getattr(self, 'd_ev', {}):
            return
        val, lab = self.d_ev[key]
        value = (value or '—').strip() or '—'
        val.setText(value)
        val.setToolTip(value)
        color = {'success': SUCCESS, 'warn': WARN, 'danger': DANGER}.get(tone, MUTED)
        lab.setText(state)
        lab.setStyleSheet(
            f'color:{color};font-size:12px;font-weight:600;background:transparent;')

    def _detail_alert(self, html, tone='warn'):
        if not html:
            self.d_unmarked_tip.hide()
            return
        if tone == 'danger':
            self.d_unmarked_tip.setStyleSheet(
                f'color:{DANGER};font-size:12px;background:{DANGER_SOFT};'
                f'border:1px solid {DANGER_BORDER};border-radius:6px;padding:8px 10px;')
        else:
            self.d_unmarked_tip.setStyleSheet(
                'color:#92400E;font-size:12px;background:#FFFBEB;'
                'border:1px solid #FDE68A;border-radius:6px;padding:8px 10px;')
        self.d_unmarked_tip.setText(html)
        self.d_unmarked_tip.show()

    def focus_edit_current_line(self):
        idx = self.table.currentRow()
        if idx < 0 or not self.editor.toPlainText().strip():
            return
        block = self.editor.document().findBlockByNumber(idx)
        if not block.isValid():
            return
        cur = QtGui.QTextCursor(block)
        cur.select(QtGui.QTextCursor.LineUnderCursor)
        self.editor.setTextCursor(cur)
        self.editor.setFocus(Qt.OtherFocusReason)
        self.status.setText(f'已定位到第 {idx + 1} 行 · 修改后按 Ctrl+Enter 重查')
        self.status.setStyleSheet(f'color:{MUTED};')

    def refresh_detail(self, keep_candidate=False):
        row = self.current_row()
        cur_idx = self.table.currentRow()
        self.fix_btn.setEnabled(row is not None)
        self.d_seq.setText(f'#{cur_idx + 1:02d}' if cur_idx >= 0 else '')
        if not row:
            self._d_pixmap = None
            if hasattr(self, 'detail_empty'):
                self.detail_scroll.hide()
                self.detail_empty.show()
            self.d_title.setText('未选择记录')
            self.d_title.setToolTip('')
            self.d_code.setText('—')
            self.d_code.setToolTip('')
            self.d_color.setText('')
            self.d_meta_code.setText('—')
            self.d_meta_sku.setText('—')
            self.d_fname.setText('—')
            self.d_fname.setToolTip('')
            self.d_dir.setText('—')
            self.d_dir.setToolTip('')
            self.d_source.setText('选择结果表中的一行查看标准色详情')
            self.d_engine.setText('—')
            self.d_engine.setStyleSheet(
                f'color:{FAINT};font-size:12px;background:transparent;')
            self.d_engine_note.setText('')
            self.d_status.set_state('未选择', 'muted')
            self.d_preview.setPixmap(QtGui.QPixmap())
            self.d_preview.setText('选择一行查看大图')
            for key in getattr(self, 'd_ev', {}):
                self._set_evidence(key, '—', '—', 'muted')
            self.d_unmarked_tip.hide()
            self.d_score.setText('')
            self.cand_title.setText('首选候选')
            self.cand_name.setText('—')
            self.cand_meta.setText('—')
            self.cand_thumb.setPixmap(QtGui.QPixmap())
            self.cand_thumb.setText('')
            self.cand_more_btn.setText('候选')
            self.cand_more_btn.setEnabled(False)
            self.d_cand_open.hide()
            self.cand_list.clear()
            self.ev_head.hide()
            self.ev_body.hide()
            self.fix_btn.setEnabled(False)
            self.lib_btn.setEnabled(False)
            self._fit_detail_preview()
            if self._candidate_drawer and self._candidate_drawer.isVisible():
                self._candidate_drawer.refresh(None)
            return

        rec = row.current
        if hasattr(self, 'detail_empty'):
            self.detail_empty.hide()
            self.detail_scroll.show()
        # 普通用户点「请选择色卡」时，详情主图必须是那张颜色相符的标准色原图，
        # 不能把排序第一的产品成图或异色卡当成主角（源表里同一条目可能挂产品图）。
        if current_ui_mode() != 'dev' and rec and biz_bucket(row) == 'choose':
            pick = next(
                (r for _, r in row.cands
                 if has_std_image(r) and (rec_color_score(r, row.req) or 0) >= 95), None)
            if pick:
                rec = pick
        engine_v2 = getattr(row, 'engine_mode', 'legacy') == 'v2'
        std = std_label_for(row.req) or '—'
        self.d_code.setText(std or '—')
        self.d_code.setToolTip(std or '')
        self.d_meta_code.setText(std or '—')
        product = (rec.get('_product') or core.product_label(rec) or '').strip() if rec else ''
        self.d_meta_sku.setText(product or '未标品名')
        if rec:
            self.d_title.setText(product or row.req.display)
            self.d_title.setToolTip(
                (product + '\n' if product else '该图片记录没有写产品品名；显示色单颜色。\n')
                + (rec.get('fname') or ''))
        else:
            self.d_title.setText(row.req.display)
            self.d_title.setToolTip(row.req.raw)
        self.fix_btn.setEnabled(True)
        self.lib_btn.setEnabled(bool(rec or row.cands))

        meta = v2_status_meta(row.v2_status, row.v2_reason_codes) if engine_v2 else None
        dev = current_ui_mode() == 'dev'
        if engine_v2:
            label, tone, group, reason = meta
            if dev:
                self.d_status.set_state(label, tone)
            else:
                bucket, blabel, btone, bsub, bhint = biz_status(row)
                self.d_status.set_state(blabel, btone)
            self.d_engine.setText('V4 本地测试' if dev else '')
            self.d_engine.setStyleSheet(
                f'color:{WARN};font-size:12px;font-weight:600;background:transparent;')
            if not dev:
                self.d_engine_note.setText('')
            else:
                self.d_engine_note.setText(
                    '仅本地验收 · 颜色缺失补偿关闭'
                    if group == 'pending' else '新引擎判定 · 生产仍用 Legacy')
            # 插件证据：身份已识别但缺标准色原图时，把 RecordID 摆出来便于回源核对
            hits = getattr(row, 'plugin_hits', None) or []
            if dev and str(getattr(row, 'v2_status', '')) == 'identified_no_std' and hits:
                h = hits[0]
                self.d_engine_note.setText(
                    f"已识别 · 缺标准图 · {h['sheet']} / {h['rid']} / {h['color'] or '无色名'}"
                    f"（候选 {len(hits)} 条，不可自动勾选）")
                self.d_engine_note.setToolTip(
                    '插件索引里有这条记录，但没有标准色原图，只有产品成图；'
                    '只能作为“色库存在该色卡”的诊断证据，不能用于调色。')
        else:
            label, tone, group, reason = self._legacy_status(row)
            self.d_status.set_state(label, tone)
            self.d_engine.setText('LEGACY')
            self.d_engine.setStyleSheet(
                f'color:{FAINT};font-size:12px;background:transparent;')
            self.d_engine_note.setText('旧引擎 · 生产默认')

        if not rec:
            # ---- 未找到：只给出「原因 + 当前查询条件 + 后续操作」 ----
            self._d_pixmap = None
            self.d_preview.setPixmap(QtGui.QPixmap())
            self.d_preview.setText('该行没有匹配到图片')
            self.d_color.setText('')
            self.d_fname.setText('未匹配到图片')
            self.d_fname.setToolTip('')
            self.d_dir.setText('—')
            self.d_dir.setToolTip('')
            scope_now = ''
            if hasattr(self, 'scope_brief'):
                scope_now = self.scope_brief.text().replace('范围：', '', 1)
            cat_txt = self._scope_display() if hasattr(self, 'cat_combo') else ''
            if self.test_only_chk.isChecked():
                src_txt = '未匹配原因：严格模式只查测试表，其他表没有参与。'
            elif self.use_shared:
                src_txt = '未匹配原因：钉钉库与共享盘均没有可用标准卡。'
            else:
                src_txt = '未匹配原因：钉钉库没有可用标准卡，共享盘未开启。'
            self.d_source.setText(src_txt)
            for key in getattr(self, 'd_ev', {}):
                self._set_evidence(key, '—', '—', 'muted')
            self._detail_alert(
                f'<b>{label}</b>　{reason}<br>'
                f'<span style="color:#52525B">当前查询条件：范围 {scope_now or "—"}'
                f' · 品类 {cat_txt or "全品"}</span><br>'
                f'<span style="color:#52525B">下一步：① 点「改条件」修正色单重查；'
                f'② 在「查询设置」里放开「只查测试表」兜底；'
                f'③ 点「色库比对」人工核对色库。</span>',
                'danger' if tone == 'danger' else 'warn')
            self.d_score.setText('')
            self.ev_head.hide()
            self.ev_body.hide()
            self.cand_title.setText('首选候选')
            self.cand_name.setText('无候选')
            self.cand_meta.setText('未匹配到图片记录')
            self.cand_thumb.setPixmap(QtGui.QPixmap())
            self.cand_thumb.setText('无图')
            self.cand_more_btn.setText('候选 0')
            self.cand_more_btn.setEnabled(False)
            self.d_cand_open.hide()
            self.cand_list.clear()
            self.cand_list.hide()
            self._fit_detail_preview()
            if self._candidate_drawer and self._candidate_drawer.isVisible():
                self._candidate_drawer.refresh(row)
            return

        pm = QtGui.QPixmap(rec.get('path') or rec.get('thumb') or '')
        if pm.isNull():
            self._d_pixmap = None
            self.d_preview.setPixmap(QtGui.QPixmap())
            self.d_preview.setText('图片读取失败\n' + (rec.get('fname') or ''))
        else:
            # 标准色图片不做任何滤镜、色彩蒙版、透明度或选中色覆盖，只等比缩放。
            self._d_pixmap = pm
            self._fit_detail_preview()
            self.d_preview.setText('')

        is_dd = rec.get('src') == 'dd'
        test_std = is_dd and core.is_test_table_standard(rec, row.req)
        is_std = is_dd and core.is_standard_record(rec)
        mismatch = is_dd and same_code_color_mismatch(rec, row.req)
        unmarked = is_dd and not is_std and std_unmarked_evidence(rec, row.req)
        color_name = rec_color_label(rec)
        self.d_color.setText(color_name if color_name and color_name != std else '')
        fname = rec.get('fname') or '—'
        if current_ui_mode() == 'dev':
            self.d_fname.setText(fname if len(fname) <= 44 else fname[:20] + '…' + fname[-20:])
            self.d_fname.setToolTip(fname)
            folder = rec.get('folder') or ''
            self.d_dir.setText(os.path.basename(folder) if folder else '—')
            self.d_dir.setToolTip(folder or '—')
        else:
            # 普通用户不关心文件名和目录：这里只写「这张图是什么」和「哪家/哪块布」。
            who = ' · '.join([x for x in (
                (core.record_maker(rec) or '').strip(),
                (core.record_fabric_name(rec) or '').strip()) if x]) or (color_name or '')
            self.d_fname.setText(who or '—')
            self.d_fname.setToolTip(fname)
            kind = ('标准色 · 以原图为准' if is_std else '产品图 · 不可调色') if is_dd else '共享盘图片'
            self.d_dir.setText(kind)
            self.d_dir.setToolTip(fname)

        maker = (core.record_maker(rec) or '').strip()
        fabric_name = (core.record_fabric_name(rec) or '').strip()
        if is_dd:
            src = '钉钉 · ' + (short_sheet(rec.get('sheet') or '') or '色库')
            if test_std:
                src += ' · 测试表标准色卡'
            src += ' · 只读副本'
        else:
            src = '共享盘 · 只读兜底'
        if current_ui_mode() != 'dev':
            # 用户模式只保留「能不能用来调色」这一层判断，不暴露表名与副本口径。
            src = '标准色图片 · 色库' if is_std else (
                '产品图（不可用于调色）' if is_dd else '共享盘图片 · 只读')
        self.d_source.setText(src)

        reasons = set(row.v2_reason_codes or []) if engine_v2 else set()
        status = str(row.v2_status or '')
        if engine_v2:
            def ident_state(kind, conflict_status):
                if kind in reasons or status == conflict_status:
                    return ('冲突', 'danger')
                if status in ('no_card', 'coverage_gap'):
                    return ('未验证', 'warn')
                if f'{kind}_unverified' in reasons:
                    return ('未验证', 'warn')
                return ('一致', 'success')

            mk_state = ident_state('manufacturer', 'manufacturer_conflict')
            fb_state = ident_state('fabric', 'fabric_conflict')
            sd_state = ident_state('std_code', 'std_code_conflict')
            if status in ('exact_match', 'approved_alias_match'):
                color_state = ('一致', 'success')
            elif status in ('color_missing_identity_candidate',
                            'ambiguous_color_missing_identity') \
                    or 'candidate_color_missing_identity' in reasons:
                color_state = ('缺失', 'warn')
            elif status == 'similar_candidate' or 'color_similar_only' in reasons:
                color_state = ('相似', 'warn')
            elif status == 'pattern_conflict':
                color_state = ('未判定', 'warn')
            elif 'color_conflict' in reasons:
                color_state = ('冲突', 'danger')
            else:
                color_state = ('未判定', 'warn')
            self._set_evidence('maker', maker or '未标', *mk_state)
            self._set_evidence('fabric', fabric_name or '未标', *fb_state)
            self._set_evidence('std', std if std != '—' else '未标', *sd_state)
            self._set_evidence(
                'color', color_name or '颜色字段缺失', *color_state)
            states = [mk_state, fb_state, sd_state, color_state]
            good = sum(1 for st in states if st[1] == 'success')
            bad_n = sum(1 for st in states if st[1] == 'danger')
            wait_n = len(states) - good - bad_n
            bits = [f'{good} 项一致']
            if bad_n:
                bits.append(f'{bad_n} 项冲突')
            if wait_n:
                bits.append(f'{wait_n} 项待核对')
            self.ev_summary.setText(' · '.join(bits))
        else:
            self._set_evidence('maker', maker or '未标', '记录', 'muted')
            self._set_evidence('fabric', fabric_name or '未标', '记录', 'muted')
            self._set_evidence('std', std if std != '—' else '未标', '旧引擎', 'muted')
            self._set_evidence('color', color_name or '—', '记录', 'muted')
            self.ev_summary.setText('4 项记录')
        # 匹配证据（厂家/面料/色号/颜色四项一致度）只在开发者模式展开；
        # 普通用户看到的是「可直接使用 / 请选择色卡 / 暂无标准色」，不需要研究判据。
        self.ev_head.setVisible(bool(dev))
        self.ev_body.setVisible(bool(dev) and bool(getattr(self, '_ev_expanded', False)))
        self.ev_toggle.setChecked(bool(getattr(self, '_ev_expanded', False)))
        self.ev_toggle.setText('▾  匹配证据' if getattr(self, '_ev_expanded', False)
                               else '▸  匹配证据')

        if engine_v2 and group == 'pending':
            if dev:
                self._detail_alert(
                    f'<b>待核对 · {reason}</b>　引擎没有自动勾选该行。<br>'
                    '请对照标准色图、厂家/面料/色号后再决定；颜色缺失补偿默认关闭。',
                    'warn')
            else:
                bucket, blabel, btone, bsub, bhint = biz_status(row)
                self._detail_alert(
                    f'<b>{blabel}</b>　{bsub}。<br>'
                    '<span style="color:#B45309">点右侧候选区的按钮挑一张，'
                    '勾选后即可下载；也可以点下面的候选先对照颜色。</span>',
                    'warn')
        elif engine_v2 and group == 'missing':
            if dev:
                self._detail_alert(
                    f'<b>缺失 · {reason}</b>　当前没有足够证据放行。<br>'
                    '只展示候选，不可当作标准色直接复制；请改条件或查色库。',
                    'danger')
            else:
                if str(row.v2_status) == 'identified_no_std':
                    self._detail_alert(
                        '<b>暂无标准色</b>　色库里有这条色卡，但没有标准色原图，'
                        '只有产品成图。<br>'
                        '<span style="color:#52525B">产品图不能拿去调色；'
                        '这条记录只说明「色库里确实有这个色」，不是这张图能用。</span>',
                        'warn')
                else:
                    self._detail_alert(
                        f'<b>暂无标准色</b>　{reason}。<br>'
                        '<span style="color:#52525B">色库里没有可直接调色的标准色原图。'
                        '下方候选只能作为线索，建议改颜色 / 放开范围 / 到色库核对。</span>',
                        'warn')
        elif not engine_v2 and mismatch:
            self._detail_alert(
                '<b>同码异色</b>　表里有这个色号，但没有当前颜色的图；'
                '当前候选颜色和色单不一致。<br>'
                '<span style="color:#B45309">请点「改条件」换颜色，'
                '或确认表格是否漏了这张标准图。</span>', 'warn')
        elif not engine_v2 and unmarked:
            self._detail_alert(
                '<b>表内未标</b>　表里已有这张同色图，也写着该标准色号，'
                '但钉钉表没有勾选「标准色」。<br>'
                '<span style="color:#B45309">使用前请以正式标准色为准，'
                '或到表格里补勾标准色。</span>', 'warn')
        else:
            self.d_unmarked_tip.hide()

        score = row_score(row)
        hit_i = next((i for i, (s, r) in enumerate(row.cands)
                      if core.rec_key(r) == core.rec_key(rec)), 0)
        if test_std:
            self.d_score.setText(f'标准色卡 · {hit_i + 1}/{len(row.cands)} · 匹配度 {score}')
        else:
            self.d_score.setText(f'匹配度 {score} · {hit_i + 1}/{len(row.cands)}')
        if not dev:
            self.d_score.setText('')

        cand_code = (rec.get('std_code') or rec.get('code') or '').strip()
        self.cand_title.setText('首选候选')
        self.cand_name.setText(cand_code or product or '未标品名')
        cand_sub = (short_sheet(rec.get('sheet') or '') if is_dd else '共享盘') or ''
        cand_sub = (cand_sub + ' · ' if cand_sub else '') + f'{hit_i + 1}/{len(row.cands)}'
        if color_name:
            cand_sub += f' · {color_name}'
        if not dev:
            # 普通用户看的是「第几张 · 什么颜色」，不看是哪张表、第几个候选。
            cand_sub = '标准色原图' if is_std else ('产品图 · 不可调色' if is_dd else '共享盘')
            if color_name:
                cand_sub += f' · {color_name}'
        self.cand_meta.setText(cand_sub)
        cpm = self._thumb_pixmap(rec.get('thumb') or rec.get('path'), 36, 44)
        if cpm is None:
            self.cand_thumb.setPixmap(QtGui.QPixmap())
            self.cand_thumb.setText('无图')
            self.cand_thumb.setStyleSheet(
                'background:#FFFFFF;border:1px solid #E4E4E7;border-radius:4px;'
                'color:#A1A1AA;font-size:11px;')
        else:
            self.cand_thumb.setText('')
            self.cand_thumb.setPixmap(cpm)
            self.cand_thumb.setStyleSheet(
                'background:#FFFFFF;border:1px solid #E4E4E7;border-radius:4px;')
        n = len(row.cands)
        self.cand_more_btn.setText(f'全部 {n}' if n > 1 else '唯一候选')
        self.cand_more_btn.setEnabled(n > 1)
        self.d_cand_open.setText(f'全部 {n}')
        # 普通用户：候选区标题栏已有「全部 N」，状态行不再重复同一个入口。
        self.d_cand_open.setVisible(n > 1 and dev)
        self.cand_more_btn.setToolTip(
            f'打开独立候选抽屉，逐张核对 {n} 个候选' if n > 1
            else '当前只有 1 个候选')

        # 多候选：详情内的独立滚动列表（高度固定，不挤压主图与证据区）
        self.cand_list.clear()
        if n > 1:
            cur_key = core.rec_key(rec)
            cur_row_i = 0
            for idx_c, (s, r) in enumerate(row.cands):
                code_c = (r.get('std_code') or r.get('code') or '—').strip()
                nm_c = rec_color_label(r)
                sub_c = ((short_sheet(r.get('sheet') or '') if r.get('src') == 'dd' else '共享盘')
                         or '色库')
                if dev:
                    txt = f'{code_c}' + (f' · {nm_c}' if nm_c and nm_c != code_c else '') \
                        + f'　{sub_c}　·　{s}'
                else:
                    # 普通用户：色号 · 色名　厂家（不出现表名和匹配分）
                    mk_c = (core.record_maker(r) or '').strip()
                    txt = f'{code_c}' + (f' · {nm_c}' if nm_c and nm_c != code_c else '')
                    if mk_c:
                        txt += f'　{mk_c}'
                it = QtWidgets.QListWidgetItem(txt)
                it.setData(Qt.UserRole, core.rec_key(r))
                it.setToolTip(txt)
                self.cand_list.addItem(it)
                if core.rec_key(r) == cur_key:
                    cur_row_i = idx_c
            self.cand_list.blockSignals(True)
            self.cand_list.setCurrentRow(cur_row_i)
            self.cand_list.blockSignals(False)
            self.cand_list.show()
        else:
            self.cand_list.hide()
        if self._candidate_drawer and self._candidate_drawer.isVisible():
            self._candidate_drawer.refresh(row)

    def _legacy_status(self, row):
        rec = row.current
        if not rec:
            return ('未找到', 'danger', 'missing', '没有候选图')
        is_dd = rec.get('src') == 'dd'
        is_std = is_dd and core.is_standard_record(rec)
        mismatch = is_dd and same_code_color_mismatch(rec, row.req)
        unmarked = is_dd and not is_std and std_unmarked_evidence(rec, row.req)
        if is_std and not mismatch:
            return ('标准色', 'success', 'exact', '旧引擎：钉钉已勾选标准色')
        if mismatch:
            return ('同码异色', 'warn', 'pending', '候选颜色和色单不一致')
        if unmarked:
            return ('表内未标', 'warn', 'pending', '表内有同色图但未勾选标准色')
        if is_dd:
            return ('无标准色', 'muted', 'pending', '钉钉记录未勾选标准色')
        return ('共享盘', 'muted', 'pending', '共享盘只读兜底')

    def _candidate_widget(self, score, rec):
        host = QtWidgets.QWidget()
        host.setAttribute(Qt.WA_TransparentForMouseEvents)
        h = QtWidgets.QHBoxLayout(host)
        h.setContentsMargins(6, 4, 8, 4)
        h.setSpacing(7)
        thumb = QtWidgets.QLabel()
        thumb.setFixedSize(32, 38)
        pm = self._thumb_pixmap(rec.get('thumb') or rec.get('path'), 32, 38)
        if pm is None:
            thumb.setText('无图')
            thumb.setAlignment(Qt.AlignCenter)
            thumb.setStyleSheet(f'color:{FAINT};font-size:11px;background:#F4F4F5;border-radius:4px;')
        else:
            thumb.setPixmap(pm)
            thumb.setStyleSheet('background:#F4F4F5;border-radius:4px;')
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
            dot.setStyleSheet(f'color:{SUCCESS};font-size:9px;')
            top.addWidget(dot)
        c = QtWidgets.QLabel(code)
        c.setStyleSheet(f'color:{TEXT};font-family:{FONT_MONO};font-size:12px;font-weight:600;')
        top.addWidget(c)
        if name and name != code:
            n = QtWidgets.QLabel(name)
            n.setStyleSheet(f'color:{MUTED};font-size:12px;')
            top.addWidget(n)
        top.addStretch(1)
        v.addLayout(top)
        dev = current_ui_mode() == 'dev'
        if is_std:
            tag = '标准色原图'
        elif rec.get('src') == 'dd':
            tag = '产品图 · 不可调色'
        else:
            tag = '共享盘 · 只读'
        maker = (core.record_maker(rec) or '').strip()
        fabric = (core.record_fabric_name(rec) or '').strip()
        if dev:
            sub_txt = (('标准色 · ' if is_std else
                        ('钉钉 · ' if rec.get('src') == 'dd' else '共享盘 · '))
                       + (short_sheet(rec.get('sheet') or '') or '色库'))
        else:
            bits = [tag]
            if maker:
                bits.append(maker)
            if fabric and fabric != maker:
                bits.append(fabric[:12])
            sub_txt = ' · '.join(bits)
        sub = QtWidgets.QLabel(sub_txt)
        sub.setStyleSheet(
            f'color:{SUCCESS if (not dev and is_std) else FAINT};'
            'font-size:12px;')
        v.addWidget(sub)
        h.addLayout(v, 1)
        if dev:
            sc = QtWidgets.QLabel(str(score))
            sc.setStyleSheet(f'color:{FAINT};font-family:{FONT_MONO};font-size:12px;')
            h.addWidget(sc, 0, Qt.AlignVCenter)
        return host

    def _sync_inline_cand(self, row):
        try:
            if not hasattr(self, 'cand_list') or not row or not row.current:
                return
            key = core.rec_key(row.current)
            self.cand_list.blockSignals(True)
            for i in range(self.cand_list.count()):
                it = self.cand_list.item(i)
                if it.data(Qt.UserRole) == key:
                    self.cand_list.setCurrentRow(i)
                    break
            self.cand_list.blockSignals(False)
        except Exception:
            pass

    def on_candidate_pick(self, item, keep_open=False):
        row = self.current_row()
        if not row:
            return
        key = item.data(Qt.UserRole)
        hit = next((r for s, r in row.cands if core.rec_key(r) == key), None)
        if not hit:
            return
        row.current = hit
        self.fill_row(row)
        self.refresh_detail(keep_candidate=True)
        self._sync_inline_cand(row)
        self.update_selection()
        if self._candidate_drawer and self._candidate_drawer.isVisible():
            self._candidate_drawer.refresh(row)
            if keep_open:
                self._candidate_drawer.raise_()

    def show_candidates(self):
        row = self.current_row()
        if not row or len(row.cands) <= 1:
            return
        if self._candidate_drawer is None:
            self._candidate_drawer = CandidateDrawer(self)
        self._candidate_drawer.show_for(row)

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

# ---------------- Responsive engine ----------------
    def _spec(self):
        return MODE_SPEC.get(self._mode or 'wide', MODE_SPEC['wide'])

    def _repolish(self, w):
        try:
            w.style().unpolish(w)
            w.style().polish(w)
            w.update()
        except Exception:
            pass

    def _apply_topbar_mode(self, mode):
        small = mode in ('compact', 'small')
        dev = current_ui_mode() == 'dev'
        self.conn_text.setVisible(dev and not small)
        self.conn_dot.setVisible(dev)
        self.sync_btn.setVisible(dev)
        # 普通用户模式不显示引擎版本；断点切换不得把它重新显示出来。
        self.engine_chip.setVisible(dev and mode != 'small')
        try:
            self.conn_dot.setToolTip(self.conn_text.text())
        except Exception:
            pass

    def _attach_detail_to_dock(self):
        if self.detail_panel.parentWidget() is not self.body:
            self.detail_panel.setGraphicsEffect(None)
            self._detail_shadow = None
            self.detail_panel.setParent(self.body)
            self.body.addWidget(self.detail_panel)
            self.body.setStretchFactor(0, 0)
            self.body.setStretchFactor(1, 1)
            self.body.setStretchFactor(2, 0)
        self._detail_is_drawer = False
        self.detail_panel.setObjectName('panelRight')
        self._repolish(self.detail_panel)

    def _detach_detail_to_drawer(self):
        if self.detail_panel.parentWidget() is self.body:
            self.detail_panel.setParent(self.root)
        self._detail_is_drawer = True
        eff = QtWidgets.QGraphicsDropShadowEffect(self.detail_panel)
        eff.setBlurRadius(24)
        eff.setOffset(-4, 0)
        eff.setColor(QtGui.QColor(24, 24, 27, 46))
        self.detail_panel.setGraphicsEffect(eff)
        self._detail_shadow = eff
        self.detail_panel.setObjectName('detailOverlay')
        self._repolish(self.detail_panel)
        self.detail_panel.hide()

    def _place_detail_drawer(self):
        if not self._detail_is_drawer:
            return
        sp = self._spec()
        top = self.body.mapTo(self.root, QtCore.QPoint(0, 0))
        # 抽屉高度不能盖住底部操作区（保存目录 / 下载按钮）：以 footer 顶边为下界。
        limit = self.root.height()
        foot = getattr(self, 'footer', None)
        if foot is not None and foot.isVisible():
            limit = min(limit, foot.mapTo(self.root, QtCore.QPoint(0, 0)).y())
        bh = max(120, min(self.body.height(), limit - top.y()))
        w = sp['detail']
        # 小窗口下抽屉最宽不超过窗口的 46%，保证主区仍可读
        w = min(w, max(280, int(self.width() * 0.46)))
        x = max(0, self.root.width() - w)
        self.detail_panel.setGeometry(x, top.y(), w, bh)
        self.detail_panel.raise_()

    def _apply_detail(self, on):
        self._detail_open = bool(on)
        if not hasattr(self, 'detail_panel') or self._mode is None:
            return
        self._apply_breakpoint(force=True)
        if self._detail_is_drawer:
            self.detail_panel.setVisible(self._detail_open)
            if self._detail_open:
                self._place_detail_drawer()
                self._fit_detail_preview()
                self.refresh_detail()
        else:
            self.detail_panel.setVisible(self._detail_open)
            if self._detail_open:
                self._fit_detail_preview()
        self._update_detail_toggle()

    def toggle_detail(self, on=None):
        target = (not self._detail_open) if on is None else bool(on)
        if target and not self.rows:
            return
        self._apply_detail(target)

    def _update_detail_toggle(self):
        btn = getattr(self, 'detail_toggle', None)
        if btn is None:
            return
        has_rows = bool(self.rows)
        btn.setVisible(has_rows)
        btn.setText('收起详情' if self._detail_open else '详情')

    def _update_left_toggle(self):
        b = getattr(self, 'left_toggle', None)
        if b is None:
            return
        b.setText('展开色单' if self._left_collapsed else '收起色单')

    def toggle_left_panel(self, show=None):
        """show=None 切换；True 展开；False 折叠。只调整布局，不动输入/查询/勾选。"""
        if show is None:
            show = self._left_collapsed
        show = bool(show)
        if show == (not self._left_collapsed):
            return
        self._left_collapsed = not show
        self._apply_breakpoint(force=True)
        if show:
            self.editor.setFocus(Qt.OtherFocusReason)

    def _on_body_moved(self, pos, index):
        if getattr(self, '_in_layout', False):
            return
        # 只记录用户真实拖动（按住鼠标左键拖分隔条）；忽略布局重排 / 显隐切换触发的程序化 splitterMoved
        if not (QtWidgets.QApplication.mouseButtons() & QtCore.Qt.MouseButton.LeftButton):
            return
        try:
            if self.detail_panel.parentWidget() is self.body:
                if self.left_panel.isVisible():
                    self._saved_left_w = self.left_panel.width()
                if self._detail_open and self.detail_panel.isVisible():
                    self._saved_detail_w = self.detail_panel.width()
        except Exception:
            pass
        # 拖动分隔条不触发窗口 resizeEvent；这里重算结果表列宽，避免色号/状态被裁。
        if hasattr(self, '_resize_timer'):
            self._resize_timer.start()

    def _result_column_widths(self, spec):
        """按结果表真实视口分配列宽。

        旧版把标准色号固定成 92px，`C297&AC014&AC242` 这类多色号会被裁掉；
        Legacy 的「标准色」状态又挤在最右。这里优先保证色号与状态可读，
        名称列吃剩余空间，任何窗口宽度下都不横向溢出。
        """
        vp = self.table.viewport().width()
        if vp <= 0:
            vp = max(320, self.table.width() - 2)
        check = max(30, spec.get('check', 40) - 8)
        no = max(30, spec.get('no', 36) - 6)
        thumb = max(52, spec.get('thumb', 64) - 6)
        status = max(100, min(118, int(vp * 0.15)))
        code = max(140, min(208, int(vp * 0.25)))
        name = vp - check - no - thumb - status - code
        # 窄窗口优先从名称列让位；名称低于 160 时再收色号/状态。
        if name < 160:
            deficit = 160 - name
            cut = min(deficit, max(0, code - 132))
            code -= cut
            deficit -= cut
            cut = min(deficit, max(0, status - 96))
            status -= cut
            deficit -= cut
            if deficit > 0:
                cut = min(deficit, max(0, thumb - 48))
                thumb -= cut
                deficit -= cut
            if deficit > 0:
                cut = min(deficit, max(0, check - 28))
                check -= cut
                deficit -= cut
            if deficit > 0:
                no = max(28, no - deficit)
        return check, no, thumb, code, status

    def _apply_center_density(self, mode, spec):
        t = self.table
        hh = t.horizontalHeader()
        hh.setFixedHeight(spec['head'])
        check, no, thumb, code, status = self._result_column_widths(spec)
        for c, w in ((0, check), (1, no), (2, thumb), (4, code), (5, status)):
            t.setColumnWidth(c, w)
        t.verticalHeader().setDefaultSectionSize(spec['row'])
        for i in range(t.rowCount()):
            if t.rowHeight(i) != spec['row']:
                t.setRowHeight(i, spec['row'])

    def _refresh_chips_visibility(self):
        """按中心区实际可用宽度决定统计芯片/批量操作的显隐：窄到放不下就收进筛选计数，不挤压裁字。"""
        narrow = getattr(self, '_narrow_chips', False)
        has_rows = bool(self.rows)
        cw = self.center_panel.width() if hasattr(self, 'center_panel') else 0
        roomy = (not narrow) and cw >= 690
        self.std_chip.setVisible(has_rows and roomy)
        self.sel_chip.setVisible(has_rows and roomy)
        for b in getattr(self, 'center_actions', []):
            if b is getattr(self, 'only_auto_btn', None):
                b.setVisible(has_rows and roomy)
            else:
                b.setVisible(has_rows)

    def _apply_breakpoint(self, force=False):
        """按主窗口实际逻辑宽度切换布局模式。只改变布局/尺寸/可见性：
        不重建控件、不触发查询、不清空输入、不改勾选与当前候选。"""
        if not hasattr(self, 'body') or getattr(self, '_in_layout', False):
            return
        mode = layout_mode_for(self.width())
        if not force and mode == self._mode:
            return
        self._in_layout = True
        try:
            prev = self._mode
            if not getattr(self, '_split_hooked', False):
                self._split_hooked = True
                self.body.splitterMoved.connect(self._on_body_moved)
            # 注意：宽度偏好只在用户拖动分隔条 / 停靠态关闭窗口时记录；
            # 断点切换由 setSizes 按 spec + 用户偏好重排，不从被压缩后的当前宽度反推。
            self._mode = mode
            spec = MODE_SPEC[mode]
            self._narrow_chips = mode in ('compact', 'small')

            # 1) 面板内外边距与宽度约束
            self.left_panel.setMinimumWidth(spec['left_min'])
            self.left_panel.setMaximumWidth(spec['left_max'])
            self.detail_panel.setMinimumWidth(spec['detail_min'])
            self.detail_panel.setMaximumWidth(spec['detail_max'])
            # 顶部不留内边距：三个面板的标题行必须从同一 y 起算，才能等基线对齐。
            self._left_lay.setContentsMargins(spec['pad'], 0, spec['pad'], spec['pad'])
            self._footer_lay.setContentsMargins(spec['pad'], 0, spec['pad'], 0)
            self.center_panel.setMinimumWidth(spec['center_min'])

            # 2) 顶栏紧凑策略
            self._apply_topbar_mode(mode)

            # 3) 详情：宽屏/标准停靠三栏；紧凑/小窗独立浮层抽屉
            drawer = mode in ('compact', 'small')
            if drawer and prev in ('wide', 'standard') and self._detail_open:
                # 停靠三栏 → 窄布局：详情改为抽屉但不自动弹出，避免缩小窗口瞬间遮住结果表
                self._detail_open = False
            if (not drawer) and prev in ('compact', 'small') and not self._detail_open and self.rows:
                # 窄布局 → 宽屏三栏：有结果时自动恢复停靠详情
                self._detail_open = True
            if drawer:
                if (not self._detail_is_drawer) or self.detail_panel.parentWidget() is self.body:
                    self._detach_detail_to_drawer()
            else:
                if self._detail_is_drawer or self.detail_panel.parentWidget() is not self.body:
                    self._attach_detail_to_dock()

            # 4) 左面板折叠 / 详情开关
            self.left_panel.setVisible(not self._left_collapsed)
            self._update_left_toggle()
            if drawer:
                self.detail_panel.setVisible(self._detail_open)
                if self._detail_open:
                    self._place_detail_drawer()
            else:
                # 宽屏三栏：没有结果时也保留详情列的空态，避免右侧留一大片空白。
                self.detail_panel.setVisible(self._detail_open or not self.rows)
            self._update_detail_toggle()

            # 5) 表格密度在 6) 分配尺寸之后计算：必须拿真实视口宽度分配列宽
            self._refresh_chips_visibility()

            # 6) 分配尺寸（记住用户拖动宽度，并夹在合理范围内）
            avail = max(0, self.width())
            left_w = self._saved_left_w or spec['left']
            left_w = max(spec['left_min'], min(spec['left_max'], int(left_w)))
            if self._left_collapsed:
                left_w = 0
            if drawer:
                center_w = max(spec['center_min'], avail - left_w - 1)
                self.body.setSizes([left_w, center_w])
            else:
                right_w = self._saved_detail_w or spec['detail']
                right_w = max(spec['detail_min'], min(spec['detail_max'], int(right_w)))
                if not (self._detail_open or not self.rows):
                    right_w = 0
                if right_w == 0:
                    center_w = max(spec['center_min'], avail - left_w - 1)
                    self.body.setSizes([left_w, center_w, 0])
                else:
                    center_w = max(spec['center_min'], avail - left_w - right_w - 2)
                    self.body.setSizes([left_w, center_w, right_w])
            if drawer and self._detail_open:
                self._place_detail_drawer()
                self.detail_panel.raise_()
            # 7) 按真实结果视口做最后一轮列宽同步
            self._apply_center_density(mode, spec)
            self._refresh_chips_visibility()
            self._fit_detail_preview()
            if hasattr(self, '_resize_timer'):
                self._resize_timer.start()
        finally:
            self._in_layout = False

    def _on_resize_settled(self):
        if hasattr(self, 'table') and self._mode:
            self._apply_center_density(self._mode, self._spec())
        self._fit_detail_preview()

    def _reposition_detail_drawer(self):
        if self._detail_is_drawer and self._detail_open:
            self._place_detail_drawer()
        self._fit_detail_preview()

    def _detail_preview_height(self):
        sp = self._spec()
        if self._detail_is_drawer:
            w = sp['detail']
        else:
            w = self.detail_panel.width() if self.detail_panel.width() > 60 else sp['detail']
        inner_w = max(160, w - 2 * SP['lg'] - 4)
        h = max(150, min(240, int(inner_w * 0.68)))
        h = min(h, max(118, int(self.height() * 0.26)))
        return int(h)

    def _fit_detail_preview(self):
        if not hasattr(self, 'd_preview_box'):
            return
        try:
            self.d_preview_box.setFixedHeight(self._detail_preview_height())
        except Exception:
            pass
        pm = getattr(self, '_d_pixmap', None)
        if pm is None or pm.isNull():
            return
        tw = max(80, self.d_preview_box.width() - 2)
        th = max(80, self.d_preview_box.height() - 2)
        # 仅等比缩放，不对标准色图片做任何滤镜/蒙版/透明叠加
        self.d_preview.setPixmap(pm.scaled(tw, th, Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation))

    def _refresh_stale_state(self):
        """输入被修改后：表格仍显示上一次查询结果时置为“结果待更新”，并禁用复制。"""
        has_rows = bool(self.rows)
        cur = self.editor.toPlainText().strip()
        last = (self._last_query_text or '').strip()
        stale = bool(has_rows) and self._last_query_text is not None and cur != last
        self._results_stale = stale
        if stale:
            n = getattr(self, '_parsed_n', 0)
            txt = (f'色单已修改（当前 {n} 条）· 下方结果仍来自上一次查询'
                   f'（{self._last_query_count} 条），请重新查找后再复制')
            self.stale_text.setText(txt)
            self.stale_text.setToolTip(txt)
            self.stale_bar.show()
        else:
            self.stale_bar.hide()
        return stale

    def _set_chip(self, lab, text, accent=None):
        lab.setText(text)
        if accent is not None:
            want = 'true' if accent else 'false'
            if str(lab.property('accent') or '') != want:
                lab.setProperty('accent', want)
                self._repolish(lab)

    def keyPressEvent(self, e):
        if (e.key() == Qt.Key_Escape and getattr(self, '_detail_is_drawer', False)
                and getattr(self, '_detail_open', False)):
            self._apply_detail(False)
            return
        super().keyPressEvent(e)

    # ---------------- Selection / stats ----------------
    def _row_group(self, row):
        if getattr(row, 'engine_mode', 'legacy') == 'v2':
            if current_ui_mode() == 'user':
                return {'direct': 'exact', 'choose': 'pending',
                        'none': 'missing'}[biz_bucket(row)]
            return v2_status_meta(row.v2_status, row.v2_reason_codes)[2]
        return self._legacy_status(row)[2]

    def _update_filter_labels(self):
        if not getattr(self, '_filter_buttons', None):
            return
        v2 = (default_engine_mode() == 'v2'
              or any(getattr(r, 'engine_mode', 'legacy') == 'v2' for r in self.rows))
        dev = current_ui_mode() == 'dev'
        if v2 and not dev:
            labels = {'all': '全部', 'exact': '可直接使用',
                      'pending': '请选择色卡', 'missing': '暂无标准色'}
        else:
            labels = {
                'all': '全部',
                'exact': '精确' if v2 else '标准色',
                'pending': '待核对',
                'missing': '缺失' if v2 else '未找到',
            }
        for key, b in self._filter_buttons.items():
            count = sum(1 for r in self.rows
                        if key == 'all' or self._row_group(r) == key)
            b.setText(f'{labels[key]} {count}')
            b.setToolTip(
                f'{labels[key]}：{count} 条' + ('（当前筛选）' if key == self.filter_mode else ''))
        if not dev:
            self.filter_note.setText('')

    def set_filter(self, mode):
        self.filter_mode = mode if mode in ('all', 'exact', 'pending', 'missing') else 'all'
        for key, b in self._filter_buttons.items():
            b.setChecked(key == self.filter_mode)
        visible = []
        for i, row in enumerate(self.rows):
            show = self.filter_mode == 'all' or self._row_group(row) == self.filter_mode
            self.table.setRowHidden(i, not bool(show))
            if show:
                visible.append(i)
        if visible and self.table.currentRow() not in visible:
            self.table.setCurrentCell(visible[0], 3)
            self.refresh_detail()
        if not self.rows:
            self.filter_note.setText('')
        else:
            self.filter_note.setText(
                f'显示 {len(visible)}/{len(self.rows)} 条'
                + (' · V4 本地测试' if (current_ui_mode() == 'dev' and any(
                    getattr(r, 'engine_mode', 'legacy') == 'v2' for r in self.rows)) else ''))

    def set_all(self, mode):
        for i, row in enumerate(self.rows):
            if not row.current:
                continue
            if self.table.isRowHidden(i):
                continue
            if mode is True:
                row.widgets['chk'].setChecked(True)
            elif mode is False:
                row.widgets['chk'].setChecked(False)
            else:
                if getattr(row, 'engine_mode', 'legacy') == 'v2':
                    auto = bool(row.cands) and row.v2_auto_selected
                else:
                    auto = (row_score(row) >= 100
                            and not same_code_color_mismatch(row.current, row.req))
                row.widgets['chk'].setChecked(auto)
            row.checked = row.widgets['chk'].isChecked()
        self.update_selection()

    def _row_copyable(self, row):
        """是否有可交给复制线程的标准色图；钉钉懒下载记录也算可复制。"""
        rec = row.current
        if not rec:
            return False
        if rec.get('src') == 'dd':
            # 普通用户模式：只有标准色原图可下载，产品成图不得冒充标准色。
            if current_ui_mode() != 'dev' and not has_std_image(rec):
                return False
            return True
        path = str(rec.get('path') or '').strip()
        return bool(path and os.path.isfile(path))

    def update_selection(self):
        selected_n = sum(1 for r in self.rows if r.checked)
        copy_n = sum(1 for r in self.rows if r.checked and self._row_copyable(r))
        matched = sum(1 for r in self.rows if r.current)
        total = len(self.rows)
        exact_n = sum(1 for r in self.rows if self._row_group(r) == 'exact')
        busy = bool(getattr(self, '_search_in_progress', False))
        stale = bool(getattr(self, '_results_stale', False))
        dev = current_ui_mode() == 'dev'
        if busy:
            self.copy_btn.setText('查询中…')
        elif selected_n and copy_n < selected_n:
            self.copy_btn.setText(
                f'复制可复制 {copy_n} · 已选 {selected_n}' if dev
                else f'可下载 {copy_n} 张 · 已选 {selected_n}')
        elif dev:
            self.copy_btn.setText(f'复制已选 {copy_n}')
        else:
            self.copy_btn.setText(f'下载已选色卡（{copy_n}）')
        can_copy = bool(copy_n) and not stale and not busy
        self.copy_btn.setEnabled(can_copy)
        if stale:
            self.copy_btn.setToolTip('色单已修改：请重新查找后再复制，避免复制上一次查询的结果')
        elif busy:
            self.copy_btn.setToolTip('正在查询，请稍候…')
        elif not copy_n:
            self.copy_btn.setToolTip('勾选带标准色图的记录后可下载，或先执行查找')
        elif dev:
            self.copy_btn.setToolTip('把已勾选的标准色原图复制到保存目录')
        else:
            self.copy_btn.setToolTip('把已选的标准色原图下载到保存目录；源文件不改动')
        if total:
            if stale:
                self._set_chip(self.hit_chip, '待重新查找', accent=False)
            else:
                self._set_chip(self.hit_chip, f'已命中 {matched}/{total}',
                               accent=bool(matched))
        else:
            self._set_chip(self.hit_chip, getattr(self, '_idle_hit_text', '等待输入'),
                           accent=False)
        v2 = (default_engine_mode() == 'v2'
              or any(getattr(r, 'engine_mode', 'legacy') == 'v2' for r in self.rows))
        if v2 and not dev:
            direct_n = sum(1 for r in self.rows if biz_bucket(r) == 'direct')
            self._set_chip(self.std_chip, f'可直接使用 {direct_n}',
                           accent=direct_n > 0)
        else:
            self._set_chip(self.std_chip, ('精确 ' if v2 else '标准色 ') + str(exact_n),
                           accent=exact_n > 0)
        self._set_chip(self.sel_chip,
                       (f'已选 {selected_n} 张' if not dev
                        else (f'已选 {selected_n}/{matched}' if matched else '已选 0')),
                       accent=selected_n > 0)
        self._update_filter_labels()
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
        if any(getattr(r, 'engine_mode', 'legacy') == 'v2' for r in self.rows):
            # V4 的“待核对/缺失”由结果表状态列与证据面板解释，不再用旧“表内未标”横幅叠加语义。
            self.unmarked_bar.hide()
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
            # Preview 3：补全 dd 索引里空着的厂家/面料/色号（只填空，不覆盖）
            self._plugin_fill = {}
            if plugin_index is not None:
                try:
                    self._plugin_fill = plugin_index.enrich(self.dd_records)
                except Exception:
                    traceback.print_exc()
                    self._plugin_fill = {}
            self._dd_built = data.get('built_at') or 0
            self.lib_chip.setText(f'{len(self.dd_records):,} 条')
            ts = time.strftime('%H:%M', time.localtime(self._dd_built or time.time()))
            self.sync_lbl.setText(f'{ts} 同步')
            self.conn_text.setText('钉钉 已连接')
            self.conn_dot.setStyleSheet(
                f'color:{SUCCESS};font-size:10px;background:transparent;')
        else:
            self.dd_records = []
            self._dd_built = 0
            self.lib_chip.setText('未同步')
            self.sync_lbl.setText('未同步')
            self.conn_text.setText('钉钉 未同步')
            self.conn_dot.setStyleSheet(
                f'color:{WARN};font-size:10px;background:transparent;')
        self._refresh_more_info()
        self._refresh_plugin_card()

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
    def _default_search_text(self):
        return '批量查印花' if self.print_mode.isChecked() else '查找标准色'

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
        self._parsed_n = n
        self._set_chip(self.parsed_chip, f'{n} 条', accent=bool(n))
        self.editor_hint.setVisible(not text)
        if n:
            self.parsed_chip.setToolTip(
                f'原始 {lines} 行，识别 {n} 条；同一行上衣/裤子重复会合并' if n > lines
                else f'已识别 {n} 条 · 按 Ctrl + Enter 查找')
        else:
            self.parsed_chip.setToolTip('尚未识别到色单')
        # 正在查询：结果区保持“正在匹配”状态，不做任何重绘
        if getattr(self, '_search_in_progress', False):
            return
        if self.rows:
            # 有上一轮结果：只更新“结果是否过期”，绝不清空表格、勾选或当前候选
            self._refresh_stale_state()
            self.update_selection()
            return
        # 空表：更新空态引导文案
        if n:
            self._idle_hit_text = f'{n} 条待查找'
            self._set_chip(self.hit_chip, self._idle_hit_text, accent=False)
            self.table_stack.setCurrentWidget(self.empty_wrap)
            self.empty_icon.setPixmap(svg_pixmap('search', 26, PRIMARY))
            self.empty_title.setText(f'已识别 {n} 条色单')
            if current_ui_mode() == 'user':
                self.empty_sub.setText(
                    f'共 {n} 条 · {colors} 个颜色 · {raw_lines} 行。'
                    f'点左侧「查找标准色」开始查询。')
            else:
                self.empty_sub.setText(
                    f'共 {n} 条 · {colors} 个颜色 · {raw_lines} 行。'
                    f'按 Ctrl + Enter 或点左侧「查找标准色」开始查询。')
            self.status.setText(f'{n} 条色单已解析 · 待查标准色')
            self.status.setStyleSheet(f'color:{MUTED};background:transparent;')
        else:
            self._idle_hit_text = '等待输入'
            self._set_chip(self.hit_chip, '等待输入', accent=False)
            self.table_stack.setCurrentWidget(self.empty_wrap)
            self.empty_icon.setPixmap(svg_pixmap('search', 26, PRIMARY))
            self.empty_title.setText('粘贴色单，开始匹配标准色')
            self.empty_sub.setText('在左侧输入框粘贴色单，每行一条。')
            self.status.setText('等待输入色单')
            self.status.setStyleSheet(f'color:{MUTED};background:transparent;')
        self._refresh_chips_visibility()
        self._update_detail_toggle()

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
            if not getattr(self, '_search_in_progress', False):
                self.search_btn.setText('批量查印花')
            self.cat_combo.setToolTip(
                '印花大类默认搜全部分表；也可只选某个面料分类。\n\n分类包含：\n'
                + dd.CATEGORY_HELP)
            if hasattr(self, 'test_only_chk'):
                self.test_only_chk.setEnabled(False)
        else:
            if (self.cat_combo.currentData() or '') == '__PRINT__':
                self.cat_combo.setCurrentIndex(0)
            if not getattr(self, '_search_in_progress', False):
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
        """默认只查测试表；其他表只在手动放开兜底后才参与。"""
        if not hasattr(self, 'scope_hint') or not hasattr(self, 'cat_combo'):
            return
        cat = self.cat_combo.currentData() or ''
        if self.print_mode.isChecked():
            self.scope_hint.setText('印花批量：选具体印花品类，一次贴整张花号色单。')
            brief = '印花批量 · 全部分表'
        elif self.test_only_chk.isChecked():
            if cat and cat != dd.TEST_SHEET[0]:
                self.scope_hint.setText(
                    f'只查测试表（严格）；「{self._scope_display()}」仅作取消勾选后的兜底范围。')
                brief = f'只查测试表（严格）· 兜底范围：{self._scope_display()}'
            else:
                self.scope_hint.setText('只查测试表（严格）；测试表没有就留空，其他表不参与。')
                brief = '只查测试表（严格）'
        elif cat and cat != dd.TEST_SHEET[0]:
            self.scope_hint.setText(
                f'已放开兜底：先查测试表；测不到才回查「{self._scope_display()}」。')
            brief = f'测试表优先 · 测不到再查「{self._scope_display()}」'
        elif cat:
            self.scope_hint.setText('已放开兜底：先查测试表；测不到再查其他分表。')
            brief = '测试表优先 · 测不到再查其他分表'
        else:
            self.scope_hint.setText('已放开兜底：先查测试表；测不到再查其他分表（不建议常开）。')
            brief = '测试表优先 · 测不到再查其他分表'
        if hasattr(self, 'scope_brief'):
            self.scope_brief.setText('范围：' + brief)
            self.scope_brief.setToolTip('当前查询范围：' + brief)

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
        # P0-05 本地测试开关：默认 legacy；只有显式 WF_MATCH_ENGINE=v2 才走新引擎。
        engine_mode = default_engine_mode()
        if engine_mode not in ('legacy', 'v2'):
            engine_mode = 'legacy'
        if engine_mode == 'v2' and print_mode:
            # 本轮 V4 只覆盖标准色查询；印花仍走 legacy，避免未验证路径。
            engine_mode = 'legacy'
        # 默认勾选 = 严格只查测试表；只有手动取消勾选，才允许测试表缺卡时兜底。
        test_only = bool(self.test_only_chk.isChecked() and not print_mode)
        allow_fallback = (not test_only) and not print_mode
        if not self.dd_records and not (self.use_shared and self.records):
            base.dlg_info(self, '钉钉色库还未同步',
                          '请先点右上角「同步」；共享盘默认关闭，需要旧图兜底时再在「查询设置」里开启。')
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
        # P0-02：先分配 request_id，再进入检索/审查/反馈；同一批次重复色单
        # 按出现顺序编号，运行期用本次 query_id 区分不同查询。
        self._review_query_id = uuid.uuid4().hex[:12]
        request_ids.assign_request_ids(reqs, batch_id=self._review_query_id,
                                       snapshot_version=APP_VERSION)
        # 色单只写“面料编码-中文色名”时（如 HX6002-固色黑），
        # 从共享盘文件名反查数字色号；只补色号，不参与选图。
        if self.records:
            core.fill_missing_std_from_share(reqs, self.records)
        # ---- 记录本次查询的输入快照：结果必须和这份快照一一对应 ----
        self._query_text_snapshot = text
        self._search_in_progress = True
        self._search_started_at = time.time()
        self._search_dots = 0
        self.search_btn.setEnabled(False)
        self.search_btn.setText('正在匹配…')
        self._set_chip(self.hit_chip, '查询中…', accent=True)
        if hasattr(self, 'stale_bar'):
            self.stale_bar.hide()
        if hasattr(self, 'unmarked_bar'):
            self.unmarked_bar.hide()
        if hasattr(self, 'copy_btn'):
            self.copy_btn.setEnabled(False)
            self.copy_btn.setToolTip('正在查询，请稍候…')
        for b in getattr(self, 'center_actions', []):
            b.hide()
        if hasattr(self, 'detail_toggle'):
            self.detail_toggle.hide()
        if print_mode:
            scope = '印花大类 · 全部分表'
        elif category and allow_fallback:
            scope = f'测试表优先 · 测不到再查「{dd.sheet_label(category)}」'
        elif allow_fallback:
            scope = '测试表优先 · 测不到再查其他表'
        else:
            scope = '测试表 · 只查测试表（严格）'
        if engine_mode == 'v2':
            scope += ' · 新引擎预览'
        self.status.setText(f'正在匹配 {len(reqs)} 条 · 范围 {scope}')
        self.status.setStyleSheet(f'color:{PRIMARY};background:transparent;')
        self._review_scope = scope
        self.prog.setMaximum(0)
        self.prog.show()
        # 查询中状态页：显示真实进度（条数、范围、已用时），避免看起来假死
        self.table_stack.setCurrentWidget(self.searching_wrap)
        self.searching_sub.setText(f'正在检索 {len(reqs)} 条色单 · 范围 {scope}')
        self.searching_sub.setToolTip(
            f'正在检索 {len(reqs)} 条色单 · 范围 {scope}\n'
            f'钉钉色库 {len(self.dd_records):,} 条'
            + (f' + 共享盘 {len(self.records):,} 张' if self.use_shared else ''))
        self.searching_time.setText('已用时 0.0 秒')
        self._search_timer.start()
        if engine_mode == 'v2':
            self._search_thread = V2SearchThread(
                reqs, self.records if self.use_shared else [], self.dd_records,
                category, test_only)
        else:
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
        self._set_chip(self.hit_chip, '查询中' + '·' * (self._search_dots + 1), accent=True)
        try:
            elapsed = max(0.0, time.time() - self._search_started_at)
            self.searching_time.setText(f'已用时 {elapsed:.1f} 秒')
        except Exception:
            pass

    def on_search_done(self, results):
        self._search_timer.stop()
        self._search_in_progress = False
        self.prog.hide()
        self.prog.setMaximum(100)
        self.search_btn.setEnabled(True)
        self.search_btn.setText(self._default_search_text())
        # Preview 3：「查不到」→ 区分「真的没有」和「有记录但缺标准色原图」
        if plugin_index is not None:
            try:
                results = plugin_index.augment_results(results)
            except Exception:
                traceback.print_exc()
        try:
            review.record_results(
                results, self.dd_records, scope=self._review_scope,
                query_id=self._review_query_id, version=APP_VERSION)
            self._refresh_review_badge()
        except Exception:
            traceback.print_exc()
        self.render(results)

    def on_search_fail(self, msg):
        if IS_PREVIEW:
            try:
                with open(os.path.join(core.APP_DIR, 'search_error.log'), 'a',
                          encoding='utf-8') as fh:
                    fh.write(time.strftime('%Y-%m-%d %H:%M:%S') + '\n' + str(msg) + '\n\n')
            except Exception:
                pass
        self._search_timer.stop()
        self._search_in_progress = False
        self.prog.hide()
        self.prog.setMaximum(100)
        self.search_btn.setEnabled(True)
        self.search_btn.setText(self._default_search_text())
        if self.rows:
            self.table_stack.setCurrentWidget(self.table)
            self._refresh_stale_state()
            self.update_selection()
            self._refresh_chips_visibility()
            self._update_detail_toggle()
        else:
            self.update_parsed()
        self.status.setText('搜索失败')
        self.status.setStyleSheet(f'color:{DANGER};background:transparent;')
        base.dlg_error(self, '搜索失败', '匹配时出现异常。', msg[:400])

    def render(self, results):
        self._clear_rows()
        matched = sum(1 for it in results if it['cands'])
        # 本次结果对应的输入快照（do_search 已记录；直接调用 render 时退回当前文本）
        if self._query_text_snapshot:
            self._last_query_text = self._query_text_snapshot
        else:
            self._last_query_text = self.editor.toPlainText().strip()
        self._last_query_count = len(results)
        self._search_in_progress = False
        self._results_stale = False
        self.stale_bar.hide()
        for i, it in enumerate(results):
            row = ResultRow(i, it, self)
            self.rows.append(row)
            self._make_row(i, row)
        if self.rows:
            self.table_stack.setCurrentWidget(self.table)
            v2 = any(getattr(r, 'engine_mode', 'legacy') == 'v2' for r in self.rows)
            self.only_auto_btn.setText(
                ('只选精确' if v2 else '只选高置信')
                if current_ui_mode() == 'dev' else '只选可直接使用的')
            self._idle_hit_text = '已命中'
        else:
            self.table_stack.setCurrentWidget(self.empty_wrap)
            self.empty_icon.setPixmap(svg_pixmap('search', 26, PRIMARY))
            self.empty_title.setText('没有匹配结果')
            cat = self.cat_combo.currentData() or ''
            if cat and cat != dd.TEST_SHEET[0] and cat != '__PRINT__':
                self.empty_sub.setText(
                    f'当前只查「{self._scope_display()}」；如果确定是别的品类，切换查询范围再查。')
            else:
                self.empty_sub.setText('检查色单格式，或改用「全品 · 只查测试表」再试')
            self._idle_hit_text = '无匹配'
            self.unmarked_bar.hide()
        self._update_filter_labels()
        self.set_filter('all')
        self.update_selection()
        # 结果回来后输入又被改过：立刻标记过期（不静默保留“已命中”的假象）
        if self.rows and self.editor.toPlainText().strip() != (self._last_query_text or '').strip():
            self._refresh_stale_state()
            self.update_selection()
        self._refresh_chips_visibility()
        self._update_detail_toggle()
        if self.rows:
            self.table.setCurrentCell(0, 3)
            self._paint_row_selection()
            if self._mode in ('wide', 'standard'):
                if not self._detail_open:
                    self._apply_detail(True)
                self.refresh_detail()
            elif self._detail_open:
                self.refresh_detail()
        else:
            self._apply_detail(False)
        if self.rows:
            n_sel = sum(1 for r in self.rows if r.current and r.checked)
            v2 = any(getattr(r, 'engine_mode', 'legacy') == 'v2' for r in self.rows)
            if v2:
                if current_ui_mode() == 'user':
                    # 三个业务状态已在列表上方 chips 显示，状态栏不再重复一遍。
                    line = f'{len(self.rows)} 条结果 · 已选 {n_sel}'
                else:
                    exact_n = sum(1 for r in self.rows if self._row_group(r) == 'exact')
                    pend_n = sum(1 for r in self.rows if self._row_group(r) == 'pending')
                    miss_n = sum(1 for r in self.rows if self._row_group(r) == 'missing')
                    line = (f'{len(self.rows)} 条 · 精确 {exact_n} · 待核对 {pend_n}'
                            f' · 缺失 {miss_n} · 已选 {n_sel}')
            else:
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
            self.status.setStyleSheet(f'color:{MUTED};background:transparent;')
        else:
            self.status.setText(f'{len(results)} 条 · 没有匹配结果' if results else '没有匹配结果')
            self.status.setStyleSheet(f'color:{MUTED};background:transparent;')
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
        self.sync_lbl.setText('同步中…')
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
            self.sync_lbl.setText('同步失败')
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
            self.sync_lbl.setText('需要登录')
            self.status.setText('登录已失效，请重新登录钉钉')
            self.set_download_state('login', '钉钉登录已失效，图片不能下载')
            base.dlg_info(self, '登录已失效',
                          '钉钉登录状态过期了。点「同步钉钉」重新扫码。')
        else:
            self.sync_lbl.setText('同步失败')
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
            'font-size:12px;')
        # 普通用户模式：只在「真的会影响下载」的异常状态下显示健康提示，
# 检查中 / 正常 / 未知一律不出现，避免底部状态栏变成技术面板。
        if current_ui_mode() != 'dev':
            self.download_chip.setVisible(
                state in ('no_cookie', 'login', 'no_index', 'throttle', 'network'))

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
        self.update_btn.hide()
        self.update_action.setText('检查更新')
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
        self.update_btn.show()
        self.update_action.setText(f'更新到 {manifest["version"]}')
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
        if result.get('status') == 'update':
            self._show_update_available(result['manifest'])
            return
        self._update_manifest = None
        self._reset_update_button()
        if not auto:
            QtWidgets.QMessageBox.information(self, '检查更新',
                                              f'当前已是最新版本 {APP_VERSION}。')

    def _on_update_failed(self, message, auto):
        self._reset_update_button()
        if auto:
            return
        QtWidgets.QMessageBox.warning(
            self, '检查更新失败',
            f'读取不到更新清单：\n{message}\n\n'
            '请确认已连接公司内网，或重新设置更新源。')
        cur = updater.load_config().get('manifest', '')
        text, ok = QtWidgets.QInputDialog.getText(
            self, '设置更新源',
            '更新清单地址（共享盘路径或 http/https 地址）：',
            text=cur)
        if ok and text.strip():
            try:
                updater.save_config(text.strip())
                self.set_info('更新源已保存，正在重新检查…')
                self.on_update_clicked(auto=False)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, '保存失败', str(exc))

    def start_update_download(self):
        manifest = self._update_manifest
        if not manifest:
            return
        if self._update_download_thread and self._update_download_thread.isRunning():
            return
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
        self._close_update_progress(dlg)
        QtWidgets.QMessageBox.warning(self, '更新失败', message)
        self.set_info('更新未完成，可稍后重试')

    def _on_update_downloaded(self, installer, dlg):
        self._close_update_progress(dlg)
        try:
            updater.launch_installer(installer)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, '启动安装失败', str(exc))
            return
        self._really_quit = True
        self.set_info('安装包已下载，正在退出并静默安装…')
        QtCore.QTimer.singleShot(700, QtWidgets.QApplication.quit)

    def _refresh_review_badge(self):
        try:
            n = len(review.ReviewStore().load())
            self.review_btn.setText(f'异常审查 {n:,}' if n else '异常审查')
            self.review_btn.setToolTip(
                f'已记录 {n} 条查不到色号的查询；点击查看色号、查询次数、面料品名和厂家'
                if n else '查看查不到的标准色：按色号、面料品名和厂家记录查询次数')
        except Exception:
            self.review_btn.setText('审查')

    def open_review_panel(self):
        try:
            # 审查面板首次创建要铺布局和样式；复用同一个窗口后，
            # 再次打开只刷新数据，不再重复创建上百个色号/品名/厂家分组行。
            dlg = getattr(self, '_review_dlg', None)
            if dlg is None:
                dlg = review.ReviewPanel(self, self.dd_records, version=APP_VERSION)
                self._review_dlg = dlg
            else:
                dlg.all_records = list(self.dd_records or [])
                dlg.std_recs = [r for r in dlg.all_records
                                if str(r.get('sheet') or '').startswith('测试表')
                                and core.is_standard_record(r)]
                dlg.refresh()
                dlg.raise_()
            dlg.exec()
        except Exception as exc:
            base.dlg_error(self, '审查面板打不开',
                           '缺失日志已保留，但面板初始化失败。', str(exc))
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
        if getattr(self, '_search_in_progress', False):
            self.status.setText('正在查询，请等查询完成后再复制')
            return
        if getattr(self, '_results_stale', False):
            base.dlg_info(
                self, '色单已修改，结果需重新查找',
                '下方结果仍来自上一次查询，为避免复制错图已暂停复制。\n\n'
                '请先按 Ctrl + Enter 或点「重新查找」，确认结果与当前色单一致后再复制。')
            return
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
        self._copy_thread.progress.connect(self._on_copy_progress)
        self._copy_thread.done.connect(lambda n: self.on_copy_done(n, dest))
        self._copy_thread.failed.connect(self.on_copy_fail)
        self._copy_thread.start()

    def _on_copy_progress(self, i, t):
        try:
            self.prog.setValue(i)
            self.status.setText(f'正在复制 {i}/{t}…')
            self.copy_btn.setText(f'复制中 {i}/{t}')
            self.copy_btn.setEnabled(False)
        except Exception:
            pass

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
            '3. 中央结果表点行查看标准色大图；宽屏停靠右侧详情，窄窗口用「详情」按钮打开抽屉。\n'
            '4. 绿色「标准色卡」才是该面料标准图；灰色「无标准色」是普通下单记录。\n'
            '5. 勾选后点底部「复制已选」；只复制图片，不改源文件。\n'
            '6. 底部「图片下载正常」表示钉钉图片通道可用；变成黄色提示时，先点它，按提示同步钉钉。\n'
            '7. 「反馈与建议」「使用说明」「视频教程」都在右上角「更多」菜单；反馈先存本机，接入钉钉表后统一同步。\n'
            '8. 左右面板可折叠、可拖动调宽；缩放窗口会自动切换宽屏/紧凑布局；Esc 关闭详情抽屉。')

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
            self._save_panel_widths()
            self.settings.setValue('dest', self.dest_edit.text().strip())
            e.ignore()
            self.hide_to_tray()
            return
        self.settings.setValue('geometry', self.saveGeometry())
        self._save_panel_widths()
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
        self._apply_breakpoint(force=True)
        QtCore.QTimer.singleShot(0, self._place_hint)
        for ms in (200, 600, 1400):
            QtCore.QTimer.singleShot(ms, lambda: base.dark_title_bar(self, False))
        # 子控件在窗口显示时才真正可见：显示后按当前模式再收敛一次。
        if not getattr(self, '_ui_mode_applied_once', False):
            self._ui_mode_applied_once = True
            try:
                self.apply_ui_mode(initial=True)
                # 无结果也要走一次详情渲染：宽屏下空详情列只显示一句提示，
                # 不能留「未选择记录 / 匹配证据 / 首选候选」这些空壳。
                self.refresh_detail()
            except Exception:
                traceback.print_exc()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if getattr(self, '_in_layout', False):
            return
        # 只按断点切换布局模式，不重建控件、不触发查询、不改输入/勾选/候选
        self._apply_breakpoint()
        self._refresh_chips_visibility()
        if getattr(self, '_detail_is_drawer', False):
            self._place_detail_drawer()
            if hasattr(self, '_drawer_timer'):
                self._drawer_timer.start()
        if hasattr(self, '_resize_timer'):
            self._resize_timer.start()
        self._place_hint()

    def _place_hint(self):
        if not hasattr(self, 'editor_hint'):
            return
        vp = self.editor.viewport()
        self.editor_hint.setGeometry(10, 10, max(0, vp.width() - 20),
                                     max(0, vp.height() - 20))



def main():
    app = QtWidgets.QApplication(sys.argv)
    base.force_light(app)
    base.install_translator(app)
    if os.path.exists(APP_ICON):
        app.setWindowIcon(QtGui.QIcon(APP_ICON))
    app.setStyleSheet(base.QSS + V2_QSS)
    f = app.font()
    f.setFamily('Microsoft YaHei UI')
    f.setPixelSize(13)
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
    if IS_PREVIEW and '--v41-query' in sys.argv:
        # 仅预览版：自动化验收时载入 --resume 文本后立即查询，不影响生产版。
        QtCore.QTimer.singleShot(800, w.do_search)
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

    app.exec()


if __name__ == '__main__':
    main()









