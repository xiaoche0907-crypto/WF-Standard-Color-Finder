# -*- coding: utf-8 -*-
"""双池独立召回（V4.2 Match Preview 2）。

问题：混池召回时，分表产品图记录凭「厂家/款号/颜色」命中抢占 12 个候选名额，
真正的标准色原图在召回阶段就被挤掉，后面怎么调阈值都救不回来。

方案：
- StandardColorPool（权威标准色池）：只放「测试表 + is_std + 有图」的记录，
  候选名额只在本池内部计算；本池是唯一可以自动勾选、唯一可以下载的池。
- AuxiliaryEvidencePool（辅助证据池）：其余记录，只用于厂家/面料/款号/别名补全
  与冲突证据，不占标准色名额，不提供下载。

同时支持本地「可信记录清单 / 错误图片排除清单」，不动公司源表：
  %LOCALAPPDATA%\\标准色查询助手_V4.1Preview\\std_pool_lists.json
  {"trusted_rids": [], "excluded_rids": [], "excluded_files": []}
"""
import json
import os
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .evidence import _compact, _std_forms
from .model import Evidence  # noqa: F401  (类型参考)
from .record_view import RecordView, build_views


def _app_data_dir() -> str:
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    name = os.environ.get('WF_APP_DATA_NAME') or '标准色查询助手_V4.1Preview'
    return os.path.join(base, name)


def lists_path() -> str:
    return os.path.join(_app_data_dir(), 'std_pool_lists.json')


def load_lists(path: str = '') -> Dict[str, list]:
    p = path or lists_path()
    data = {'trusted_rids': [], 'excluded_rids': [], 'excluded_files': []}
    try:
        with open(p, encoding='utf-8') as f:
            raw = json.load(f)
        for k in data:
            if isinstance(raw.get(k), list):
                data[k] = [str(x).strip() for x in raw[k] if str(x or '').strip()]
    except Exception:  # noqa: BLE001
        pass
    return data


def save_lists(data: Dict[str, list], path: str = '') -> str:
    p = path or lists_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    clean = {k: sorted({str(x).strip() for x in (data.get(k) or []) if str(x or '').strip()})
             for k in ('trusted_rids', 'excluded_rids', 'excluded_files')}
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    return p


def _has_image(rec: dict) -> bool:
    return bool(rec.get('image_url') or rec.get('path') or rec.get('thumb'))


def is_standard_record(rec: dict, lists: Optional[Dict[str, list]] = None) -> bool:
    """判定一条记录能否进入权威标准色池。"""
    lists = lists or {}
    rid = str(rec.get('rid') or '')
    if rid and rid in set(lists.get('excluded_rids') or []):
        return False
    fname = str(rec.get('fname') or rec.get('path') or rec.get('thumb') or '')
    if fname:
        base = os.path.basename(fname)
        if base and base in set(lists.get('excluded_files') or []):
            return False
    sheet = str(rec.get('sheet') or '')
    if sheet.startswith('测试表') and rec.get('is_std') and _has_image(rec):
        return True
    # 本地可信清单：允许把个别确认过的非测试表记录纳入标准色池（不改源表）
    if rid and rid in set(lists.get('trusted_rids') or []) and _has_image(rec):
        return True
    return False


class MatchPools:
    """一次性构建的双池，避免每条请求重复分池。"""

    def __init__(self, records: Sequence[dict], lists: Optional[Dict[str, list]] = None,
                 views: Optional[Sequence[RecordView]] = None):
        from .entities import EntityIndex
        ent = EntityIndex()
        self.lists = lists if lists is not None else load_lists()
        self.views = list(views) if views is not None else build_views(list(records))
        std_rids = {str(r.get('rid') or '') for r in (records or [])}
        self.std: List[RecordView] = []
        self.aux: List[RecordView] = []
        for v in self.views:
            rid = str(v.rec.get('rid') or '')
            if rid and rid in std_rids and is_standard_record(v.rec, self.lists):
                self.std.append(v)
            else:
                self.aux.append(v)
        self.std_by_form: Dict[str, List[RecordView]] = {}
        for v in self.std:
            for form in v.std_tokens:
                self.std_by_form.setdefault(form, []).append(v)
        self.aux_by_form: Dict[str, List[RecordView]] = {}
        for v in self.aux:
            for form in v.std_tokens:
                self.aux_by_form.setdefault(form, []).append(v)
        # 预先算好厂家/面料键，避免逐候选重复解析实体（1 万级请求下这步是主要开销）
        self._maker: Dict[str, Tuple[str, str]] = {}
        self._product: Dict[str, str] = {}
        for v in self.views:
            self._maker[v.rid] = (_manufacturer_id(v, ent), _compact(v.maker_root or v.maker or ''))
            self._product[v.rid] = _compact(v.product_norm or v.product or '')

    # ---------- 标准色身份查重（T3 安全复核用） ----------

    def identity_peers(self, view: RecordView, entities=None) -> List[RecordView]:
        """完整标准色池里，与本记录构成「同一身份」的其他记录。

        身份 = 厂家 + 面料 + 标准色号。同一厂家在**不同面料**里复用同一色号，
        属于不同身份，不算歧义（监工 P0 复核意见）；只有同厂家 + 同面料 +
        同色号出现两张卡，才判定身份不唯一。
        """
        peers: List[RecordView] = []
        seen = {view.rid}
        mine = self._maker.get(view.rid, ('', ''))
        my_product = self._product.get(view.rid, '')
        for form in (view.std_tokens or ()):
            for other in self.std_by_form.get(form, ())[:400]:
                if other.rid in seen:
                    continue
                theirs = self._maker.get(other.rid, ('', ''))
                same_maker = (mine[0] and theirs[0] and mine[0] == theirs[0]) or \
                             (mine[1] and theirs[1] and mine[1] == theirs[1])
                if not same_maker:
                    continue
                other_product = self._product.get(other.rid, '')
                if my_product and other_product and \
                        not (my_product in other_product or other_product in my_product):
                    # 同厂家不同面料：不同身份
                    continue
                seen.add(other.rid)
                peers.append(other)
        return peers

    def aux_same_identity(self, view: RecordView, entities=None, limit: int = 300) -> List[RecordView]:
        """辅助池里与标准卡同厂家、同色号、面料相近但颜色不同的记录。"""
        out: List[RecordView] = []
        mine = self._product.get(view.rid, '')
        for form in (view.std_tokens or ()):
            for other in self.aux_by_form.get(form, ())[:limit]:
                if not (other.colors or []):
                    continue
                a = self._maker.get(view.rid, ('', ''))
                b = self._maker.get(other.rid, ('', ''))
                same = (a[0] and b[0] and a[0] == b[0]) or (a[1] and b[1] and a[1] == b[1])
                if not same:
                    continue
                pb = self._product.get(other.rid, '')
                if mine and pb and not (mine in pb or pb in mine):
                    continue
                out.append(other)
                if len(out) >= 3:
                    return out
        return out


