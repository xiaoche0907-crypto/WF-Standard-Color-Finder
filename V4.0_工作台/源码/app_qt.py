# -*- coding: utf-8 -*-
"""标准色查询助手 — Qt 界面（UI/UX Pro Max 规范：8pt 网格 / 固定列宽 / 统一基线）"""
import json
import os
import re
import sys
import time
import traceback
import threading

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt
from workspace_ui import FitImage, fit_window, natural_icon

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core
import dd

# ---- Design tokens（Productivity Tool 配色，来自 ui-ux-pro-max）----
PRIMARY = '#2563EB'
PRIMARY_HOVER = '#1D4ED8'
PRIMARY_SOFT = '#EFF6FF'
BG = '#F8FAFC'
SURFACE = '#FFFFFF'
BORDER = '#E2E8F0'
TEXT = '#1E293B'
MUTED = '#64748B'
SUCCESS = '#15803D'
SUCCESS_BG = '#F0FDF4'
WARN = '#B45309'
WARN_BG = '#FFF7ED'
DANGER = '#B91C1C'
DANGER_BG = '#FEF2F2'


def dd_test_first_pools(category, records):
    """返回 (标准色集合优先池, 其他表兜底池)。

    - 全品（category 为空）：先标准色集合，标准色集合没有标准卡，才查正式 11 张分表；
    - 选中标准色集合：同样先标准色集合，找不到再正式表；
    - 选中某个正式分类：仍然先查标准色集合；只有标准色集合没有这张卡，才回查该分表。
    正常操作永远先吃标准色集合，其他分表只是兜底，不抢主范围。
    """
    test_name = dd.TEST_SHEET[0]
    test_recs = [r for r in records if r.get('sheet') == test_name]
    if category == test_name:
        return test_recs, [r for r in records
                           if r.get('sheet') not in (test_name, dd.PRINT_SHEET[0])]
    if category:
        return test_recs, [r for r in records if r.get('sheet') == category]
    return test_recs, [r for r in records
                       if r.get('sheet') not in (test_name, dd.PRINT_SHEET[0])]


def search_dd_test_first(reqs, shared, records, category='', topn=6, dd_topn=5):
    primary, other = dd_test_first_pools(category, records)
    if not primary:
        return core.match_requests(reqs, shared, other, topn=topn, dd_topn=dd_topn)
    out = core.match_requests(reqs, [], primary, topn=topn, dd_topn=dd_topn)
    # 标准色集合优先池里也必须按「厂家+面料品名+色号」字段收窄；
    # 否则同厂家同色号 1 的 RL062 / RL757 会被一起带出来，用户看到的第二条就是错品名。
    for x in out:
        x['cands'] = [
            (s, r) for s, r in x.get('cands', [])
            if core.test_table_candidate(r, x['req'])
        ]
        if not x['cands']:
            # 430/147 这类记录可能被粗排筛掉；按字段直接回扫标准色集合，
            # 不让同一色号的错误产品候选顶上来。
            direct = [r for r in primary
                      if core.test_table_candidate(r, x['req'])]
            if not direct:
                # 字段匹配失败但同品名组唯一：A73 只写 image.png 的卡也能取回，
                # 前提是全表唯一，避免放宽成同品类整批猜测。
                one = core.alias_test_table_fallback(x['req'], primary)
                if one:
                    direct = [one]
                    x['_alias_hit'] = True
            if direct:
                direct.sort(key=lambda r: (
                    -core.record_text_color_score(r, x['req']),
                    -core.image_color_score(r, x['req']),
                    -(core.score_dd(x['req'], r) or 0),
                    len(str(r.get('fname') or ''))))
                x['cands'] = [((core.score_dd(x['req'], r) or 0), r)
                              for r in direct[:topn]]
    # 标准色集合优先不等于“标准色集合有候选就无条件用”：
    # 标准色集合里同码异色、组合条纹卡、或产品款号对不上时，必须回正式分表找正确标准卡。
    missing = [
        x['req'] for x in out
        if not x.get('_alias_hit')
        and (not x['cands']
             or not core.is_test_table_standard(x['cands'][0][1], x['req']))
    ]
    if missing and other:
        fallback = core.match_requests(missing, shared, other,
                                       topn=topn, dd_topn=dd_topn)
        at = {id(x['req']): i for i, x in enumerate(out)}
        for x in fallback:
            out[at[id(x['req'])]] = x
    return out


# ---- 网格 ---- GAP=12 STEP, PAD=16
PAD = 16
GAP = 12
CARD_H = 136
THUMB_W, THUMB_H = 84, 112
BADGE_W = 78
RAIL_W = 286

def asset_path(name):
    if getattr(sys, 'frozen', False):
        base = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, name)


SAMPLE_TEXT = '''杏色-["短袖T恤:大身:彬盛纺织-BS-1255-HR28361-A/(杏色)", "休闲裤:大身:彬盛纺织-BS-1255-HR28361-A/(杏色)"]
黑色-["短袖T恤:大身:瑞利纺织-加厚S278-黑色/(黑色)", "休闲裤:大身:瑞利纺织-加厚S278-黑色/(黑色)"]
卡其色-["短袖T恤:大身:彬盛纺织-BS-1255-31/(卡其色)", "休闲裤:大身:彬盛纺织-BS-1255-31/(卡其色)"]
酒红色-["短袖T恤:大身:彬盛纺织-BS-1255-77/(酒红色)", "休闲裤:大身:彬盛纺织-BS-1255-77/(酒红色)"]
黑灰色-["短袖T恤:大身:彬盛纺织-BS-1255-70/(黑灰色)", "休闲裤:大身:彬盛纺织-BS-1255-70/(黑灰色)"]
绿色-["短袖T恤:大身:彬盛纺织-BS-1255-41/(绿色)", "休闲裤:大身:彬盛纺织-BS-1255-41/(绿色)"]
浅蓝色-["短袖T恤:大身:彬盛纺织-BS-1255-83/(浅蓝色)", "休闲裤:大身:彬盛纺织-BS-1255-83/(浅蓝色)"]
紫色-["短袖T恤:大身:彬盛纺织-BS-1255-62/(紫色)", "休闲裤:大身:彬盛纺织-BS-1255-62/(紫色)"]
深粉色-["短袖T恤:大身:彬盛纺织-BS-1255-4/(深粉色)", "休闲裤:大身:彬盛纺织-BS-1255-4/(深粉色)"]
巧克力色-["短袖T恤:大身:彬盛纺织-BS-1255-HT30441-A/(深咖色)", "休闲裤:大身:彬盛纺织-BS-1255-HT30441-A/(深咖色)"]
灰杏色-["短袖T恤:大身:彬盛纺织-BS-1255-HT30557-A/(浅花灰)", "休闲裤:大身:彬盛纺织-BS-1255-HT30557-A/(浅花灰)"]'''

QSS = '''
* { font-family: "Microsoft YaHei UI", "Microsoft YaHei"; font-size: 9.5pt; color: %(TEXT)s; }
QMainWindow, QWidget#root, QWidget#body { background: %(BG)s; }
QToolTip { background: #0F172A; color: #FFFFFF; border: none; padding: 6px 8px; }

/* ---------------- header ---------------- */
QFrame#header { background: %(SURFACE)s; border-bottom: 1px solid %(BORDER)s; }
QLabel#hTitle { color: %(TEXT)s; font-size: 15pt; font-weight: 700; }
QLabel#hSub { color: %(MUTED)s; font-size: 8.5pt; }
QLabel#hInfo { color: %(MUTED)s; font-size: 8.5pt; }
QLabel#hChip { color: %(MUTED)s; background: %(BG)s; border: 1px solid %(BORDER)s;
               border-radius: 11px; padding: 4px 10px; font-size: 8.5pt; }
QPushButton#mini { border: none; background: transparent; color: %(MUTED)s;
                   padding: 4px 8px; font-size: 8.5pt; border-radius: 4px; }
QPushButton#mini:hover { color: %(PRIMARY)s; background: %(PRIMARY_SOFT)s; }
QLabel#countChip { color: %(PRIMARY)s; background: %(PRIMARY_SOFT)s; border: 1px solid #DBEAFE;
                   border-radius: 10px; padding: 3px 9px; font-size: 8.5pt; font-weight: 700; }
QLabel#countChip.muted { color: %(MUTED)s; background: #F1F5F9; border-color: %(BORDER)s; font-weight: 400; }

/* ---------------- cards / sections ---------------- */
QFrame#section { background: %(SURFACE)s; border: 1px solid %(BORDER)s; border-radius: 10px; }
QLabel#stepNo { color: #FFFFFF; background: %(PRIMARY)s; border-radius: 9px;
                font-size: 8pt; font-weight: 700; }
QLabel#stepNo.alt { background: #94A3B8; }
QLabel#secTitle { color: %(TEXT)s; font-size: 10.5pt; font-weight: 700; }
QLabel#secHint { color: %(MUTED)s; font-size: 8.5pt; }
QLabel#roChip { color: #B91C1C; background: #FEF2F2; border: 1px solid #FECACA; border-radius: 10px; padding: 3px 9px; font-size: 8.5pt; }
QLabel#tipsBox { color: #475569; background: #F8FAFC; border: 1px dashed #CBD5E1;
                  border-radius: 8px; padding: 7px 10px; font-size: 8.3pt; }

/* ---------------- inputs ---------------- */
QTextEdit#editor { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 8px;
                   padding: 8px 10px; color: %(TEXT)s;
                   font-family: Consolas, "Microsoft YaHei UI"; font-size: 9pt;
                   selection-background-color: %(PRIMARY)s; selection-color: white; }
QTextEdit#editor:focus { border: 1px solid %(PRIMARY)s; }
QLineEdit { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 8px;
            padding: 0 10px; min-height: 32px; color: %(TEXT)s; }
QLineEdit:focus { border: 1px solid %(PRIMARY)s; }

QPushButton { background: #FFFFFF; color: %(TEXT)s; border: 1px solid %(BORDER)s;
              border-radius: 8px; padding: 0 14px; min-height: 32px; font-size: 9pt; }
QPushButton:hover { background: %(BG)s; border-color: #CBD5E1; }
QPushButton:pressed { background: #F1F5F9; }
QPushButton:disabled { color: #94A3B8; background: #F8FAFC; border-color: %(BORDER)s; }
QPushButton#primary { background: %(PRIMARY)s; color: #FFFFFF; border: none; font-weight: 700; }
QPushButton#primary:hover { background: %(PRIMARY_HOVER)s; }
QPushButton#primary:disabled { background: #BFDBFE; color: #FFFFFF; }
QPushButton#ghost { background: transparent; color: %(MUTED)s; border: none;
                    padding: 0 8px; min-height: 24px; font-size: 8.5pt; border-radius: 4px; }
QPushButton#ghost:hover { color: %(PRIMARY)s; background: %(PRIMARY_SOFT)s; }
QPushButton#secondary { background: #FFFFFF; color: #475569; border: 1px solid %(BORDER)s;
                        border-radius: 8px; padding: 0 14px; min-height: 34px; font-size: 9pt; }
QPushButton#secondary:hover { background: #F8FAFC; border-color: #CBD5E1; color: %(TEXT)s; }
QPushButton#bulk { background: #FFFFFF; color: #475569; border: 1px solid %(BORDER)s;
                   border-radius: 7px; padding: 0 10px; min-height: 28px; font-size: 8.5pt; }
QPushButton#bulk:hover { background: %(PRIMARY_SOFT)s; color: %(PRIMARY)s; border-color: #BFDBFE; }

/* ---------------- result cards ---------------- */
QFrame#card { background: %(SURFACE)s; border: 1px solid %(BORDER)s; border-radius: 10px; }
QFrame#card:hover { border: 1px solid #BFDBFE; background: #FCFDFF; }
QLabel#idxNo { color: #94A3B8; font-size: 8pt; }
QLabel#colorName { color: %(TEXT)s; font-size: 11.5pt; font-weight: 700; }
QLabel#chip { color: #475569; background: #F1F5F9; border-radius: 4px;
              padding: 2px 7px; font-size: 8pt; }
QLabel#stdChip { color: #1D4ED8; background: #DBEAFE; border: 1px solid #93C5FD;
                 border-radius: 4px; padding: 2px 7px; font-size: 8pt; font-weight: 700; }
QLabel#srcChip { color: #64748B; background: #F1F5F9; border-radius: 4px;
                 padding: 2px 7px; font-size: 8pt; font-weight: 600; }
QLabel#srcChip[dd="true"] { color: #1D4ED8; background: #EFF6FF; }
QLabel#srcChip[std="true"] { color: #15803D; background: #DCFCE7; border: 1px solid #86EFAC; }
QLabel#fname { color: %(TEXT)s; font-size: 9pt; }
QLabel#meta { color: %(MUTED)s; font-size: 8.5pt; }
QLabel#cardHint { color: #B45309; font-size: 8.2pt; }
QLabel#railLabel { color: #94A3B8; font-size: 8pt; }
QLabel#thumb { background: #F1F5F9; border: 1px solid %(BORDER)s; border-radius: 6px; color: %(MUTED)s; }

QListWidget#resultList { background: #FFFFFF; border: 1px solid %(BORDER)s;
                         border-radius: 8px; padding: 4px; }
QListWidget#resultList::item { padding: 6px 4px; border-bottom: 1px solid #F1F5F9; }
QListWidget#resultList::item:selected { background: %(PRIMARY_SOFT)s; color: %(TEXT)s;
                                        border-radius: 6px; }

/* ---------------- empty state ---------------- */
QFrame#emptyBox { background: #FFFFFF; border: 1px dashed #CBD5E1; border-radius: 14px; }
QLabel#emptyTitle { color: %(TEXT)s; font-size: 11pt; font-weight: 700; }
QLabel#emptySub { color: #475569; font-size: 9pt; }
QLabel#emptyHint { color: #94A3B8; font-size: 8.5pt; }
QLabel#parsedChip { color: %(MUTED)s; background: #F1F5F9; border: 1px solid %(BORDER)s;
                    border-radius: 10px; padding: 2px 9px; font-size: 8.5pt; }
QLabel#parsedChip[on="true"] { color: %(PRIMARY)s; background: %(PRIMARY_SOFT)s; border-color: #DBEAFE; }
QLabel#hintKey { color: #94A3B8; font-size: 8pt; }

/* ---------------- misc ---------------- */
QComboBox { border: 1px solid %(BORDER)s; border-radius: 8px; padding: 0 26px 0 10px;
            min-height: 30px; background: #FFFFFF; color: %(TEXT)s; }
QComboBox#catCombo { min-height: 34px; padding-left: 12px; }
QComboBox:hover { border-color: #CBD5E1; }
QComboBox:focus { border-color: %(PRIMARY)s; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right;
                       width: 30px; border: none; background: transparent; }
QComboBox::down-arrow { image: url("%(ARROW)s"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { border: 1px solid %(BORDER)s; border-radius: 8px;
                              background: #FFFFFF; color: %(TEXT)s; outline: 0; padding: 4px;
                              selection-background-color: %(PRIMARY_SOFT)s;
                              selection-color: %(PRIMARY)s; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 0 12px; color: %(TEXT)s; }
QComboBox QAbstractItemView::item:hover { background: #F1F5F9; }
QComboBox QAbstractItemView::item:selected { background: %(PRIMARY_SOFT)s; color: %(PRIMARY)s; }

/* 菜单 / 列表 / 对话框：强制浅色，不受系统深色模式影响 */
QMenu { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 18px; color: %(TEXT)s; border-radius: 6px; }
QMenu::item:selected { background: %(PRIMARY_SOFT)s; color: %(PRIMARY)s; }
QListView, QTreeView { background: #FFFFFF; color: %(TEXT)s; outline: 0; }
QTreeView::item { min-height: 24px; }
QHeaderView::section { background: %(BG)s; color: %(MUTED)s; border: none;
                       border-bottom: 1px solid %(BORDER)s; padding: 5px 8px; }
QLineEdit#fileNameEdit { background: #FFFFFF; color: %(TEXT)s; }
QFileDialog { background: %(SURFACE)s; }
QFileDialog QLabel { color: %(TEXT)s; }
QFileDialog QToolButton { background: transparent; border: none; border-radius: 6px; padding: 4px; }
QFileDialog QToolButton:hover { background: %(BG)s; }
QFileDialog QPushButton { min-height: 30px; border-radius: 8px; padding: 0 16px; }
QFileDialog QPushButton:default { background: %(PRIMARY)s; color: #FFFFFF; border: none; font-weight: 700; }
QFileDialog QPushButton:default:hover { background: %(PRIMARY_HOVER)s; }
QFileDialog QComboBox { min-height: 28px; }
QCheckBox { color: %(TEXT)s; spacing: 8px; font-size: 8.5pt; }
QCheckBox#printToggle { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 8px;
                         padding: 0 10px; font-weight: 600; }
QCheckBox#printToggle:checked { background: %(PRIMARY_SOFT)s; border-color: #DBEAFE;
                                  color: %(PRIMARY)s; }
QCheckBox#confirmToggle { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 8px;
                          padding: 0 10px; font-weight: 600; }
QCheckBox#confirmToggle:checked { background: %(PRIMARY_SOFT)s; border-color: #DBEAFE;
                                 color: %(PRIMARY)s; }
QCheckBox::indicator { width: 16px; height: 16px; }
QProgressBar { border: none; border-radius: 2px; background: #E2E8F0; height: 4px; }
QProgressBar::chunk { background: %(PRIMARY)s; border-radius: 2px; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 0 2px 0; }
QScrollBar::handle:vertical { background: #CBD5E1; border-radius: 4px; min-height: 40px; }
QScrollBar::handle:vertical:hover { background: #94A3B8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

QPushButton#linkBtn { background: transparent; color: %(PRIMARY)s; border: none;
                      padding: 0; min-height: 22px; font-size: 8.3pt; text-align: left; }
QPushButton#linkBtn:hover { color: %(PRIMARY_HOVER)s; text-decoration: underline; }
QDialog#fixDlg { background: #FFFFFF; }
QLabel#fixTitle { color: %(TEXT)s; font-size: 13pt; font-weight: 700; }
QLabel#fixSub { color: %(MUTED)s; font-size: 8.5pt; }
QLabel#fixHint { color: %(MUTED)s; font-size: 8.5pt; }
QTableWidget#confirmTable { background: #FFFFFF; border: 1px solid %(BORDER)s;
                            gridline-color: #F1F5F9; alternate-background-color: #F8FAFC; }
QTableWidget#confirmTable::item { padding: 4px 6px; }
QHeaderView#confirmTable QHeaderView::section { background: #FFFFFF; }
QLabel#fixField { color: #475569; font-size: 8.8pt; font-weight: 700; }
QLabel#fixOriginal { color: #475569; background: #F8FAFC; border: 1px solid %(BORDER)s;
                     border-radius: 8px; padding: 8px 10px; font-family: "Microsoft YaHei UI";
                     font-size: 8.5pt; }
QListWidget#fixList { background: #FFFFFF; border: 1px solid %(BORDER)s; border-radius: 8px;
                      padding: 4px; outline: 0; }
QListWidget#fixList::item { padding: 7px 8px; border-radius: 6px; }
QListWidget#fixList::item:selected { background: %(PRIMARY_SOFT)s; color: %(PRIMARY)s; }
QLabel#fixPreview { background: #F8FAFC; border: 1px solid %(BORDER)s; border-radius: 8px;
                     color: %(MUTED)s; font-size: 8.3pt; }

QDialog#uiDlg { background: #FFFFFF; }
QLabel#dlgTitle { color: %(TEXT)s; font-size: 12pt; font-weight: 700; }
QLabel#dlgText { color: #334155; font-size: 9.5pt; }
QPlainTextEdit#dlgDetail { background: #F8FAFC; border: 1px solid %(BORDER)s; border-radius: 8px;
                           color: #475569; font-family: "Consolas", "Cascadia Mono", "Microsoft YaHei";
                           font-size: 8.5pt; padding: 6px; }
QPushButton#dlgPrimary { background: %(PRIMARY)s; color: #FFFFFF; border: none;
                         font-weight: 700; min-width: 84px; }
QPushButton#dlgPrimary:hover { background: %(PRIMARY_HOVER)s; }
QPushButton#dlgDanger { background: %(DANGER)s; color: #FFFFFF; border: none;
                        font-weight: 700; min-width: 84px; }
QPushButton#dlgDanger:hover { background: #991B1B; }
QPushButton#dlgGhost { background: #FFFFFF; color: #475569; border: 1px solid %(BORDER)s; min-width: 84px; }
QPushButton#dlgGhost:hover { background: %(BG)s; border-color: #CBD5E1; }
''' % dict(PRIMARY=PRIMARY, PRIMARY_HOVER=PRIMARY_HOVER, PRIMARY_SOFT=PRIMARY_SOFT,
           BG=BG, SURFACE=SURFACE, BORDER=BORDER, TEXT=TEXT, MUTED=MUTED,
           WARN=WARN, WARN_BG=WARN_BG, DANGER=DANGER,
           ARROW=asset_path('chevron_down.png').replace('\\', '/'))


