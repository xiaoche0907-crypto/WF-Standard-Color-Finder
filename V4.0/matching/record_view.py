# -*- coding: utf-8 -*-
"""一次性预计算的只读记录视图，避免每次请求重复跑正则和字段提取。"""
import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Set

from .compat import core
from .evidence import _compact, _record_colors, _record_text


def _norm_color_set(colors: Sequence[str]) -> Set[str]:
    out = set()
    for c in colors:
        try:
            v = core.norm_color(c)
        except Exception:
            v = str(c or '').strip()
        if v:
            out.add(v)
    return out


@dataclass(frozen=True)
class RecordView:
    rec: dict
    rid: str
    cat: str
    code_norm: str
    codes_norm: Set[str]
    std_tokens: Set[str]
    product: str
    product_norm: str
    text_norm: str
    maker: str
    maker_norm: str
    maker_root: str
    colors: tuple
    colors_norm: Set[str]
    fabric_terms: Set[str]
    is_test: bool
    is_std: bool
    image_url: str
    source_reliable: bool
    is_pattern: bool


def build_views(records: Sequence[dict]) -> List[RecordView]:
    views = []
    for rec in records or []:
        rid = str(rec.get('rid') or '')
        cat = str(rec.get('cat') or '')
        code_norm = _compact(rec.get('code'))
        codes = {code_norm} if code_norm else set()
        for c in rec.get('codes') or []:
            c = _compact(c)
            if c:
                codes.add(c)
        # 标准色号的结构化来源只取 code/codes，避免把备注里的同数字当标准卡。
        std_tokens = set(codes)
        for token in list(std_tokens):
            m = re.fullmatch(r'(\d+)(?:号花|号|#)', token)
            if m:
                std_tokens.add(m.group(1))
        product = core.record_fabric_name(rec)
        product_norm = _compact(product)
        text_norm = _compact(_record_text(rec))
        maker = str(core.record_maker(rec) or rec.get('manufacturer') or '')
        maker_norm = _compact(maker)
        try:
            maker_root = _compact(core._brand_root(maker))
        except Exception:
            maker_root = maker_norm
        colors = tuple(_record_colors(rec))
        terms = set()
        try:
            terms = {_compact(t) for t in core._fabric_terms(product or _record_text(rec)) if t}
        except Exception:
            terms = set()
        is_test = str(rec.get('sheet') or '').startswith('测试表')
        is_std = bool(rec.get('is_std'))
        image_url = str(rec.get('image_url') or '')
        source_reliable = bool(is_test and is_std and image_url)
        is_pattern = any(w in text_norm for w in ('印花', '条纹', '格子', '波点', '菱'))
        views.append(RecordView(
            rec=rec,
            rid=rid,
            cat=cat,
            code_norm=code_norm,
            codes_norm=codes,
            std_tokens=std_tokens,
            product=product,
            product_norm=product_norm,
            text_norm=text_norm,
            maker=maker,
            maker_norm=maker_norm,
            maker_root=maker_root,
            colors=colors,
            colors_norm=_norm_color_set(colors),
            fabric_terms=terms,
            is_test=is_test,
            is_std=is_std,
            image_url=image_url,
            source_reliable=source_reliable,
            is_pattern=is_pattern,
        ))
    return views