def _manufacturer_id(view: RecordView, entities):
    try:
        rid, _ = entities.resolve_manufacturer(view.maker or '')
        return rid or ''
    except Exception:  # noqa: BLE001
        return ''


def _same_maker(a: RecordView, b: RecordView, entities) -> bool:
    ia, ib = _manufacturer_id(a, entities), _manufacturer_id(b, entities)
    if ia and ib:
        return ia == ib
    ka = _compact(a.maker_root or a.maker or '')
    kb = _compact(b.maker_root or b.maker or '')
    return bool(ka) and ka == kb


def _fabric_compatible(a: RecordView, b: RecordView) -> bool:
    pa = _compact(a.product_norm or a.product or '')
    pb = _compact(b.product_norm or b.product or '')
    if not pa or not pb:
        return True
    return pa in pb or pb in pa


_SEP_RE = re.compile(r'[\s_\-—–·,，。.;；:：/\\]+')


def recall_std(req, pools: MatchPools, entities, limit: int = 12) -> List[Tuple[RecordView, List[str]]]:
    """只在标准色池内召回；名额不跨池共享。"""
    from .recall import _paths, _req_text

    req_terms = set()
    try:
        from .compat import core
        req_terms = {_compact(t) for t in core._fabric_terms(getattr(req, 'fabric', '') or '') if t}
    except Exception:  # noqa: BLE001
        req_terms = set()
    std = str(getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '')
    forms = _std_forms(std)
    req_code = _compact(getattr(req, 'code', '') or '')
    target = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '')
    try:
        from .compat import core
        req_root = _compact(core._brand_root(_req_text(req))) if _req_text(req) else ''
    except Exception:  # noqa: BLE001
        req_root = _compact(_req_text(req))

    # 先用标准色号做倒排，避免整池扫描；无色号时才退回全池。
    pool: Iterable[RecordView] = pools.std
    if forms:
        hit = {}
        for f in forms:
            for v in pools.std_by_form.get(f, ()):
                hit[v.rid] = v
        pool = list(hit.values()) if hit else pools.std

    out = []
    for view in pool:
        paths = _paths(req, view, entities, req_terms, forms, req_code, req_root, target)
        if not paths:
            if forms and _same_maker(view, _DummyRoot(req_root), entities):
                paths = ['std_code']
            else:
                continue
        out.append((view, paths))
    strength = {'std_code': 10, 'product_code': 5, 'manufacturer': 2, 'color': 3, 'fabric_alias': 3}
    out.sort(key=lambda x: (-sum(strength.get(p, 0) for p in x[1]), x[0].rid))
    return out[:limit]


class _DummyRoot:
    """给 _same_maker 用的轻量替身：只带厂家根词。"""

    def __init__(self, root: str):
        self.maker_root = root or ''
        self.maker = root or ''
        self.rid = '__req__'
        self.product_norm = ''
        self.product = ''
        self.colors = []


def aux_conflict_codes(view: RecordView, target: str, entities, pools: MatchPools) -> List[str]:
    """辅助池冲突证据：同厂家同色号，但辅助池记录里有与请求明显不同的颜色。"""
    codes: List[str] = []
    if not target:
        return codes
    try:
        from .compat import core
    except Exception:  # noqa: BLE001
        return codes
    for other in pools.aux_same_identity(view, entities):
        best = 0
        for c in other.colors or ():
            try:
                best = max(best, int(core.color_similarity(target, c)))
            except Exception:  # noqa: BLE001
                pass
        if best and best < 90:
            codes.append('aux_same_identity_diff_color')
            break
    return codes