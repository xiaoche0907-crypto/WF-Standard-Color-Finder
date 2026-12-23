# -*- coding: utf-8 -*-
"""查不到色号审查面板（历史聚合视图，只读）。

V3.8.28 UI Fix 3 起，审查主入口换成 review2.py 的“色单查询审查”：
每次查询存一个完整批次（原始色单 + 每行解析与结果 + 未匹配原因）。
本模块保留两件事：

1. 打开旧的 miss_review.json（事件级、按“色号+面料品名+厂家”聚合），
   只读查看，不迁移、不改写、不推断缺失的原始色单；
2. 新版面板顶部的「旧版记录」按钮就是打开这里。

不要再往 miss_review.json 写新事件。
"""
from __future__ import annotations

import csv
import html
import json
import os
import re
import time
import uuid
from collections import Counter, defaultdict
from types import SimpleNamespace

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

import core
import dd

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

STORE_FILE = os.path.join(dd.APP_DIR, 'miss_review.json')
MAX_EVENTS = 20000

REASON_META = {
    'field': ('字段问题', WARN, WARN_SOFT),
    'method': ('方法/召回', PRIMARY, PRIMARY_SOFT),
    'guard': ('硬守卫拦截', DANGER, DANGER_SOFT),
    'no_data': ('标准色集合缺卡', MUTED, '#F4F4F5'),
    'pending': ('待诊断', FAINT, '#F4F4F5'),
}

TYPE_FILTERS = [
    ('全部记录', 'all'),
    ('未处理', 'open'),
    ('已处理', 'processed'),
]


def _atomic_write(path, events):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'version': 3, 'updated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                   'events': events[-MAX_EVENTS:]}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


