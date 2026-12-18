# -*- coding: utf-8 -*-
"""逐候选证据判定：只回答“这条记录有什么证据、是否有硬冲突”，不做自动放行。"""
import re
from typing import Iterable, List, Tuple

from .compat import core
from .model import Evidence


_PATTERN_WORDS = tuple(getattr(core, 'PATTERN_WORDS', ()) or ())


def _n(s) -> str:
    return str(s or '').strip()


def _compact(s) -> str:
    return re.sub(r'[\s_\-—–·,，。.;；:：/\\]+', '', _n(s)).upper()


def _record_text(rec: dict) -> str:
    fields = [
        rec.get('code'), rec.get('fabric_name'), rec.get('fabric_note'),
        rec.get('fabric'), rec.get('text'), rec.get('fname'), rec.get('folder'),
    ]
    fields += list(rec.get('codes') or [])
    return ' '.join(_n(v) for v in fields if v)


def _record_colors(rec: dict, include_hints: bool = False) -> List[str]:
    colors = []
    for c in [rec.get('color')] + list(rec.get('colors') or []) + [rec.get('pic_color')]:
        c = _n(c)
        if c and c not in colors:
            colors.append(c)
    if include_hints and not colors:
        try:
            for c in core._note_color_hints(rec) or []:
                c = _n(c)
                if c and c not in colors:
                    colors.append(c)
        except Exception:
            pass
    return colors


def _pattern_flags(req, rec: dict, view=None) -> Tuple[bool, bool, bool]:
    """返回 (request_is_pattern, record_is_pattern, pattern_known)。"""
    req_text = _n(getattr(req, 'fabric', '')) + _n(getattr(req, 'color', '')) + _n(getattr(req, 'inner', ''))
    req_pattern = bool(getattr(req, 'is_print', False) or getattr(req, 'is_stripe', False)
                       or any(w in req_text for w in _PATTERN_WORDS))
    rec_text = view.text_norm if view is not None else _compact(_record_text(rec))
    rec_pattern = bool(view.is_pattern) if view is not None else any(w in rec_text for w in _PATTERN_WORDS)
    rec_known = bool(rec_text.strip()) and rec_text.strip().lower() not in ('image.png', 'image.jpg', 'image.jpeg')
    return req_pattern, rec_pattern, rec_known


def _pattern_status(req, rec: dict, view=None) -> Tuple[str, List[str]]:
    req_pattern, rec_pattern, rec_known = _pattern_flags(req, rec, view)
    if req_pattern and rec_pattern:
        req_words = {w for w in _PATTERN_WORDS if w in (_n(getattr(req, 'fabric', '')) + _n(getattr(req, 'color', '')) + _n(getattr(req, 'inner', '')))}
        rec_words = {w for w in _PATTERN_WORDS if w in (view.text_norm if view is not None else _compact(_record_text(rec)))}
        if req_words and rec_words and not (req_words & rec_words):
            return 'conflict', ['pattern_conflict']
        return 'exact', []
    if req_pattern and not rec_pattern:
        # 记录没有花型文本，不能证明是纯色，也不能证明是同一花型。
        return ('conflict', ['pattern_conflict']) if rec_known else ('unknown', [])
    if rec_pattern and not req_pattern:
        return 'conflict', ['pattern_conflict']
    return 'exact', []


def _req_manufacturer_text(req) -> str:
    """订单里的 manufacturer 字段偶尔是“大身口袋”这类部位名；
    优先使用解析后的 brand，只有 brand 缺失时才退回 vendor。"""
    return _n(getattr(req, 'brand', '')) or _n(getattr(req, 'vendor', ''))


