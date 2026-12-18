# -*- coding: utf-8 -*-
"""候选召回层：按类别分池，分别以标准色号/款号/品名/颜色/厂家为入口。

只负责“把可能相关的记录拉到台面上”，不做最终判定，也不因候选数量少而提高可信度。
使用一次性预计算的 RecordView，避免每条请求重复提取字段。
"""
import re
from typing import Iterable, List, Sequence, Tuple

from .compat import core
from .evidence import _compact, _std_forms
from .record_view import RecordView


def _pool_for(req, views: Sequence[RecordView]) -> List[RecordView]:
    cat = str(getattr(req, 'cat', '') or '').strip()
    if cat:
        return [v for v in views if v.cat == cat]
    return list(views)


def _req_text(req) -> str:
    return str(getattr(req, 'brand', '') or getattr(req, 'vendor', '') or '')


def _manufacturer_related(req, view: RecordView, entities, req_root: str = '') -> bool:
    req_text = _req_text(req)
    if not req_text or not view.maker:
        return False
    req_id, _ = entities.resolve_manufacturer(req_text)
    rec_id, _ = entities.resolve_manufacturer(view.maker)
    if req_id and rec_id and req_id == rec_id:
        return True
    return bool(req_root and req_root == view.maker_root)


def _color_best(req, view: RecordView, target: str = '') -> int:
    target = target or str(getattr(req, 'target', '') or getattr(req, 'color', '') or '')
    if not target or not view.colors:
        return 0
    best = 0
    for c in view.colors:
        try:
            best = max(best, int(core.color_similarity(target, c)))
        except Exception:
            pass
    return best


def _paths(req, view: RecordView, entities, req_terms: set,
           std_forms: set = frozenset(), req_code: str = '',
           req_root: str = '', target: str = '') -> List[str]:
    paths = []
    if std_forms and std_forms & view.std_tokens:
        paths.append('std_code')
    if req_code and (req_code in view.codes_norm or req_code in view.product_norm or req_code in view.text_norm):
        paths.append('product_code')
    related = _manufacturer_related(req, view, entities, req_root)
    if related:
        paths.append('manufacturer')
    # 颜色只用于同厂家/同款号的召回，避免跨厂家整表比色。
    if related or 'product_code' in paths:
        if _color_best(req, view, target) >= 90:
            paths.append('color')
    if req_terms and view.fabric_terms and set(req_terms) & set(view.fabric_terms):
        paths.append('fabric_alias')
    return paths


def recall_candidates(req, views: Sequence[RecordView], entities,
                      limit: int = 12) -> List[Tuple[RecordView, List[str]]]:
    """返回按稳定规则粗排后的候选视图和召回路径。"""
    pool = _pool_for(req, views)
    req_terms = set()
    try:
        req_terms = {_compact(t) for t in core._fabric_terms(getattr(req, 'fabric', '') or '') if t}
    except Exception:
        req_terms = set()
    std = str(getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '')
    std_forms = _std_forms(std)
    req_code = _compact(getattr(req, 'code', ''))
    target = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '')
    try:
        req_root = _compact(core._brand_root(_req_text(req))) if _req_text(req) else ''
    except Exception:
        req_root = _compact(_req_text(req))
    out = []
    for view in pool:
        paths = _paths(req, view, entities, req_terms, std_forms, req_code, req_root, target)
        if not paths:
            # 同色号 + 同厂家但款号/品名不同，保留为诊断候选，不静默丢掉。
            if std_forms and _manufacturer_related(req, view, entities, req_root):
                paths = ['std_code']
            else:
                continue
        out.append((view, paths))
        if len(out) > 400:
            # 防止异常请求把整张表拉入内存；正常快照不会触发。
            break
    # 先按路径强度粗排，再由 engine 用逐项证据和稳定 rid 排序。
    strength = {'std_code': 10, 'product_code': 5, 'manufacturer': 2,
                'color': 3, 'fabric_alias': 3}
    out.sort(key=lambda x: (-sum(strength.get(p, 0) for p in x[1]), x[0].rid))
    return out[:limit]