def glyph_pixmap(kind, size, color):
    pm = QtGui.QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor(color))
    pen.setWidthF(3.0)
    p.setPen(pen)
    box = size * 2
    if kind == 'search':
        d = box * 0.56
        p.drawEllipse(QtCore.QPointF(box * 0.44, box * 0.44), d / 2, d / 2)
        p.drawLine(QtCore.QPointF(box * 0.42 + d * 0.42, box * 0.42 + d * 0.42),
                   QtCore.QPointF(box * 0.86, box * 0.86))
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def lvl_style(lvl):
    return {
        '高': (SUCCESS_BG, SUCCESS),
        '中': (WARN_BG, WARN),
        '低': (DANGER_BG, DANGER),
    }.get(lvl, (DANGER_BG, DANGER))


# ---------------- 自绘对话框（不跟随系统深色模式，避免黑底黑字） ----------------
DIALOG_TONES = {'info': PRIMARY, 'warn': '#B45309', 'error': '#DC2626', 'success': SUCCESS}


class UiDialog(QtWidgets.QDialog):
    def __init__(self, parent, title, text, detail='', ok='确定', cancel=None, tone='info'):
        super().__init__(parent)
        self.setObjectName('uiDlg')
        self.setWindowTitle(title)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setModal(True)
        self.setFixedWidth(500)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(0)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(12)
        ic = QtWidgets.QLabel()
        ic.setFixedSize(36, 36)
        ic.setPixmap(self._badge(tone))
        head.addWidget(ic, 0, Qt.AlignTop)
        tl = QtWidgets.QLabel(title)
        tl.setObjectName('dlgTitle')
        tl.setTextFormat(Qt.PlainText)
        head.addWidget(tl, 1, Qt.AlignVCenter)
        lay.addLayout(head)

        lay.addSpacing(8)
        body = QtWidgets.QLabel(text)
        body.setObjectName('dlgText')
        body.setTextFormat(Qt.PlainText)
        body.setWordWrap(True)
        body.setContentsMargins(48, 0, 0, 0)
        lay.addWidget(body)

        if detail:
            lay.addSpacing(12)
            de = QtWidgets.QPlainTextEdit(detail)
            de.setObjectName('dlgDetail')
            de.setReadOnly(True)
            de.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
            de.setFixedHeight(min(196, 28 * min(detail.count('\n') + 1, 7) + 12))
            lay.addWidget(de)

        lay.addSpacing(20)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        if cancel:
            b_cancel = QtWidgets.QPushButton(cancel)
            b_cancel.setObjectName('dlgGhost')
            b_cancel.setCursor(Qt.PointingHandCursor)
            b_cancel.clicked.connect(self.reject)
            row.addWidget(b_cancel)
        b_ok = QtWidgets.QPushButton(ok)
        b_ok.setObjectName('dlgDanger' if tone == 'error' else 'dlgPrimary')
        b_ok.setCursor(Qt.PointingHandCursor)
        b_ok.setDefault(True)
        b_ok.clicked.connect(self.accept)
        row.addWidget(b_ok)
        lay.addLayout(row)

    def _badge(self, tone):
        color = DIALOG_TONES.get(tone, PRIMARY)
        pm = QtGui.QPixmap(72, 72)
        pm.fill(Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(color))
        p.drawEllipse(3, 3, 66, 66)
        glyph = {'info': 'i', 'warn': '!', 'error': '!', 'success': '✓'}.get(tone, 'i')
        f = p.font()
        f.setPixelSize(36)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QtGui.QColor('#FFFFFF'))
        p.drawText(pm.rect(), Qt.AlignCenter, glyph)
        p.end()
        pm.setDevicePixelRatio(2)
        return pm

    def showEvent(self, ev):
        super().showEvent(ev)
        par = self.parentWidget()
        if par:
            g = par.window().frameGeometry()
            self.move(g.center().x() - self.width() // 2,
                      g.center().y() - self.height() // 2)
        dark_title_bar(self, False)


def dlg_info(parent, title, text, detail=''):
    UiDialog(parent, title, text, detail, ok='知道了', tone='info').exec()


def dlg_warn(parent, title, text, detail=''):
    UiDialog(parent, title, text, detail, ok='知道了', tone='warn').exec()


def dlg_error(parent, title, text, detail=''):
    UiDialog(parent, title, text, detail, ok='关闭', tone='error').exec()


def dlg_confirm(parent, title, text, ok='确定', tone='info'):
    return UiDialog(parent, title, text, '', ok=ok, cancel='取消', tone=tone).exec() == QtWidgets.QDialog.Accepted


class ElideLabel(QtWidgets.QLabel):
    """单行省略，保证卡片高度稳定、基线不跳动。"""

    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self._full = text
        self.setWordWrap(False)
        self.setText(text)

    def setText(self, text):
        self._full = text or ''
        self._apply()

    def full_text(self):
        return self._full

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply()

    def _apply(self):
        w = max(self.width() - 2, 60)
        QtWidgets.QLabel.setText(self, self.fontMetrics().elidedText(self._full, Qt.ElideMiddle, w))


class CheckMark(QtWidgets.QAbstractButton):
    """自绘勾选框：圆角方块 + 白色对勾，尺寸恒定，避免系统主题干扰。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(18, 18)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(1, 1, 16, 16)
        enabled = self.isEnabled()
        if self.isChecked():
            col = PRIMARY if enabled else '#BFDBFE'
            p.setPen(QtGui.QPen(QtGui.QColor(col), 1))
            p.setBrush(QtGui.QColor(col))
        else:
            p.setPen(QtGui.QPen(QtGui.QColor(PRIMARY if (self._hover and enabled) else '#CBD5E1'), 1))
            p.setBrush(QtGui.QColor('#FFFFFF'))
        p.drawRoundedRect(r, 4, 4)
        if self.isChecked():
            p.setPen(QtGui.QPen(QtGui.QColor('#FFFFFF'), 2))
            path = QtGui.QPainterPath()
            path.moveTo(5.2, 9.2)
            path.lineTo(7.8, 11.8)
            path.lineTo(12.8, 6.4)
            p.drawPath(path)
        if self.hasFocus():
            p.setPen(QtGui.QPen(QtGui.QColor('#93C5FD'), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QtCore.QRectF(0.5, 0.5, 17, 17), 5, 5)
        p.end()


class ScanThread(QtCore.QThread):
    progress = QtCore.Signal(int)
    done = QtCore.Signal(list)
    failed = QtCore.Signal(str)

    def run(self):
        try:
            recs = core.scan_share(lambda n: self.progress.emit(n))
            core.save_cache(recs)
            self.done.emit(recs)
        except Exception as e:
            self.failed.emit(str(e))


class SyncThread(QtCore.QThread):
    stage = QtCore.Signal(str)
    progress = QtCore.Signal(int, int, str)
    done = QtCore.Signal(list)
    failed = QtCore.Signal(str)

    def __init__(self, items, cookies=''):
        super().__init__()
        self.items = items
        self.cookies = cookies
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            self.stage.emit(f'共 {len(self.items)} 条，正在下载缩略图…')
            dd.download_thumbs(self.items, self.cookies,
                               progress=lambda i, t, m: self.progress.emit(i, t, m),
                               stop=lambda: self._stop)
            items = self.items
            dd.save_index(items)
            self.done.emit(items)
        except Exception as e:
            self.failed.emit(str(e) + '\n' + traceback.format_exc())


class CopyThread(QtCore.QThread):
    progress = QtCore.Signal(int, int)
    done = QtCore.Signal(int)
    failed = QtCore.Signal(str)

    def __init__(self, items, dest, manifest, filename_mode='stem', duplicate_mode='number'):
        super().__init__()
        self.items, self.dest, self.manifest = items, dest, manifest
        self.filename_mode = filename_mode
        self.duplicate_mode = duplicate_mode

    def run(self):
        try:
            rows = core.copy_selected(self.items, self.dest,
                                      progress=lambda i, t: self.progress.emit(i, t),
                                      make_manifest=self.manifest,
                                      filename_mode=self.filename_mode,
                                      duplicate_mode=self.duplicate_mode)
            self.done.emit(len(rows))
        except Exception as e:
            self.failed.emit(str(e) + '\n' + traceback.format_exc())


class SearchThread(QtCore.QThread):
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def __init__(self, reqs, shared, dd_recs, category='', print_mode=False,
                 test_only=False):
        super().__init__()
        self.reqs = reqs
        self.shared = shared
        self.dd_recs = dd_recs
        self.category = category
        self.print_mode = print_mode
        self.test_only = test_only

    def run(self):
        try:
            dd_recs = self.dd_recs
            if self.print_mode:
                # 印花大类：全部分表一起找；选了面料分类才收窄，不把 0-印花库当成唯一来源。
                if self.category:
                    dd_recs = [r for r in dd_recs if r.get('sheet') == self.category]
                # 钉钉没有的新花型/新色号，共享盘里可能已经有图；共享盘只读兜底。
                self.done.emit(core.match_print_requests(
                    self.reqs, list(dd_recs) + list(self.shared or []), topn=8))
                return
            if self.test_only:
                # 用户明确要求“只查标准色集合”：标准色集合没有这个色号就留空，
                # 不拿正式分表或共享盘顶替。候选底线是「标准色号 + 产品款号」
                # 对上；标准色集合颜色列常为空或写得粗，不能因此把真实测试卡全清空。
                dd_recs = [r for r in dd_recs
                           if r.get('sheet') == dd.TEST_SHEET[0]]
                # 严格兜底仅遍历同结构色号行。按原序保留重复卡，精确判定仍交给 core。
                by_code = {}
                for rec in dd_recs:
                    keys = {core.norm_code(v) for v in
                            [rec.get('std_code'), rec.get('code'), *(rec.get('codes') or [])]}
                    for key in list(keys):
                        if key.startswith('E') and key[1:].isdigit():
                            keys.add(key[1:])
                        for suffix in ('号花', '号条纹'):
                            if key.endswith(suffix):
                                keys.add(key[:-len(suffix)])
                    for key in keys:
                        if key:
                            by_code.setdefault(key, []).append(rec)
                out = core.match_requests(self.reqs, [], dd_recs, topn=6)
                for x in out:
                    kept = [
                        (s, r) for s, r in x.get('cands', [])
                        if core.test_table_candidate(r, x['req'])
                    ]
                    if not kept:
                        # match_requests 的粗排会把「只有色号、面料是 image.png」的
                        # 标准色集合卡筛掉（430/147 就是这种）。严格模式直接回扫标准色集合，
                        # 同色号多张时按图片主色把正确颜色排前面。
                        q = x['req']
                        std = core.norm_code((q.std_code or q.seq or '').strip().strip('#')).strip('#')
                        pool = dd_recs if std.startswith('E') and std[1:].isdigit() else by_code.get(std, ())
                        direct = [r for r in pool
                                  if core.test_table_candidate(r, x['req'])]
                        # 只收有颜色/图色证据的卡，避免同色号 1 把一堆无关测试卡带出来。
                        if core.request_is_pattern(x['req']):
                            direct = [r for r in direct
                                      if (core.record_text_color_score(r, x['req']) >= 75
                                          or (core.record_fabric_name(r)
                                              and core.product_code_key(x['req'].code)
                                              in core.product_code_key(core.record_fabric_name(r)))
                                          or core.fabric_alias_matches(r, x['req'].fabric, x['req'].code))]
                        else:
                            direct = [r for r in direct
                                      if (core.record_text_color_score(r, x['req']) >= 75
                                          or core.image_color_score(r, x['req']) >= 80
                                          # 标准色集合已能按「厂家+面料品名」字段精确取卡时，
                                          # 乳白/米黄这类图色会被颜色算法判成白色；
                                          # 不能因此把字段证据正确的 396 黄色标准卡清空。
                                          or (core.record_fabric_name(r)
                                              and core.product_code_key(x['req'].code)
                                              in core.product_code_key(core.record_fabric_name(r)))
                                          or core.fabric_alias_matches(r, x['req'].fabric, x['req'].code))]
                        if not direct:
                            one = core.alias_test_table_fallback(x['req'], pool)
                            if one:
                                direct = [one]
                        if direct:
                            direct.sort(key=lambda r: (
                                -core.record_text_color_score(r, x['req']),
                                -core.image_color_score(r, x['req']),
                                -(core.score_dd(x['req'], r) or 0),
                                len(str(r.get('fname') or ''))))
                            kept = [((core.score_dd(x['req'], r) or 0), r)
                                    for r in direct[:6]]
                        numbered = core._NUMBERED_ORDER_LINE.fullmatch(q.raw)
                        explicit_number = (numbered and std.isdigit()
                                           and core.norm_code(numbered['std']) == std)
                        if not kept and (explicit_number or re.fullmatch(r'[A-Z]{1,6}\d{5,12}-[A-Z]', std)):
                            # 完整卡号和面料编码均吻合的已标标准卡，厂家冲突时只供人工核对。
                            possible = []
                            fabric_code = core.norm_code(q.code)
                            for rec in pool:
                                if (fabric_code and core.is_standard_record(rec)
                                        and core.norm_code(rec.get('std_code')) == std
                                        and core.record_maker(rec) and q.brand
                                        and re.match(re.escape(fabric_code) + r'(?![A-Z0-9])',
                                                     core.norm_code(core.record_fabric_name(rec)))
                                        and not core.test_table_candidate(rec, q)):
                                    possible.append(rec)
                            if len(possible) == 1:
                                kept = [(0, dict(possible[0], _manufacturer_review=True))]
                    x['cands'] = kept
                self.done.emit(out)
                return
            if not self.category:
                # 印花库单独查，不参与标准色混排，避免印花行号/花号污染标准色结果。
                dd_recs = [r for r in dd_recs if r.get('sheet') != dd.PRINT_SHEET[0]]
            # 标准色集合优先；标准色集合完全没有标准卡时，才回退到其他表（品类选择只限制兜底池）。
            self.done.emit(search_dd_test_first(
                self.reqs, self.shared, dd_recs, self.category, topn=6))
            return
        except Exception as e:
            self.failed.emit(str(e) + '\n' + traceback.format_exc())


class CategoryCombo(QtWidgets.QComboBox):
    """分类下拉：用自绘浅色 QMenu 代替 Windows 原生黑色弹层，保持和主界面一致。"""

    def showPopup(self):
        menu = QtWidgets.QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.setStyleSheet('QMenu::item {padding:5px 24px 5px 12px;}')
        menu.setMinimumWidth(self.width())
        menu.setFont(self.font())
        for i in range(self.count()):
            act = menu.addAction(self.itemText(i).replace('&', '&&'))
            act.setData(i)
            act.setCheckable(True)
            act.setChecked(i == self.currentIndex())
            tip = self.itemData(i, Qt.ToolTipRole)
            if tip:
                act.setToolTip(str(tip))
        pos = self.mapToGlobal(QtCore.QPoint(0, self.height() + 6))
        menu.triggered.connect(self._pick_menu)
        self._popup_menu = menu
        menu.popup(pos)

    def _pick_menu(self, act):
        idx = act.data()
        if idx is not None:
            self.setCurrentIndex(int(idx))


class SafeComboBox(QtWidgets.QComboBox):
    """候选只靠点击切换：滚轮无论展开与否都不改选中项，避免下滑时误换图。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setFocusPolicy(Qt.NoFocus)

    def wheelEvent(self, ev):
        ev.ignore()

    def showPopup(self):
        super().showPopup()
        if self.view():
            self.view().setFocusPolicy(Qt.NoFocus)


class FixSearchDialog(QtWidgets.QDialog):
    """单条深搜：字段可手改，再只对这一条查钉钉/共享盘索引。"""

    def __init__(self, card, parent=None):
        super().__init__(parent)
        self.card = card
        self.app = card.app
        self.results = []
        self.setObjectName('fixDlg')
        self.setWindowTitle('改条件重查')
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setModal(True)
        screen = self.screen().availableGeometry()
        self.resize(min(940, screen.width() - 32), min(680, screen.height() - 64))

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(8)
        title = QtWidgets.QLabel('改条件重查 · ' + (card.req.color or '当前色单'))
        title.setTextFormat(Qt.PlainText)
        title.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        title.setObjectName('fixTitle')
        lay.addWidget(title)
        sub = QtWidgets.QLabel(
            '清空不确定的字段，按回车只搜这一条。选择候选并点击“采用此候选”后才会更新。')
        sub.setObjectName('fixSub')
        sub.setWordWrap(True)
        lay.addWidget(sub)

        orig = QtWidgets.QLabel('原识别：' + card.req.raw)
        orig.setObjectName('fixOriginal')
        orig.setWordWrap(True)
        orig.setMaximumHeight(52)
        orig.setToolTip(card.req.raw)
        lay.addWidget(orig)

        fields = QtWidgets.QWidget()
        form = QtWidgets.QGridLayout(fields)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)

        # 大分类：对应钉钉的 11 张分表，下拉里直接显示分表短 ID。
        # 选了“2-锦高弹 / qVzXAj8”，就只在锦高弹分表里找，避免跨分类误命中。
        cat_host = QtWidgets.QWidget()
        cat_lay = QtWidgets.QVBoxLayout(cat_host)
        cat_lay.setContentsMargins(0, 0, 0, 0)
        cat_lay.setSpacing(4)
        cat_lab = QtWidgets.QLabel('查询分表')
        cat_lab.setObjectName('fixField')
        cat_lay.addWidget(cat_lab)
        self.cat_combo = CategoryCombo()
        self.cat_combo.setObjectName('catCombo')
        self.cat_combo.setFixedHeight(36)
        self.cat_combo.setStyleSheet('QComboBox#catCombo {min-height:34px;max-height:34px;}')
        self.cat_combo.setMinimumWidth(200)
        self.cat_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cat_combo.setToolTip(
            '默认「全品」= 先查标准色集合，标准色集合没有该色再查正式 11 张面料分表；\n'
            '共享盘默认关闭，开启后才兜底。\n\n'
            '分类包含：\n' + dd.CATEGORY_HELP)
        self.cat_combo.addItem('全品（默认 · 先查标准色集合）', '')
        for _name, _sid in dd.ALL_SHEETS:
            idx = self.cat_combo.count()
            _text = ('　↳ ' + dd.sheet_label(_name)
                     if _name == dd.TEST_SHEET[0] else dd.sheet_label(_name))
            self.cat_combo.addItem(_text, _name)
            self.cat_combo.setItemData(idx, dd.sheet_tip(_name, _sid), Qt.ToolTipRole)
        cur_sheet = ''
        if getattr(card, 'current', None):
            cur_sheet = card.current.get('sheet') or ''
        if cur_sheet:
            idx = self.cat_combo.findData(cur_sheet)
            if idx >= 0:
                self.cat_combo.setCurrentIndex(idx)
        cat_lay.addWidget(self.cat_combo)
        form.addWidget(cat_host, 0, 0)
        for i in range(3):
            form.setColumnStretch(i, 1)
            form.setRowMinimumHeight(i, 64)

        self.color_edit = self._field(form, 0, 1, '颜色', card.req.color,
                                      '如 卡其 / 活性黑 / 军绿')
        self.brand_edit = self._field(form, 0, 2, '厂家', card.req.vendor or card.req.brand,
                                      '如 盛氏布行 / 瑞利纺织')
        # 解析器没认出款号时，从原文里捞一个像款号的片段做初值，用户仍可改
        code_value = card.req.code
        if not code_value:
            mm = re.search(r'(?<![A-Za-z0-9])[A-Za-z]{1,6}[-_]?\d{3,}(?![A-Za-z0-9])',
                           card.req.raw or '')
            if mm:
                code_value = mm.group(0)
        self.code_edit = self._field(form, 1, 0, '款号', code_value,
                                     '如 SD301 / C-41428 / BS-1255')
        self.fabric_name_edit = self._field(
            form, 1, 2, '面料品名',
            getattr(card.req, 'fabric_name', '') or '',
            '如 彩棉拉架 / 高弹包芯纱 / 日本棉')
        # 真实色库表只有「品名 / 色号」两列；色号就是标准色，不再设重复输入框。
        # 牛仔色号只能取表里 9 列；表里为空就显示空，不能拿品名/编码顶替
        if getattr(card.req, 'is_denim', False):
            std_value = (card.req.std_display or '').strip()
        else:
            std_value = (card.req.std_code or card.req.std_display or card.req.seq or '').strip()
        code_norm = core.norm_code(code_value)
        if code_value and std_value.upper().startswith(code_value.upper() + '-'):
            std_value = std_value[len(code_value) + 1:]
        elif code_norm and std_value.upper().startswith(code_norm + '-'):
            std_value = std_value[len(code_norm) + 1:]
        self.seq_edit = self._field(form, 1, 1, '标准色号', std_value,
                                    '如 167 / QH266645 / 266303-A')
        self.seq_edit.setToolTip(
            '按真实色库表：品名 SD2503 + 色号 167，色号就是标准色。\n'
            '不要填成 SD2503-167，否则标准色会被重复截断。')
        # 兼容旧逻辑：标准色与色号是同一个字段
        self.std_edit = self.seq_edit
        self.kw_edit = self._field(form, 2, 0, 'ID / 文件名 / 备注关键词', '',
                                   '可选：锦高弹ID、SKU、彩棉小卫衣…', colspan=2)
        self.strict_chk = QtWidgets.QCheckBox('严格：所有填写的字段都要命中')
        self.strict_chk.setToolTip('不勾选时只要任一字段命中；找不到时建议取消严格或减少字段')
        form.addWidget(self.strict_chk, 2, 2, Qt.AlignBottom)
        fields.setFixedHeight(form.minimumSize().height())
        lay.addWidget(fields)

        self.status = QtWidgets.QLabel('修改字段后点“只搜这一条”。')
        self.status.setObjectName('fixSub')
        lay.addWidget(self.status)

        candidates = QtWidgets.QWidget()
        candidates.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Ignored)
        candidates.setMinimumHeight(100)
        body = QtWidgets.QHBoxLayout(candidates)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)
        self.list = QtWidgets.QListWidget()
        self.list.setObjectName('fixList')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setMinimumHeight(100)
        self.list.currentRowChanged.connect(self._on_pick)
        body.addWidget(self.list, 1)
        self.preview = QtWidgets.QLabel('选中候选后\n在这里预览')
        self.preview.setObjectName('fixPreview')
        self.preview.setFixedWidth(190)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(100)
        self.preview.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Ignored)
        body.addWidget(self.preview, 0)
        lay.addWidget(candidates, 1)

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        self.reset_btn = QtWidgets.QPushButton('恢复自动解析')
        self.reset_btn.setObjectName('dlgGhost')
        self.reset_btn.setCursor(Qt.PointingHandCursor)
        self.reset_btn.clicked.connect(self._reset_fields)
        row.addWidget(self.reset_btn)
        self.std_btn = QtWidgets.QPushButton('只查标准色号')
        self.std_btn.setObjectName('dlgGhost')
        self.std_btn.setCursor(Qt.PointingHandCursor)
        self.std_btn.setToolTip(
            '只按“标准色（WF 前编码）”在当前钉钉大分类里精确查，\n'
            '颜色/品牌/款号/关键词全部忽略；适合颜色名不准时先锁标准色号。\n'
            '共享盘不参与，避免跨分类图片混进来。')
        self.std_btn.clicked.connect(lambda: self.run_search(std_only=True))
        row.addWidget(self.std_btn)
        row.addStretch(1)
        cancel = QtWidgets.QPushButton('取消')
        cancel.setObjectName('dlgGhost')
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.search_btn = QtWidgets.QPushButton('只搜这一条')
        self.search_btn.setObjectName('dlgPrimary')
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.clicked.connect(self.run_search)
        row.addWidget(self.search_btn)
        self.use_btn = QtWidgets.QPushButton('采用此候选')
        self.use_btn.setObjectName('dlgPrimary')
        self.use_btn.setCursor(Qt.PointingHandCursor)
        self.use_btn.setEnabled(False)
        self.use_btn.clicked.connect(self.use_selected)
        row.addWidget(self.use_btn)
        lay.addLayout(row)

        # 回车默认动作必须是“只搜这一条”，不能落到“恢复自动解析”上；
        # 之前 reset_btn 是 QDialog 里的第一个按钮，回车会被它抢走，
        # 表现为字段刚改完按回车，状态一闪又回到“已恢复自动解析”。
        self.reset_btn.setAutoDefault(False)
        cancel.setAutoDefault(False)
        self.use_btn.setAutoDefault(False)
        self.search_btn.setAutoDefault(True)
        self.search_btn.setDefault(True)
        for field in (self.color_edit, self.brand_edit, self.code_edit,
                      self.fabric_name_edit, self.seq_edit, self.kw_edit):
            field.textChanged.connect(self._invalidate_results)
        self.cat_combo.currentIndexChanged.connect(self._invalidate_results)
        self.strict_chk.toggled.connect(self._invalidate_results)

    def _invalidate_results(self):
        self.results = []
        self.list.clear()
        self.use_btn.setEnabled(False)
        self.preview.setText('选中候选后\n在这里预览')
        self.status.setText('条件已更改，按回车重新搜索。')

    def _sync_pair(self, src, dst):
        if self._sync_lock:
            return
        if src.text() == dst.text():
            return
        self._sync_lock = True
        dst.setText(src.text())
        self._sync_lock = False

    def _field(self, grid, r, c, label, value, placeholder, colspan=1):
        host = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        lab = QtWidgets.QLabel(label)
        lab.setObjectName('fixField')
        v.addWidget(lab)
        edit = QtWidgets.QLineEdit(value or '')
        edit.setFixedHeight(36)
        edit.setPlaceholderText(placeholder)
        v.addWidget(edit)
        grid.addWidget(host, r, c, 1, colspan)
        return edit

    def _reset_fields(self):
        r = self.card.req
        self.color_edit.setText(r.color or '')
        self.brand_edit.setText(r.vendor or r.brand or '')
        code_value = r.code or ''
        if not code_value:
            mm = re.search(r'(?<![A-Za-z0-9])[A-Za-z]{1,6}[-_]?\d{3,}(?![A-Za-z0-9])',
                           r.raw or '')
            if mm:
                code_value = mm.group(0)
        self.code_edit.setText(code_value)
        self.fabric_name_edit.setText(getattr(r, 'fabric_name', '') or '')
        if getattr(r, 'is_denim', False):
            std_value = (r.std_display or '').strip()
        else:
            std_value = (r.std_code or r.std_display or r.seq or '').strip()
        if code_value and std_value.upper().startswith(code_value.upper() + '-'):
            std_value = std_value[len(code_value) + 1:]
        self.seq_edit.setText(std_value)
        self.kw_edit.clear()
        cur_sheet = ''
        if getattr(self.card, 'current', None):
            cur_sheet = self.card.current.get('sheet') or ''
        idx = self.cat_combo.findData(cur_sheet) if cur_sheet else 0
        self.cat_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.results = []
        self.list.clear()
        self.status.setText('已恢复自动解析结果，可继续修改后重搜。')
        self.use_btn.setEnabled(False)

    def _make_req(self):
        r = self.card.req
        color = self.color_edit.text().strip()
        brand_text = self.brand_edit.text().strip()
        req = core.Request(color, brand_text or r.fabric,
                          '', r.raw, r.part)
        # 弹窗显示完整厂家（盛氏布行）；索引里常用短名（盛氏）匹配。
        if r.vendor and brand_text == r.vendor:
            req.brand = r.brand
        else:
            req.brand = brand_text
        req.vendor = brand_text
        req.code = core.norm_code(self.code_edit.text())
        req.fabric_name = self.fabric_name_edit.text().strip()
        req.seq = self.seq_edit.text().strip()
        req.std_code = self.std_edit.text().strip()
        req.is_print = bool(getattr(r, 'is_print', False))
        return req

    def run_search(self, std_only=False):
        self._invalidate_results()
        std_val = self.std_edit.text().strip()
        if std_only and not std_val:
            self.status.setText('请先填写标准色号或花型编号。')
            self.std_edit.setFocus()
            return
        if not std_only and not any(e.text().strip() for e in (
                self.color_edit, self.brand_edit, self.code_edit,
                self.fabric_name_edit, self.seq_edit, self.std_edit,
                self.kw_edit)):
            self.status.setText('至少填一个字段再搜；不确定的字段可以先清空。')
            return
        category = self.cat_combo.currentData() or ''
        self.search_btn.setEnabled(False)
        self.std_btn.setEnabled(False)
        if std_only:
            self.search_btn.setText('正在查标准色号…')
            self.status.setText(
                (f'只在 {category} 分表里按标准色号精确查…' if category
                 else f'在钉钉全部分表里按标准色号精确查…'))
        else:
            self.search_btn.setText('正在索引里查找…')
            if category:
                self.status.setText(
                    f'正在 {category} 分表'
                    + (' + 共享盘索引里查找…' if self.app.use_shared else '里查找…'))
            else:
                self.status.setText(
                    f'正在查钉钉 {len(self.app.dd_records)} 条'
                    + (f' + 共享盘 {len(self.app.records)} 条索引…'
                       if self.app.use_shared else '（共享盘已关闭）…'))
        QtWidgets.QApplication.processEvents()
        try:
            dd_recs = self.app.dd_records
            if category:
                dd_primary = [rec for rec in dd_recs if rec.get('sheet') == category]
                dd_fallback = []
            else:
                dd_primary, dd_fallback = dd_test_first_pools('', dd_recs)
            print_like = bool(category == dd.PRINT_SHEET[0] or
                              getattr(getattr(self.card, 'req', None), 'is_print', False))

            def do_deep(pool, cat):
                if std_only:
                    # 只锁标准色号的精确模式：不混颜色，也不让共享盘跨分类图片进来
                    return core.deep_search(
                        std_code=std_val,
                        share_recs=[],
                        dd_recs=pool,
                        strict=False,
                        topn=40,
                        category=cat,
                        std_in_text=print_like,
                    )
                brand_value = self.brand_edit.text().strip()
                base_req = self.card.req
                if base_req.vendor and brand_value == base_req.vendor:
                    brand_value = base_req.brand or brand_value
                return core.deep_search(
                    color=self.color_edit.text(),
                    brand=brand_value,
                    code=self.code_edit.text(),
                    seq=self.seq_edit.text(),
                    std_code=std_val,
                    keyword=self.kw_edit.text(),
                    fabric_name=self.fabric_name_edit.text(),
                    share_recs=(self.app.records if self.app.use_shared else []),
                    dd_recs=pool,
                    strict=self.strict_chk.isChecked(),
                    topn=40,
                    category=cat,
                    std_in_text=print_like,
                )

            results = do_deep(dd_primary, category)
            if not results and dd_fallback:
                results = do_deep(dd_fallback, '')
        except Exception as e:
            self.status.setText('深搜失败：' + str(e)[:160])
            self.search_btn.setEnabled(True)
            self.std_btn.setEnabled(True)
            self.search_btn.setText('只搜这一条')
            return
        self.search_btn.setEnabled(True)
        self.std_btn.setEnabled(True)
        self.search_btn.setText('只搜这一条')
        self.results = results
        self.list.clear()
        self.use_btn.setEnabled(False)
        if not results:
            self.status.setText('仍没有找到。建议清空一个不确定字段，或只留“品名/色号/关键词”再搜。')
            self.preview.setText('没有候选\n\n可以试着减少字段')
            return
        for i, (score, rec) in enumerate(results):
            lvl = core.confidence(score)[0]
            tag = '钉钉' if rec.get('src') == 'dd' else '共享盘'
            if rec.get('src') == 'dd' and rec.get('sheet'):
                tag = f'钉钉 · {dd.sheet_label(rec.get("sheet"))}'
                if rec.get('sheet_id'):
                    tag += f' · {rec.get("sheet_id")}'
            label = rec.get('color') or rec.get('pic_color') or ''
            stem = os.path.splitext(rec.get('fname') or '')[0]
            if not label:
                _, col = core.parse_stem(stem)
                label = col
            if not label:
                label = rec.get('code') or rec.get('sku') or ''
            text = f'[{lvl}] {tag} · {label or "—"} · {rec.get("fname") or stem}'
            item = QtWidgets.QListWidgetItem(text[:110])
            item.setData(Qt.UserRole, i)
            item.setToolTip(text + '\n' + (rec.get('fabric') or '') + '\n' + str(rec.get('folder') or ''))
            self.list.addItem(item)
        self.status.setText(
            (f'{category or "全部分类"}：只查标准色号命中 {len(results)} 条，选一个后点“采用此候选”。'
             if std_only else
             f'{category or "全部分类"}：深搜命中 {len(results)} 条，选一个后点“采用此候选”。'))
        self.list.setCurrentRow(0)

    def _on_pick(self, row):
        if row < 0 or row >= len(self.results):
            return
        rec = self.results[row][1]
        path = rec.get('thumb') or rec.get('path') or ''
        pm = QtGui.QPixmap(path) if path else QtGui.QPixmap()
        if pm.isNull():
            self.preview.setPixmap(QtGui.QPixmap())
            self.preview.setText('候选无缩略图\n' + (rec.get('fname') or ''))
        else:
            self.preview.setPixmap(pm.scaled(178, max(80, self.preview.height()-12),
                                             Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.use_btn.setEnabled(True)

    def use_selected(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.results):
            return
        req = self._make_req()
        self.card.apply_cands(req, list(self.results), self.results[row][1])
        self.accept()


class ResultCard(QtWidgets.QFrame):
    def __init__(self, idx, item, app):
        super().__init__()
        self.app = app
        self.setObjectName('card')
        self.setFixedHeight(CARD_H)
        self.idx = idx
        req = item['req']
        self.req = req
        self.cands = item['cands']
        self.current = self.cands[0][1] if self.cands else None

        # 四列固定网格：勾选 20 / 缩略图 84 / 文本自适应 / 右侧信息栏 300
        grid = QtWidgets.QGridLayout(self)
        grid.setContentsMargins(PAD, 12, PAD, 12)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(0)
        grid.setColumnMinimumWidth(0, 20)
        grid.setColumnMinimumWidth(1, THUMB_W)
        grid.setColumnMinimumWidth(3, RAIL_W)
        grid.setColumnStretch(2, 1)
        grid.setRowMinimumHeight(0, CARD_H - 24)
        grid.setRowStretch(0, 1)

        self.chk = CheckMark()
        self.chk.setChecked(bool(self.cands))
        self.chk.setEnabled(bool(self.cands))
        self.chk.toggled.connect(lambda *_: self.app.update_selection())
        grid.addWidget(self.chk, 0, 0, Qt.AlignVCenter | Qt.AlignLeft)

        self.thumb = QtWidgets.QLabel()
        self.thumb.setObjectName('thumb')
        self.thumb.setFixedSize(THUMB_W, THUMB_H)
        self.thumb.setScaledContents(False)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setCursor(Qt.PointingHandCursor)
        self.thumb.setToolTip('点击查看大图')
        self.thumb.mousePressEvent = lambda e: self.open_preview()
        grid.addWidget(self.thumb, 0, 1, Qt.AlignVCenter | Qt.AlignLeft)

        # 文本列（顶部对齐，每行固定高度，跨卡片基线一致）
        colw = QtWidgets.QWidget()
        colw.setStyleSheet('background: transparent;')
        col = QtWidgets.QVBoxLayout(colw)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)

        head_host = QtWidgets.QWidget()
        head_host.setStyleSheet('background: transparent;')
        head_host.setFixedHeight(24)
        head = QtWidgets.QHBoxLayout(head_host)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        n = QtWidgets.QLabel(str(idx))
        n.setObjectName('idxNo')
        n.setFixedWidth(22)
        head.addWidget(n, 0, Qt.AlignVCenter)
        c = QtWidgets.QLabel(req.display)
        c.setObjectName('colorName')
        c.setFixedWidth(132)
        c.setToolTip(req.display)
        head.addWidget(c, 0, Qt.AlignVCenter)
        self.color_lbl = c
        self.src_chip = QtWidgets.QLabel('共享盘')
        self.src_chip.setObjectName('srcChip')
        self.src_chip.setFixedWidth(64)
        self.src_chip.setAlignment(Qt.AlignCenter)
        head.addWidget(self.src_chip, 0, Qt.AlignVCenter)
        # 色库字段：code=品名/款号；E805/E648 这类纯色号不是款号，改显示底布
        if req.code and re.fullmatch(r'E\d{2,4}', core.norm_code(req.code)):
            fabric_label = req.brand or req.code
            code_kind = '底布'
        else:
            fabric_label = req.code or req.brand or '—'
            code_kind = '品名' if req.code else '底布'
        chip1 = QtWidgets.QLabel(f'{code_kind} {fabric_label}')
        chip1.setObjectName('chip')
        chip1.setFixedWidth(110)
        self.chip1 = chip1
        chip1.setToolTip(req.code or req.fabric or req.raw)
        head.addWidget(chip1, 0, Qt.AlignVCenter)
        chip2 = QtWidgets.QLabel(f'色号 {req.std_display or "—"}')
        self.chip2 = chip2
        chip2.setObjectName('chip')
        chip2.setFixedWidth(160)
        chip2.setToolTip(str(req.seq or ''))
        head.addWidget(chip2, 0, Qt.AlignVCenter)
        head.addStretch(1)
        col.addWidget(head_host)

        self.fname_lbl = ElideLabel()
        self.fname_lbl.setObjectName('fname')
        self.fname_lbl.setFixedHeight(20)
        col.addWidget(self.fname_lbl)

        self.dir_lbl = ElideLabel()
        self.dir_lbl.setObjectName('meta')
        self.dir_lbl.setFixedHeight(18)
        col.addWidget(self.dir_lbl)

        self.hint_lbl = QtWidgets.QLabel()
        self.hint_lbl.setObjectName('cardHint')
        self.hint_lbl.setFixedHeight(16)
        col.addWidget(self.hint_lbl)
        col.insertStretch(0, 1)
        col.addStretch(1)

        grid.addWidget(colw, 0, 2)

        # 右侧信息栏：首行「候选标签 + 匹配度徽章」同基线，次行候选下拉，右边缘严格对齐
        rail = QtWidgets.QWidget()
        rail.setFixedWidth(RAIL_W)
        rail.setStyleSheet('background: transparent;')
        rv = QtWidgets.QVBoxLayout(rail)
        rv.setContentsMargins(0, 0, 14, 0)
        rv.setSpacing(4)

        top_host = QtWidgets.QWidget()
        top_host.setStyleSheet('background: transparent;')
        top_host.setFixedHeight(22)
        top = QtWidgets.QHBoxLayout(top_host)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        self.rail_label = QtWidgets.QLabel('其它候选')
        self.rail_label.setObjectName('railLabel')
        top.addWidget(self.rail_label, 1, Qt.AlignVCenter)
        self.badge = QtWidgets.QLabel()
        self.badge.setFixedSize(BADGE_W, 22)
        self.badge.setAlignment(Qt.AlignCenter)
        top.addWidget(self.badge, 0, Qt.AlignVCenter)
        rv.addWidget(top_host)

        self.rail_note = QtWidgets.QLabel('')
        self.rail_note.setObjectName('railLabel')
        self.rail_note.setFixedHeight(20)
        rv.addWidget(self.rail_note)

        self.rail_layout = rv
        self.combo = None
        self._build_combo()

        self.fix_btn = QtWidgets.QPushButton('单条深搜 / 改条件')
        self.fix_btn.setObjectName('linkBtn')
        self.fix_btn.setFixedHeight(18)
        self.fix_btn.setCursor(Qt.PointingHandCursor)
        self.fix_btn.setToolTip('如果钉钉/共享盘都未找到，或字段识别错了，可只对这一条修改字段后重查索引')
        self.fix_btn.clicked.connect(self.open_fix_search)
        rv.addWidget(self.fix_btn)
        rv.insertStretch(0, 1)
        rv.addStretch(1)
        grid.addWidget(rail, 0, 3, Qt.AlignTop)

        self.refresh()
        if self.current:
            # 只有一个候选时，用户没有别的可选；自动勾上，避免“单候选却显示待核”。
            self.chk.setChecked(len(self.cands) == 1 or self.cands[0][0] >= 150)

    def _build_combo(self):
        if self.combo:
            self.combo.setParent(None)
            self.combo.deleteLater()
        self.combo = None
        if len(self.cands) > 1:
            self.combo = SafeComboBox()
            self.combo.setToolTip('点击展开候选；滚轮不会切换，避免误滑到别的颜色')
            for s, r in self.cands:
                lvl = core.confidence(s)[0]
                short = os.path.splitext(r['fname'])[0]
                tag = '钉钉 ' if r.get('src') == 'dd' else '盘 '
                seq, col = core.parse_stem(short)
                label = r.get('color') or col or r.get('code') or short
                if label and not any('\u4e00' <= ch <= '\u9fff' for ch in label):
                    label = core.en_color_to_cn(label) or label
                code = r.get('code') or seq
                req_std = (self.req.std_code or self.req.seq or '').strip()
                is_std = r.get('src') == 'dd' and core.is_standard_record(r)
                # 只有记录本表的「标准色」字段确实命中，才允许出现“标准色”三个字；
                # 普通下单色即使带着同一个色号，也只能写“钉钉 · 色号”，不能冒充标准色。
                if is_std and req_std and core.std_code_in_rec(r, req_std):
                    text = f'[{lvl}] ★标准色 {req_std}'
                    if label and label != req_std:
                        text += f' · {label}'
                elif is_std:
                    text = f'[{lvl}] ★标准色 {label}'
                    if code and code != label:
                        text += f' · {code}'
                else:
                    text = f'[{lvl}] {tag}{label}'
                    if code and code != label:
                        text += f' · {code}'
                if len(text) > 26:
                    text = text[:25] + '…'
                self.combo.addItem(text)
                self.combo.setItemData(self.combo.count() - 1, r['fname'], Qt.ToolTipRole)
            self.combo.setFixedHeight(28)
            self.combo.setMinimumWidth(RAIL_W - 14)
            self.combo.setMaximumWidth(RAIL_W - 14)
            self.combo.setMaxVisibleItems(8)
            self.combo.setSizeAdjustPolicy(
                QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.combo.setMinimumContentsLength(16)
            if self.combo.view():
                self.combo.view().setTextElideMode(Qt.ElideRight)
                self.combo.view().setMinimumWidth(RAIL_W - 14)
                self.combo.view().setMaximumWidth(RAIL_W - 14)
            self.combo.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                     QtWidgets.QSizePolicy.Fixed)
            self.combo.currentIndexChanged.connect(self.on_pick)
            idx = 0
            for i in range(self.rail_layout.count()):
                if self.rail_layout.itemAt(i).widget() is self.rail_note:
                    idx = i + 1
                    break
            self.rail_layout.insertWidget(idx, self.combo)

    def enterEvent(self, e):
        self.setStyleSheet('QFrame#card { border: 1px solid #BFDBFE; background: #FCFDFF; }')
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.setStyleSheet('')
        super().leaveEvent(e)

    def _title_line(self):
        rec = self.current or {}
        fabric = (rec.get('fabric') or '').strip()
        if fabric and fabric.lower() not in ('image.png', 'image.jpg', 'image.jpeg', 'image.webp'):
            return fabric
        color = (rec.get('color') or rec.get('pic_color') or '').strip()
        fname = rec.get('fname') or ''
        if color:
            return f'{color} · {fname}'
        return fname

    def refresh(self):
        # 单条深搜改过字段后，标题/面料/色号要跟着更新
        self.color_lbl.setText(self.req.display)
        self.color_lbl.setToolTip(self.req.display)
        if self.req.is_print:
            fabric_label = self.req.code or self.req.brand or '—'
            self.chip1.setText(f'印花 {fabric_label}')
            self.chip1.setToolTip(f'{self.req.fabric}\n{self.req.raw}')
            self.chip2.setObjectName('chip')
            std = (self.req.std_code or '').strip()
            if std:
                self.chip2.setText(f'标准色 {std}')
                self.chip2.setToolTip(
                    f'标准色/花型编号 {std}\n花号 {self.req.seq or "—"}\n{self.req.fabric}')
            else:
                self.chip2.setText(f'花号 {self.req.seq or "—"}')
                self.chip2.setToolTip(f'{self.req.seq or ""}\n{self.req.fabric}')
        else:
            if self.req.code and re.fullmatch(r'E\d{2,4}', core.norm_code(self.req.code)):
                fabric_label = self.req.brand or self.req.code
                code_kind = '底布'
            else:
                fabric_label = self.req.code or self.req.brand or '—'
                code_kind = '品名' if self.req.code else '底布'
            self.chip1.setText(f'{code_kind} {fabric_label}')
            self.chip1.setToolTip(self.req.code or self.req.fabric or self.req.raw)
            self.chip2.setObjectName('chip')
            self.chip2.setText(f'色号 {self.req.std_display or "—"}')
            self.chip2.setToolTip(str(self.req.std_display or ''))
        if hasattr(self, 'fix_btn'):
            self.fix_btn.setText('改条件再搜' if self.current else '单条深搜 / 改条件')
        if not self.current:
            self.badge.setText('未找到')
            self.badge.setStyleSheet(f'background:{DANGER_BG};color:{DANGER};border-radius:5px;'
                                     f'font-weight:700;font-size:8.5pt;')
            self.fname_lbl.setText(
                '钉钉 / 共享盘未匹配到；可点右侧“单条深搜”重查'
                if self.app.use_shared else
                '钉钉未匹配到；可点右侧“单条深搜”重查（共享盘当前关闭）')
            self.fname_lbl.setStyleSheet(f'color:{DANGER};')
            self.dir_lbl.setText('改颜色 / 品名 / 色号后再搜；仍无再联系对色组补拍')
            self.dir_lbl.setStyleSheet(f'color:{MUTED};')
            self.dir_lbl.setToolTip('点右侧“单条深搜 / 改条件”，可只对这一条修改识别字段并重查索引')
            self.hint_lbl.setText('')
            self.rail_label.setText('候选来源')
            if hasattr(self, 'src_chip'):
                self.src_chip.setText('钉钉色库' if not self.app.use_shared else '钉钉 / 共享盘')
            if self.combo:
                self.combo.hide()
            self.rail_note.setText('未收录 · 无法复制')
            self.set_thumb(None)
            if not self.req.is_print:
                self.chip2.setObjectName('chip')
                std = (self.req.std_code or self.req.seq or '').strip().strip('#')
                if std:
                    self.chip2.setText(f'标准色 {std} · 未找到图')
                    src_txt = '钉钉 / 共享盘均未匹配到图' if self.app.use_shared else '钉钉未匹配到图；共享盘当前关闭'
                    self.chip2.setToolTip(f'标准色 {std}\n{src_txt}')
                else:
                    self.chip2.setText('标准色未收录 · 未找到')
                    self.chip2.setToolTip(
                        '钉钉 / 共享盘均未匹配' if self.app.use_shared
                        else '钉钉未匹配；共享盘当前关闭')
            self.chip2.style().unpolish(self.chip2)
            self.chip2.style().polish(self.chip2)
            return
        score = next((s for s, r in self.cands
                      if core.rec_key(r) == core.rec_key(self.current)), 0)
        lvl = core.confidence(score)[0]
        bg, fg = lvl_style(lvl)
        is_dd = self.current.get('src') == 'dd'
        # 钉钉记录里的标准色色号（220 / 0173 这类）优先展示并高亮。
        # 老索引可能没有 std_code，回退到 code/codes 中的纯数字色号。
        std_code = ''
        if is_dd and not self.req.is_print:
            # 当前候选确实写了色单的标准号时，卡片上的“标准色”必须显示这个号，
            # 不能显示记录里另一个 std_code（否则会出现候选 619、卡片 601 的矛盾）。
            req_std = (self.req.std_code or self.req.seq or '').strip().strip('#')
            if req_std and core.std_code_in_rec(self.current, req_std):
                std_code = req_std
            else:
                # 钉钉标准色：优先结构化 std_code / code / codes；
                # TR037043-D、ZTH260335911-A 这类色卡代码也算标准色，不能只认纯数字。
                vals = [self.current.get('std_code'), self.current.get('code')]
                vals += list(self.current.get('codes') or [])
                for v in vals:
                    raw_v = str(v or '').strip().strip('#')
                    if not raw_v:
                        continue
                    # 牛仔标准色是 NZ0002 这种带前导零的编号，必须原样显示；
                    # 不能先 norm_code 成 NZ2，否则会误判成“没有单独色号”。
                    if re.fullmatch(r'\d{1,4}', raw_v) \
                            or re.fullmatch(r'[A-Za-z]{1,6}\d{2,12}(?:-[A-Za-z0-9]{1,4})?', raw_v):
                        std_code = raw_v
                        break
                    v = core.norm_code(raw_v).strip('#')
                    if re.fullmatch(r'\d{1,4}', v) \
                            or re.fullmatch(r'[A-Za-z]{1,6}\d{2,12}(?:-[A-Za-z0-9]{1,4})?', v):
                        std_code = v
                        break
                if not std_code:
                    seq = core.norm_code(self.req.seq).strip('#')
                    if re.fullmatch(r'\d{1,4}', seq) \
                            or re.fullmatch(r'[A-Za-z]{1,6}\d{2,12}(?:-[A-Za-z0-9]{1,4})?', seq):
                        std_code = seq
        if is_dd and not self.req.is_print:
            self.chip2.setObjectName('stdChip')
            req_show = (self.req.std_display or '').strip()
            if self.req.auth_std is not None:
                # 命中真实色库表：色号以表为准，哪怕候选记录写的是别的色号
                self.chip2.setText(f'标准色 {req_show}' if req_show else '标准色 未标注')
                tip = [f'标准色 {req_show}' if req_show else '色库表未写标准色']
            elif req_show.startswith('条纹') or re.fullmatch(r'E\d{2,6}', req_show):
                # 条纹组合色号、E 码以色单写法为准，不拿候选记录里的单色覆盖
                self.chip2.setText(f'标准色 {req_show}')
                tip = [f'标准色 {req_show}']
            elif not req_show and '牛仔' in (self.req.fabric or ''):
                # 牛仔表标准色本就为空，不能把款号冒充成标准色
                self.chip2.setText('标准色 未标注')
                tip = ['牛仔色单未写标准色']
            elif std_code:
                self.chip2.setText(f'标准色 {std_code}')
                tip = [f'标准色色号 {std_code}']
            else:
                self.chip2.setText('标准色 已收录')
                tip = ['钉钉标准色已收录；记录未单独写色号']
            std_name = self.current.get('std_name') or self.current.get('color') or ''
            maker = self.current.get('manufacturer') or self.current.get('factory') or ''
            if std_name:
                tip.append(f'标准色 {std_name}')
            if maker:
                tip.append(f'厂家 {maker}')
            tip.append(self.current['fname'])
            self.chip2.setToolTip('\n'.join(tip))
        else:
            if self.req.is_print:
                pass
            else:
                self.chip2.setObjectName('chip')
                seq = core.norm_code(self.req.std_code or self.req.seq).strip('#')
                if seq:
                    # 标准色号是色单里明确写的，(WFxxx) 前的编码就是它。
                    # 即使只有共享盘兜底图，也不能显示“未收录”，否则等于把标准色丢了。
                    self.chip2.setText(f'标准色 {seq}')
                    self.chip2.setToolTip(f'标准色 {seq}\n'
                                          f'共享盘兜底；钉钉标准色分表没有这一条')
                else:
                    self.chip2.setText('标准色未收录')
                    self.chip2.setToolTip('共享盘兜底；标准色分表没有这一条')
        self.chip2.style().unpolish(self.chip2)
        self.chip2.style().polish(self.chip2)
        self.chip2.style().unpolish(self.chip2)
        self.chip2.style().polish(self.chip2)
        is_std_ref = is_dd and core.is_standard_record(self.current)
        self.src_chip.setText('标准色卡' if is_std_ref
                              else ('无标准色' if is_dd else '共享盘'))
        self.src_chip.setToolTip(
            '本表「标准色」字段未标记该颜色：这是普通下单色，不是标准色卡'
            if is_dd and not is_std_ref else '')
        self.src_chip.setProperty('dd', is_dd and not is_std_ref)
        self.src_chip.setProperty('std', is_std_ref)
        self.src_chip.style().unpolish(self.src_chip)
        self.src_chip.style().polish(self.src_chip)
        self.badge.setText(f'匹配度 {lvl}')
        self.badge.setStyleSheet(f'background:{bg};color:{fg};border-radius:5px;'
                                 f'font-weight:700;font-size:8.5pt;')
        self.fname_lbl.setText(self._title_line())
        self.fname_lbl.setToolTip(self.current['fname'])
        self.fname_lbl.setStyleSheet(f'color:{TEXT};')
        maker = self.current.get('manufacturer') or self.current.get('factory') or ''
        if is_dd:
            src_line = '来源　钉钉 · ' + dd.sheet_label(self.current.get('sheet') or '')
        else:
            src_line = '目录　' + self.current['folder']
        if maker:
            src_line += f' · 厂家 {maker}'
        self.dir_lbl.setText(src_line)
        self.dir_lbl.setStyleSheet(f'color:{MUTED};')
        if lvl == '低':
            self.hint_lbl.setText('色号 / 色名未完全对上，请核对缩略图后再勾选')
        else:
            self.hint_lbl.setText('')
        if self.combo:
            self.rail_label.setText(f'共 {len(self.cands)} 个候选 · 点击切换')
            self.rail_note.hide()
            self.combo.show()
        else:
            self.rail_label.setText('候选来源')
            self.rail_note.setText('仅 1 个候选，已自动选中')
        self.set_thumb(self.current.get('thumb') or self.current.get('path'))

    def _set_thumb_style(self, empty):
        if empty:
            self.thumb.setStyleSheet('background:#F8FAFC;border:1px dashed #CBD5E1;'
                                     'border-radius:6px;color:#94A3B8;font-size:8.5pt;')
        else:
            self.thumb.setStyleSheet(f'background:#F1F5F9;border:1px solid {BORDER};'
                                     f'border-radius:6px;color:{MUTED};')
        self.thumb.setFixedSize(THUMB_W, THUMB_H)

    def set_thumb(self, path):
        if not path:
            self._set_thumb_style(True)
            self.thumb.setPixmap(QtGui.QPixmap())
            self.thumb.setText('无图片')
            return
        pm = QtGui.QPixmap(path)
        if pm.isNull():
            self._set_thumb_style(True)
            self.thumb.setText('读取失败')
            return
        self._set_thumb_style(False)
        pm = pm.scaled(THUMB_W - 8, THUMB_H - 8, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.thumb.setPixmap(pm)

    def on_pick(self, i):
        if 0 <= i < len(self.cands):
            self.current = self.cands[i][1]
            self.refresh()
            # 选完把焦点交还输入框：之后滚轮划过下拉框只会滚动列表，不会换图
            if self.combo:
                self.combo.clearFocus()
            self.app.editor.setFocus()

    def open_fix_search(self):
        dlg = FixSearchDialog(self, self.window())
        dlg.show()
        QtCore.QTimer.singleShot(250, lambda: dark_title_bar(dlg, False))
        dlg.exec()

    def apply_cands(self, req, cands, selected=None):
        self.req = req
        self.cands = cands or []
        self.current = selected or (self.cands[0][1] if self.cands else None)
        self._build_combo()
        self.chk.setEnabled(bool(self.current))
        self.chk.setChecked(bool(self.current))
        self.refresh()
        self.app.update_selection()

    def open_preview(self):
        if self.current:
            PreviewDialog(self.current, self.req.display, self).exec()


class PreviewDialog(QtWidgets.QDialog):
    def __init__(self, rec, color, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f'预览 · {color}')
        fit_window(self, 760, 920)
        self.setStyleSheet(f'QDialog {{ background: {SURFACE}; }}')
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(PAD + 4, PAD + 4, PAD + 4, PAD)
        lay.setSpacing(GAP)

        area = FitImage()
        area.setStyleSheet('background:white;border:1px solid #dde4ee;border-radius:10px;')
        for key in ('path', 'thumb'):
            if rec.get(key):
                pm = QtGui.QPixmap(rec[key])
                if not pm.isNull():
                    area.setPixmap(pm)
                    kind = '缩略图' if key == 'thumb' else '原图'
                    self.setWindowTitle(f'{kind} · {color} · {pm.width()} × {pm.height()}')
                    break
        else:
            area.setText('图片暂不可用，请检查本地文件或同步状态。')
        scroll = QtWidgets.QScrollArea()
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setAlignment(Qt.AlignCenter)
        scroll.setWidgetResizable(True)
        scroll.setWidget(area)
        lay.addWidget(scroll, 1)
        title = ElideLabel(f'{color}  ·  {rec.get("fname") or "未命名色卡"}')
        title.setTextFormat(Qt.PlainText)
        title.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        title.setStyleSheet(f'color:{TEXT};font-size:16px;font-weight:600;')
        lay.addWidget(title)
        src = '钉钉色库' if rec.get('src') == 'dd' else '共享盘'
        meta = QtWidgets.QLabel(f'{src}  ·  {rec.get("folder") or rec.get("sheet") or "—"}')
        meta.setTextFormat(Qt.PlainText)
        meta.setStyleSheet(f'color:{MUTED};font-size:13px;')
        meta.setWordWrap(True)
        meta.setToolTip(meta.text())
        meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        meta.setMaximumHeight(52)
        lay.addWidget(meta)
        btn = QtWidgets.QPushButton('关闭')
        btn.setObjectName('primary')
        btn.setFixedWidth(96)
        btn.clicked.connect(self.accept)
        tools = QtWidgets.QHBoxLayout()
        if not area.source.isNull() and key == 'path':
            zoom = QtWidgets.QPushButton('原始大小')
            zoom.setCheckable(True)
            def resize_image(actual):
                scroll.setWidgetResizable(not actual)
                if actual:
                    area.resize(area.source.size() + QtCore.QSize(8, 8))
                zoom.setText('适应窗口' if actual else '原始大小')
            zoom.toggled.connect(resize_image)
            tools.addWidget(zoom)
        tools.addStretch()
        tools.addWidget(btn)
        lay.addLayout(tools)



class PrintSearchDialog(QtWidgets.QDialog):
    """印花批量查找：全部标准色分表一起找，不局限于 0-印花库。"""

    def __init__(self, app, parent=None):
        super().__init__(parent or (app if isinstance(app, QtWidgets.QWidget) else None))
        self.app = app
        self.records = list(app.dd_records or [])
        self.requests = []
        self.groups = []
        self.flat = []
        self.current_rec = None
        self.setWindowTitle('印花批量查找 · 全部面料分类')
        fit_window(self, 1060, 736)
        self.setModal(True)
        self.setStyleSheet(f'QDialog {{ background: {SURFACE}; }}')

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(10)
        title = QtWidgets.QLabel('印花批量查找')
        title.setStyleSheet(f'color:{TEXT};font-size:15pt;font-weight:700;')
        outer.addWidget(title)
        hint = QtWidgets.QLabel('每行输入一条印花色单，按 Ctrl + Enter 查询全部分表。选择结果可核对原图和来源。')
        hint.setWordWrap(True)
        hint.setStyleSheet(f'color:{MUTED};font-size:9pt;')
        outer.addWidget(hint)

        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(8)
        self.edit = QtWidgets.QPlainTextEdit()
        self.edit.setObjectName('printInput')
        self.edit.setPlaceholderText('例如：潮艺HX6002印花-WF090-粉棕条纹\n瑞利纺织RL-60-49棕底波点')
        self.edit.setFixedHeight(80)
        self.edit.setTabChangesFocus(True)
        bar.addWidget(self.edit, 1)
        self.search_btn = QtWidgets.QPushButton('批量查找')
        self.search_btn.setObjectName('primary')
        self.search_btn.setFixedSize(124, 40)
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.clicked.connect(self.run_search)
        bar.addWidget(self.search_btn)
        outer.addLayout(bar)
        sc = QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Return'), self)
        sc.activated.connect(self.run_search)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(12)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setObjectName('printTree')
        self.tree.setHeaderLabels(['请求 / 印花编号 · 花号', '花号 / 颜色', '来源与文件名'])
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(16)
        self.tree.setIconSize(QtCore.QSize(56, 76))
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tree.setAlternatingRowColors(False)
        self.tree.header().setStretchLastSection(True)
        self.tree.setColumnWidth(0, 218)
        self.tree.setColumnWidth(1, 128)
        self.tree.itemSelectionChanged.connect(self.on_pick)
        self.tree.itemDoubleClicked.connect(lambda *_: self.copy_selected())
        body.addWidget(self.tree, 1)

        side = QtWidgets.QVBoxLayout()
        side.setSpacing(8)
        self.preview = FitImage('选择左侧结果查看大图')
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedWidth(240)
        self.preview.setStyleSheet('background:#F8FAFC;border:1px solid #E2E8F0;'
                                  'border-radius:8px;color:#94A3B8;')
        self.preview.setWordWrap(True)
        side.addWidget(self.preview, 3)
        self.detail = QtWidgets.QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setFixedWidth(240)
        self.detail.setMinimumHeight(82)
        self.detail.setStyleSheet('color:#44536a;font-size:12px;border:1px solid #dce3ed;border-radius:6px;padding:5px;')
        side.addWidget(self.detail, 2)
        body.addLayout(side)
        outer.addLayout(body, 1)

        foot = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel('')
        self.status.setStyleSheet(f'color:{MUTED};font-size:8.5pt;')
        foot.addWidget(self.status, 1)
        self.copy_btn = QtWidgets.QPushButton('复制选中图片')
        self.copy_btn.setObjectName('secondary')
        self.copy_btn.setFixedHeight(32)
        self.copy_btn.setEnabled(False)
        self.copy_btn.clicked.connect(self.copy_selected)
        foot.addWidget(self.copy_btn)
        close = QtWidgets.QPushButton('关闭')
        close.setObjectName('ghost')
        close.setFixedHeight(32)
        close.clicked.connect(self.reject)
        foot.addWidget(close)
        outer.addLayout(foot)

        if not self.records:
            self.status.setText('钉钉色库还没有同步：请先回主界面点右上角「同步钉钉」。')
        else:
            self.status.setText(f'已加载 {len(self.records)} 条标准色记录；粘贴多行后点「批量查找」')

    def _meta(self, rec, req=None):
        # 标准色分表里的印花编号常只写在 text/文件名里；优先展示请求里的印花编号，
        # 这样用户一眼能核对是不是自己要找的那支花。
        code = (req.code if req and req.code else '')
        if not code:
            blob = core._print_rec_blob(rec)
            m = core.PRINT_CODE_RE.search(blob)
            if m:
                code = core._split_print_code(m.group(1))[0]
        if not code:
            code = rec.get('print_code') or rec.get('code') or rec.get('sku') or '—'
        flower = rec.get('flower') or rec.get('color') or rec.get('pic_color') or '—'
        sheet = rec.get('sheet') or '钉钉'
        fabric = rec.get('fabric') or ''
        return code, flower, sheet, fabric

    def run_search(self):
        q = self.edit.toPlainText().strip()
        if not q:
            self.tree.clear()
            self.flat = []
            self.groups = []
            self.current_rec = None
            self.status.setText(f'共 {len(self.records)} 条标准色记录；请粘贴一行或多行印花请求')
            self.preview.setText('粘贴印花请求后点「批量查找」')
            self.detail.setPlainText('')
            self.copy_btn.setEnabled(False)
            return
        self.requests = core.parse_print_requests(q)
        self.groups = core.match_print_requests(self.requests, self.records, topn=8)
        self.tree.clear()
        self.tree.setUpdatesEnabled(False)
        self.flat = []
        hit = 0
        for gi, group in enumerate(self.groups):
            req = group['req']
            cands = group['cands']
            if cands:
                hit += 1
            label = req.raw if not req.part else f'{req.part}：{req.raw}'
            top = QtWidgets.QTreeWidgetItem([
                label,
                f'{len(cands)} 个候选' if cands else '未匹配',
                (req.fabric or '')[:40],
            ])
            top.setData(0, Qt.UserRole, -1)
            top.setData(0, Qt.UserRole + 1, gi)
            top.setForeground(0, QtGui.QBrush(QtGui.QColor('#0F172A')))
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.tree.addTopLevelItem(top)
            if not cands:
                continue
            for score, rec in cands:
                code, flower, sheet, fabric = self._meta(rec, req)
                idx = len(self.flat)
                self.flat.append(rec)
                child = QtWidgets.QTreeWidgetItem([
                    f'{code} · {flower}',
                    flower,
                    f'{sheet}｜{rec.get("fname") or ""}',
                ])
                child.setData(0, Qt.UserRole, idx)
                child.setData(0, Qt.UserRole + 1, gi)
                child.setToolTip(0, f'{fabric}\n{rec.get("folder") or ""}')
                icon = rec.get('thumb') or rec.get('path') or ''
                if icon and os.path.exists(icon):
                    child.setIcon(0, natural_icon(icon))
                # 印花编号高亮，方便核对是不是标准色里的那一张
                child.setForeground(0, QtGui.QBrush(QtGui.QColor('#2563EB')))
                top.addChild(child)
        self.tree.setUpdatesEnabled(True)
        self.status.setText(f'共 {len(self.groups)} 个部位请求，命中 {hit} 个；'
                            f'每个请求最多显示 8 条候选（优先非 0-印花库的标准色分表）')
        if self.tree.topLevelItemCount():
            top = self.tree.topLevelItem(0)
            if top.childCount():
                self.tree.setCurrentItem(top.child(0))
            else:
                self.tree.setCurrentItem(top)
        else:
            self.preview.setText('没有匹配的印花\n换个印花编号 / 花号 / 面料试试')
            self.detail.setPlainText('')
            self.copy_btn.setEnabled(False)

    def _selected_rec(self):
        item = self.tree.currentItem()
        if item is None:
            return None
        idx = item.data(0, Qt.UserRole)
        if isinstance(idx, int) and 0 <= idx < len(self.flat):
            return self.flat[idx]
        gi = item.data(0, Qt.UserRole + 1)
        if isinstance(gi, int) and 0 <= gi < len(self.groups):
            cands = self.groups[gi]['cands']
            return cands[0][1] if cands else None
        return None

    def on_pick(self):
        rec = self._selected_rec()
        self.current_rec = rec
        self.copy_btn.setEnabled(bool(rec))
        if not rec:
            self.preview.setText('选择左侧结果查看大图')
            self.detail.setPlainText('')
            return
        item = self.tree.currentItem()
        gi = item.data(0, Qt.UserRole + 1) if item is not None else -1
        req = self.requests[gi] if isinstance(gi, int) and 0 <= gi < len(self.requests) else None
        path = rec.get('thumb') or rec.get('path') or ''
        pm = QtGui.QPixmap(path) if path else QtGui.QPixmap()
        if pm.isNull():
            self.preview.setPixmap(QtGui.QPixmap())
            self.preview.setText('无缩略图\n' + (rec.get('fname') or ''))
        else:
            self.preview.setPixmap(pm)
        code, flower, sheet, fabric = self._meta(rec, req)
        lines = [
            f'请求：{req.raw if req else "—"}',
            f'印花编号：{code}',
            f'花号 / 颜色：{flower}',
            f'标准色分类：{sheet}',
            f'面料：{fabric or "—"}',
            f'文件名：{rec.get("fname") or "—"}',
            f'来源：{rec.get("folder") or sheet}',
        ]
        self.detail.setPlainText('\n'.join(lines))

    def _selected_req(self):
        item = self.tree.currentItem()
        if item is None:
            return None
        gi = item.data(0, Qt.UserRole + 1)
        if isinstance(gi, int) and 0 <= gi < len(self.requests):
            return self.requests[gi]
        return None

    def copy_selected(self):
        rec = self._selected_rec()
        if not rec:
            return
        dest = QtWidgets.QFileDialog.getExistingDirectory(self, '选择保存目录')
        if not dest:
            return
        try:
            core.assert_not_share(dest)
            cookies = self.app._dd_cookies or dd.read_cookies()
            if not cookies:
                raise RuntimeError('钉钉未登录，无法下载原图')
            src = dd.ensure_original(rec, cookies)
            code, flower, sheet, fabric = self._meta(rec, self._selected_req())
            name = re.sub(r'[\\/:*?"<>|]', '_',
                          f'{code}_{flower}.jpg' if flower and flower != '—' else f'{code}.jpg')
            dst = os.path.join(dest, name)
            core.save_as_jpeg(src, dst)
            self.status.setText(f'已复制：{name}')
        except Exception as e:
            dlg_error(self, '复制印花失败', str(e)[:300])


class ParseConfirmDialog(QtWidgets.QDialog):
    """粘贴色单后的第一步：先把真正要搜的标准色号摆出来，让人确认/修正。

    每个输入行只显示一个有效部位（上衣优先，其次大身/第一项），
    里布/口袋不参与；标准色号优先取 (WFxxx) 前面的数字。
    """

    def __init__(self, reqs, parent=None, print_mode=False):
        super().__init__(parent)
        self.reqs = list(reqs)
        self.print_mode = print_mode
        self.result_reqs = []
        self.setObjectName('fixDlg')
        self.setWindowTitle('确认识别结果 · 印花' if print_mode else '确认识别结果')
        fit_window(self, 1000, min(660, 240 + len(reqs) * 42))
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)

        title = QtWidgets.QLabel(
            f'识别到 {len(reqs)} 条印花，请先核对印花编号和标准色号'
            if print_mode else f'识别到 {len(reqs)} 条，请先核对标准色号')
        title.setObjectName('fixTitle')
        lay.addWidget(title)

        hint = QtWidgets.QLabel(
            '双击单元格可修改花型编号。请保留完整编号，例如 3331-3。'
            if print_mode else
            '每行优先取上衣，其次取大身或第一项。里布和口袋不参与查询。')
        hint.setObjectName('fixHint')
        hint.setWordWrap(True)
        lay.addWidget(hint)

        table = QtWidgets.QTableWidget(len(reqs), 6 if print_mode else 7)
        table.setObjectName('confirmTable')
        table.setHorizontalHeaderLabels(
            ['行', '部位', '印花 / 面料编号', '标准色 / 花型编号', '颜色', '面料']
            if print_mode else
            ['行', '部位', '面料品名', '款号', '色号', '颜色', '面料'])
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        table.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked |
                              QtWidgets.QAbstractItemView.SelectedClicked |
                              QtWidgets.QAbstractItemView.EditKeyPressed)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setDefaultSectionSize(40)
        hh = table.horizontalHeader()
        widths = ((48, 78, 164, 186, 116, 0) if print_mode
                  else (52, 92, 112, 112, 108, 104, 0))
        for i, w in enumerate(widths):
            if w:
                table.setColumnWidth(i, w)
        hh.setSectionResizeMode(5 if print_mode else 6,
                                QtWidgets.QHeaderView.Stretch)
        hh.setFixedHeight(36)
        table.setMinimumHeight(min(270, 40 + len(reqs)*40))

        for i, req in enumerate(reqs):
            table.setItem(i, 0, QtWidgets.QTableWidgetItem(str(i + 1)))
            table.item(i, 0).setFlags(Qt.ItemIsEnabled)
            table.setItem(i, 1, QtWidgets.QTableWidgetItem(req.part or '—'))
            if print_mode:
                table.setItem(i, 2, QtWidgets.QTableWidgetItem(
                    req.code or req.std_code or '—'))
                table.setItem(i, 3, QtWidgets.QTableWidgetItem(
                    req.std_display or '—'))
                table.setItem(i, 4, QtWidgets.QTableWidgetItem(req.color or '—'))
                fabric_item = QtWidgets.QTableWidgetItem(req.fabric or '')
                fabric_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                table.setItem(i, 5, fabric_item)
                seq = req.std_display or '—'
                seq_col = 3
            else:
                # 面料品名是独立字段：彩棉拉架 / 高弹包芯纱 / 日本棉。
                # 款号单独一列（SD301 / C-41428），不能让款号或 (WFxxx) 顶成品名。
                name_show = (getattr(req, 'fabric_name', '') or req.code or '—')
                table.setItem(i, 2, QtWidgets.QTableWidgetItem(name_show))
                code_show = (req.code if (req.code and not re.search(
                    r'[\u4e00-\u9fff]', req.code)) else '—')
                table.setItem(i, 3, QtWidgets.QTableWidgetItem(code_show))
                seq = req.std_display or '—'
                table.setItem(i, 4, QtWidgets.QTableWidgetItem(seq))
                table.setItem(i, 5, QtWidgets.QTableWidgetItem(req.color or '—'))
                fabric_item = QtWidgets.QTableWidgetItem(req.fabric or '')
                fabric_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                table.setItem(i, 6, fabric_item)
                seq_col = 4
            for column in range(table.columnCount()):
                cell = table.item(i, column)
                cell.setTextAlignment(Qt.AlignCenter)
                cell.setToolTip(cell.text())
            table.item(i, seq_col).setForeground(QtGui.QColor('#1956C5'))
            table.item(i, seq_col).setBackground(QtGui.QColor('#EEF3FF'))
            if seq == '—':
                table.item(i, seq_col).setForeground(
                    QtGui.QBrush(QtGui.QColor(WARN)))
                table.item(i, seq_col).setToolTip(
                    '这一条没有识别到印花花型编号，确认后只按印花代码/颜色核对。'
                    if print_mode else
                    '这一条没有识别到 (WFxxx) 前的标准色号，确认后仍会按现有字段查索引。')
        lay.addWidget(table, 1)

        note = QtWidgets.QLabel(
            '双击表格可修正识别结果，确认后才会开始查询。')
        note.setObjectName('fixHint')
        note.setWordWrap(True)
        lay.addWidget(note)

        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        cancel = QtWidgets.QPushButton('返回修改')
        cancel.setObjectName('dlgGhost')
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        ok = QtWidgets.QPushButton('确认并查找')
        ok.setObjectName('dlgPrimary')
        ok.setCursor(Qt.PointingHandCursor)
        ok.setAutoDefault(True)
        ok.setDefault(True)
        ok.clicked.connect(self._accept)
        row.addWidget(ok)
        lay.addLayout(row)

    def _accept(self):
        # 读回表格，允许用户在确认前修正标准色号/颜色/款号。
        out = []
        table = self.findChild(QtWidgets.QTableWidget, 'confirmTable')
        for i, req in enumerate(self.reqs):
            if table is None:
                out.append(req)
                continue

            def cell(col):
                item = table.item(i, col)
                text = item.text().strip() if item else ''
                return '' if text == '—' else text

            req.part = cell(1)
            if self.print_mode:
                code_text = cell(2)
                # 未改动时保留原款号：norm_code 会吃掉前导零
                # （CDSM0277C -> CDSM277C），曾导致手动查找误判无此卡。
                if code_text and code_text != (req.code or ''):
                    req.code = core.norm_code(code_text) or req.code
                seq = cell(3)
                req.color = cell(4)
            else:
                req.fabric_name = cell(2)
                code_text = cell(3)
                if code_text and code_text != (req.code or ''):
                    req.code = core.norm_code(code_text) or req.code
                seq = cell(4)
                req.color = cell(5)
            req.std_code = seq
            if not self.print_mode:
                req.seq = seq
            elif seq and re.search(r'[-_]', seq):
                # 印花：完整花型编号 3331-3 -> 花号 3；SD2503-430 -> 430
                sm = re.search(r'([0-9]{1,4})$', seq)
                if sm:
                    req.seq = sm.group(1)
            out.append(req)
        # 一行只保留一个有效部位；表里已经是一行一条，不再额外拆分。
        self.result_reqs = out
        self.accept()


