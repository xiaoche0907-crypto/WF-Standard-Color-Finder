# -*- coding: utf-8 -*-
"""色单查询审查（批次级）。

旧版 review.py 只记“查不到的色号”，按「色号 + 面料品名 + 厂家」聚合，
原始色单在写入时就丢了，没法回看用户当时到底粘了什么、程序解析成什么。
新版按“一次查询 = 一个批次”保存：

    批次号 / 时间 / 用户 / 查询范围与开关 / 完整原始色单 /
    每行的原始行号、原始内容、解析字段、匹配结果、候选数、
    自动勾选状态、未匹配原因 / 色库版本 / 处理状态

三个分页：
    色单记录 —— 按批次看完整色单，未匹配行高亮
    缺失色号 —— 只统计“色库确实没有”的色号，用于补库
    异常匹配 —— 色库有、但因为面料/厂家/色名/花型/范围没匹配上的

旧的 miss_review.json 不改写、不迁移，作为“历史聚合记录”只读入口保留。
"""
from __future__ import annotations

import csv
import json
import os
import re
import socket
import time
import uuid
from collections import Counter, OrderedDict

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

import core
import dd

# ---------------------------------------------------------------- 视觉
PRIMARY = '#315DE7'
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

STORE_DIR = os.path.join(dd.APP_DIR, 'query_batches')
LEGACY_FILE = os.path.join(dd.APP_DIR, 'miss_review.json')
MAX_BATCHES_PER_READ = 400

# 未匹配原因：用户要求可分类，不能一句“查不到”糊过去
REASONS = OrderedDict([
    ('lib_missing', ('色库确实不存在', DANGER, DANGER_SOFT)),
    ('scope_missing', ('当前查询范围不存在', WARN, WARN_SOFT)),
    ('fabric_mismatch', ('面料不一致', WARN, WARN_SOFT)),
    ('brand_mismatch', ('厂家不一致', WARN, WARN_SOFT)),
    ('color_mismatch', ('色名不一致', WARN, WARN_SOFT)),
    ('pattern_mismatch', ('花型不一致', WARN, WARN_SOFT)),
    ('manual_review', ('需人工核对', '#995006', '#FFF7E8')),
    ('multi_candidate', ('多个候选无法确认', PRIMARY, PRIMARY_SOFT)),
    ('parse_error', ('原始色单解析异常', MUTED, '#F4F4F5')),
    ('other', ('其他异常', FAINT, '#F4F4F5')),
])


def reason_meta(key):
    return REASONS.get(key, REASONS['other'])


def _now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _today_key():
    return time.strftime('%Y%m')


def _user_tag():
    try:
        user = os.environ.get('USERNAME') or os.environ.get('USER') or ''
        host = socket.gethostname().split('.')[0]
        return (user + '@' + host) if user else host
    except Exception:
        return ''


# ---------------------------------------------------------------- 存储
class BatchStore:
    """按月分文件存 JSONL，避免单文件无限膨胀；写入用临时文件 + 原子替换。"""

    def __init__(self, root=STORE_DIR):
        self.root = root
        self._cache = None

    # -- 路径
    def _month_path(self, month):
        return os.path.join(self.root, f'{month}.jsonl')

    def _months(self):
        if not os.path.isdir(self.root):
            return []
        out = []
        for name in os.listdir(self.root):
            if re.fullmatch(r'\d{6}\.jsonl', name):
                out.append(name[:-6])
        return sorted(out, reverse=True)

    # -- 读
    def load(self, limit=MAX_BATCHES_PER_READ, force=False):
        if self._cache is not None and not force:
            return self._cache[:limit]
        batches = []
        for month in self._months():
            try:
                with open(self._month_path(month), 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except Exception:
                            continue
                        if isinstance(obj, dict) and obj.get('id'):
                            batches.append(obj)
            except Exception:
                continue
            if len(batches) >= limit:
                break
        batches.sort(key=lambda b: b.get('ts') or '', reverse=True)
        self._cache = batches
        return batches[:limit]

    def invalidate(self):
        self._cache = None

    # -- 写
    def append(self, batch):
        os.makedirs(self.root, exist_ok=True)
        path = self._month_path(str(batch.get('ts') or '')[:7].replace('-', '') or _today_key())
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(batch, ensure_ascii=False) + '\n')
        self._cache = None
        return batch

    def patch(self, batch_id, patch):
        """改一个批次的状态：整月文件重写（月文件通常只有几 MB）。"""
        for month in self._months():
            path = self._month_path(month)
            rows, hit = [], False
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except Exception:
                            rows.append(line)
                            continue
                        if obj.get('id') == batch_id:
                            obj.update(patch or {})
                            hit = True
                            rows.append(json.dumps(obj, ensure_ascii=False))
                        else:
                            rows.append(line)
            except Exception:
                continue
            if hit:
                tmp = path + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    f.write('\n'.join(rows) + '\n')
                os.replace(tmp, path)
                self._cache = None
                return True
        return False


