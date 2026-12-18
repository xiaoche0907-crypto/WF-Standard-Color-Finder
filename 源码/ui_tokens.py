# -*- coding: utf-8 -*-
"""WF 标准色查询助手 · Design Tokens 与统一 QSS（V4.1 Preview 2）

约定：
- 这里所有尺寸都是 Qt 逻辑像素（device-independent px），在 100%–200% 系统缩放下
  由 Qt 6 自动换算，不在页面里按物理像素硬编码，也不混用 pt。
- 颜色、字号、间距、控件高度只能从本文件取值；页面里不再零散写颜色/字号。
"""
from string import Template

# ---------------- 色彩 ----------------
C = {
    'primary': '#2563EB',
    'primaryHover': '#1D4ED8',
    'primaryPressed': '#1E40AF',
    'primarySoft': '#EFF6FF',
    'primaryBorder': '#BFDBFE',
    'workspace': '#FFFFFF',
    'sidebar': '#F7F8FA',
    'secondary': '#F4F5F7',
    'text': '#18181B',
    'textSecondary': '#52525B',
    'textMuted': '#71717A',
    'textDisabled': '#A1A1AA',
    'border': '#E4E4E7',
    'borderSoft': '#F1F1F3',
    'success': '#16805D',
    'successSoft': '#ECFDF5',
    'successBorder': '#A7F3D0',
    'pending': '#B7791F',
    'pendingSoft': '#FFFBEB',
    'pendingBorder': '#FDE68A',
    'danger': '#DC2626',
    'dangerSoft': '#FEF2F2',
    'dangerBorder': '#FECACA',
    'hover': '#F4F4F5',
    'selected': '#EFF6FF',
    'white': '#FFFFFF',
    'neutralSoft': '#F4F5F7',
    'neutralBorder': '#E4E4E7',
}

# ---------------- 字体与字号（px） ----------------
FONT_UI = '"Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei"'
FONT_MONO = '"Cascadia Mono", "Consolas", "Microsoft YaHei UI"'

FS = {
    'appTitle': 18,      # 应用标题
    'detailTitle': 16,   # 详情标题 / 空态标题
    'panelTitle': 15,    # 面板标题（14–16）
    'body': 13,          # 正文、表格、输入框
    'helper': 12,        # 辅助信息、表头、徽标（下限 12）
    'code': 22,          # 详情大色号
    'nav': 14,           # 顶栏导航
}

# ---------------- 间距 / 圆角 / 控件尺寸（px） ----------------
SP = {'xs': 4, 'sm': 8, 'md': 12, 'lg': 16, 'xl': 24}
RADIUS = 6
CTRL = {
    'btn': 32,          # 普通按钮 32–36
    'btnPrimary': 38,   # 主要操作按钮 36–40
    'input': 34,        # 输入框 32–36
    'topbar': 56,
    'footer': 56,
    'statusbar': 28,
    'panelHead': 32,
    'row': 60,          # 结果行高 56–64
    'rowCompact': 58,
    'rowSmall': 56,
    'tableHead': 38,
    'tableHeadCompact': 36,
    'tableHeadSmall': 34,
}
ICON = {'sm': 16, 'md': 20}

# ---------------- 布局断点（主窗口逻辑像素宽度） ----------------
BREAK_WIDE = 1600       # ≥1600 宽屏三栏
BREAK_STANDARD = 1280   # 1280–1599 标准三栏
BREAK_COMPACT = 1024    # 1024–1279 两栏 + 详情抽屉
BREAK_SMALL = 840       # 840–1023 紧凑两栏；<840 由最小窗口尺寸兜底
MIN_WINDOW_W, MIN_WINDOW_H = 840, 600


def layout_mode_for(width):
    w = int(width or 0)
    if w >= BREAK_WIDE:
        return 'wide'
    if w >= BREAK_STANDARD:
        return 'standard'
    if w >= BREAK_COMPACT:
        return 'compact'
    return 'small'