class StandardCodeHighlighter(QtGui.QSyntaxHighlighter):
    """把色单里真正要查的标准色号提前标黄，避免用户在一长串面料/款号里找错。"""

    def __init__(self, document):
        super().__init__(document)
        self.fmt = QtGui.QTextCharFormat()
        self.fmt.setBackground(QtGui.QColor('#FEF3C7'))
        self.fmt.setForeground(QtGui.QColor('#92400E'))
        self.fmt.setFontWeight(QtGui.QFont.Bold)

    def highlightBlock(self, text):
        if not text.strip():
            return
        try:
            reqs = core.parse_requests(text)
        except Exception:
            return
        numbered = core._NUMBERED_ORDER_LINE.fullmatch(text.translate(core._ERP_TRANS))
        if numbered and len(text.translate(core._ERP_TRANS)) == len(text):
            start, end = numbered.span('std')
            if any(core.norm_code(req.std_display) == core.norm_code(numbered['std'])
                   for req in reqs):
                self.setFormat(start, end - start, self.fmt)
                return
        spans = []
        for req in reqs:
            token = (getattr(req, 'std_display', '') or '').strip().strip('#＃ ')
            if not token:
                continue
            parts = re.split(r'&|＋', token) if ('&' in token or '＋' in token) else [token]
            for part in parts:
                part = part.strip()
                if not part or not re.search(r'[A-Za-z0-9]', part):
                    continue
                pat = re.compile(r'(?<![A-Za-z0-9])' + re.escape(part) +
                                 r'(?![A-Za-z0-9])', re.I)
                for m in pat.finditer(text):
                    spans.append((m.start(), m.end()))
        if not spans:
            return
        # 合并重叠片段，避免同一段被重复设置格式。
        spans.sort()
        merged = []
        for a, b in spans:
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        for a, b in merged:
            self.setFormat(a, b - a, self.fmt)