# ---------------------------------------------------------------- 诊断
def _norm_code(v):
    s = str(v or '').strip().strip('#＃ ')
    return re.sub(r'\s+', '', s).upper()


def _code_in_record(rec, code):
    code = _norm_code(code)
    if not code:
        return False
    for key in ('std', 'std_code', 'seq', 'code', 'sku'):
        if _norm_code(rec.get(key)) == code:
            return True
    # 单字符色号（2、3）只认字段，避免在文件名里到处命中；
    # E936/31018 这类至少两位的再去正文里找。
    if len(code) < 2:
        return False
    blob = _norm_code(' '.join(str(rec.get(k) or '') for k in
                               ('title', 'text', 'fname', 'fabric', 'color', 'pic_color')))
    return code in blob


def _scope_test_only(scope):
    s = str(scope or '')
    return ('只查测试表' in s) or ('只查标准色集合' in s) or ('严格' in s)


def _in_scope(rec, scope):
    if _scope_test_only(scope):
        return str(rec.get('sheet') or '').startswith('标准色集合')
    return True


def _safe(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception:
        return ''


def diagnose_miss(req, recs, scope):
    """给一条没匹配上的色单定原因，只做归类，不改匹配结果。"""
    color = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '').strip()
    code = str(getattr(req, 'std_code', '') or getattr(req, 'seq', '')
               or getattr(req, 'code', '') or '').strip()
    brand = str(getattr(req, 'brand', '') or '').strip()
    fabric = str(getattr(req, 'fabric', '') or '').strip()
    if not color or not code:
        return 'parse_error'
    same = [r for r in recs if _code_in_record(r, code)]
    if not same:
        return 'lib_missing'
    scoped = [r for r in same if _in_scope(r, scope)]
    if not scoped:
        return 'scope_missing'
    root = ''
    try:
        root = core._brand_root(brand) if brand else ''
    except Exception:
        root = brand
    if root:
        by_brand = []
        for r in scoped:
            mk = str(_safe(core.record_maker, r) or '')
            if mk and root in mk:
                by_brand.append(r)
        if not by_brand:
            return 'brand_mismatch'
        scoped = by_brand
    if fabric:
        by_fabric = []
        for r in scoped:
            name = str(_safe(core.record_fabric_name, r) or '')
            if (name and (name in fabric or fabric in name)) or \
                    (fabric and fabric in str(r.get('fabric') or '')):
                by_fabric.append(r)
        if scoped and not by_fabric:
            return 'fabric_mismatch'
        if by_fabric:
            scoped = by_fabric
    sims = []
    for r in scoped:
        rc = str(r.get('color') or r.get('pic_color') or '').strip()
        if not rc:
            continue
        sims.append(_safe(core.color_similarity, color, rc) or 0)
    if sims and max(sims) < 60:
        has_stripe = any('条纹' in str(r.get('color') or '') or '条纹' in str(r.get('fabric') or '')
                         for r in scoped)
        return 'pattern_mismatch' if ('条纹' in color or has_stripe) else 'color_mismatch'
    return 'other'


# ---------------------------------------------------------------- 记录
def _row_state(row):
    """一行的最终状态：ok（有结果）/ partial（多候选待确认）/ miss（没结果）。"""
    cands = getattr(row, 'cands', None) or []
    if not cands:
        return 'miss'
    return 'ok' if getattr(row, 'checked', False) else 'partial'


def _picked_desc(rec):
    if not rec:
        return ''
    try:
        maker = core.record_maker(rec) or ''
        fabric = core.record_fabric_name(rec) or ''
    except Exception:
        maker = fabric = ''
    code = str(rec.get('std') or rec.get('std_code') or rec.get('seq') or '')
    color = str(rec.get('pic_color') or rec.get('color') or '')
    sheet = str(rec.get('sheet') or '')
    parts = [p for p in (maker, fabric, code, color, sheet) if p]
    return ' · '.join(parts)


def _line_map(raw_text):
    """原始色单行号：同一行可能解析出多条请求，按内容就近匹配。"""
    lines = str(raw_text or '').splitlines()
    index = {}
    for i, ln in enumerate(lines, 1):
        key = ln.strip()
        if key and key not in index:
            index[key] = i
            index.setdefault(core.normalize_order_line(key), i)
    return lines, index


def _find_line_no(raw, lines, index):
    key = str(raw or '').strip()
    if not key:
        return 0
    if key in index:
        return index[key]
    for i, ln in enumerate(lines, 1):
        if key and key in ln:
            return i
    return 0