# 各断点下的面板宽度与密度
MODE_SPEC = {
    'wide':     {'left': 320, 'left_min': 288, 'left_max': 420, 'detail': 344, 'detail_min': 336, 'detail_max': 440,
                 'center_min': 560, 'row': CTRL['row'], 'head': CTRL['tableHead'],
                 'pad': 16, 'check': 44, 'no': 40, 'thumb': 68, 'code': 96, 'status': 132, 'thumb_px': (44, 50)},
    'standard': {'left': 304, 'left_min': 280, 'left_max': 400, 'detail': 344, 'detail_min': 336, 'detail_max': 400,
                 'center_min': 540, 'row': CTRL['row'], 'head': CTRL['tableHead'],
                 'pad': 16, 'check': 42, 'no': 38, 'thumb': 66, 'code': 92, 'status': 128, 'thumb_px': (44, 50)},
    'compact':  {'left': 288, 'left_min': 264, 'left_max': 320, 'detail': 352, 'detail_min': 336, 'detail_max': 360,
                 'center_min': 500, 'row': CTRL['rowCompact'], 'head': CTRL['tableHeadCompact'],
                 'pad': 16, 'check': 40, 'no': 36, 'thumb': 64, 'code': 88, 'status': 122, 'thumb_px': (42, 48)},
    'small':    {'left': 264, 'left_min': 248, 'left_max': 288, 'detail': 336, 'detail_min': 328, 'detail_max': 344,
                 'center_min': 500, 'row': CTRL['rowSmall'], 'head': CTRL['tableHeadSmall'],
                 'pad': 12, 'check': 38, 'no': 34, 'thumb': 60, 'code': 82, 'status': 112, 'thumb_px': (40, 46)},
}