class LineNumberGutter(QtWidgets.QWidget):
    """输入框左侧的 1/2/3 行号轨道，单独成控件，避免被 QTextEdit 视口盖住。"""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAutoFillBackground(False)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor('#F1F5F9'))
        painter.setPen(QtGui.QColor('#CBD5E1'))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        block = self.editor.document().begin()
        while block.isValid():
            cur = QtGui.QTextCursor(block)
            r = self.editor.cursorRect(cur)
            top = r.top()
            if top > self.height():
                break
            if top + r.height() >= 0:
                painter.setPen(QtGui.QColor('#94A3B8'))
                painter.drawText(QtCore.QRectF(0, top, self.width() - 8, r.height()),
                                 Qt.AlignRight | Qt.AlignVCenter,
                                 str(block.blockNumber() + 1))
            block = block.next()
        painter.end()


class ResizeBar(QtWidgets.QWidget):
    """输入框下方的一条可见拖动条：用户自己决定输入框占多高，给结果区留空间。"""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self._start_y = None
        self._start_h = 0
        self.setFixedHeight(14)
        self.setCursor(Qt.SizeVerCursor)
        self.setToolTip('按住上下拖动：加高输入框看更多行，或压低输入框给结果区留空间')

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor('#F8FAFC'))
        painter.setPen(QtGui.QColor('#E2E8F0'))
        painter.drawLine(8, 0, self.width() - 8, 0)
        painter.setPen(QtGui.QColor('#94A3B8'))
        painter.drawText(QtCore.QRectF(8, 0, self.width() - 16, self.height()),
                         Qt.AlignRight | Qt.AlignVCenter,
                         '上下拖动调整输入框高度')
        # 左侧三道短横线，提示可拖动
        painter.setPen(QtGui.QColor('#CBD5E1'))
        cx, cy = 24, self.height() // 2
        for i in range(3):
            painter.drawLine(cx - 8 + i * 4, cy, cx - 4 + i * 4, cy)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start_y = event.globalPosition().y()
            self._start_h = self.editor.height()
            self.editor._manual = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._start_y is not None:
            dy = event.globalPosition().y() - self._start_y
            h = max(self.editor.MIN_H, min(self.editor.MAX_H,
                                            int(self._start_h + dy)))
            self.editor.setFixedHeight(h)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._start_y = None
        event.accept()