def record_batch(rows, raw_text='', scope='', flags=None, recs=None,
                 lib_meta=None, version='', store=None):
    """把一次查询落成一个批次。rows 是界面上的 ResultRow 列表。"""
    if not rows:
        return None
    store = store or BatchStore()
    lines, index = _line_map(raw_text)
    items = []
    stat = Counter()
    for row in rows:
        req = getattr(row, 'req', None)
        if req is None:
            continue
        cands = getattr(row, 'cands', None) or []
        cur = getattr(row, 'current', None)
        state = _row_state(row)
        stat['total'] += 1
        stat[state] += 1
        raw = str(getattr(req, 'raw', '') or '')
        line_no = _find_line_no(raw, lines, index)
        item = {
            'ln': line_no,
            'raw': lines[line_no - 1] if line_no else raw,
            'color': str(getattr(req, 'target', '') or getattr(req, 'color', '') or ''),
            'std': str(getattr(req, 'std_code', '') or ''),
            'seq': str(getattr(req, 'seq', '') or ''),
            'code': str(getattr(req, 'code', '') or ''),
            'fabric': str(getattr(req, 'fabric', '') or ''),
            'fabric_name': str(_safe(core.extract_fabric_name,
                                     getattr(req, 'fabric', '') or '') or ''),
            'brand': str(getattr(req, 'brand', '') or ''),
            'vendor': str(getattr(req, 'vendor', '') or ''),
            # 审查给人看的是完整厂家（佳润泰纺织），匹配用的短名留在 brand
            'maker': str(getattr(req, 'vendor', '') or getattr(req, 'brand', '') or ''),
            'n': len(cands),
            'score': int(cands[0][0]) if cands else 0,
            'checked': bool(getattr(row, 'checked', False)),
            'state': state,
            'picked': _picked_desc(cur),
            'sheets': sorted({str(r.get('sheet') or '') for _s, r in cands[:6]}),
        }
        if state == 'miss':
            key = diagnose_miss(req, recs or [], scope)
            item['reason'] = key
            item['reason_label'] = reason_meta(key)[0]
        elif state == 'partial':
            reason = getattr(row, 'reason', '')
            item['reason'] = 'manual_review' if reason else 'multi_candidate'
            item['reason_label'] = reason or reason_meta('multi_candidate')[0]
        else:
            item['reason'] = ''
            item['reason_label'] = ''
        items.append(item)

    batch = {
        'id': time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:4],
        'ts': _now(),
        'user': _user_tag(),
        'scope': str(scope or ''),
        'flags': list(flags or []),
        'version': str(version or ''),
        'lib': lib_meta or _lib_meta(recs or []),
        'raw_text': str(raw_text or ''),
        'lines': items,
        'stat': {
            'total': stat['total'],
            'ok': stat['ok'],
            'partial': stat['partial'],
            'miss': stat['miss'],
            'checked': sum(1 for i in items if i['checked']),
        },
        'status': 'pending' if stat['miss'] or stat['partial'] else 'clean',
    }
    store.append(batch)
    return batch


def _lib_meta(recs):
    try:
        return {'count': len(recs or []), 'built_at': str(dd.index_built_at() or '')}
    except Exception:
        return {'count': len(recs or []), 'built_at': ''}


# ---------------------------------------------------------------- 聚合
def missing_codes(batches):
    """缺失色号：只统计原因=色库确实不存在。"""
    agg = {}
    for b in batches:
        for it in b.get('lines') or []:
            if it.get('reason') != 'lib_missing':
                continue
            key = (it.get('std') or it.get('seq') or it.get('code') or '',
                   it.get('fabric_name') or it.get('fabric') or '',
                   it.get('maker') or it.get('brand') or '')
            rec = agg.setdefault(key, {'code': key[0], 'fabric': key[1], 'brand': key[2],
                                       'count': 0, 'colors': Counter(), 'last': '',
                                       'raws': []})
            rec['count'] += 1
            if it.get('color'):
                rec['colors'][it['color']] += 1
            rec['last'] = max(rec['last'], b.get('ts') or '')
            if it.get('raw') not in rec['raws']:
                rec['raws'].append(it.get('raw'))
    return sorted(agg.values(), key=lambda x: (-x['count'], x['code']))


def abnormal_matches(batches):
    """异常匹配：色库有、但因为面料/厂家/色名/花型/范围/解析没匹配上。"""
    out = []
    for b in batches:
        for it in b.get('lines') or []:
            key = it.get('reason') or ''
            if key in ('', 'lib_missing'):
                continue
            out.append({'ts': b.get('ts'), 'batch': b.get('id'), 'user': b.get('user'),
                        'scope': b.get('scope'), 'item': it})
    return out