_TOKEN = Template(r'''
/* ================= WF V4.1 Preview 2 · Design System QSS ================= */
* { font-family: $FONT_UI; font-size: ${FS_BODY}px; color: $TEXT; }
QMainWindow, QDialog { background: $SIDEBAR; }
QWidget#root, QWidget#workspace { background: $WORKSPACE; }
QToolTip { background: $TEXT; color: #FFFFFF; border: none; padding: 4px 8px; font-size: ${FS_HELPER}px; }

/* ---------------- 顶部工具栏 ---------------- */
QFrame#topbar { background: #FFFFFF; border: none; border-bottom: 1px solid $BORDER; }
QLabel#brandMark { background: #2563EB; color: #FFFFFF; font-family: $FONT_UI; font-size: 12px; font-weight: 700; border-radius: 7px; }
QLabel#brandTitle { font-size: ${FS_APP}px; font-weight: 600; color: $TEXT; }
QLabel#brandSub { font-size: ${FS_HELPER}px; color: $TEXT_MUTED; }
QPushButton#topNav { background: transparent; color: $TEXT_SECONDARY; border: none; border-bottom: 2px solid transparent; border-radius: 0; padding: 0 12px; height: 55px; font-size: ${FS_NAV}px; font-weight: 500; }
QPushButton#topNav:hover { color: $TEXT; background: transparent; }
QPushButton#topNav:checked { color: $PRIMARY; border-bottom: 2px solid $PRIMARY; font-weight: 600; }
QLabel#engineChip { background: $SECONDARY; color: $TEXT_SECONDARY; border: 1px solid $BORDER; border-radius: 13px; padding: 0 10px; font-size: ${FS_HELPER}px; font-weight: 600; }
QLabel#engineChip[v2="true"] { background: $PRIMARY_SOFT; color: $PRIMARY; border-color: $PRIMARY_BORDER; }
QLabel#legacyChip { background: $SECONDARY; color: $TEXT_SECONDARY; border: 1px solid $BORDER; border-radius: 13px; padding: 0 10px; font-size: ${FS_HELPER}px; font-weight: 600; }
QLabel#connDot { font-size: 10px; background: transparent; }
QLabel#topStatus { font-size: ${FS_HELPER}px; color: $TEXT_SECONDARY; background: transparent; }
QPushButton#topSync { background: #FFFFFF; color: $PRIMARY; border: 1px solid $PRIMARY_BORDER; border-radius: 6px; padding: 0 12px; min-height: 32px; max-height: 32px; font-size: 13px; font-weight: 600; }
QPushButton#topSync:hover { background: $PRIMARY_SOFT; border-color: #93C5FD; }
QPushButton#topSync:pressed { background: #DBEAFE; }
QPushButton#topSync:disabled { color: $TEXT_MUTED; background: $SECONDARY; border-color: $BORDER; }
QToolButton#topMore { background: #FFFFFF; color: $TEXT_SECONDARY; border: 1px solid $BORDER; border-radius: 6px; padding: 0 10px; min-height: 32px; max-height: 32px; font-size: 13px; }
QToolButton#topMore:hover { background: $HOVER; color: $TEXT; }
QToolButton#topMore::menu-indicator { image: none; width: 0; }
QPushButton#topAction { background: #FFFFFF; color: $TEXT_SECONDARY; border: 1px solid $BORDER; border-radius: 6px; padding: 0 10px; min-height: 32px; max-height: 32px; font-size: 13px; }
QPushButton#topAction:hover { background: $HOVER; color: $TEXT; }
QPushButton#topUpdate { background: $PRIMARY; color: #FFFFFF; border: 1px solid $PRIMARY; border-radius: 6px; padding: 0 12px; min-height: 32px; max-height: 32px; font-size: 13px; font-weight: 600; }
QPushButton#topUpdate:hover { background: $PRIMARY_HOVER; }

/* ---------------- 面板骨架 ---------------- */
QFrame#panelLeft { background: $SIDEBAR; border: none; border-right: 1px solid $BORDER; }
QFrame#panelCenter { background: $WORKSPACE; border: none; }
QFrame#panelRight { background: $WORKSPACE; border: none; border-left: 1px solid $BORDER; }
QFrame#detailOverlay { background: $WORKSPACE; border: 1px solid $BORDER; border-radius: 8px; }
QFrame#centerHead { background: #FFFFFF; border: none; border-bottom: 1px solid $BORDER; }
QFrame#footer { background: #FFFFFF; border: none; border-top: 1px solid $BORDER; }
QFrame#statusbar { background: $SIDEBAR; border: none; border-top: 1px solid $BORDER; }
QFrame#syncBanner { background: $PENDING_SOFT; border: none; border-bottom: 1px solid $PENDING_BORDER; }
QLabel#syncBannerText { color: #92400E; font-size: 12px; font-weight: 600; background: transparent; }
QPushButton#syncBannerBtn { background: $PENDING; color: #FFFFFF; border: none; border-radius: 5px; padding: 0 12px; min-height: 28px; max-height: 28px; font-size: 12px; font-weight: 600; }
QPushButton#syncBannerBtn:hover { background: #96620F; }
QFrame#unmarkedBar { background: $PENDING_SOFT; border: 1px solid $PENDING_BORDER; border-radius: 6px; }
QFrame#staleBar { background: $PENDING_SOFT; border: 1px solid $PENDING_BORDER; border-radius: 6px; }
QLabel#staleText { color: #92400E; font-size: 13px; font-weight: 500; background: transparent; }
QPushButton#staleBtn { background: $PENDING; color: #FFFFFF; border: none; border-radius: 5px; padding: 0 12px; min-height: 28px; max-height: 28px; font-size: 12px; font-weight: 600; }
QPushButton#staleBtn:hover { background: #96620F; }
QPushButton#staleLink { background: transparent; color: #92400E; border: none; padding: 0 4px; min-height: 28px; font-size: 12px; text-decoration: underline; }

/* ---------------- 文字层级 ---------------- */
QLabel#panelTitle { font-size: ${FS_PANEL}px; font-weight: 600; color: $TEXT; background: transparent; }
QLabel#detailTitle { font-size: ${FS_DETAIL}px; font-weight: 600; color: $TEXT; background: transparent; }
QLabel#detailCode { font-size: ${FS_CODE}px; font-weight: 600; color: $TEXT; background: transparent; }
QLabel#detailColorName { font-size: 13px; color: $TEXT_SECONDARY; background: transparent; }
QLabel#detailFile { font-size: 12px; color: $TEXT_MUTED; background: transparent; }
QLabel#panelHint { font-size: ${FS_HELPER}px; color: $TEXT_MUTED; background: transparent; }
QLabel#sectionLabel { font-size: ${FS_HELPER}px; font-weight: 600; color: $TEXT_SECONDARY; background: transparent; }
QLabel#meta { font-size: ${FS_HELPER}px; color: $TEXT_MUTED; background: transparent; }
QLabel#engineNote { font-size: ${FS_HELPER}px; color: $TEXT_MUTED; background: transparent; }
QLabel#scopeHint { font-size: ${FS_HELPER}px; color: $TEXT_MUTED; background: transparent; }
QLabel#scopeBrief { font-size: ${FS_HELPER}px; color: $TEXT_SECONDARY; background: transparent; }
QLabel#emptyTitle { font-size: ${FS_DETAIL}px; font-weight: 600; color: $TEXT; background: transparent; }
QLabel#emptySub { font-size: 13px; color: $TEXT_MUTED; background: transparent; }
QLabel#emptyIcon { background: $PRIMARY_SOFT; border-radius: 28px; }
QLabel#countChip { background: $SECONDARY; color: $TEXT_SECONDARY; border: 1px solid $BORDER; border-radius: 11px; padding: 0 9px; min-height: 22px; max-height: 22px; font-size: ${FS_HELPER}px; font-weight: 600; }
QLabel#countChip[accent="true"] { background: $PRIMARY_SOFT; color: $PRIMARY; border-color: $PRIMARY_BORDER; }
QLabel#countChip[tone="danger"] { background: $DANGER_SOFT; color: $DANGER; border-color: $DANGER_BORDER; }
QLabel#countChip[tone="success"] { background: $SUCCESS_SOFT; color: $SUCCESS; border-color: $SUCCESS_BORDER; }
QLabel#countChip[tone="warn"] { background: $PENDING_SOFT; color: $PENDING; border-color: $PENDING_BORDER; }
QLabel#statusText { font-size: ${FS_HELPER}px; color: $TEXT_SECONDARY; background: transparent; }
QLabel#statusRight { font-size: ${FS_HELPER}px; color: $TEXT_MUTED; background: transparent; }
QPushButton#health { background: transparent; color: $TEXT_MUTED; border: none; padding: 0 4px; min-height: 22px; max-height: 22px; font-size: ${FS_HELPER}px; }
QPushButton#health:hover { color: $PRIMARY; }
QLabel#candCount { font-size: ${FS_HELPER}px; color: $TEXT_MUTED; background: transparent; }
QLabel#evidenceKey { font-size: 12px; color: $TEXT_MUTED; background: transparent; }
QLabel#evidenceVal { font-size: 13px; color: $TEXT; background: transparent; }
QLabel#evidenceState { font-size: 12px; font-weight: 600; background: transparent; }
QFrame#evidenceRow { background: transparent; border: none; border-bottom: 1px solid $BORDER_SOFT; }
QLabel#keyCap { background: $SECONDARY; border: 1px solid $BORDER; border-radius: 4px; padding: 0 5px; min-height: 20px; font-size: 12px; color: $TEXT_SECONDARY; }
QFrame#previewBox { background: $SECONDARY; border: 1px solid $BORDER; border-radius: 6px; }
QLabel#parsedNum { font-size: 15px; font-weight: 600; color: $TEXT; background: transparent; }

/* ---------------- 按钮 ---------------- */
QPushButton { background: #FFFFFF; color: $TEXT; border: 1px solid $BORDER; border-radius: 6px; padding: 0 12px; font-size: 13px; }
QPushButton:hover { background: $HOVER; }
QPushButton:pressed { background: #E4E4E7; }
QPushButton:disabled { color: $TEXT_DISABLED; background: $SECONDARY; border-color: $BORDER; }
QPushButton#primary { background: $PRIMARY; color: #FFFFFF; border: 1px solid $PRIMARY; font-weight: 600; padding: 0 16px; min-height: 38px; max-height: 38px; }
QPushButton#primary:hover { background: $PRIMARY_HOVER; border-color: $PRIMARY_HOVER; }
QPushButton#primary:pressed { background: $PRIMARY_PRESSED; border-color: $PRIMARY_PRESSED; }
QPushButton#primary:disabled { background: #93C5FD; border-color: #93C5FD; color: #FFFFFF; }
QPushButton#secondary { background: #FFFFFF; color: $TEXT; border: 1px solid $BORDER; border-radius: 6px; padding: 0 12px; font-size: 13px; min-height: 34px; max-height: 34px; }
QPushButton#secondary[lg="true"] { min-height: 38px; max-height: 38px; }
QPushButton#secondary:hover { background: $HOVER; }
QPushButton#secondary[active="true"] { background: $PRIMARY_SOFT; border-color: $PRIMARY_BORDER; color: $PRIMARY; font-weight: 600; }
QPushButton#ghost { background: transparent; color: $TEXT_SECONDARY; border: none; padding: 0 8px; font-size: 12px; border-radius: 5px; min-height: 28px; max-height: 28px; }
QPushButton#ghost:hover { color: $PRIMARY; background: $PRIMARY_SOFT; }
QPushButton#iconBtn { background: transparent; color: $TEXT_SECONDARY; border: 1px solid transparent; border-radius: 6px; padding: 0; min-height: 28px; max-height: 28px; }
QPushButton#iconBtn[isz="32"] { min-height: 32px; max-height: 32px; }
QPushButton#iconBtn:hover { background: $HOVER; color: $TEXT; }
QPushButton#iconBtn:checked { background: $PRIMARY_SOFT; color: $PRIMARY; border-color: $PRIMARY_BORDER; }
QPushButton#linkBtn { background: transparent; color: $PRIMARY; border: none; padding: 0 2px; font-size: 12px; text-align: left; min-height: 26px; max-height: 26px; }
QPushButton#linkBtn:hover { color: $PRIMARY_HOVER; text-decoration: underline; }
QPushButton#filterChip { background: transparent; color: $TEXT_SECONDARY; border: 1px solid transparent; border-radius: 13px; padding: 0 10px; min-height: 26px; max-height: 26px; font-size: 12px; font-weight: 500; }
QPushButton#filterChip:hover { background: $HOVER; color: $TEXT; }
QPushButton#filterChip:checked { background: $PRIMARY_SOFT; color: $PRIMARY; border-color: $PRIMARY_BORDER; font-weight: 600; }
QToolButton#sectionToggle { background: transparent; color: $TEXT; border: none; padding: 0; font-size: 13px; font-weight: 600; }
QToolButton#sectionToggle:hover { color: $PRIMARY; }
QToolButton#sectionToggle::menu-indicator { image: none; width: 0; }
QPushButton#candMore { background: $PRIMARY_SOFT; color: $PRIMARY; border: 1px solid $PRIMARY_BORDER; border-radius: 5px; padding: 0 10px; min-height: 28px; max-height: 28px; font-size: 12px; font-weight: 600; }
QPushButton#candMore:hover { background: #DBEAFE; }

/* ---------------- 输入 ---------------- */
QTextEdit#editor { background: #FFFFFF; border: 1px solid $BORDER; border-radius: 6px; padding: 8px 8px 8px 2px; color: $TEXT; font-family: $FONT_UI; font-size: 13px; selection-background-color: #BFDBFE; selection-color: $TEXT; }
QTextEdit#editor:focus { border: 1px solid $PRIMARY; }
QLineEdit { background: #FFFFFF; border: 1px solid $BORDER; border-radius: 6px; padding: 0 10px; color: $TEXT; font-size: 13px; }
QLineEdit:focus { border: 1px solid $PRIMARY; }
QLineEdit#destEdit { font-size: 13px; }
QComboBox { background: #FFFFFF; color: $TEXT; border: 1px solid $BORDER; border-radius: 6px; padding: 0 26px 0 10px; font-size: 13px; }
QComboBox:hover { border-color: #D4D4D8; }
QComboBox:focus { border-color: $PRIMARY; }
QComboBox#catCombo { padding: 0 26px 0 10px; min-height: 34px; max-height: 34px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 26px; border: none; background: transparent; }
QComboBox::down-arrow { image: url("$ARROW"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { border: 1px solid $BORDER; border-radius: 6px; background: #FFFFFF; color: $TEXT; outline: 0; padding: 4px; selection-background-color: $PRIMARY_SOFT; selection-color: $PRIMARY; font-size: 13px; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 0 10px; color: $TEXT; font-size: 13px; }
QComboBox QAbstractItemView::item:hover { background: $HOVER; }
QComboBox QAbstractItemView::item:selected { background: $PRIMARY_SOFT; color: $PRIMARY; }

/* ---------------- 设置 Popover ---------------- */
QFrame#settingsPopover { background: #FFFFFF; border: 1px solid $BORDER; border-radius: 8px; }
QFrame#settingsHead { background: #FFFFFF; border: none; border-bottom: 1px solid $BORDER_SOFT; }
QLabel#settingsTitle { font-size: 15px; font-weight: 600; color: $TEXT; background: transparent; }
QFrame#optCard { background: $SIDEBAR; border: 1px solid $BORDER_SOFT; border-radius: 6px; }
QCheckBox { color: $TEXT; spacing: 8px; font-size: 13px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QCheckBox#optionChk { background: transparent; border: none; padding: 0; font-size: 13px; font-weight: 400; }
QCheckBox#optionChk:checked { color: $PENDING; font-weight: 600; }
QCheckBox#confirmToggle, QCheckBox#printToggle { background: transparent; border: none; padding: 0; font-size: 13px; font-weight: 400; }
QCheckBox#confirmToggle:checked, QCheckBox#printToggle:checked { color: $PENDING; font-weight: 600; }

/* ---------------- 结果表 ---------------- */
QTableWidget#resultTable { background: #FFFFFF; border: none; outline: 0; gridline-color: transparent; selection-background-color: transparent; selection-color: $TEXT; font-size: 13px; }
QTableWidget#resultTable::item { border-bottom: 1px solid $BORDER_SOFT; padding: 0; }
QTableWidget#resultTable::item:selected { background: transparent; }
QHeaderView { background: transparent; }
QHeaderView::section { background: #FFFFFF; color: $TEXT_MUTED; border: none; border-bottom: 1px solid $BORDER; padding: 0 8px; font-size: 12px; font-weight: 600; }
QTableCornerButton::section { background: #FFFFFF; border: none; }

/* ---------------- 菜单 / 滚动条 ---------------- */
QMenu { background: #FFFFFF; border: 1px solid $BORDER; border-radius: 8px; padding: 6px; font-size: 13px; }
QMenu::item { padding: 6px 20px 6px 12px; color: $TEXT; border-radius: 5px; font-size: 13px; }
QMenu::item:selected { background: $PRIMARY_SOFT; color: $PRIMARY; }
QMenu::item:disabled { color: $TEXT_MUTED; }
QMenu::separator { height: 1px; background: $BORDER_SOFT; margin: 5px 6px; }
QMenu::section { padding: 4px 12px; color: $TEXT_MUTED; font-size: 12px; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 0; }
QScrollBar::handle:vertical { background: #D4D4D8; border-radius: 4px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: #A1A1AA; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 0 2px; }
QScrollBar::handle:horizontal { background: #D4D4D8; border-radius: 4px; min-width: 36px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QSplitter::handle { background: $BORDER; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
QProgressBar { border: none; border-radius: 2px; background: #E4E4E7; height: 4px; text-align: center; }
QProgressBar::chunk { background: $PRIMARY; border-radius: 2px; }

/* ---------------- 候选抽屉 ---------------- */
QDialog#candDrawer { background: #FFFFFF; }
QFrame#drawerHead { background: #FFFFFF; border: none; border-bottom: 1px solid $BORDER; }
QLabel#drawerTitle { font-size: 15px; font-weight: 600; color: $TEXT; background: transparent; }
QLabel#drawerSub { font-size: 12px; color: $TEXT_MUTED; background: transparent; }
QListWidget#candList { background: #FFFFFF; border: none; outline: 0; }
QListWidget#candList::item { border-bottom: 1px solid $BORDER_SOFT; }
QListWidget#candList::item:selected { background: $PRIMARY_SOFT; }
QListWidget#candList::item:hover { background: $HOVER; }

/* ---------------- 反馈 / 联系 / 视频帮助（沿用旧结构，统一到新令牌） ---------------- */
QFrame#caCard, QFrame#vhCard, QFrame#vhVideoCard { background: #FFFFFF; border: 1px solid $BORDER; border-radius: 8px; }
QFrame#caHead, QFrame#vhHead { background: $SIDEBAR; border: none; border-bottom: 1px solid $BORDER; }
QLabel#caKicker, QLabel#vhKicker { font-size: 12px; color: $TEXT_MUTED; background: transparent; }
QLabel#caTitle, QLabel#vhTitle { font-size: 18px; font-weight: 600; color: $TEXT; background: transparent; }
QLabel#caSub, QLabel#vhSub, QLabel#vhCardTitle, QLabel#vhBadge { font-size: 12px; color: $TEXT_MUTED; background: transparent; }
QLabel#caBody, QLabel#vhNote, QLabel#vhStep, QLabel#vhFootNote, QLabel#caNote, QLabel#caRole { font-size: 13px; color: $TEXT_SECONDARY; background: transparent; }
QLabel#caName { font-size: 13px; font-weight: 600; color: $TEXT; background: transparent; }
QPushButton#caPrimary, QPushButton#vhPrimary { background: $PRIMARY; color: #FFFFFF; border: none; font-weight: 600; border-radius: 6px; min-height: 36px; }
QPushButton#caGhost, QPushButton#vhGhost { background: #FFFFFF; color: $TEXT; border: 1px solid $BORDER; border-radius: 6px; min-height: 36px; padding: 0 12px; }
QPushButton#caQuiet, QPushButton#vhQuiet { background: transparent; color: $TEXT_SECONDARY; border: none; padding: 0 8px; min-height: 28px; }
''')