class NumberedTextEdit(QtWidgets.QTextEdit):
    """左侧带 1/2/3 序号、按内容轻度自动长高的色单输入框；高度可用下方拖动条调整。"""

    MIN_H = 112
    MAX_H = 460
    DEFAULT_H = 132
    AUTO_MAX_H = 160

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gutter = 34
        self._manual = False
        self.setViewportMargins(self._gutter, 0, 0, 0)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.document().blockCountChanged.connect(self._sync_gutter)
        self.textChanged.connect(self._auto_height)
        self.textChanged.connect(self._refresh_gutter)
        self.verticalScrollBar().valueChanged.connect(lambda *_: self._refresh_gutter())
        self._highlighter = StandardCodeHighlighter(self.document())
        self.gutter = LineNumberGutter(self)
        self.gutter.show()
        self.setFixedHeight(self.DEFAULT_H)
        QtCore.QTimer.singleShot(0, self._sync_gutter)

    def _digits(self):
        return len(str(max(1, self.document().blockCount())))

    def _refresh_gutter(self):
        if hasattr(self, 'gutter'):
            self.gutter.update()

    def _sync_gutter(self):
        if not hasattr(self, 'gutter'):
            return
        width = max(28, 12 + 8 * self._digits())
        self._gutter = width
        self.setViewportMargins(width, 0, 0, 0)
        vp = self.viewport().geometry()
        self.gutter.setGeometry(0, vp.top(), width, vp.height())
        self.gutter.raise_()
        self.gutter.update()
        self.viewport().update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_gutter()

    def _auto_height(self):
        text = self.toPlainText()
        if not text.strip():
            self._manual = False
        if self._manual:
            return
        lines = max(1, self.document().blockCount())
        line_h = self.fontMetrics().lineSpacing()
        h = max(self.MIN_H, 18 + lines * line_h + 14)
        # 自动高度只给到 160px，不默认把结果区挤没；用户可用下方拖动条继续加高。
        self.setFixedHeight(min(self.AUTO_MAX_H, h))


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('标准色查询助手 · 共享盘可选')
        self.resize(1240, 900)
        self.setMinimumSize(1080, 760)
        self.records = []
        self.dd_records = []
        self.use_shared = False
        self.cards = []
        self.dest = ''
        self._scan_thread = None
        self._sync_thread = None
        self._dd_cookies = ''
        self._copy_thread = None
        self._search_thread = None
        self._search_dots = 0
        self._search_timer = QtCore.QTimer(self)
        self._search_timer.setInterval(360)
        self._search_timer.timeout.connect(self._tick_search)
        self.settings = QtCore.QSettings('标准色助手', '标准色查询助手')
        self._really_quit = False
        self._tray_tip_shown = False
        self.tray = None

        root = QtWidgets.QWidget()
        root.setObjectName('root')
        self.setCentralWidget(root)
        lay = QtWidgets.QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        lay.addWidget(self._build_header())

        body = QtWidgets.QWidget()
        body.setObjectName('body')
        bl = QtWidgets.QVBoxLayout(body)
        bl.setContentsMargins(PAD, PAD, PAD, PAD)
        bl.setSpacing(GAP)
        lay.addWidget(body, 1)

        bl.addWidget(self._build_input())
        bl.addWidget(self._build_results(), 1)
        bl.addWidget(self._build_actions())

        self.load_index()
        geo = self.settings.value('geometry')
        if geo:
            self.restoreGeometry(geo)
        dest = self.settings.value('dest')
        if dest and os.path.isdir(str(dest)):
            self.dest_edit.setText(str(dest))
            self.dest_edit.setCursorPosition(0)

        sc = QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Return'), self)
        sc.activated.connect(self.request_search)
        self._init_tray()

    def _init_tray(self):
        """系统托盘：关闭/最小化不退出，缩到右下角通知区域继续运行。"""
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QtGui.QIcon(icon_path())
        self.tray = QtWidgets.QSystemTrayIcon(icon, self)
        self.tray.setToolTip('标准色查询助手 · 双击打开')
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
            self.tray.showMessage(
                '标准色查询助手',
                '程序仍在后台运行。双击托盘图标可重新打开，右键菜单可退出。',
                QtWidgets.QSystemTrayIcon.Information, 3500)

    def closeEvent(self, e):
        # 点右上角 X 默认只是收进系统托盘；托盘菜单的「退出」才真正结束进程。
        if not self._really_quit and self.tray:
            self.settings.setValue('geometry', self.saveGeometry())
            self.settings.setValue('dest', self.dest_edit.text().strip())
            e.ignore()
            self.hide_to_tray()
            return
        self.settings.setValue('geometry', self.saveGeometry())
        self.settings.setValue('dest', self.dest_edit.text().strip())
        for name in ('_sync_thread', '_copy_thread', '_search_thread'):
            th = getattr(self, name, None)
            try:
                if th and th.isRunning():
                    if hasattr(th, 'stop'):
                        th.stop()
                    th.wait(3000)
            except Exception:
                pass
        super().closeEvent(e)

    def showEvent(self, ev):
        super().showEvent(ev)
        dark_title_bar(self, False)
        self._place_hint()
        for ms in (200, 600, 1400):
            QtCore.QTimer.singleShot(ms, lambda: dark_title_bar(self, False))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place_hint()

    def _place_hint(self):
        if not hasattr(self, 'editor_hint'):
            return
        vp = self.editor.viewport()
        self.editor_hint.setGeometry(10, 8, max(0, vp.width() - 20),
                                     max(0, vp.height() - 16))

    # ---------------- 结构 ----------------
    def _build_header(self):
        header = QtWidgets.QFrame()
        header.setObjectName('header')
        header.setFixedHeight(64)
        hl = QtWidgets.QHBoxLayout(header)
        hl.setContentsMargins(PAD + 2, 0, PAD + 2, 0)
        hl.setSpacing(10)

        mark = QtWidgets.QLabel()
        mark.setFixedSize(28, 28)
        pm = QtGui.QPixmap(icon_path())
        if not pm.isNull():
            mark.setPixmap(pm.scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        hl.addWidget(mark, 0, Qt.AlignVCenter)

        tt = QtWidgets.QVBoxLayout()
        tt.setSpacing(1)
        t = QtWidgets.QLabel('标准色查询助手')
        t.setObjectName('hTitle')
        tt.addWidget(t)
        s = QtWidgets.QLabel('粘贴色单 → 自动匹配 → 预览核对 → 选择目录复制')
        s.setObjectName('hSub')
        tt.addWidget(s)
        hl.addLayout(tt)
        hl.addStretch(1)

        self.info_lbl = QtWidgets.QLabel('共享盘 已关闭')
        self.info_lbl.setObjectName('hChip')
        hl.addWidget(self.info_lbl, 0, Qt.AlignVCenter)

        self.shared_btn = QtWidgets.QPushButton('共享盘检索 关')
        self.shared_btn.setObjectName('mini')
        self.shared_btn.setCheckable(True)
        self.shared_btn.setCursor(Qt.PointingHandCursor)
        self.shared_btn.setFixedHeight(28)
        self.shared_btn.setToolTip(
            '共享盘已逐步停用：默认关闭，不扫描也不参与查询。\n'
            '只有钉钉找不到旧图时，才临时点开做兜底。')
        self.shared_btn.clicked.connect(self.on_shared_toggle)
        self._paint_shared_btn(False)
        hl.addWidget(self.shared_btn, 0, Qt.AlignVCenter)

        self.dd_chip = QtWidgets.QLabel('钉钉 未同步')
        self.dd_chip.setObjectName('hChip')
        self.dd_chip.setToolTip('钉钉「产品标准色库」本地副本，只读')
        hl.addWidget(self.dd_chip, 0, Qt.AlignVCenter)

        db = QtWidgets.QPushButton('同步钉钉')
        db.setObjectName('mini')
        db.setCursor(Qt.PointingHandCursor)
        db.setFixedHeight(28)
        db.setStyleSheet(f'QPushButton {{ background:{PRIMARY_SOFT}; color:{PRIMARY};'
                         f' border:1px solid #BFDBFE; border-radius:6px; padding:0 12px;'
                         f' font-weight:600; }}'
                         f'QPushButton:hover {{ background:#DBEAFE; }}')
        db.setToolTip('点此更新钉钉色库；还没登录时会先弹出钉钉扫码，登录成功后自动继续')
        db.clicked.connect(self.sync_dingtalk)
        hl.addWidget(db, 0, Qt.AlignVCenter)

        rb = QtWidgets.QPushButton('重建索引')
        rb.setObjectName('mini')
        rb.setCursor(Qt.PointingHandCursor)
        rb.setFixedHeight(28)
        rb.clicked.connect(self.rebuild_index)
        rb.setEnabled(False)
        rb.setToolTip('共享盘检索关闭时不可用；先点右上角「共享盘 关」切换为开启')
        self.rebuild_btn = rb
        hl.addWidget(rb, 0, Qt.AlignVCenter)
        return header

    def _paint_shared_btn(self, on):
        if on:
            self.shared_btn.setText('共享盘检索 开')
            self.shared_btn.setStyleSheet(
                f'QPushButton {{ background:{PRIMARY_SOFT}; color:{PRIMARY};'
                f' border:1px solid #BFDBFE; border-radius:6px; padding:0 12px;'
                f' font-weight:700; }}'
                f'QPushButton:hover {{ background:#DBEAFE; }}')
        else:
            self.shared_btn.setText('共享盘检索 关')
            self.shared_btn.setStyleSheet(
                'QPushButton { background:#F1F5F9; color:#64748B;'
                ' border:1px solid #E2E8F0; border-radius:6px; padding:0 12px;'
                ' font-weight:600; }'
                'QPushButton:hover { background:#E2E8F0; color:#475569; }')

    def on_shared_toggle(self, checked):
        """共享盘默认关闭；用户主动点开才加载/参与查询。"""
        self.use_shared = bool(checked)
        self.shared_btn.setChecked(self.use_shared)
        self._paint_shared_btn(self.use_shared)
        if hasattr(self, 'rebuild_btn'):
            self.rebuild_btn.setEnabled(self.use_shared)
            self.rebuild_btn.setToolTip(
                '重新扫描共享盘并更新本地缓存' if self.use_shared
                else '共享盘检索关闭时不可用；先点「共享盘 关」开启')
        if self.use_shared:
            if self.records:
                ts = ''
                data = core.load_cache() or {}
                if data.get('built_at'):
                    ts = time.strftime('%m-%d %H:%M',
                                       time.localtime(data.get('built_at')))
                self.set_info(f'共享盘 {len(self.records)} 张'
                              + (f' · {ts}' if ts else ' · 已开启兜底'))
            else:
                self.start_scan()
        else:
            self.set_info('共享盘 已关闭')

    def _section(self, no, title, hint=''):
        frame = QtWidgets.QFrame()
        frame.setObjectName('section')
        outer = QtWidgets.QVBoxLayout(frame)
        outer.setContentsMargins(PAD, GAP, PAD, PAD)
        outer.setSpacing(GAP - 2)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(10)
        num = QtWidgets.QLabel(str(no))
        num.setObjectName('stepNo')
        num.setFixedSize(18, 18)
        num.setAlignment(Qt.AlignCenter)
        head.addWidget(num, 0, Qt.AlignVCenter)
        t = QtWidgets.QLabel(title)
        t.setObjectName('secTitle')
        head.addWidget(t, 0, Qt.AlignVCenter)
        if hint:
            h = QtWidgets.QLabel(hint)
            h.setObjectName('secHint')
            head.addWidget(h, 0, Qt.AlignVCenter)
        self._head_slot = head
        outer.addLayout(head)
        frame._outer = outer
        frame._head = head
        return frame

    def _build_input(self):
        sec = self._section(1, '粘贴色单', '支持 ERP 导出格式，也支持「颜色 面料款号」简写')

        sec._head.addStretch(1)
        r = QtWidgets.QLabel('只复制图片 · 不改动源文件')
        r.setToolTip('共享盘开启时也只读：不写入 / 不更名 / 不移除')
        r.setObjectName('roChip')
        sec._head.addWidget(r, 0, Qt.AlignVCenter)
        tips_btn = QtWidgets.QPushButton('使用提示')
        tips_btn.setObjectName('mini')
        tips_btn.setCursor(Qt.PointingHandCursor)
        tips_btn.setToolTip('第一次用？点这里看粘贴格式、确认、核对和复制的完整步骤')
        tips_btn.clicked.connect(self.show_usage_tips)
        sec._head.addWidget(tips_btn, 0, Qt.AlignVCenter)

        self.editor = NumberedTextEdit()
        self.editor.setObjectName('editor')
        self.editor.setToolTip(
            '每行一条色单；左侧 1/2/3 序号与下方结果卡一一对应。\n'
            '黄色高亮 = 自动识别出的标准色号；下方拖动条可自行调整输入框高度。')
        self.editor.setLineWrapMode(QtWidgets.QTextEdit.NoWrap)
        self.editor.textChanged.connect(self.update_parsed)
        sec._outer.addWidget(self.editor)
        self.resize_bar = ResizeBar(self.editor)
        sec._outer.addWidget(self.resize_bar)

        # QSS 下 QTextEdit 的 placeholder 在部分环境不绘制，这里自绘一层提示
        self.editor_hint = QtWidgets.QLabel(self.editor.viewport())
        self.editor_hint.setWordWrap(True)
        self.editor_hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.editor_hint.setStyleSheet(
            'color:#94A3B8; font-size:9pt; background:transparent;')
        self.editor_hint.setText(
            '把 ERP 色单整段粘进来，每行一条：\n'
            '杏色-["短袖T恤:大身:彬盛纺织-BS-1255-HR28361-A/(杏色)"]\n'
            '也可以简写：杏色 彬盛纺织-BS-1255-HR28361-A')
        self.editor_hint.show()

        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(8)
        self.search_btn = QtWidgets.QPushButton('查找标准色')
        self.search_btn.setObjectName('primary')
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.setFixedSize(128, 36)
        self.search_btn.clicked.connect(self.request_search)
        bar.addWidget(self.search_btn)

        self.confirm_chk = QtWidgets.QCheckBox('先确认')
        self.confirm_chk.setObjectName('confirmToggle')
        self.confirm_chk.setCursor(Qt.PointingHandCursor)
        self.confirm_chk.setFixedHeight(36)
        self.confirm_chk.setChecked(True)
        self.confirm_chk.setToolTip(
            '勾选后：先弹出识别结果，核对 / 修改标准色号，再开始查找。\n'
            '不勾选：按旧流程直接查找，适合已经确认过的色单。')
        bar.addWidget(self.confirm_chk, 0, Qt.AlignVCenter)

        self.print_mode = QtWidgets.QCheckBox('有印花')
        self.print_mode.setObjectName('printToggle')
        self.print_mode.setCursor(Qt.PointingHandCursor)
        self.print_mode.setFixedHeight(36)
        self.print_mode.setToolTip(
            '勾选后这批按「印花大类」批量查找：\n'
            '面料 + 印花编号/花号 + 颜色/花型，\n'
            '会同时搜索 0-印花库和各面料标准色分表。')
        self.print_mode.toggled.connect(self.on_print_mode_toggle)
        bar.addWidget(self.print_mode, 0, Qt.AlignVCenter)

        self.print_btn = QtWidgets.QPushButton('印花查找')
        self.print_btn.setObjectName('secondary')
        self.print_btn.setCursor(Qt.PointingHandCursor)
        self.print_btn.setFixedSize(96, 36)
        self.print_btn.setToolTip('打开印花批量查找窗口：印花编号 / 花号 / 颜色 / 文件名，会查全部分表')
        self.print_btn.clicked.connect(self.open_print_search)
        bar.addWidget(self.print_btn)

        b_paste = QtWidgets.QPushButton('从剪贴板粘贴')
        b_paste.setObjectName('secondary')
        b_paste.setCursor(Qt.PointingHandCursor)
        b_paste.setFixedHeight(36)
        b_paste.clicked.connect(self.paste_clipboard)
        bar.addWidget(b_paste)

        b_sample = QtWidgets.QPushButton('粘贴示例')
        b_sample.setObjectName('ghost')
        b_sample.setFixedHeight(28)
        b_sample.setCursor(Qt.PointingHandCursor)
        b_sample.clicked.connect(self.fill_sample)
        bar.addWidget(b_sample)
        b_clear = QtWidgets.QPushButton('清空')
        b_clear.setObjectName('ghost')
        b_clear.setFixedHeight(28)
        b_clear.setCursor(Qt.PointingHandCursor)
        b_clear.clicked.connect(self.editor.clear)
        bar.addWidget(b_clear)

        bar.addSpacing(6)
        self.cat_combo = CategoryCombo()
        self.cat_combo.setObjectName('catCombo')
        self.cat_combo.setFixedHeight(36)
        self.cat_combo.setMinimumWidth(260)
        self.cat_combo.setMaximumWidth(340)
        self.cat_combo.setToolTip(
            '默认「全品」= 先查标准色集合，标准色集合没有该色再查正式 11 张面料分表；\n'
            '共享盘默认关闭，点右上角「共享盘」按钮开启后才兜底。\n'
            '印花请勾选上方「有印花」，或选「印花大类 · 全部分表」；\n'
            '选「0-印花库」时只查印花库，选具体面料分类时只查该分表。\n\n'
            '分类包含：\n' + dd.CATEGORY_HELP)
        self.cat_combo.addItem('全品（默认 · 先查标准色集合）', '')
        for _name, _sid in dd.ALL_SHEETS:
            idx = self.cat_combo.count()
            _text = ('　↳ ' + dd.sheet_label(_name)
                     if _name == dd.TEST_SHEET[0] else dd.sheet_label(_name))
            self.cat_combo.addItem(_text, _name)
            self.cat_combo.setItemData(idx, dd.sheet_tip(_name, _sid), Qt.ToolTipRole)
        self.cat_combo.addItem('印花大类 · 全部分表', '__PRINT__')
        self.cat_combo.currentIndexChanged.connect(self.on_category_changed)
        bar.addWidget(self.cat_combo, 0, Qt.AlignVCenter)

        bar.addStretch(1)
        self.parsed_chip = QtWidgets.QLabel('识别 0 条')
        self.parsed_chip.setObjectName('parsedChip')
        self.parsed_chip.setProperty('on', False)
        bar.addWidget(self.parsed_chip, 0, Qt.AlignVCenter)
        key = QtWidgets.QLabel('Ctrl + Enter')
        key.setObjectName('hintKey')
        bar.addWidget(key, 0, Qt.AlignVCenter)
        sec._outer.addLayout(bar)

        self.tips_lbl = QtWidgets.QLabel(
            '第一次用？按「粘贴色单 → 查找标准色 → 核对绿色标准色卡 → 勾选复制」四步走。　'
            '<span style="background:#FEF3C7;color:#92400E;font-weight:700;">黄色高亮</span>'
            ' = 自动识别到的标准色号；结果里绿色「标准色卡」才是标准图，'
            '蓝色「无标准色」是普通下单记录。')
        self.tips_lbl.setObjectName('tipsBox')
        self.tips_lbl.setWordWrap(True)
        self.tips_lbl.setTextFormat(Qt.RichText)
        sec._outer.addWidget(self.tips_lbl)
        return sec

    def _build_results(self):
        sec = self._section(2, '核对匹配结果', '点缩略图看大图')

        self.summary = QtWidgets.QLabel('命中 0/0')
        self.summary.setObjectName('countChip')
        self.summary.setMinimumWidth(92)
        sec._head.addWidget(self.summary, 0, Qt.AlignVCenter)
        self.summary_sub = QtWidgets.QLabel('粘贴色单后开始核对')
        self.summary_sub.setObjectName('secHint')
        self.summary_sub.setMinimumWidth(160)
        sec._head.addWidget(self.summary_sub, 0, Qt.AlignVCenter)

        sec._head.addStretch(1)
        for text, fn in (('全选', lambda: self.set_all(True)),
                         ('全不选', lambda: self.set_all(False)),
                         ('只选高置信', lambda: self.set_all(None))):
            b = QtWidgets.QPushButton(text)
            b.setObjectName('bulk')
            b.setFixedHeight(28)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            sec._head.addWidget(b, 0, Qt.AlignVCenter)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_host = QtWidgets.QWidget()
        self.list_host.setObjectName('root')
        self.list_lay = QtWidgets.QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(0, 0, 56, 0)
        self.list_lay.setSpacing(8)

        # 空状态：告诉用户下一步做什么，而不是一片空白
        self.empty_wrap = QtWidgets.QWidget()
        self.empty_wrap.setObjectName('root')
        el = QtWidgets.QVBoxLayout(self.empty_wrap)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(0)
        el.addStretch(1)
        box = QtWidgets.QFrame()
        box.setObjectName('emptyBox')
        box.setFixedWidth(560)
        box.setFixedHeight(212)
        bl = QtWidgets.QVBoxLayout(box)
        bl.setContentsMargins(24, 22, 24, 22)
        bl.setSpacing(6)
        ic = QtWidgets.QLabel()
        ic.setPixmap(glyph_pixmap('search', 40, '#94A3B8'))
        bl.addWidget(ic, 0, Qt.AlignHCenter)
        bl.addSpacing(4)
        t = QtWidgets.QLabel('还没有查询结果')
        t.setObjectName('emptyTitle')
        t.setAlignment(Qt.AlignCenter)
        bl.addWidget(t)
        self.empty_title = t
        s = QtWidgets.QLabel('把 ERP 色单粘贴到第 1 步，点「查找标准色」即可逐条核对')
        s.setObjectName('emptySub')
        s.setAlignment(Qt.AlignCenter)
        bl.addWidget(s)
        self.empty_sub = s
        h = QtWidgets.QLabel('也可以先点「粘贴示例」熟悉格式　·　Ctrl + Enter 直接查找')
        h.setObjectName('emptyHint')
        h.setAlignment(Qt.AlignCenter)
        bl.addWidget(h)
        self.empty_hint = h
        bl.addStretch(1)
        el.addWidget(box, 0, Qt.AlignHCenter)
        el.addStretch(1)
        self.list_lay.addWidget(self.empty_wrap, 1)

        self.scroll.setWidget(self.list_host)
        sec._outer.addWidget(self.scroll, 1)
        return sec

    def _build_actions(self):
        sec = self._section(3, '复制到本地', '只复制图片，共享盘全程只读')

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        lab = QtWidgets.QLabel('保存到')
        lab.setStyleSheet(f'color:{TEXT};font-size:9pt;font-weight:600;')
        lab.setFixedWidth(46)
        row.addWidget(lab, 0, Qt.AlignVCenter)

        self.dest_edit = QtWidgets.QLineEdit()
        self.dest_edit.setPlaceholderText('选择一个本地文件夹，例如 D:\\标准色打包')
        self.dest_edit.setFixedHeight(36)
        row.addWidget(self.dest_edit, 1)

        b_browse = QtWidgets.QPushButton('浏览…')
        b_browse.setObjectName('secondary')
        b_browse.setFixedHeight(36)
        b_browse.setCursor(Qt.PointingHandCursor)
        b_browse.clicked.connect(self.pick_dest)
        row.addWidget(b_browse)

        row.addSpacing(4)
        self.manifest_chk = CheckMark()
        self.manifest_chk.setChecked(True)
        self.manifest_chk.setToolTip('复制完成后在目标目录生成「标准色清单.csv」')
        row.addWidget(self.manifest_chk, 0, Qt.AlignVCenter)
        mlab = QtWidgets.QLabel('生成清单 CSV')
        mlab.setStyleSheet(f'color:{MUTED};font-size:8.5pt;')
        row.addWidget(mlab, 0, Qt.AlignVCenter)

        row.addSpacing(4)
        self.copy_btn = QtWidgets.QPushButton('下载已选 (0)')
        self.copy_btn.setObjectName('primary')
        self.copy_btn.setFixedHeight(36)
        self.copy_btn.setMinimumWidth(150)
        self.copy_btn.setEnabled(False)
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.clicked.connect(self.do_copy)
        row.addWidget(self.copy_btn)
        sec._outer.addLayout(row)

        foot = QtWidgets.QHBoxLayout()
        foot.setSpacing(10)
        self.prog = QtWidgets.QProgressBar()
        self.prog.setFixedHeight(4)
        self.prog.setFixedWidth(180)
        self.prog.setValue(0)
        self.prog.setTextVisible(False)
        self.prog.hide()
        foot.addWidget(self.prog, 0, Qt.AlignVCenter)
        self.status = QtWidgets.QLabel('')
        self.status.setObjectName('secHint')
        foot.addWidget(self.status, 1)
        sec._outer.addLayout(foot)
        return sec

    # ---------------- 状态 ----------------
    def set_info(self, txt):
        self.info_lbl.setText(txt)

    def load_index(self):
        # 共享盘默认不开启：有缓存也只在内存里备用，不自动扫描、不参与搜索。
        data = core.load_cache()
        if data and data.get('records'):
            self.records = data['records']
            ts = time.strftime('%m-%d %H:%M', time.localtime(data.get('built_at', time.time())))
            # 默认关闭：有缓存也不显示张数，避免被误解成已经参与检索
            self.set_info('共享盘 已关闭')
        else:
            self.records = []
            self.set_info('共享盘 已关闭')
        self.load_dd_index()

    def load_dd_index(self):
        data = dd.load_index()
        if data and data.get('records'):
            self.dd_records = data['records']
            core.learn_denim_from_records(self.dd_records)
            ts = time.strftime('%m-%d %H:%M', time.localtime(data.get('built_at', time.time())))
            self.dd_chip.setText(f'钉钉 {len(self.dd_records)} 色 · {ts}')
            self.dd_chip.setStyleSheet(f'background:{PRIMARY_SOFT};color:{PRIMARY};'
                                       f'border-radius:5px;padding:2px 8px;font-size:8.5pt;')
        else:
            self.dd_records = []
            self.dd_chip.setText('钉钉 未同步')
            self.dd_chip.setStyleSheet('')

    def relaunch_after_login(self):
        """登录窗口还占着 cookie 库，读不到会话；带着当前输入重启一次，新进程直接读库同步。"""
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
        self.status.setStyleSheet(f'color:{SUCCESS};')
        QtWidgets.QApplication.processEvents()
        # 留 1.2 秒让用户看到提示，再退出交给新进程
        QtCore.QTimer.singleShot(1200, QtWidgets.QApplication.quit)

    def sync_dingtalk(self):
        if self._sync_thread and self._sync_thread.isRunning():
            dlg_info(self, '正在同步', '钉钉色库还在同步，请等当前任务完成。')
            return
        self.status.setText('正在连接钉钉…')
        self.status.setStyleSheet(f'color:{MUTED};')
        QtWidgets.QApplication.processEvents()

        cookies = self._dd_cookies or dd.read_cookies()
        if not cookies and '--auto-sync' in sys.argv:
            # 登录后重启的进程：等旧进程彻底退出、cookie 库解锁（最多 5 秒）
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
                dlg_error(self, '无法打开登录窗口', str(err))
                return
            if not getattr(dlg, '_ready', False):
                self.status.setText('还没有登录钉钉')
                dlg_info(self, '还没有登录',
                         '请在弹出窗口里用手机钉钉扫码，并在手机上点“确认登录”。'
                         '窗口会自动检测；显示「已登录」后才算成功。')
                return
            dd.clear_cookie_cache()
            cookies = dd.read_cookies()
            try:
                logged = bool(cookies) and dd.check_login(cookies)
            except Exception:
                logged = False
            if not logged:
                # 网页已确认登录，但登录窗口进程还锁着 cookie 库，重启后即可读到
                self.relaunch_after_login()
                return
        self._dd_cookies = cookies
        self.dd_chip.setText('钉钉 同步中…')
        self.dd_chip.setStyleSheet(f'background:{WARN_BG};color:{WARN};'
                                   f'border-radius:5px;padding:2px 8px;font-size:8.5pt;')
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
            self.dd_chip.setText('钉钉 同步失败')
            self.dd_chip.setStyleSheet(f'background:{DANGER_BG};color:{DANGER};'
                                       f'border-radius:5px;padding:2px 8px;font-size:8.5pt;')
            head, _, detail = str(e).partition('\n')
            dlg_error(self, '钉钉同步失败', head or '读取钉钉色库时出错。', detail.strip()[:400])
            return
        if not items:
            self.prog.hide()
            dlg_error(self, '钉钉色库为空', '没有读到任何带图的标准色，请确认文档权限。')
            return
        # 复用上次已下载的缩略图/原图，重登后同步不必再拉 9k 张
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
        self._sync_thread = SyncThread(items, cookies)
        self._sync_thread.stage.connect(lambda s: self.status.setText(s))
        self._sync_thread.progress.connect(
            lambda i, t, m: (self.prog.setMaximum(t), self.prog.setValue(i),
                             self.status.setText(m or f'下载缩略图 {i}/{t}…')))
        self._sync_thread.done.connect(self.on_dd_done)
        self._sync_thread.failed.connect(self.on_dd_fail)
        self._sync_thread.start()

    def on_dd_done(self, items):
        self.dd_records = items
        dd.save_index(items)
        self.prog.hide()
        self.prog.setMaximum(100)
        self.load_dd_index()
        self.status.setText(f'钉钉色库同步完成 · {len(items)} 条')
        self.status.setStyleSheet(f'color:{SUCCESS};')
        if self.editor.toPlainText().strip():
            self.do_search()

    def on_dd_fail(self, msg):
        self.prog.hide()
        head, _, detail = msg.partition('\n')
        auth_bad = ('401' in head) or ('403' in head) or ('Unauthorized' in head) \
            or ('login' in head.lower()) or ('A-TOKEN' in head)
        if auth_bad:
            dd.clear_cookie_cache()
            self.dd_chip.setText('钉钉 需要登录')
            self.dd_chip.setStyleSheet(f'background:{WARN_BG};color:{WARN};'
                                       f'border-radius:5px;padding:2px 8px;font-size:8.5pt;')
            self.status.setText('登录已失效，请重新登录钉钉')
            dlg_info(self, '登录已失效',
                     '钉钉登录状态过期了。点「同步钉钉」重新扫码，登录后会自动继续同步。')
        else:
            self.dd_chip.setText('钉钉 同步失败')
            self.status.setText('钉钉同步失败')
        self.status.setStyleSheet(f'color:{DANGER};')
        dlg_error(self, '钉钉同步失败', head or '读取钉钉色库时出错。', detail.strip()[:400])

    def start_scan(self):
        if self._scan_thread and self._scan_thread.isRunning():
            return
        self.set_info('正在扫描共享盘…')
        self._scan_thread = ScanThread()
        self._scan_thread.progress.connect(lambda n: self.set_info(f'正在扫描 · 已发现 {n} 张'))
        self._scan_thread.done.connect(self.on_scan_done)
        self._scan_thread.failed.connect(self.on_scan_fail)
        self._scan_thread.start()

    def on_scan_done(self, recs):
        self.records = recs
        if self.use_shared:
            self.set_info(f'共享盘 {len(recs)} 张 · 刚刚更新')
        else:
            self.set_info('共享盘 已关闭')

    def on_scan_fail(self, msg):
        self.set_info('共享盘不可访问')
        dlg_error(self, '共享盘不可访问', f'{core.SHARE_ROOT}\n\n{msg}')

    def rebuild_index(self):
        if dlg_confirm(self, '重建索引',
                       '重新扫描共享盘并更新本地缓存？\n（只读取文件名，不会改动共享盘中的任何文件）',
                       ok='重新扫描'):
            self.start_scan()

    # ---------------- 搜索 ----------------
    def show_usage_tips(self):
        dlg_info(
            self,
            '第一次用？按这四步走',
            '粘贴色单 → 查找标准色 → 核对绿色标准色卡 → 勾选复制',
            '1. 从 ERP / 钉钉复制整段色单，直接粘贴到第 1 步；每行一条，左侧 1/2/3 就是行号。\n'
            '2. 支持 ERP 格式，也支持简写「颜色 面料款号」，例如：杏色 彬盛纺织-BS-1255-HR28361-A。\n'
            '3. 输入框里黄色高亮的片段，就是系统识别出的标准色号；觉得识别错了，可在「先确认」弹窗里双击改。\n'
            '4. 结果卡绿色「标准色卡」= 该面料标准图；蓝色「无标准色」= 普通下单记录，不是标准色卡。\n'
            '5. 勾选需要的行，再选保存目录，点右下角「下载已选」；只复制图片，不改源文件。\n'
            '6. 输入框下方拖动条可自行加高或压低，行数多时看更多行，也能给结果区留空间。')

    def update_parsed(self):
        text = self.editor.toPlainText().strip()
        try:
            reqs = core.parse_requests(text) if text else []
            n = len(reqs)
            lines = len({r.raw for r in reqs})
        except Exception:
            n = 0
            lines = 0
        if n and lines and n > lines:
            self.parsed_chip.setText(f'识别 {n} 条 · {lines} 行')
            self.parsed_chip.setToolTip(
                f'原始 {lines} 行，识别 {n} 条；同一行的上衣/裤子重复会合并，'
                '只有主色/间色等真正不同颜色才拆成多条')
        else:
            self.parsed_chip.setText(f'识别 {n} 条')
            self.parsed_chip.setToolTip('')
        self.editor_hint.setVisible(not text)
        on = n > 0
        if bool(self.parsed_chip.property('on')) != on:
            self.parsed_chip.setProperty('on', on)
            self.parsed_chip.style().unpolish(self.parsed_chip)
            self.parsed_chip.style().polish(self.parsed_chip)

    def paste_clipboard(self):
        txt = QtWidgets.QApplication.clipboard().text().strip()
        if not txt:
            dlg_info(self, '剪贴板里没有文字', '先在 ERP 里复制色单，再回来点「从剪贴板粘贴」。')
            return
        self.editor.setPlainText(txt)
        if self.dd_records or (self.use_shared and self.records):
            self.do_search()

    def fill_sample(self):
        self.editor.setPlainText(SAMPLE_TEXT)

    def open_print_search(self):
        dlg = PrintSearchDialog(self)
        dlg.exec()

    def on_print_mode_toggle(self, on):
        if on:
            self.search_btn.setText('批量查印花')
            self.cat_combo.setToolTip(
                '印花大类默认搜全部分表；也可只选某个面料分类，\n'
                '例如「2-锦高弹」或「0-印花库」，再按该分类批量核对。\n\n'
                '分类包含：\n' + dd.CATEGORY_HELP)
        else:
            if (self.cat_combo.currentData() or '') == '__PRINT__':
                self.cat_combo.setCurrentIndex(0)
            self.search_btn.setText('查找标准色')
            self.cat_combo.setToolTip(
                '默认「全品」= 先查标准色集合，标准色集合没有该色再查正式 11 张面料分表；\n'
                '共享盘默认关闭，点右上角「共享盘」按钮开启后才兜底。\n'
                '印花请勾选左侧「有印花」；选「0-印花库」时只查印花库，\n'
                '选具体面料分类时只查该分表。\n\n'
                '分类包含：\n' + dd.CATEGORY_HELP)

    def on_category_changed(self):
        if (self.cat_combo.currentData() or '') == '__PRINT__':
            self.print_mode.setChecked(True)

    def request_search(self):
        """按钮/回车入口：先识别确认，再走原来的搜索。"""
        if self._search_thread and self._search_thread.isRunning():
            return
        if not self.confirm_chk.isChecked():
            return self.do_search()
        text = self.editor.toPlainText().strip()
        if not text:
            return self.do_search()
        # 有印花也要先确认：先按印花规则拆印花编号/花号/标准色号，
        # 核对完再查；不能勾上“有印花”就直接跳过确认。
        print_mode = self.print_mode.isChecked()
        reqs = core.parse_print_requests(text) if print_mode else core.parse_requests(text)
        if not reqs:
            return self.do_search()
        dlg = ParseConfirmDialog(reqs, self, print_mode=print_mode)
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
        if not print_mode and not self.dd_records and not (self.use_shared and self.records):
            if self.use_shared:
                dlg_info(self, '共享盘还在扫描', '共享盘还在读取，请稍等；也可以先同步钉钉色库。')
            else:
                dlg_info(self, '钉钉色库还未同步',
                         '请先点右上角「同步钉钉」；共享盘默认关闭，需要旧图兜底时再点开。')
            return
        if print_mode and not self.dd_records and not (self.use_shared and self.records):
            dlg_info(self, '印花库还未同步',
                     '请先点右上角「同步钉钉」；共享盘默认关闭，需要旧图兜底时再点开。')
            return
        text = self.editor.toPlainText().strip()
        if not text and reqs is None:
            dlg_info(self, '还没有色单', '请先把 ERP 色单粘贴到上方输入框。')
            return
        if reqs is None:
            if print_mode:
                reqs = core.parse_print_requests(text)
            else:
                reqs = core.parse_requests(text)
        if not reqs:
            if print_mode:
                dlg_warn(self, '没解析出印花条目',
                         '请检查格式：每行一条，写清印花编号/花号/颜色，'
                         '例如「潮艺HX6002印花-WF090-粉棕条纹」。')
            else:
                dlg_warn(self, '没解析出条目',
                         '请检查色单格式：应为「颜色-["品类:部位:面料编码/(色名)", …]」或「颜色 面料款号」每行一条。')
            return
        self.search_btn.setEnabled(False)
        self.search_btn.setText('正在搜索…')
        self.summary.setText('正在搜索…')
        shared_note = ' + 共享盘兜底' if self.use_shared else ' · 共享盘已关'
        if print_mode:
            self.summary_sub.setText(
                (f'范围：{category} · 印花批量{shared_note}' if category
                 else f'范围：印花大类 · 钉钉全部分表{shared_note}'))
            self.status.setText('正在按印花编号、花号与颜色核对…')
            self.empty_title.setText('正在搜索印花…')
            self.empty_sub.setText(
                f'正在比对 {len(self.dd_records)} 条钉钉记录'
                + (f' + {len(self.records)} 张共享盘图片' if self.use_shared else '（共享盘已关闭）'))
            self.empty_hint.setText('优先匹配面料 + 印花编号/花号；一行可拆大身/领子/上衣/裤子')
        else:
            if category == dd.TEST_SHEET[0]:
                scope_txt = f'范围：标准色集合（缺色回退正式表）{shared_note}'
            elif category:
                scope_txt = f'范围：{dd.sheet_label(category)}{shared_note}'
            else:
                scope_txt = f'范围：全品 · 先查标准色集合，缺色回退正式表{shared_note}'
            self.summary_sub.setText(scope_txt)
            self.status.setText('正在匹配品名、色号与颜色…')
            self.empty_title.setText('正在搜索…')
            self.empty_sub.setText(
                f'正在比对 {len(self.dd_records)} 条钉钉色库'
                + (f' + {len(self.records)} 张共享盘图片' if self.use_shared else '（共享盘已关闭）'))
            self.empty_hint.setText('品名、色号、花型与颜色会逐条核对，请稍候')
        self.status.setStyleSheet(f'color:{PRIMARY};')
        self.prog.setMaximum(0)  # 不确定进度，显示持续流动的动画
        self.prog.show()
        self.empty_wrap.setVisible(True)
        self._search_dots = 0
        self._search_timer.start()
        self._search_thread = SearchThread(
            reqs, self.records if self.use_shared else [], self.dd_records, category,
            print_mode)
        self._search_thread.done.connect(self.on_search_done)
        self._search_thread.failed.connect(self.on_search_fail)
        self._search_thread.start()

    def _tick_search(self):
        if not (self._search_thread and self._search_thread.isRunning()):
            self._search_timer.stop()
            return
        self._search_dots = (self._search_dots + 1) % 4
        self.summary.setText('正在搜索' + '·' * self._search_dots)

    def on_search_done(self, results):
        self._search_timer.stop()
        self.prog.hide()
        self.prog.setMaximum(100)
        self.search_btn.setEnabled(True)
        self.search_btn.setText('批量查印花' if self.print_mode.isChecked() else '查找标准色')
        self.render(results)

    def on_search_fail(self, msg):
        self._search_timer.stop()
        self.prog.hide()
        self.prog.setMaximum(100)
        self.search_btn.setEnabled(True)
        self.search_btn.setText('批量查印花' if self.print_mode.isChecked() else '查找标准色')
        self.status.setText('搜索失败')
        self.status.setStyleSheet(f'color:{DANGER};')
        self.empty_title.setText('搜索失败')
        self.empty_sub.setText(
            '请稍后重试；共享盘已开启时，可点右上角「重建索引」检查共享盘。'
            if self.use_shared else '请稍后重试，或先同步钉钉色库。')
        self.empty_hint.setText('')
        dlg_error(self, '搜索失败', '匹配时出现异常。', msg[:400])

    def render(self, results):
        for c in self.cards:
            c.setParent(None)
            c.deleteLater()
        self.cards = []
        matched = sum(1 for it in results if it['cands'])
        lines = len({it['req'].raw for it in results})
        self.summary.setText(f'命中 {matched}/{len(results)}')
        if lines and len(results) > lines:
            self.summary.setToolTip(f'共 {lines} 行，组合行拆分为 {len(results)} 条')
        self.empty_wrap.setVisible(False)
        self.list_lay.setAlignment(Qt.AlignTop)
        for i, it in enumerate(results, 1):
            card = ResultCard(i, it, self)
            self.list_lay.addWidget(card)
            card.show()
            self.cards.append(card)
        self.update_selection()
        self.list_lay.invalidate()
        self.list_host.adjustSize()
        self.status.setText('')
        # 渲染后把焦点交还输入框，并回到列表顶部，避免被某个下拉框抢走焦点后自动滚动
        self.editor.setFocus()
        QtCore.QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(0))
        QtCore.QTimer.singleShot(80, lambda: self.scroll.verticalScrollBar().setValue(0))

    def set_all(self, mode):
        for c in self.cards:
            if not c.current:
                continue
            if mode is True:
                c.chk.setChecked(True)
            elif mode is False:
                c.chk.setChecked(False)
            else:
                score = next((s for s, r in c.cands
                              if core.rec_key(r) == core.rec_key(c.current)), 0)
                c.chk.setChecked(score >= 100)
        self.update_selection()

    def update_selection(self):
        items = [1 for c in self.cards if c.current and c.chk.isChecked()]
        n = len(items)
        self.copy_btn.setText(f'下载已选 ({n})')
        self.copy_btn.setEnabled(bool(n))
        if self.cards:
            matched = sum(1 for c in self.cards if c.current)
            total = len(self.cards)
            std_n = sum(1 for c in self.cards
                        if c.current and core.is_standard_record(c.current))
            lines = len({c.req.raw for c in self.cards})
            self.summary.setText(f'命中 {matched}/{total}')
            parts = []
            if matched:
                parts.append(f'标准色 {std_n}/{matched}')
            if lines and total > lines:
                parts.append(f'{lines}行拆{total}条')
            parts.append(f'已选{n}')
            if matched > n:
                parts.append(f'待核{matched - n}')
            if total > matched:
                parts.append(f'未收录{total - matched}')
            self.summary_sub.setText('　·　'.join(parts))

    def pick_dest(self):
        start = self.dest_edit.text().strip() or os.path.expanduser('~')
        dest = pick_directory(self, start)
        if dest:
            self.dest_edit.setText(dest)

    # ---- 复制 ----
    def do_copy(self):
        items = []
        for i, c in enumerate(self.cards, 1):
            if c.chk.isChecked() and c.current:
                items.append((i, c.req.display, c.current))
        if not items:
            dlg_info(self, '没有可下载的条目', '当前没有勾选任何已命中的标准色。')
            return
        dest = self.dest_edit.text().strip()
        if not dest or not os.path.isdir(dest):
            self.pick_dest()
            dest = self.dest_edit.text().strip()
            if not dest or not os.path.isdir(dest):
                return
        try:
            core.assert_not_share(dest)
        except Exception as e:
            dlg_error(self, '目标目录不可用', str(e))
            return
        if not dlg_confirm(self, '确认下载',
                           f'将下载 {len(items)} 张标准色到：\n{dest}\n\n共享盘保持只读，不受任何影响。',
                           ok=f'下载 {len(items)} 张'):
            return
        # 钉钉源按需拉原图；缓存里的“暂无权限访问”占位图不能直接下载
        lazy = [(i, c, r) for i, c, r in items
                if r.get('src') == 'dd'
                and not dd.cached_original(r)]
        if lazy:
            ok_n = 0
            bad = set()
            errors = []
            for i, c, r in lazy:
                try:
                    dd.ensure_original(r, self._dd_cookies)
                    ok_n += 1
                except Exception as e:
                    bad.add(id(r))
                    errors.append(f'{r.get("fname") or r.get("rid") or "未知图片"}：{e}')
            if errors:
                dlg_error(self, '部分原图下载失败',
                          f'共 {len(errors)} 张未下载成功，已跳过这些条目：\n\n'
                          + '\n'.join(errors[:5])
                          + ('\n…' if len(errors) > 5 else ''))
            if ok_n < len(lazy):
                self.status.setText(f'部分原图未下载 · {ok_n}/{len(lazy)}')
                items = [it for it in items if id(it[2]) not in bad]
                if not items:
                    return
        self.copy_btn.setEnabled(False)
        self.status.setStyleSheet(f'color: {MUTED};')
        self.prog.setMaximum(len(items))
        self.prog.setValue(0)
        self.prog.show()
        self._copy_thread = CopyThread(items, dest, self.manifest_chk.isChecked())
        self._copy_thread.progress.connect(
            lambda i, t: (self.prog.setValue(i), self.status.setText(f'正在下载 {i}/{t}…')))
        self._copy_thread.done.connect(lambda n: self.on_copy_done(n, dest))
        self._copy_thread.failed.connect(self.on_copy_fail)
        self._copy_thread.start()

    def on_copy_done(self, n, dest):
        self.update_selection()
        self.prog.hide()
        msg = f'{n} 张标准色已下载到：\n{dest}'
        status = f'已完成 · {n} 张已下载到本地'
        self.status.setText(status)
        self.status.setStyleSheet(f'color: {SUCCESS};')
        if dlg_confirm(self, '下载完成', msg + '\n\n是否打开该文件夹？', ok='打开文件夹'):
            os.startfile(dest)

    def on_copy_fail(self, msg):
        self.update_selection()
        self.prog.hide()
        self.status.setText('复制失败 · 详见弹窗')
        self.status.setStyleSheet(f'color: {DANGER};')
        head, _, detail = msg.partition('\n')
        dlg_error(self, '复制失败', head or '复制过程中出错，请重试。', detail.strip())