def _manufacturer_status(req, rec: dict, entities, view=None) -> Tuple[str, str, List[str]]:
    req_text = _req_manufacturer_text(req)
    rec_text = _n(view.maker if view is not None else (core.record_maker(rec) or rec.get('manufacturer') or ''))
    if not req_text:
        return 'missing', '', []
    if not rec_text:
        return 'unknown', '', []
    req_id, req_status = entities.resolve_manufacturer(req_text)
    rec_id, rec_status = entities.resolve_manufacturer(rec_text)
    if req_id and rec_id and req_id == rec_id:
        return 'exact', req_id, []
    # 未登记或登记不全时，只接受规范化后完全相等，绝不接受模糊相似。
    if _compact(req_text) == _compact(rec_text):
        return 'exact', req_id or rec_id, []
    try:
        req_root = _compact(core._brand_root(req_text))
        rec_root = view.maker_root if view is not None else _compact(core._brand_root(rec_text))
    except Exception:
        req_root = _compact(req_text)
        rec_root = _compact(rec_text)
    if req_root and req_root == rec_root:
        return 'exact', req_id or rec_id, []
    if req_id and rec_id and req_id != rec_id:
        return 'conflict', req_id, ['manufacturer_conflict']
    return 'conflict', req_id or rec_id, ['manufacturer_conflict']


def _fabric_status(req, rec: dict, entities, manufacturer_id: str,
                   req_terms: Iterable[str] = (), view=None) -> Tuple[str, str, List[str]]:
    req_code = _compact(getattr(req, 'code', ''))
    req_fabric = _n(getattr(req, 'fabric', ''))
    rec_product = view.product_norm if view is not None else _compact(core.record_fabric_name(rec))
    rec_text = view.text_norm if view is not None else _compact(_record_text(rec))
    if not req_code and not req_fabric:
        return 'missing', '', []
    if not rec_product and not rec_text:
        return 'unknown', '', []
    # 厂商+面料 code 的实体精确命中。
    fab_id, fab_status = entities.resolve_fabric(req_fabric, manufacturer_id)
    rec_fab_id, rec_fab_status = entities.resolve_fabric(view.product if view is not None else core.record_fabric_name(rec),
                                                        manufacturer_id)
    if fab_id and rec_fab_id and fab_id == rec_fab_id:
        return 'exact', fab_id, []
    # 款号/品名在记录结构化字段或备注中精确出现。
    if req_code and req_code in rec_text:
        return 'exact', fab_id, []
    if req_code and rec_product and (req_code == rec_product or req_code in rec_product or rec_product in req_code):
        return 'exact', fab_id, []
    # 已登记/已审核的面料别名；不把旧启发式模糊匹配当作 exact。
    if req_terms:
        rec_terms = view.fabric_terms if view is not None else set()
        if rec_terms and set(req_terms) & set(rec_terms):
            return 'alias', fab_id, []
    if req_code and rec_product and req_code != rec_product:
        return 'conflict', fab_id, ['fabric_conflict']
    if req_code and rec_text and req_code not in rec_text:
        return 'conflict', fab_id, ['fabric_conflict']
    return 'unknown', fab_id, []


def _std_forms(std: str) -> set:
    """标准色号的严格形式。

    只允许 E 前缀与纯数字之间的书写差异（E601 / 601），
    不再使用 core._seq_forms 的“去掉首尾字母”规则：
    34A 与 34、A9547 与 9547 属于不同色号，不能互相冒充。
    """
    s = _compact(std)
    if not s:
        return set()
    forms = {s}
    if s.isdigit() and len(s) >= 3:
        forms.add('E' + s)
    elif s.startswith('E') and s[1:].isdigit():
        forms.add(s[1:])
    return forms


def _code_statuses(req, rec: dict, view=None) -> Tuple[str, str, str, List[str]]:
    req_code = _compact(getattr(req, 'code', ''))
    std = _n(getattr(req, 'std_code', '') or getattr(req, 'seq', ''))
    rec_struct = view.codes_norm | ({view.product_norm} if view.product_norm else set()) if view is not None \
        else {_compact(v) for v in ([rec.get('code'), core.record_fabric_name(rec)] + list(rec.get('codes') or [])) if v}
    rec_text = view.text_norm if view is not None else _compact(_record_text(rec))
    if not req_code:
        code_status = 'missing'
    elif req_code in rec_struct or (rec_text and req_code in rec_text):
        code_status = 'exact'
    else:
        code_status = 'conflict'
    if not std:
        return code_status, 'missing', 'missing', (['code_missing'] if code_status == 'missing' else [])
    forms = _std_forms(std)
    rec_std = view.std_tokens if view is not None else {_compact(v) for v in ([rec.get('code')] + list(rec.get('codes') or [])) if v}
    std_exact = bool(forms & rec_std)
    std_status = 'exact' if std_exact else 'conflict'
    conflicts = []
    if code_status == 'conflict':
        conflicts.append('code_conflict')
    if std_status == 'conflict':
        conflicts.append('std_code_conflict')
    return code_status, std_status, code_status, conflicts