class ReviewStore:
    def __init__(self, path=STORE_FILE):
        self.path = path

    def load(self):
        if not os.path.exists(self.path):
            return []
        try:
            with open(self.path, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                events = raw.get('events') or []
            elif isinstance(raw, list):
                events = raw
            else:
                events = []
            return [e for e in events if isinstance(e, dict)]
        except Exception:
            return []

    def save(self, events):
        _atomic_write(self.path, events[-MAX_EVENTS:])

    def append(self, new_events):
        events = self.load()
        events.extend(new_events)
        self.save(events)
        return events

    def update_status(self, ids, status):
        wanted = set(ids or [])
        events = self.load()
        for e in events:
            if e.get('id') in wanted:
                e['status'] = status
                e['status_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        self.save(events)
        return events

    def clear(self):
        self.save([])


def _snapshot(req):
    return {
        'color': str(getattr(req, 'color', '') or ''),
        'target': str(getattr(req, 'target', '') or ''),
        'fabric': str(getattr(req, 'fabric', '') or ''),
        'inner': str(getattr(req, 'inner', '') or ''),
        'brand': str(getattr(req, 'brand', '') or ''),
        'vendor': str(getattr(req, 'vendor', '') or ''),
        'code': str(getattr(req, 'code', '') or ''),
        'seq': str(getattr(req, 'seq', '') or ''),
        'std_code': str(getattr(req, 'std_code', '') or ''),
        'part': str(getattr(req, 'part', '') or ''),
        'raw': str(getattr(req, 'raw', '') or '')[:500],
    }


def _display_color(snap):
    return (snap.get('target') or snap.get('color') or '').strip().strip('#＃ ') or '未识别颜色'


def _code_of(snap):
    return (snap.get('std_code') or snap.get('seq') or snap.get('code') or '').strip().strip('#＃ ')


def _brand_of(snap):
    # brand 是解析后的厂家；vendor 在“大身/白色大身”这类部位前缀下会夹带部位词，
    # 审查要求显示真实厂家，所以优先 brand，vendor 只在 brand 为空时兜底。
    brand = str(snap.get('brand') or '').strip()
    if brand:
        return brand
    vendor = str(snap.get('vendor') or '').strip()
    if vendor and not any(p in vendor for p in ('大身', '小身', '领口', '袖', '裤', '袋', '腰')):
        return vendor
    return ''


def _fabric_name_of(snap):
    """审查只记用户需要的面料品名，不把整段“厂家-款号-色号”塞进品名。"""
    raw = str(snap.get('fabric') or '').strip()
    if not raw:
        return ''
    try:
        name = core.extract_fabric_name(raw)
    except Exception:
        name = ''
    return (name or raw).strip()


def _quick_reason(snap):
    if not (snap.get('target') or snap.get('color')):
        return 'field', '色单没有可用的颜色名'
    if not _brand_of(snap):
        return 'field', '色单没有厂家字段'
    if not _code_of(snap):
        return 'field', '色单没有色号/款号字段'
    return 'pending', '等待对照标准色集合诊断'


def _make_req(snap):
    return SimpleNamespace(
        color=snap.get('color') or '',
        target=snap.get('target') or snap.get('color') or '',
        fabric=snap.get('fabric') or '',
        inner=snap.get('inner') or '',
        brand=snap.get('brand') or '',
        vendor=snap.get('vendor') or '',
        code=snap.get('code') or '',
        seq=snap.get('seq') or '',
        std_code=snap.get('std_code') or '',
        part=snap.get('part') or '',
        raw=snap.get('raw') or '',
        is_denim=False,
        is_print=False,
        stripe_codes=[],
    )


def _card_desc(rec):
    maker = ''
    fabric = ''
    color = ''
    code = ''
    try:
        maker = core.record_maker(rec) or ''
        fabric = core.record_fabric_name(rec) or ''
    except Exception:
        pass
    code = str(rec.get('std_code') or rec.get('code') or '')
    color = str(rec.get('pic_color') or rec.get('color') or rec.get('std_color') or '')
    parts = [p for p in (maker, fabric, code, color) if p]
    return ' · '.join(parts) or '（无字段）'


def _variants(code):
    code = str(code or '').strip().strip('#＃ ')
    out = []
    for v in (code,
              re.sub(r'(号花|号条纹)$', '', code),
              re.sub(r'(?i)^E', '', code) if re.fullmatch(r'(?i)E\d{2,4}', code) else ''):
        v = v.strip().strip('#＃ ')
        if v and v not in out:
            out.append(v)
    return out


def _color_score(rec, req):
    try:
        return core.record_text_color_score(rec, req)
    except Exception:
        return 0


def _record_hits(std_recs, code):
    if not code:
        return []
    return [r for r in std_recs if core.test_table_code_exact(r, code)]


def diagnose_event(event, std_recs):
    """六层递归诊断：字段 → 色号 → 厂家 → 款号/品名 → 颜色 → 召回。

    返回结构直接给面板渲染；不修改任何匹配规则。
    """
    snap = event.get('snap') or {}
    req = _make_req(snap)
    color = _display_color(snap)
    code = _code_of(snap)
    brand = _brand_of(snap)
    std_recs = std_recs or []
    checks = []
    examples = []
    suggestions = []

    def add(name, status, detail):
        checks.append({'name': name, 'status': status, 'detail': detail})

    fields_ok = bool(color and color != '未识别颜色' and brand and code)
    add('色单字段', 'pass' if fields_ok else 'fail',
        f'颜色={color or "空"} · 厂家={brand or "空"} · 色号={code or "空"}')
    if not (color and color != '未识别颜色'):
        suggestions.append('色单行首或括号内补颜色名；商品色和面料色不一致时，在括号里写面料色名。')
    if not brand:
        suggestions.append('补厂家字段：形如「大身:厂家-款号-色号/(颜色)」，否则标准色集合无法按厂家收窄。')
    if not code:
        suggestions.append('补款号/色号：标准色集合按结构色号精确匹配，缺色号只能人工找。')

    code_hits = _record_hits(std_recs, code)
    alt_hits = []
    if not code_hits:
        for v in _variants(code):
            for r in _record_hits(std_recs, v):
                if r not in alt_hits:
                    alt_hits.append(r)
    add('色号精确命中', 'pass' if code_hits else ('warn' if alt_hits else 'fail'),
        f'结构色号 {code or "空"}：命中 {len(code_hits)} 张测试卡'
        + (f'；写法变体命中 {len(alt_hits)} 张' if alt_hits and not code_hits else ''))

    color_hits = []
    if color and color != '未识别颜色':
        try:
            color_hits = [r for r in std_recs if _color_score(r, req) >= 70]
        except Exception:
            color_hits = []
    add('颜色线索', 'pass' if color_hits else 'warn',
        f'标准色集合颜色/图片色命中 {len(color_hits)} 张')

    guard_brand = guard_product = guard_color = False
    candidate_hits = []
    if code_hits:
        for r in code_hits:
            try:
                if core.test_table_candidate(r, req):
                    candidate_hits.append(r)
                if brand:
                    rb = core._brand_root(brand)
                    mb = core._brand_root(core.record_maker(r))
                    if rb and mb and rb not in mb and mb not in rb:
                        guard_brand = True
                if not core._test_record_product_evidence(req, r):
                    guard_product = True
                if color and color != '未识别颜色' and not core.test_table_candidate(r, req):
                    # 颜色只是候选被拒的一个可能原因，用分数进一步确认。
                    if _color_score(r, req) < 65:
                        guard_color = True
            except Exception:
                pass
    add('厂家字段', 'pass' if not guard_brand else 'fail',
        '厂家根名可对上' if not guard_brand else '同色号卡属于不同厂家，被厂家守卫拒绝')
    add('款号/品名证据', 'pass' if not guard_product else 'fail',
        '款号/品名能对上' if not guard_product else '测试卡没有同款号/同品名证据')
    add('颜色守卫', 'pass' if not guard_color else 'fail',
        '颜色能对上' if not guard_color else '同色号异色，颜色证据不足')
    add('召回/排序', 'pass' if candidate_hits else ('warn' if code_hits else 'fail'),
        f'候选层命中 {len(candidate_hits)} 张' if code_hits else '没有进入候选层')

    if candidate_hits:
        reason_key, reason_label = 'method', '候选存在但未进入结果'
        suggestions.append('检查粗排/评分是否把已通过字段守卫的卡筛掉；可把这张卡加入回归用例。')
        examples = candidate_hits[:5]
    elif guard_brand:
        reason_key, reason_label = 'guard', '厂家守卫拦截'
        suggestions.append('在厂家别名表登记该厂家根名；或核对色单厂家是否写错。')
        examples = code_hits[:5]
    elif guard_product:
        reason_key, reason_label = 'guard', '款号/品名证据缺失'
        suggestions.append('标准色集合补款号/品名；或把同一面料组内其他颜色的款号补到这张卡。')
        examples = code_hits[:5]
    elif guard_color:
        reason_key, reason_label = 'guard', '同色号异色被拒'
        suggestions.append('同色号存在多张异色卡，需要人工确认目标色；不要用近似色自动放宽。')
        examples = code_hits[:5]
    elif alt_hits:
        reason_key, reason_label = 'method', '色号写法差异'
        suggestions.append('统一色号写法：检查「号花/号条纹」、E 前缀、长款号后缀是否能解析成结构色号。')
        examples = alt_hits[:5]
    elif color_hits:
        reason_key, reason_label = 'method', '颜色有卡但色号对不上'
        suggestions.append('核对标准色集合的色号是否写在 std_code/code/codes；只写在备注里的不能算结构命中。')
        examples = color_hits[:5]
    elif code_hits:
        reason_key, reason_label = 'guard', '候选被组合/评分守卫拒绝'
        suggestions.append('检查是否拿条纹/组合卡顶纯色，或短色号撞到其他面料；需要补厂家/款号证据。')
        examples = code_hits[:5]
    elif fields_ok:
        reason_key, reason_label = 'no_data', '标准色集合没有对应标准卡'
        suggestions.append('标准色集合补录该色号/颜色标准卡；在补录前不要跨表硬找近似图。')
        # 同厂家/同颜色的近邻只作为补录线索，不当作匹配结果。
        near = []
        if brand:
            rb = core._brand_root(brand)
            for r in std_recs:
                try:
                    if rb and core._brand_root(core.record_maker(r)) == rb:
                        near.append(r)
                except Exception:
                    pass
        examples = near[:5]
    else:
        reason_key, reason_label = 'field', '色单字段不完整'
        suggestions.append('先把色单拆成「部位:厂家-款号-色号/(颜色)」，再查；缺字段时匹配核心无法收窄。')
        examples = []

    # 诊断树顺序：字段 → 色号 → 厂家 → 款号 → 颜色 → 召回
    # 上面的检查已按这个顺序写入。
    return {
        'reason_key': reason_key,
        'reason_label': reason_label,
        'checks': checks,
        'suggestions': suggestions,
        'examples': [_card_desc(r) for r in examples],
        'example_records': examples,
    }


def record_results(results, dd_records, scope='', query_id='', version=''):
    """把没有拿到标准色集合标准色的条目写入本地审查日志。"""
    test_recs = [r for r in (dd_records or [])
                 if str(r.get('sheet') or '').startswith('标准色集合')
                 and core.is_standard_record(r)]
    new_events = []
    seen = set()
    for item in results or []:
        req = item.get('req')
        cands = item.get('cands') or []
        has_std = False
        for _, rec in cands:
            try:
                if core.is_standard_record(rec) and core.is_test_table_standard(rec, req):
                    has_std = True
                    break
            except Exception:
                pass
        if has_std:
            continue
        if not req:
            continue
        snap = _snapshot(req)
        fp = '|'.join([_display_color(snap), _brand_of(snap), _code_of(snap),
                       snap.get('fabric') or ''])
        if fp in seen:
            continue
        seen.add(fp)
        quick_key, quick_label = _quick_reason(snap)
        event = {
            'id': uuid.uuid4().hex[:12],
            'query_id': query_id or uuid.uuid4().hex[:12],
            'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'date': time.strftime('%Y-%m-%d'),
            'version': version,
            'scope': scope,
            'status': 'open',
            'snap': snap,
            'candidate_count': len(cands),
            'reason_key': quick_key,
            'reason_label': quick_label,
        }
        new_events.append(event)
        if len(new_events) >= 500:
            break
    if new_events:
        ReviewStore().append(new_events)
    return len(new_events)


def build_groups(events, std_recs=None, diagnose=True, diag_cache=None):
    """按“色号 + 面料品名 + 厂家”聚合缺失查询。

    审查只回答四个业务问题：哪个色号查不到、哪个面料品名、哪个厂家、
    一共查了多少次。颜色、部位这些明细放在详情里，不参与分组。
    """
    groups = defaultdict(list)
    for e in events or []:
        snap = e.get('snap') or {}
        code = _code_of(snap)
        fabric_name = _fabric_name_of(snap)
        brand = _brand_of(snap)
        color = _display_color(snap)
        key = (code or color, fabric_name, brand)
        groups[key].append(e)
    out = []
    for key, evs in groups.items():
        code, fabric_name, brand = key
        brands = Counter()
        parts = Counter()
        colors = Counter()
        reasons = Counter()
        last = ''
        for e in evs:
            snap = e.get('snap') or {}
            if _brand_of(snap):
                brands[_brand_of(snap)] += 1
            if snap.get('part'):
                parts[snap.get('part')] += 1
            colors[_display_color(snap)] += 1
            reasons[e.get('reason_key') or 'pending'] += 1
            last = max(last, e.get('created_at') or '')
        latest = max(evs, key=lambda x: x.get('created_at') or '')
        diag = latest.get('diag') if isinstance(latest.get('diag'), dict) else None
        if diag is None and diag_cache is not None:
            diag = diag_cache.get(key)
        diag_full = bool(diag and diag.get('checks'))
        if diag is None and diagnose:
            diag = diagnose_event(latest, std_recs or [])
            diag_full = True
            if diag_cache is not None:
                diag_cache[key] = diag
        if diag is None:
            diag = {
                'reason_key': latest.get('reason_key') or 'pending',
                'reason_label': latest.get('reason_label') or '待诊断',
                'checks': [],
                'suggestions': [],
                'examples': [],
            }
        out.append({
            'key': key,
            'color': _display_color(latest.get('snap') or {}),
            'title': code or '未识别色号',
            'code': code or '未识别色号',
            'fabric_name': fabric_name or '未标面料',
            'brand': brand or '未标厂家',
            'count': len(evs),
            'brands': brands,
            'parts': parts,
            'colors': colors,
            'reasons': reasons,
            'last': last,
            'events': evs,
            'latest': latest,
            'diag': diag,
            'diag_full': diag_full,
        })
    out.sort(key=lambda g: (-g['count'], g['title']))
    return out


class MiniBar(QtWidgets.QWidget):
    def __init__(self, value, max_value, color=PRIMARY, parent=None):
        super().__init__(parent)
        self.value = value
        self.max_value = max(1, max_value)
        self.color = color
        self.setMinimumHeight(8)
        self.setMaximumHeight(8)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor('#EEF0F4'))
        p.drawRoundedRect(self.rect(), 4, 4)
        if self.value:
            w = max(4, int(self.width() * min(1.0, self.value / self.max_value)))
            p.setBrush(QtGui.QColor(self.color))
            p.drawRoundedRect(QtCore.QRect(0, 0, w, self.height()), 4, 4)
        p.end()


class GroupRow(QtWidgets.QWidget):
    def __init__(self, rank, group, max_count, parent=None):
        super().__init__(parent)
        meta = REASON_META.get(group['diag']['reason_key'], REASON_META['pending'])
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(12, 7, 12, 7)
        h.setSpacing(8)
        r = QtWidgets.QLabel(f'{rank:02d}')
        r.setFixedWidth(22)
        r.setStyleSheet(f'color:{FAINT};font-family:"Cascadia Mono","Consolas";font-size:11px;')
        h.addWidget(r, 0, Qt.AlignVCenter)
        title_box = QtWidgets.QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(1)
        title = QtWidgets.QLabel(group['title'])
        title.setStyleSheet(f'color:{TEXT};font-size:13px;font-weight:600;')
        title_box.addWidget(title)
        sub = QtWidgets.QLabel(f'{group["fabric_name"]} · {group["brand"]}')
        sub.setStyleSheet(f'color:{MUTED};font-size:11px;')
        title_box.addWidget(sub)
        h.addLayout(title_box, 1)
        cnt = QtWidgets.QLabel(str(group['count']))
        cnt.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        cnt.setFixedWidth(34)
        cnt.setStyleSheet(f'color:{PRIMARY};font-family:"Cascadia Mono","Consolas";font-size:13px;font-weight:700;')
        h.addWidget(cnt, 0, Qt.AlignVCenter)
        bar = MiniBar(group['count'], max_count, PRIMARY)
        bar.setFixedWidth(122)
        h.addWidget(bar, 0, Qt.AlignVCenter)


class ReviewRowDelegate(QtWidgets.QStyledItemDelegate):
    """审查列表用绘制代替 125 个 QWidget，打开和搜索不再卡。"""

    def sizeHint(self, option, index):
        return QtCore.QSize(0, 56)

    def paint(self, painter, option, index):
        g = index.data(Qt.UserRole + 1) or {}
        meta = REASON_META.get((g.get('diag') or {}).get('reason_key'), REASON_META['pending'])
        painter.save()
        rect = option.rect
        if option.state & QtWidgets.QStyle.State_Selected:
            painter.fillRect(rect, QtGui.QColor(SELECTED))
        elif option.state & QtWidgets.QStyle.State_MouseOver:
            painter.fillRect(rect, QtGui.QColor('#FAFAFB'))
        painter.setPen(QtGui.QColor(BORDER_SOFT))
        painter.drawLine(rect.left() + 12, rect.bottom(), rect.right() - 12, rect.bottom())

        rank = str(index.row() + 1).zfill(2)
        f = QtGui.QFont(option.font)
        f.setFamilies(['Cascadia Mono', 'Consolas'])
        f.setPixelSize(11)
        painter.setFont(f)
        painter.setPen(QtGui.QColor(FAINT))
        painter.drawText(QtCore.QRect(rect.left() + 12, rect.top(), 24, rect.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, rank)

        bar_w = 86 if rect.width() >= 360 else 60
        text_right = rect.right() - 12 - bar_w - 10
        f.setFamilies(option.font.families())
        f.setPixelSize(13)
        f.setBold(True)
        painter.setFont(f)
        painter.setPen(QtGui.QColor(TEXT))
        title_rect = QtCore.QRect(rect.left() + 40, rect.top() + 7, max(40, text_right - rect.left() - 40), 22)
        title = painter.fontMetrics().elidedText(str(g.get('title') or ''), Qt.ElideRight, title_rect.width())
        painter.drawText(title_rect, Qt.AlignVCenter | Qt.AlignLeft, title)

        f.setPixelSize(11)
        f.setBold(False)
        painter.setFont(f)
        painter.setPen(QtGui.QColor(MUTED))
        sub = f'{g.get("fabric_name", "")} · {g.get("brand", "")} · 查询 {g.get("count", 0)} 次'
        sub_rect = QtCore.QRect(rect.left() + 40, rect.top() + 28, max(40, text_right - rect.left() - 40), 18)
        painter.drawText(sub_rect, Qt.AlignVCenter | Qt.AlignLeft,
                         painter.fontMetrics().elidedText(sub, Qt.ElideRight, sub_rect.width()))

        # 右侧频次条
        max_count = option.widget.property('max_count') if option.widget else None
        mx = max(1, int(max_count or 1))
        bar_x = rect.right() - 12 - bar_w
        bar_y = rect.top() + (rect.height() - 8) // 2
        painter.setPen(Qt.NoPen)
        painter.setBrush(QtGui.QColor('#EEF0F4'))
        painter.drawRoundedRect(QtCore.QRect(bar_x, bar_y, bar_w, 8), 4, 4)
        frac = min(1.0, max(0, int(g.get('count') or 0)) / mx)
        if frac:
            painter.setBrush(QtGui.QColor(PRIMARY))
            painter.drawRoundedRect(QtCore.QRect(bar_x, bar_y, max(4, int(bar_w * frac)), 8), 4, 4)
        painter.restore()


class ReviewPanel(QtWidgets.QDialog):
    def __init__(self, parent=None, dd_records=None, version='', store_path=STORE_FILE):
        super().__init__(parent)
        self.setWindowTitle('查不到色号审查')
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        avail = (parent or self).screen().availableGeometry()
        self.setMinimumSize(min(880, avail.width() - 32), min(520, avail.height() - 64))
        self.resize(min(1520, int(avail.width() * 0.94), avail.width() - 32),
                    min(960, int(avail.height() * 0.90), avail.height() - 64))
        self.version = version
        self.all_records = list(dd_records or [])
        self.std_recs = [r for r in self.all_records
                         if str(r.get('sheet') or '').startswith('标准色集合')
                         and core.is_standard_record(r)]
        self.store = ReviewStore(store_path)
        self.events = self.store.load()
        self.groups = []
        self._diag_cache = {}
        self.current_group = None
        self._search_timer = QtCore.QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(220)
        self._search_timer.timeout.connect(self._apply_filter)
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        self.setStyleSheet(f'''
            QDialog {{ background:{WORKSPACE}; }}
            QFrame#rvHeader {{ background:{PANEL}; border-bottom:1px solid {BORDER}; }}
            QLabel#rvTitle {{ color:{TEXT}; font-size:22px; font-weight:600; }}
            QLabel#rvSub {{ color:{MUTED}; font-size:11px; }}
            QFrame#rvCard {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:10px; }}
            QLabel#rvCardTitle {{ color:{TEXT}; font-size:13px; font-weight:600; }}
            QLabel#rvCardSub {{ color:{MUTED}; font-size:11px; }}
            QFrame#rvStat {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:10px; }}
            QLabel#rvStatNum {{ color:{PRIMARY}; font-family:"Cascadia Mono","Consolas"; font-size:24px; font-weight:700; }}
            QLabel#rvStatCap {{ color:{MUTED}; font-size:11px; }}
            QListWidget#rvList {{ background:{PANEL}; border:none; outline:none; }}
            QListWidget#rvList::item {{ border-bottom:1px solid {BORDER_SOFT}; }}
            QListWidget#rvList::item:selected {{ background:{SELECTED}; }}
            QTextBrowser#rvBody {{ background:{PANEL}; border:none; padding:0; }}
            QPushButton#rvPrimary {{ background:{PRIMARY}; color:white; border:none; border-radius:6px;
                                    padding:0 16px; min-height:32px; font-size:12px; font-weight:600; }}
            QPushButton#rvPrimary:hover {{ background:{PRIMARY_HOVER}; }}
            QPushButton#rvGhost {{ background:transparent; color:{MUTED}; border:1px solid {BORDER};
                                   border-radius:6px; padding:0 12px; min-height:32px; font-size:12px; }}
            QPushButton#rvGhost:hover {{ color:{PRIMARY}; background:{PRIMARY_SOFT}; border-color:#C9D7FF; }}
            QPushButton#rvDanger {{ background:transparent; color:{DANGER}; border:1px solid #F1C9C9;
                                    border-radius:6px; padding:0 12px; min-height:32px; font-size:12px; }}
            QPushButton#rvDanger:hover {{ background:{DANGER_SOFT}; }}
            QComboBox#rvFilter, QLineEdit#rvSearch {{ background:{PANEL}; color:{TEXT};
                                                     border:1px solid {BORDER};
                                                     border-radius:6px; padding:4px 8px; min-height:26px; font-size:11px; }}
            QComboBox#rvFilter QAbstractItemView {{ background:{PANEL}; color:{TEXT};
                                                     selection-background-color:{SELECTED}; }}
        ''')

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QtWidgets.QFrame()
        header.setObjectName('rvHeader')
        header.setFixedHeight(88)
        h = QtWidgets.QHBoxLayout(header)
        h.setContentsMargins(24, 14, 24, 14)
        h.setSpacing(12)
        mark = QtWidgets.QLabel('!')
        mark.setFixedSize(38, 38)
        mark.setAlignment(Qt.AlignCenter)
        mark.setStyleSheet(f'background:{WARN_SOFT};color:{WARN};border-radius:8px;font-size:22px;font-weight:700;')
        h.addWidget(mark, 0, Qt.AlignVCenter)
        tv = QtWidgets.QVBoxLayout()
        tv.setSpacing(2)
        title = QtWidgets.QLabel('查不到色号审查')
        title.setObjectName('rvTitle')
        tv.addWidget(title)
        sub = QtWidgets.QLabel('只记录查不到的色号、查询次数、面料品名和厂家；按“色号 + 面料品名 + 厂家”聚合。')
        sub.setObjectName('rvSub')
        tv.addWidget(sub)
        h.addLayout(tv, 1)
        self.version_lbl = QtWidgets.QLabel(self.version or '')
        self.version_lbl.setStyleSheet(f'color:{FAINT};font-size:11px;')
        h.addWidget(self.version_lbl, 0, Qt.AlignVCenter)
        root.addWidget(header)

        stats = QtWidgets.QHBoxLayout()
        stats.setContentsMargins(20, 14, 20, 0)
        stats.setSpacing(10)
        self.stat_total = self._stat_card('累计查询', '0', '条记录')
        self.stat_colors = self._stat_card('查不到色号', '0', '个色号')
        self.stat_today = self._stat_card('今日新增', '0', '条记录')
        self.stat_open = self._stat_card('待处理', '0', '个色号')
        for w in (self.stat_total, self.stat_colors, self.stat_today, self.stat_open):
            stats.addWidget(w, 1)
        root.addLayout(stats)

        tools = QtWidgets.QHBoxLayout()
        tools.setContentsMargins(20, 12, 20, 10)
        tools.setSpacing(8)
        cap = QtWidgets.QLabel('筛选')
        cap.setStyleSheet(f'color:{MUTED};font-size:11px;')
        tools.addWidget(cap)
        self.filter_combo = QtWidgets.QComboBox()
        self.filter_combo.setObjectName('rvFilter')
        for label, key in TYPE_FILTERS:
            self.filter_combo.addItem(label, key)
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        tools.addWidget(self.filter_combo)
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setObjectName('rvSearch')
        self.search_edit.setPlaceholderText('搜索色号 / 面料品名 / 厂家')
        self.search_edit.textChanged.connect(self._queue_filter)
        self.search_edit.setMaximumWidth(260)
        tools.addWidget(self.search_edit)
        tools.addStretch(1)
        rediag = QtWidgets.QPushButton('刷新记录')
        rediag.setObjectName('rvGhost')
        rediag.clicked.connect(self.refresh)
        tools.addWidget(rediag)
        export = QtWidgets.QPushButton('导出 CSV')
        export.setObjectName('rvGhost')
        export.clicked.connect(self.export_csv)
        tools.addWidget(export)
        root.addLayout(tools)

        split = QtWidgets.QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(1)

        left = QtWidgets.QFrame()
        left.setObjectName('rvCard')
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 14, 0, 0)
        lv.setSpacing(0)
        lh = QtWidgets.QHBoxLayout()
        lh.setContentsMargins(16, 0, 16, 10)
        lh.setSpacing(6)
        lt = QtWidgets.QLabel('查不到的色号')
        lt.setObjectName('rvCardTitle')
        lh.addWidget(lt)
        self.list_cap = QtWidgets.QLabel('0 组记录')
        self.list_cap.setObjectName('rvCardSub')
        lh.addWidget(self.list_cap)
        lh.addStretch(1)
        lv.addLayout(lh)
        self.listw = QtWidgets.QListWidget()
        self.listw.setObjectName('rvList')
        self.listw.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.listw.setUniformItemSizes(True)
        self.listw.setItemDelegate(ReviewRowDelegate(self.listw))
        self.listw.currentItemChanged.connect(self._on_group_changed)
        lv.addWidget(self.listw, 1)
        split.addWidget(left)

        right = QtWidgets.QFrame()
        right.setObjectName('rvCard')
        rv = QtWidgets.QVBoxLayout(right)
        rv.setContentsMargins(18, 14, 18, 12)
        rv.setSpacing(6)
        rh = QtWidgets.QHBoxLayout()
        rh.setSpacing(8)
        self.detail_title = QtWidgets.QLabel('选择一个色号查看')
        self.detail_title.setObjectName('rvCardTitle')
        rh.addWidget(self.detail_title)
        self.detail_badge = QtWidgets.QLabel('待处理')
        self.detail_badge.setStyleSheet(f'color:{FAINT};background:#F4F4F5;border-radius:4px;padding:2px 7px;font-size:11px;')
        rh.addWidget(self.detail_badge)
        rh.addStretch(1)
        rv.addLayout(rh)
        self.detail_sub = QtWidgets.QLabel('从左侧选择查不到的色号')
        self.detail_sub.setObjectName('rvCardSub')
        rv.addWidget(self.detail_sub)
        self.body = QtWidgets.QTextBrowser()
        self.body.setObjectName('rvBody')
        self.body.setOpenExternalLinks(False)
        rv.addWidget(self.body, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([420, 700])
        root.addWidget(split, 1)

        footer = QtWidgets.QHBoxLayout()
        footer.setContentsMargins(20, 10, 20, 14)
        footer.setSpacing(8)
        self.footer_hint = QtWidgets.QLabel('这里只记账：色号、查询次数、面料品名、厂家；修改匹配规则不在此面板进行。')
        self.footer_hint.setStyleSheet(f'color:{MUTED};font-size:11px;')
        footer.addWidget(self.footer_hint, 1)
        self.mark_btn = QtWidgets.QPushButton('标记本组已处理')
        self.mark_btn.setObjectName('rvGhost')
        self.mark_btn.clicked.connect(self.mark_processed)
        footer.addWidget(self.mark_btn)
        clear = QtWidgets.QPushButton('清空日志')
        clear.setObjectName('rvDanger')
        clear.clicked.connect(self.clear_log)
        footer.addWidget(clear)
        close = QtWidgets.QPushButton('关闭')
        close.setObjectName('rvPrimary')
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        root.addLayout(footer)

    def _stat_card(self, caption, value, unit):
        f = QtWidgets.QFrame()
        f.setObjectName('rvStat')
        v = QtWidgets.QVBoxLayout(f)
        v.setContentsMargins(14, 10, 14, 10)
        v.setSpacing(0)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        num = QtWidgets.QLabel(value)
        num.setObjectName('rvStatNum')
        row.addWidget(num)
        u = QtWidgets.QLabel(unit)
        u.setObjectName('rvStatCap')
        row.addWidget(u, 0, Qt.AlignBottom)
        row.addStretch(1)
        v.addLayout(row)
        c = QtWidgets.QLabel(caption)
        c.setObjectName('rvStatCap')
        v.addWidget(c)
        f._num = num
        return f

    def _filtered_groups(self):
        key = self.filter_combo.currentData() or 'all'
        q = (self.search_edit.text() or '').strip().lower()
        out = []
        for g in self.groups:
            if key == 'open' and any(e.get('status') == 'processed' for e in g['events']):
                continue
            if key == 'processed' and not any(e.get('status') == 'processed' for e in g['events']):
                continue
            if q:
                blob = ' '.join([g['title'], g['fabric_name'], g['brand'],
                                 *[c for c, _ in g['colors'].most_common(3)]])
                if q not in blob.lower():
                    continue
            out.append(g)
        return out

    def _queue_filter(self):
        self._search_timer.start()

    def _apply_filter(self):
        filtered = self._filtered_groups()
        self.list_cap.setText(f'{len(filtered)} 组记录')
        current_key = self.current_group['key'] if self.current_group else None
        max_count = max([g['count'] for g in filtered] or [1])
        self.listw.setProperty('max_count', max_count)
        self.listw.setUpdatesEnabled(False)
        self.listw.blockSignals(True)
        self.listw.clear()
        for g in filtered:
            item = QtWidgets.QListWidgetItem()
            item.setData(Qt.UserRole, g['key'])
            item.setData(Qt.UserRole + 1, g)
            item.setSizeHint(QtCore.QSize(0, 56))
            self.listw.addItem(item)
        self.listw.blockSignals(False)
        self.listw.setUpdatesEnabled(True)
        self.listw.viewport().update()
        if filtered:
            selected = None
            for i in range(self.listw.count()):
                if self.listw.item(i).data(Qt.UserRole) == current_key:
                    selected = i
                    break
            self.listw.setCurrentRow(selected if selected is not None else 0)
        else:
            self.current_group = None
            self.detail_title.setText('没有匹配的色号')
            self.detail_sub.setText('调整筛选条件，或先查几条色单。')
            self.detail_badge.setText('空')
            self.detail_badge.setStyleSheet(
                f'color:{FAINT};background:#F4F4F5;border-radius:4px;padding:2px 7px;font-size:11px;')
            self.body.setHtml(self._empty_html())
        self.mark_btn.setEnabled(
            bool(self.current_group)
            and any(e.get('status') != 'processed' for e in self.current_group['events']))

    def refresh(self):
        self.events = self.store.load()
        self.groups = build_groups(self.events, self.std_recs,
                                   diagnose=False, diag_cache=self._diag_cache)
        self._update_stats()
        self._apply_filter()

    def _update_stats(self):
        total = len(self.events)
        codes = len({_code_of(e.get('snap') or {}) or _display_color(e.get('snap') or {})
                     for e in self.events})
        today = time.strftime('%Y-%m-%d')
        today_n = sum(1 for e in self.events if e.get('date') == today)
        open_codes = len({_code_of(e.get('snap') or {}) or _display_color(e.get('snap') or {})
                          for e in self.events if e.get('status') != 'processed'})
        self.stat_total._num.setText(f'{total:,}')
        self.stat_colors._num.setText(str(codes))
        self.stat_today._num.setText(str(today_n))
        self.stat_open._num.setText(str(open_codes))

    def _on_group_changed(self, current, previous):
        if current is None:
            return
        key = current.data(Qt.UserRole)
        self.current_group = next((g for g in self.groups if g['key'] == key), None)
        if not self.current_group:
            return
        g = self.current_group
        processed = all(e.get('status') == 'processed' for e in g['events'])
        self.detail_title.setText(g['title'])
        self.detail_badge.setText('已处理' if processed else '未处理')
        self.detail_badge.setStyleSheet(
            f'color:{SUCCESS if processed else WARN};'
            f'background:{SUCCESS_SOFT if processed else WARN_SOFT};'
            'border-radius:4px;padding:2px 7px;font-size:11px;')
        self.detail_sub.setText(
            f'{g["fabric_name"]} · {g["brand"]} · 查询 {g["count"]} 次 · 最近 {g["last"]}')
        self.mark_btn.setEnabled(not processed)
        self.body.setHtml(self._detail_html(g))
        self.body.verticalScrollBar().setValue(0)

    def _empty_html(self):
        return f'''<div style="padding:40px 20px;text-align:center;color:{MUTED};">
        <div style="font-size:28px;color:{SUCCESS};margin-bottom:8px;">✓</div>
        <div style="font-size:14px;font-weight:600;color:{TEXT};">当前没有查不到的色号</div>
        <div style="font-size:11px;margin-top:6px;">执行查询后，标准色集合没有标准色的色号会自动记录在这里。</div>
        </div>'''

    def _detail_html(self, g):
        rows = []
        for e in sorted(g['events'], key=lambda x: x.get('created_at') or '', reverse=True)[:30]:
            snap = e.get('snap') or {}
            rows.append(
                f'<tr>'
                f'<td style="padding:4px 8px 4px 0;color:{MUTED};font-size:11px;white-space:nowrap;">'
                f'{html.escape(str(e.get("created_at") or ""))}</td>'
                f'<td style="padding:4px 8px 4px 0;color:{TEXT};font-size:11px;">'
                f'{html.escape(_display_color(snap))}</td>'
                f'<td style="padding:4px 0;color:{MUTED};font-size:11px;">'
                f'{html.escape(str(snap.get("part") or "未标部位"))}</td>'
                f'</tr>')
        return f'''
        <div style="font-size:11px;color:{MUTED};margin:2px 0 8px;">
          记录口径：色号查不到时记一条；同一色号 + 面料品名 + 厂家每查一次累加一次。
        </div>
        <table style="border-collapse:collapse;width:100%;margin-bottom:14px;">
          <tr>
            <td style="padding:4px 8px 4px 0;color:{MUTED};font-size:11px;">色号</td>
            <td style="padding:4px 0;color:{TEXT};font-size:12px;font-weight:600;">{html.escape(g['title'])}</td>
          </tr>
          <tr>
            <td style="padding:4px 8px 4px 0;color:{MUTED};font-size:11px;">面料品名</td>
            <td style="padding:4px 0;color:{TEXT};font-size:12px;">{html.escape(g['fabric_name'])}</td>
          </tr>
          <tr>
            <td style="padding:4px 8px 4px 0;color:{MUTED};font-size:11px;">厂家</td>
            <td style="padding:4px 0;color:{TEXT};font-size:12px;">{html.escape(g['brand'])}</td>
          </tr>
          <tr>
            <td style="padding:4px 8px 4px 0;color:{MUTED};font-size:11px;">查询次数</td>
            <td style="padding:4px 0;color:{TEXT};font-size:12px;">{g['count']} 次</td>
          </tr>
          <tr>
            <td style="padding:4px 8px 4px 0;color:{MUTED};font-size:11px;">涉及颜色</td>
            <td style="padding:4px 0;color:{TEXT};font-size:12px;">
              {'、'.join(f'{k}({v})' for k, v in g['colors'].most_common())}</td>
          </tr>
        </table>
        <div style="font-size:11px;color:{MUTED};margin:4px 0;">最近查询记录</div>
        <table style="border-collapse:collapse;width:100%;">{''.join(rows)}</table>
        '''

    def mark_processed(self):
        if not self.current_group:
            return
        ids = [e.get('id') for e in self.current_group['events'] if e.get('id')]
        self.store.update_status(ids, 'processed')
        self.refresh()

    def clear_log(self):
        if not self.events:
            return
        ret = QtWidgets.QMessageBox.question(
            self, '清空缺失日志',
            '将删除本机全部缺失记录，不可恢复。建议先导出 CSV。确定清空？',
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No)
        if ret == QtWidgets.QMessageBox.Yes:
            self.store.clear()
            self.refresh()

    def export_csv(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, '导出查不到色号 CSV', '查不到色号审查.csv', 'CSV (*.csv)')
        if not path:
            return
        filtered = self._filtered_groups()
        try:
            with open(path, 'w', encoding='utf-8-sig', newline='') as f:
                w = csv.writer(f)
                w.writerow(['色号', '面料品名', '厂家', '查询次数', '最近查询', '涉及颜色'])
                for g in filtered:
                    w.writerow([
                        g['title'], g['fabric_name'], g['brand'], g['count'],
                        g['last'], '、'.join(f'{k}({v})' for k, v in g['colors'].most_common()),
                    ])
            QtWidgets.QMessageBox.information(self, '导出完成', f'已导出 {len(filtered)} 组记录：\n{path}')
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, '导出失败', str(exc))