def light_palette():
    P = QtGui.QPalette
    p = P()
    p.setColor(P.Window, QtGui.QColor(BG))
    p.setColor(P.WindowText, QtGui.QColor(TEXT))
    p.setColor(P.Base, QtGui.QColor('#FFFFFF'))
    p.setColor(P.AlternateBase, QtGui.QColor(BG))
    p.setColor(P.Text, QtGui.QColor(TEXT))
    p.setColor(P.Button, QtGui.QColor('#FFFFFF'))
    p.setColor(P.ButtonText, QtGui.QColor(TEXT))
    p.setColor(P.BrightText, QtGui.QColor('#FFFFFF'))
    p.setColor(P.Light, QtGui.QColor('#FFFFFF'))
    p.setColor(P.Midlight, QtGui.QColor(BG))
    p.setColor(P.Mid, QtGui.QColor(BORDER))
    p.setColor(P.Dark, QtGui.QColor('#CBD5E1'))
    p.setColor(P.Shadow, QtGui.QColor('#94A3B8'))
    p.setColor(P.Highlight, QtGui.QColor(PRIMARY))
    p.setColor(P.HighlightedText, QtGui.QColor('#FFFFFF'))
    p.setColor(P.Link, QtGui.QColor(PRIMARY))
    p.setColor(P.PlaceholderText, QtGui.QColor(MUTED))
    p.setColor(P.ToolTipBase, QtGui.QColor('#0F172A'))
    p.setColor(P.ToolTipText, QtGui.QColor('#FFFFFF'))
    for g in (P.Disabled,):
        p.setColor(g, P.WindowText, QtGui.QColor('#94A3B8'))
        p.setColor(g, P.Text, QtGui.QColor('#94A3B8'))
        p.setColor(g, P.ButtonText, QtGui.QColor('#94A3B8'))
        p.setColor(g, P.Base, QtGui.QColor('#F8FAFC'))
    return p