def _color_norm(s) -> str:
    s = _compact(s)
    if len(s) > 1 and s.endswith('色'):
        s = s[:-1]
    return s


def _color_status(req, rec: dict, entities, view=None) -> Tuple[str, int, List[str]]:
    target = _n(getattr(req, 'target', '')) or _n(getattr(req, 'color', ''))
    if not target:
        return 'missing', 0, ['color_missing']
    colors = list(view.colors) if view is not None else _record_colors(rec)
    if not colors:
        return 'missing', 0, ['color_missing']
    best = 0
    best_exact = False
    approved = False
    target_norm = _color_norm(target)
    for c in colors:
        try:
            score = int(core.color_similarity(target, c))
        except Exception:
            score = 0
        best = max(best, score)
        # 精确层只接受字面一致（允许“浅蓝/浅蓝色”这类统一后缀）。
        if target_norm and target_norm == _color_norm(c):
            best_exact = True
        if entities.color_is_approved_alias(target, c) or entities.color_is_approved_alias(c, target):
            approved = True
    if approved:
        return 'alias', max(best, 100), []
    if best_exact:
        return 'exact', best, []
    if best >= 90:
        return 'similar', best, ['color_similar_only']
    return 'conflict', best, ['same_code_diff_color']


def _source_status(rec: dict, view=None) -> Tuple[str, bool]:
    is_test = view.is_test if view is not None else str(rec.get('sheet') or '').startswith('测试表')
    is_std = view.is_std if view is not None else bool(rec.get('is_std'))
    # Qt 生产记录常只有 thumb/path（钉钉懒下载），没有 image_url；
    # 只要本地已有图片资产，就按可靠来源处理，不再把可用标准卡判成不可靠。
    image = _n(view.image_url if view is not None else rec.get('image_url'))
    if not image:
        image = _n(rec.get('path')) or _n(rec.get('thumb'))
    if is_test and is_std and image:
        return 'reliable', True
    if is_test and is_std and not image:
        return 'unreliable', True
    if is_test:
        return 'unknown', False
    return 'unknown', False


def analyze_candidate(req, rec: dict, entities, view=None,
                      req_fabric_terms: Iterable[str] = ()) -> Evidence:
    """逐项判定一条候选；不读取图片、不写回记录。"""
    manufacturer_status, manufacturer_id, m_conflicts = _manufacturer_status(req, rec, entities, view)
    fabric_status, fabric_id, f_conflicts = _fabric_status(
        req, rec, entities, manufacturer_id, req_fabric_terms, view)
    code_status, std_status, product_status, c_conflicts = _code_statuses(req, rec, view)
    color_status, color_score, color_conflicts = _color_status(req, rec, entities, view)
    pattern_status, pattern_conflicts = _pattern_status(req, rec, view)
    source_status, standard_source = _source_status(rec, view)
    conflicts = []
    for x in (m_conflicts + f_conflicts + c_conflicts + color_conflicts + pattern_conflicts):
        if x not in conflicts:
            conflicts.append(x)
    if source_status == 'unreliable':
        conflicts.append('source_unreliable')
    notes = []
    if color_status == 'missing':
        notes.append('record_color_missing')
    if pattern_status == 'unknown':
        notes.append('pattern_unverified')
    if source_status == 'unknown':
        notes.append('source_unverified')
    return Evidence(
        manufacturer_status=manufacturer_status,
        fabric_status=fabric_status,
        product_status=product_status,
        code_status=code_status,
        std_code_status=std_status,
        color_status=color_status,
        pattern_status=pattern_status,
        source_status=source_status,
        standard_source=standard_source,
        manufacturer_id=manufacturer_id,
        fabric_id=fabric_id,
        color_score=color_score,
        conflict_codes=tuple(conflicts),
        notes=tuple(notes),
    )