_SUBS = {
    'FONT_UI': FONT_UI,
    'FONT_MONO': FONT_MONO,
    'ARROW': '',
    'FS_APP': FS['appTitle'], 'FS_DETAIL': FS['detailTitle'], 'FS_PANEL': FS['panelTitle'],
    'FS_BODY': FS['body'], 'FS_HELPER': FS['helper'], 'FS_CODE': FS['code'], 'FS_NAV': FS['nav'],
    'PRIMARY': C['primary'], 'PRIMARY_HOVER': C['primaryHover'], 'PRIMARY_PRESSED': C['primaryPressed'],
    'PRIMARY_SOFT': C['primarySoft'], 'PRIMARY_BORDER': C['primaryBorder'],
    'WORKSPACE': C['workspace'], 'SIDEBAR': C['sidebar'], 'SECONDARY': C['secondary'],
    'TEXT': C['text'], 'TEXT_SECONDARY': C['textSecondary'], 'TEXT_MUTED': C['textMuted'],
    'TEXT_DISABLED': C['textDisabled'], 'BORDER': C['border'], 'BORDER_SOFT': C['borderSoft'],
    'SUCCESS': C['success'], 'SUCCESS_SOFT': C['successSoft'], 'SUCCESS_BORDER': C['successBorder'],
    'PENDING': C['pending'], 'PENDING_SOFT': C['pendingSoft'], 'PENDING_BORDER': C['pendingBorder'],
    'DANGER': C['danger'], 'DANGER_SOFT': C['dangerSoft'], 'DANGER_BORDER': C['dangerBorder'],
    'HOVER': C['hover'], 'SELECTED': C['selected'],
}


def build_qss(arrow_path=''):
    subs = dict(_SUBS)
    subs['ARROW'] = (arrow_path or '').replace('\\', '/')
    return _TOKEN.substitute(**subs)