def force_light(app):
    """强制浅色：系统深色模式下下拉列表/菜单/文件对话框也不会变黑。"""
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except Exception:
        pass
    try:
        app.setStyle('Fusion')
    except Exception:
        pass
    app.setPalette(light_palette())


def install_translator(app):
    """让 Qt 自带控件（文件对话框等）显示中文，否则是英文。"""
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    dirs = [os.path.join(base, 'translations'), base]
    try:
        import PySide6
        dirs.append(os.path.join(os.path.dirname(PySide6.__file__), 'translations'))
    except Exception:
        pass
    for d in dirs:
        p = os.path.join(d, 'qtbase_zh_CN.qm')
        if os.path.exists(p):
            tr = QtCore.QTranslator(app)
            if tr.load(p):
                app.installTranslator(tr)
                app._tr_zh = tr
                return


def dark_title_bar(widget, dark=False):
    """Windows 11 标题栏跟随系统深色，这里强制浅色，避免窗口顶部长条发黑。"""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        v = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE（不同系统版本取值不同）
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(v), ctypes.sizeof(v)) == 0:
                break
        if not dark:
            # Win11 22H2+：直接给标题栏指定浅色背景 / 深色文字（COLORREF = 0x00BBGGRR）
            for attr, color in ((35, 0x00FFFFFF), (36, 0x003B291E)):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(ctypes.c_int(color)), 4)
    except Exception:
        pass