# ---------------------------------------------------------------- 界面
QSS = f"""
QDialog {{ background:{WORKSPACE}; }}
QLabel {{ color:{TEXT}; }}
QTabWidget::pane {{ border:none; background:{WORKSPACE}; }}
QTabBar::tab {{ background:transparent; color:{MUTED}; padding:8px 14px; margin-right:2px;
               border:none; border-bottom:2px solid transparent; font-size:13px; }}
QTabBar::tab:selected {{ color:{PRIMARY}; border-bottom:2px solid {PRIMARY}; font-weight:600; }}
QTabBar::tab:hover {{ color:{TEXT}; }}
QLineEdit {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:6px;
             padding:0 9px; min-height:32px; font-size:13px; color:{TEXT}; }}
QLineEdit:focus {{ border-color:{PRIMARY}; }}
QPushButton {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:6px;
               padding:0 10px; min-height:32px; font-size:13px; color:{TEXT}; }}
QPushButton:hover {{ background:{HOVER}; border-color:#D4D4D8; }}
QPushButton#primary {{ background:{PRIMARY}; border:1px solid {PRIMARY}; color:#fff; font-weight:600; }}
QPushButton#primary:hover {{ background:#244CCB; }}
QListWidget {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:8px; outline:none; }}
QListWidget::item {{ border-bottom:1px solid {BORDER_SOFT}; padding:0px; }}
QListWidget::item:selected {{ background:{SELECTED}; }}
QTableWidget {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:8px;
                gridline-color:{BORDER_SOFT}; font-size:12px; color:{TEXT};
                alternate-background-color:#FCFCFD; }}
QTableWidget::item {{ color:{TEXT}; padding:2px 4px; border-bottom:1px solid {BORDER_SOFT}; }}
QTableWidget::item:selected {{ background:{SELECTED}; color:{TEXT}; }}
QTableCornerButton::section {{ background:#FAFAFB; border:none; }}
QHeaderView::section {{ background:#f1f4f9; color:{MUTED}; border:none;
                        border-bottom:1px solid {BORDER}; padding:5px 3px; font-size:12px; }}
QPlainTextEdit {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:8px;
                  font-family:'Consolas','Microsoft YaHei UI'; font-size:12px; color:{TEXT}; }}
QScrollBar:vertical {{ background:transparent; width:10px; margin:0; }}
QScrollBar::handle:vertical {{ background:#D0D0D6; border-radius:5px; min-height:28px; }}
QScrollBar::handle:vertical:hover {{ background:#B6B6BE; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; }}
"""


def _chip(text, fg=MUTED, bg='#F4F4F5'):
    lab = QtWidgets.QLabel(text)
    lab.setStyleSheet(f'color:{fg};background:{bg};border-radius:9px;padding:1px 8px;font-size:12px;')
    return lab


class BatchItemWidget(QtWidgets.QWidget):
    """批次列表里的单行卡片：时间 / 用户 / 条数 / 结果分布 / 状态。"""

    def __init__(self, batch, parent=None):
        super().__init__(parent)
        st = batch.get('stat') or {}
        ts = str(batch.get('ts') or '')
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(4)
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(6)
        head = QtWidgets.QLabel(ts[5:16] if len(ts) >= 16 else ts)
        head.setStyleSheet(f'color:{TEXT};font-size:12px;font-weight:600;')
        top.addWidget(head)
        top.addStretch(1)
        miss = int(st.get('miss') or 0)
        partial = int(st.get('partial') or 0)
        if miss:
            top.addWidget(_chip(f'未匹配 {miss}', DANGER, DANGER_SOFT))
        if partial:
            top.addWidget(_chip(f'待确认 {partial}', WARN, WARN_SOFT))
        if not miss and not partial:
            top.addWidget(_chip('全部匹配', SUCCESS, SUCCESS_SOFT))
        lay.addLayout(top)
        sub = QtWidgets.QLabel(
            f'{st.get("total", 0)} 条 · 已匹配 {st.get("ok", 0)} · 自动勾选 {st.get("checked", 0)}'
        )
        sub.setToolTip(batch.get('user') or '本机')
        sub.setStyleSheet(f'color:{MUTED};font-size:12px;')
        lay.addWidget(sub)


class BatchDetail(QtWidgets.QWidget):
    """右侧：原始色单 + 逐行结果。"""

    COLS = ['行', '原始色单', '色名', '标准色号', '面料', '厂家', '结果', '候选', '分数', '原因']

    def __init__(self, on_requery=None, parent=None):
        super().__init__(parent)
        self.batch = None
        self.on_requery = on_requery
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(8)
        self.title = QtWidgets.QLabel('选择左侧一条查询记录')
        self.title.setStyleSheet(f'color:{TEXT};font-size:13px;font-weight:600;')
        self.title.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        head.addWidget(self.title, 1)
        self.btn_copy = QtWidgets.QPushButton('复制原始色单')
        self.btn_copy.clicked.connect(self.copy_raw)
        self.btn_requery = QtWidgets.QPushButton('重新查询')
        self.btn_requery.clicked.connect(self.requery)
        self.btn_done = QtWidgets.QPushButton('标记已处理')
        self.btn_done.clicked.connect(self.mark_done)
        for b in (self.btn_copy, self.btn_requery, self.btn_done):
            head.addWidget(b)
        lay.addLayout(head)

        self.meta = QtWidgets.QLabel('')
        self.meta.setStyleSheet(f'color:{MUTED};font-size:12px;')
        self.meta.setWordWrap(True)
        lay.addWidget(self.meta)

        split = QtWidgets.QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(4)
        cap = QtWidgets.QLabel('原始色单（用户粘贴的原文，未做任何修改）')
        cap.setStyleSheet(f'color:{MUTED};font-size:12px;')
        lv.addWidget(cap)
        self.raw = QtWidgets.QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setLineWrapMode(QtWidgets.QPlainTextEdit.WidgetWidth)
        self.raw.setMinimumHeight(66)
        lv.addWidget(self.raw)
        split.addWidget(left)

        right = QtWidgets.QWidget()
        rv = QtWidgets.QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(4)
        cap2 = QtWidgets.QLabel('逐行结果')
        cap2.setStyleSheet(f'color:{MUTED};font-size:12px;')
        rv.addWidget(cap2)
        self.table = QtWidgets.QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        hh.setMinimumSectionSize(26)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        for column, width in enumerate((30, 0, 54, 68, 66, 76, 56, 42, 44, 66)):
            if width:
                self.table.setColumnWidth(column, width)
        hh.setStretchLastSection(False)
        rv.addWidget(self.table)
        split.addWidget(right)
        split.setSizes([200, 380])
        lay.addWidget(split, 1)

        self._set_enabled(False)

    def _set_enabled(self, on):
        for b in (self.btn_copy, self.btn_requery, self.btn_done):
            b.setEnabled(on)

    def _apply_meta(self):
        b = self.batch
        if not b:
            self.meta.setText('')
            return
        ts = b.get('ts') or ''
        st = b.get('stat') or {}
        self.title.setText(f'{ts[5:16]} · {st.get("total", 0)} 条色单')
        self.title.setToolTip(ts)
        flags = '、'.join(b.get('flags') or []) or '默认'
        lib = b.get('lib') or {}
        built = f'（{lib.get("built_at")}）' if lib.get('built_at') else ''
        self.meta.setText(
            f'用户 {b.get("user") or "本机"} · 范围 {b.get("scope") or "全量"}'
            f' · 开关 {flags} · 色库 {lib.get("count", 0)} 条{built}'
            f' · 状态 {"已处理" if b.get("status") == "done" else "待处理"}')

    def set_batch(self, batch):
        self.batch = batch
        if not batch:
            self.title.setText('选择左侧一条查询记录')
            self.meta.setText('')
            self.raw.setPlainText('')
            self.table.setRowCount(0)
            self._set_enabled(False)
            return
        self._set_enabled(True)
        self._apply_meta()
        self.raw.setPlainText(batch.get('raw_text') or '\n'.join(
            it.get('raw', '') for it in (batch.get('lines') or [])))
        self._fill_table(batch.get('lines') or [])

    def _fill_table(self, lines):
        self.table.setRowCount(len(lines))
        for i, it in enumerate(lines):
            state = it.get('state') or 'miss'
            res = {'ok': '已匹配', 'partial': '待确认', 'miss': '未匹配'}.get(state, state)
            vals = [str(it.get('ln') or ''),
                    it.get('raw') or '',
                    it.get('color') or '',
                    it.get('std') or it.get('seq') or it.get('code') or '',
                    it.get('fabric_name') or it.get('fabric') or '',
                    it.get('maker') or it.get('brand') or '',
                    res,
                    str(it.get('n') or 0),
                    str(it.get('score') or 0),
                    it.get('reason_label') or '']
            for c, v in enumerate(vals):
                cell = QtWidgets.QTableWidgetItem(v)
                cell.setTextAlignment(Qt.AlignCenter)
                if state == 'miss':
                    cell.setForeground(QtGui.QColor(DANGER))
                    cell.setBackground(QtGui.QColor(DANGER_SOFT))
                elif state == 'partial':
                    cell.setForeground(QtGui.QColor(WARN))
                if c == 1:
                    cell.setToolTip(v)
                self.table.setItem(i, c, cell)
            self.table.setRowHeight(i, 34)

    def copy_raw(self):
        if not self.batch:
            return
        text = self.batch.get('raw_text') or '\n'.join(
            it.get('raw', '') for it in (self.batch.get('lines') or []))
        QtWidgets.QApplication.clipboard().setText(text)

    def requery(self):
        if self.batch and self.on_requery:
            self.on_requery(self.batch.get('raw_text') or '')

    def mark_done(self):
        if not self.batch:
            return
        store = BatchStore()
        new_state = 'pending' if self.batch.get('status') == 'done' else 'done'
        store.patch(self.batch['id'], {'status': new_state})
        self.batch['status'] = new_state
        self.btn_done.setText('撤销已处理' if new_state == 'done' else '标记已处理')
        self._apply_meta()
        win = self.window()
        if hasattr(win, 'reload'):
            win.reload(keep=self.batch.get('id'))