def pick_directory(parent, start):
    """直接调 Windows 原生文件夹选择框。

    注意：必须用静态 getExistingDirectory；如果先 new QFileDialog 再 exec，
    在本程序的 Fusion 样式下会退回 Qt 自绘框，左侧只剩“我的电脑 / 用户”，
    看不到桌面和各盘符。
    """
    start = start if start and os.path.isdir(start) else os.path.expanduser('~')
    return QtWidgets.QFileDialog.getExistingDirectory(
        parent, '选择保存目录（不能是共享盘）', start,
        QtWidgets.QFileDialog.Option.ShowDirsOnly)


def icon_path():
    if getattr(sys, 'frozen', False):
        base = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, '标准色查询助手.ico')


def main():
    # 打包自检：不启动界面，直接跑一次复制 + 清单写入，结果写 selfcheck.log
    chk = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--selfcheck=')), None)
    if chk:
        log_path = os.path.join(core.APP_DIR, 'selfcheck.txt')
        os.makedirs(core.APP_DIR, exist_ok=True)
        try:
            data = core.load_cache() or {'records': []}
            all_recs = data.get('records') or []
            if not all_recs:
                raise RuntimeError('索引缓存为空，自检需要至少 1 条记录')
            # 自检优先挑 PNG，确保打包后的 JPG 转换链真的可用
            recs = [r for r in all_recs if str(r.get('path') or '').lower().endswith('.png')][:2]
            if not recs:
                recs = all_recs[:2]
            items = [(i, '自检', r) for i, r in enumerate(recs, 1)]
            core.copy_selected(items, chk, make_manifest=True)
        except Exception:
            with open(log_path, 'w', encoding='utf-8') as f:
                f.write('FAIL\n' + traceback.format_exc())
            sys.exit(1)
        with open(log_path, 'w', encoding='utf-8') as f:
            f.write(f'OK {time.strftime("%Y-%m-%d %H:%M:%S")} -> {chk}\n')
        sys.exit(0)

    app = QtWidgets.QApplication(sys.argv)
    force_light(app)
    install_translator(app)
    if os.path.exists(icon_path()):
        app.setWindowIcon(QtGui.QIcon(icon_path()))
    app.setStyleSheet(QSS)
    f = app.font()
    f.setFamily('Microsoft YaHei UI')
    f.setPointSize(9)
    app.setFont(f)
    w = MainWindow()
    w.show()

    resume = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--resume=')), None)
    if resume and os.path.exists(resume):
        try:
            with open(resume, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if data.get('text'):
                w.editor.setPlainText(data['text'])
            if data.get('dest'):
                w.dest_edit.setText(data['dest'])
        except Exception:
            pass
        try:
            os.remove(resume)
        except OSError:
            pass
    if '--auto-sync' in sys.argv:
        QtCore.QTimer.singleShot(6000, w.sync_dingtalk)

    if '--demo' in sys.argv or '--demo-low' in sys.argv:
        low = '--demo-low' in sys.argv

        def demo():
            if not w.records:
                QtCore.QTimer.singleShot(700, demo)
                return
            if low:
                w.editor.setPlainText(
                    '军绿色-["短袖T恤:大身:杰盛纺织 V3108-AW25A02_AU1116/(军绿色)"]\n'
                    '咖啡色 彬盛纺织-BS-1255-HT30441-A\n'
                    '深蓝色 瑞利RL554-WFWA0065\n'
                    '白色 瑞利针织日本棉（佳润泰-30099）-EZau526')
            else:
                w.fill_sample()
            w.do_search()
        QtCore.QTimer.singleShot(700, demo)

    shot = None
    for a in sys.argv:
        if a.startswith('--shot='):
            shot = a.split('=', 1)[1]
    if shot:
        def take():
            w.grab().save(shot)
            app.quit()
        QtCore.QTimer.singleShot(4200, take)

    if any(a == '--printmode' for a in sys.argv):
        w.print_mode.setChecked(True)

    runshot = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotrun=')), None)
    if runshot:
        def run_take():
            src = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--runtext=')), None)
            if src and os.path.exists(src):
                with open(src, 'r', encoding='utf-8') as f:
                    w.editor.setPlainText(f.read())
            w.do_search()
            def run_grab():
                if w._search_thread and w._search_thread.isRunning():
                    QtCore.QTimer.singleShot(600, run_grab)
                    return
                try:
                    if any(a == '--scrollend' for a in sys.argv):
                        sb = w.scroll.verticalScrollBar()
                        sb.setValue(sb.maximum())
                    w.grab().save(runshot)
                finally:
                    app.quit()
            QtCore.QTimer.singleShot(1200, run_grab)
        QtCore.QTimer.singleShot(800, run_take)

    dshot = None
    for a in sys.argv:
        if a.startswith('--shotdialog='):
            dshot = a.split('=', 1)[1]
    if dshot:
        def dlg_take():
            d = UiDialog(w, '复制失败', '目标目录不可写（拒绝访问）：D:\\标准色打包',
                         '请换一个本地文件夹，或确认该目录没有只读/占用。\n共享盘全程只读，不受影响。',
                         ok='关闭', tone='error')
            d.show()
            app.processEvents()
            d.grab().save(dshot)
            app.quit()
        QtCore.QTimer.singleShot(1500, dlg_take)

    pshot = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotprint=')), None)
    if pshot:
        def print_take():
            dlg = PrintSearchDialog(w, w)
            dlg.show()
            dlg.edit.setPlainText(
                '潮艺HX6002印花-WF090-粉棕条纹\n'
                '瑞利纺织RL-60-49棕底波点\n'
                '瑞利纺织-RL-23-4号花\n'
                '盛扬纺织-6B001-1号棕白条纹\n'
                '大身：宏兴6002-39黑色；领子：宏兴6002-3白色')
            dlg.run_search()
            app.processEvents()
            if dlg.tree.topLevelItem(0) and dlg.tree.topLevelItem(0).childCount():
                dlg.tree.setCurrentItem(dlg.tree.topLevelItem(0).child(0))
            app.processEvents()
            dlg.grab().save(pshot)
            dlg.close()
            app.quit()
        QtCore.QTimer.singleShot(1500, print_take)

    mpshot = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotmainprint=')), None)
    if mpshot:
        def main_print_take():
            w.print_mode.setChecked(True)
            w.editor.setPlainText(
                '潮艺HX6002印花-WF090-粉棕条纹\n'
                '瑞利纺织RL-60-49棕底波点\n'
                '瑞利纺织-RL-23-4号花\n'
                '盛扬纺织-6B001-1号棕白条纹\n'
                '大身：宏兴6002-39黑色；领子：宏兴6002-3白色')
            w.do_search()

            def grab():
                if w._search_thread and w._search_thread.isRunning():
                    QtCore.QTimer.singleShot(800, grab)
                    return
                app.processEvents()
                w.grab().save(mpshot)
                app.quit()
            QtCore.QTimer.singleShot(1800, grab)
        QtCore.QTimer.singleShot(1800, main_print_take)

    cfshot = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotconfirm=')), None)
    if cfshot:
        def confirm_take():
            try:
                with open(cfshot, 'r', encoding='utf-8') as f:
                    text = f.read()
            except OSError:
                app.quit()
                return
            reqs = core.parse_requests(text)
            dlg = ParseConfirmDialog(reqs, w)
            dlg.show()
            app.processEvents()
            dlg.grab().save(cfshot.rsplit('.', 1)[0] + '.png')
            dlg.close()
            app.quit()
        QtCore.QTimer.singleShot(1500, confirm_take)

    cfp = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotconfirmprint=')), None)
    if cfp:
        def confirm_print_take():
            src = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--runtext=')), None)
            if not src or not os.path.exists(src):
                app.quit()
                return
            try:
                with open(src, 'r', encoding='utf-8') as f:
                    text = f.read()
            except OSError:
                app.quit()
                return
            reqs = core.parse_print_requests(text)
            dlg = ParseConfirmDialog(reqs, w, print_mode=True)
            dlg.show()
            app.processEvents()
            dlg.grab().save(cfp.rsplit('.', 1)[0] + '.png')
            dlg.close()
            app.quit()
        QtCore.QTimer.singleShot(1500, confirm_print_take)

    sstd = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotstd=')), None)
    if sstd:
        def std_take():
            w.print_mode.setChecked(False)
            try:
                with open(sstd, 'r', encoding='utf-8') as f:
                    w.editor.setPlainText(f.read())
            except OSError:
                app.quit()
                return
            w.do_search()

            def grab_std():
                if w._search_thread and w._search_thread.isRunning():
                    QtCore.QTimer.singleShot(800, grab_std)
                    return
                app.processEvents()
                w.grab().save(sstd.rsplit('.', 1)[0] + '.png')
                app.quit()
            QtCore.QTimer.singleShot(1800, grab_std)
        QtCore.QTimer.singleShot(1800, std_take)

    fshot2 = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotfix=')), None)
    if fshot2:
        def fix_take():
            w.print_mode.setChecked(False)
            try:
                with open(fshot2, 'r', encoding='utf-8') as f:
                    w.editor.setPlainText(f.read())
            except OSError:
                app.quit()
                return
            w.do_search()

            def grab_fix():
                if (w._search_thread and w._search_thread.isRunning()) or not w.cards:
                    QtCore.QTimer.singleShot(800, grab_fix)
                    return
                dlg = FixSearchDialog(w.cards[0], w)
                dlg.show()
                app.processEvents()
                dlg.grab().save(fshot2.rsplit('.', 1)[0] + '.png')
                dlg.close()
                app.quit()
            QtCore.QTimer.singleShot(1800, grab_fix)
        QtCore.QTimer.singleShot(1800, fix_take)

    dsx = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotdeepstd=')), None)
    if dsx:
        def deep_std_take():
            src = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--runtext=')), None)
            if not src or not os.path.exists(src):
                app.quit()
                return
            with open(src, 'r', encoding='utf-8') as f:
                w.editor.setPlainText(f.read())
            if any(a == '--printmode' for a in sys.argv):
                w.print_mode.setChecked(True)
            w.do_search()

            def grab_deep():
                if (w._search_thread and w._search_thread.isRunning()) or not w.cards:
                    QtCore.QTimer.singleShot(800, grab_deep)
                    return
                card = w.cards[0]
                dlg = FixSearchDialog(card, w)
                dlg.show()
                idx = dlg.cat_combo.findData('9-莫代尔')
                if idx >= 0:
                    dlg.cat_combo.setCurrentIndex(idx)
                dlg.std_edit.setText(card.req.std_code or '')
                dlg.run_search(std_only=True)
                app.processEvents()
                dlg.grab().save(dsx)
                dlg.close()
                app.quit()
            QtCore.QTimer.singleShot(1800, grab_deep)
        QtCore.QTimer.singleShot(1500, deep_std_take)

    cshot = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotcombo=')), None)
    if cshot:
        def combo_take():
            if not w.cards or not w.cards[0].combo:
                QtCore.QTimer.singleShot(600, combo_take)
                return
            cb = w.cards[0].combo
            cb.showPopup()

            def grab():
                w.screen().grabWindow(0).save(cshot)
                cb.hidePopup()
                app.quit()
            QtCore.QTimer.singleShot(600, grab)
        QtCore.QTimer.singleShot(3600, combo_take)

    fshot = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotfile=')), None)
    if fshot:
        def file_take():
            def grab():
                w.screen().grabWindow(0).save(fshot)
                os._exit(0)
            QtCore.QTimer.singleShot(2600, grab)
            pick_directory(w, os.path.expanduser('~'))
        QtCore.QTimer.singleShot(1200, file_take)

    lshot = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--shotlogin=')), None)
    if lshot:
        def login_take():
            try:
                dd.open_login(w, auto_close_ms=9000, shot_path=lshot)
            finally:
                app.quit()
        QtCore.QTimer.singleShot(1200, login_take)

    app.exec()


if __name__ == '__main__':
    main()