class ReviewDialog(QtWidgets.QDialog):
    """色单查询审查主面板。"""

    def __init__(self, parent=None, recs=None, version='', on_requery=None):
        super().__init__(parent)
        self.setWindowTitle('色单查询审查')
        from workspace_ui import fit_window
        fit_window(self, 1200, 790)
        self.setStyleSheet(QSS)
        self.recs = list(recs or [])
        self.version = version
        self.on_requery = on_requery
        self.store = BatchStore()
        self.batches = []
        self.filtered = []
        self.cur_id = ''

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        # 顶部
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(8)
        title = QtWidgets.QLabel('色单查询审查')
        title.setStyleSheet(f'color:{TEXT};font-size:15px;font-weight:700;')
        top.addWidget(title)
        self.stat_lab = QtWidgets.QLabel('')
        self.stat_lab.setStyleSheet(f'color:{MUTED};font-size:12px;')
        self.stat_lab.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        top.addWidget(self.stat_lab, 1)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText('搜索色号 / 色名 / 面料 / 厂家 / 原始色单')
        self.search.setFixedWidth(226)
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('搜索色号、面料、厂家或色单')
        self.search.textChanged.connect(self.apply_filter)
        top.addWidget(self.search)
        self.btn_export = QtWidgets.QPushButton('导出 Excel')
        self.btn_export.clicked.connect(self.export_current)
        top.addWidget(self.btn_export)
        self.btn_legacy = QtWidgets.QPushButton('旧版记录')
        self.btn_legacy.setToolTip('V3.8.28 之前的按色号聚合记录（只读，未保存原始色单）')
        self.btn_legacy.clicked.connect(self.open_legacy)
        top.addWidget(self.btn_legacy)
        self.btn_refresh = QtWidgets.QPushButton('刷新')
        self.btn_refresh.clicked.connect(lambda: self.reload())
        top.addWidget(self.btn_refresh)
        lay.addLayout(top)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_batch_tab(), '色单记录')
        self.tabs.addTab(self._build_missing_tab(), '缺失色号')
        self.tabs.addTab(self._build_abnormal_tab(), '异常匹配')
        for table in (self.miss_table, self.ab_table, self.detail.table):
            table.verticalHeader().setDefaultSectionSize(36)
            table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
            table.setShowGrid(False)
            table.setAlternatingRowColors(True)
            table.horizontalHeader().setFixedHeight(36)
        self.tabs.currentChanged.connect(lambda _i: self._sync_tab())
        lay.addWidget(self.tabs, 1)

        self.hint = QtWidgets.QLabel('这里保留查询时的色单和结果。标记处理状态不会改动色库。')
        self.hint.setStyleSheet(f'color:{MUTED};font-size:12px;')
        lay.addWidget(self.hint)

        self.reload()

    # ---------------- 构建
    def _build_batch_tab(self):
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        self.chip_all = self._filter_chip('全部', 'all')
        self.chip_miss = self._filter_chip('含未匹配', 'miss')
        self.chip_pending = self._filter_chip('待处理', 'pending')
        self.chip_done = self._filter_chip('已处理', 'done')
        for c in (self.chip_all, self.chip_miss, self.chip_pending, self.chip_done):
            bar.addWidget(c)
        bar.addStretch(1)
        self.mode_lab = QtWidgets.QLabel('')
        self.mode_lab.setStyleSheet(f'color:{FAINT};font-size:12px;')
        bar.addWidget(self.mode_lab)
        lay.addLayout(bar)

        split = QtWidgets.QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        self.list = QtWidgets.QListWidget()
        split.setHandleWidth(12)
        self.list.setMinimumWidth(252)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setMaximumWidth(420)
        self.list.setUniformItemSizes(False)
        self.list.setSpacing(0)
        self.list.currentItemChanged.connect(self._on_pick)
        split.addWidget(self.list)
        self.detail = BatchDetail(on_requery=self._requery)
        split.addWidget(self.detail)
        split.setSizes([300, 860])
        lay.addWidget(split, 1)
        self.mode = 'all'
        return page

    def _filter_chip(self, text, mode):
        btn = QtWidgets.QPushButton(text)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda _c=False, m=mode: self.set_mode(m))
        btn.setStyleSheet(
            f'QPushButton{{border:1px solid {BORDER};border-radius:12px;padding:3px 12px;'
            f'font-size:12px;color:{MUTED};background:{PANEL};}}'
            f'QPushButton:checked{{background:{PRIMARY_SOFT};border-color:{PRIMARY};color:{PRIMARY};font-weight:600;}}')
        return btn

    def _build_missing_tab(self):
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(6)
        tip = QtWidgets.QLabel('这里只收“在色库里确实找不到该色号”的记录，是补库清单；'
                               '色库有但没匹配上的在「异常匹配」里。')
        tip.setStyleSheet(f'color:{MUTED};font-size:12px;')
        lay.addWidget(tip)
        self.miss_table = QtWidgets.QTableWidget(0, 6)
        self.miss_table.setHorizontalHeaderLabels(
            ['标准色号', '面料品名', '厂家', '未匹配次数', '最近一次', '涉及色名'])
        self.miss_table.verticalHeader().setVisible(False)
        self.miss_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.miss_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.miss_table.setWordWrap(True)
        hh = self.miss_table.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        for i, w in enumerate((110, 190, 130, 90, 140)):
            self.miss_table.setColumnWidth(i, w)
        hh.setStretchLastSection(True)
        lay.addWidget(self.miss_table, 1)
        return page

    def _build_abnormal_tab(self):
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(6)
        tip = QtWidgets.QLabel('这些色号在色库里存在，但因为范围、面料、厂家、色名、花型或色单解析没匹配上，需要修规则或补别名。')
        tip.setStyleSheet(f'color:{MUTED};font-size:12px;')
        lay.addWidget(tip)
        self.ab_table = QtWidgets.QTableWidget(0, 8)
        self.ab_table.setHorizontalHeaderLabels(
            ['时间', '色名', '标准色号', '面料', '厂家', '原因', '候选', '原始色单'])
        self.ab_table.verticalHeader().setVisible(False)
        self.ab_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.ab_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.ab_table.setWordWrap(True)
        hh = self.ab_table.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        for i, w in enumerate((120, 90, 90, 150, 110, 120, 60)):
            self.ab_table.setColumnWidth(i, w)
        hh.setStretchLastSection(True)
        self.ab_table.cellDoubleClicked.connect(self._open_batch_of_row)
        lay.addWidget(self.ab_table, 1)
        return page

    # ---------------- 数据
    def reload(self, keep=None):
        self.store.invalidate()
        try:
            self.batches = self.store.load()
        except Exception:
            self.batches = []
        self.apply_filter(keep=keep or self.cur_id)
        self._fill_missing()
        self._fill_abnormal()

    def set_mode(self, mode):
        self.mode = mode
        for m, btn in (('all', self.chip_all), ('miss', self.chip_miss),
                       ('pending', self.chip_pending), ('done', self.chip_done)):
            btn.setChecked(m == mode)
        self.apply_filter()

    def _match_text(self, batch, q):
        if not q:
            return True
        blob = [batch.get('raw_text') or '', batch.get('scope') or '', batch.get('user') or '']
        for it in batch.get('lines') or []:
            blob.extend([it.get('raw') or '', it.get('color') or '', it.get('std') or '',
                         it.get('fabric') or '', it.get('maker') or it.get('brand') or ''])
        return q.lower() in ' '.join(blob).lower()

    def apply_filter(self, _txt=None, keep=None):
        q = (self.search.text() or '').strip()
        mode = getattr(self, 'mode', 'all')
        out = []
        for b in self.batches:
            st = b.get('stat') or {}
            if mode == 'miss' and not int(st.get('miss') or 0):
                continue
            if mode == 'pending' and b.get('status') == 'done':
                continue
            if mode == 'done' and b.get('status') != 'done':
                continue
            if not self._match_text(b, q):
                continue
            out.append(b)
        self.filtered = out
        self._fill_list(keep if keep is not None else self.cur_id)
        total = len(self.batches)
        miss_batches = sum(1 for b in self.batches if int((b.get('stat') or {}).get('miss') or 0))
        lines = sum(int((b.get('stat') or {}).get('total') or 0) for b in self.batches)
        miss_lines = sum(int((b.get('stat') or {}).get('miss') or 0) for b in self.batches)
        self.stat_lab.setText(
            f'{total} 次查询 · {lines} 条色单 · 未匹配 {miss_lines} 条')
        self.stat_lab.setToolTip(f'{miss_batches} 次查询含未匹配 · 显示 {len(out)} 次')
        self.mode_lab.setText(f'当前筛选：{len(out)} / {total}')

    def _fill_list(self, keep=None):
        keep = keep or self.cur_id
        self.list.blockSignals(True)
        self.list.clear()
        for b in self.filtered:
            it = QtWidgets.QListWidgetItem()
            it.setData(Qt.UserRole, b.get('id'))
            self.list.addItem(it)
            w = BatchItemWidget(b)
            self.list.setItemWidget(it, w)
            it.setSizeHint(QtCore.QSize(0,
                                        max(60, w.sizeHint().height())))
        self.list.blockSignals(False)
        if not self.filtered:
            self.detail.set_batch(None)
            self.cur_id = ''
            return
        pick = 0
        for i, b in enumerate(self.filtered):
            if b.get('id') == keep:
                pick = i
                break
        self.list.setCurrentRow(pick)
        self._on_pick(self.list.item(pick))

    def _on_pick(self, item, _prev=None):
        if item is None:
            return
        bid = item.data(Qt.UserRole)
        self.cur_id = bid or ''
        batch = next((b for b in self.filtered if b.get('id') == bid), None)
        self.detail.set_batch(batch)
        self.detail.btn_done.setText('撤销已处理' if (batch and batch.get('status') == 'done') else '标记已处理')

    def _fill_missing(self):
        rows = missing_codes(self.batches)
        self.miss_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            colors = '、'.join(k for k, _ in r['colors'].most_common(5))
            vals = [r['code'], r['fabric'], r['brand'] or '未标厂家',
                    str(r['count']), r['last'][5:16] if r['last'] else '', colors]
            for c, v in enumerate(vals):
                cell = QtWidgets.QTableWidgetItem(v)
                cell.setTextAlignment(Qt.AlignCenter)
                cell.setToolTip(v)
                self.miss_table.setItem(i, c, cell)
            self.miss_table.setRowHeight(i, 28)

    def _fill_abnormal(self):
        rows = abnormal_matches(self.batches)
        self._ab_rows = rows
        self.ab_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            it = r['item']
            vals = [r['ts'][5:16] if r['ts'] else '',
                    it.get('color') or '',
                    it.get('std') or it.get('seq') or it.get('code') or '',
                    it.get('fabric_name') or it.get('fabric') or '',
                    it.get('maker') or it.get('brand') or '',
                    it.get('reason_label') or '',
                    str(it.get('n') or 0),
                    it.get('raw') or '']
            for c, v in enumerate(vals):
                cell = QtWidgets.QTableWidgetItem(v)
                cell.setTextAlignment(Qt.AlignCenter)
                cell.setToolTip(v)
                self.ab_table.setItem(i, c, cell)
            self.ab_table.setRowHeight(i, 26)

    def _sync_tab(self):
        idx = self.tabs.currentIndex()
        if idx == 1:
            self._fill_missing()
        elif idx == 2:
            self._fill_abnormal()

    def _open_batch_of_row(self, row, _col):
        rows = getattr(self, '_ab_rows', [])
        if not (0 <= row < len(rows)):
            return
        bid = rows[row].get('batch') or ''
        self.tabs.setCurrentIndex(0)
        self.mode = 'all'
        for m, btn in (('all', self.chip_all), ('miss', self.chip_miss),
                       ('pending', self.chip_pending), ('done', self.chip_done)):
            btn.setChecked(m == 'all')
        self.apply_filter(keep=bid)

    def _requery(self, text):
        if self.on_requery and text:
            self.accept()
            QtCore.QTimer.singleShot(60, lambda: self.on_requery(text))

    def open_legacy(self):
        try:
            import review as legacy
            dlg = legacy.ReviewPanel(self, self.recs, version=self.version)
            dlg.exec()
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, '旧版记录打不开', str(exc))

    # ---------------- 导出
    def export_current(self):
        idx = self.tabs.currentIndex()
        default = {0: '色单查询记录', 1: '缺失色号清单', 2: '异常匹配清单'}.get(idx, '审查导出')
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, '导出', os.path.join(os.path.expanduser('~'), default + '.csv'),
            'CSV 文件 (*.csv)')
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8-sig', newline='') as f:
                w = csv.writer(f)
                if idx == 0:
                    w.writerow(['批次', '时间', '用户', '查询范围', '行号', '原始色单',
                                '色名', '标准色号', '面料', '厂家', '结果', '候选数',
                                '分数', '自动勾选', '未匹配原因'])
                    for b in self.filtered:
                        for it in b.get('lines') or []:
                            w.writerow([
                                b.get('id'), b.get('ts'), b.get('user'), b.get('scope'),
                                it.get('ln'), it.get('raw'), it.get('color'),
                                it.get('std') or it.get('seq') or it.get('code'),
                                it.get('fabric_name') or it.get('fabric'),
                                it.get('maker') or it.get('brand'),
                                {'ok': '已匹配', 'partial': '待确认', 'miss': '未匹配'}.get(
                                    it.get('state'), it.get('state')),
                                it.get('n'), it.get('score'),
                                '是' if it.get('checked') else '否',
                                it.get('reason_label') or ''])
                elif idx == 1:
                    w.writerow(['标准色号', '面料品名', '厂家', '未匹配次数', '最近一次', '涉及色名', '原始色单'])
                    for r in missing_codes(self.batches):
                        w.writerow([r['code'], r['fabric'], r['brand'], r['count'], r['last'],
                                    '、'.join(r['colors'].keys()), ' | '.join(r['raws'][:5])])
                else:
                    w.writerow(['时间', '色名', '标准色号', '面料', '厂家', '原因', '候选数', '原始色单'])
                    for r in getattr(self, '_ab_rows', []):
                        it = r['item']
                        w.writerow([r['ts'], it.get('color'),
                                    it.get('std') or it.get('seq') or it.get('code'),
                                    it.get('fabric_name') or it.get('fabric'),
                                    it.get('maker') or it.get('brand'),
                                    it.get('reason_label'), it.get('n'), it.get('raw')])
            QtWidgets.QMessageBox.information(self, '已导出', path)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, '导出失败', str(exc))


# 兼容旧调用名
ReviewPanel = ReviewDialog
