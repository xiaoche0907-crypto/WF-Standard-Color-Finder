# -*- coding: utf-8 -*-
"""WF Matching Engine 2.0 主入口：召回 → 证据 → 排序 → 自动勾选决策。

本模块默认只读、离线；不会修改 records，不读取图片，不写生产审查库。
"""
import time
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence

from .entities import EntityIndex
from .compat import core
from .auto_select import decide_auto
from .evidence import analyze_candidate
from .model import CandidateDecision, RequestDecision
from .policy_v42 import Policy42Config, decide_v42
from .pools import MatchPools, aux_conflict_codes, recall_std
from .recall import recall_candidates
from .record_view import build_views


@dataclass(frozen=True)
class EngineConfig:
    max_candidates: int = 12
    # 精确层和已审核别名层才允许自动勾选；相似层始终不自动。
    allow_similar_auto: bool = False
    # 多个 exact 候选同时存在时默认拒绝自动选择，避免“第一个就是对的”假设。
    allow_ambiguous_exact_auto: bool = False
    # 字段缺失补偿默认关闭：只有开发集人工确认后，才允许“唯一身份且颜色缺失”自动。
    allow_color_missing_identity_auto: bool = False
    # 选择决策层版本：'v4' 为 Preview 4 行为，'v42' 走 policy_v42 的分层放行。
    policy: str = 'v4'
    policy42: Policy42Config = Policy42Config()
    # 双池独立召回：标准色池单独占候选名额，辅助池只提供证据，不参与自动勾选。
    dual_pool: bool = False
    # 标准色池内部候选上限（与 max_candidates 分开，避免被混池截断）
    std_pool_limit: int = 12


_CONFLICT_PRIORITY = (
    'same_code_diff_color',
    'manufacturer_conflict',
    'fabric_conflict',
    'code_conflict',
    'std_code_conflict',
    'pattern_conflict',
    'source_unreliable',
)


def _target(req) -> str:
    return str(getattr(req, 'target', '') or getattr(req, 'color', '') or '').strip()


def _score(ev) -> int:
    s = 0
    if ev.manufacturer_status == 'exact':
        s += 40
    elif ev.manufacturer_status == 'alias':
        s += 25
    if ev.fabric_status == 'exact':
        s += 50
    elif ev.fabric_status == 'alias':
        s += 30
    if ev.product_status == 'exact':
        s += 55
    if ev.std_code_status == 'exact':
        s += 60
    if ev.color_status == 'exact':
        s += 80
    elif ev.color_status == 'alias':
        s += 60
    elif ev.color_status == 'similar':
        s += min(50, max(20, ev.color_score // 2))
    elif ev.color_status == 'missing':
        s += 5
    if ev.pattern_status == 'exact':
        s += 8
    if ev.source_status == 'reliable':
        s += 10
    if ev.conflict_codes:
        s -= 80
    return max(0, min(300, int(s)))


def _conflict_status(ev) -> str:
    for code in _CONFLICT_PRIORITY:
        if code in ev.conflict_codes:
            return code
    return ''


def _candidate_status(ev) -> str:
    conflict = _conflict_status(ev)
    if conflict:
        return conflict
    base_exact = (
        ev.manufacturer_status == 'exact'
        and ev.fabric_status == 'exact'
        and ev.product_status == 'exact'
        and ev.std_code_status == 'exact'
        and ev.pattern_status == 'exact'
        and ev.source_status == 'reliable'
    )
    if base_exact and ev.color_status == 'exact':
        return 'exact_match'
    if base_exact and ev.color_status == 'missing':
        # 厂家、面料、款号、标准色号、花型、来源均已精确，仅颜色名缺失；
        # 这是候选证据，不等于自动放行，必须交人工确认规则。
        return 'color_missing_identity_candidate'
    if base_exact and ev.color_status == 'alias':
        return 'approved_alias_match'
    if base_exact and ev.color_status == 'similar':
        return 'similar_candidate'
    if ev.color_status == 'missing':
        return 'single_candidate_insufficient'
    if ev.color_status == 'similar':
        return 'similar_candidate'
    return 'single_candidate_insufficient'


def _candidate_reasons(status: str, ev) -> List[str]:
    reasons = []
    if status in ('exact_match', 'approved_alias_match'):
        return reasons
    for code in ev.conflict_codes:
        if code not in reasons:
            reasons.append(code)
    if ev.color_status == 'missing':
        reasons.append('candidate_color_missing_identity')
    elif ev.color_status == 'similar':
        reasons.append('color_similar_only')
    elif ev.color_status == 'conflict':
        reasons.append('color_conflict')
    if ev.fabric_status in ('unknown', 'missing'):
        reasons.append('fabric_unverified')
    if ev.manufacturer_status in ('unknown', 'missing'):
        reasons.append('manufacturer_unverified')
    if ev.product_status in ('unknown', 'missing'):
        reasons.append('product_unverified')
    if ev.std_code_status in ('unknown', 'missing'):
        reasons.append('std_code_unverified')
    if ev.pattern_status == 'unknown':
        reasons.append('pattern_unverified')
    if ev.source_status != 'reliable':
        reasons.append('source_unverified')
    return reasons


def _is_auto_exact(status: str) -> bool:
    return status in ('exact_match', 'approved_alias_match')


def evaluate_request(req, records: Sequence[dict],
                     category: str = '', snapshot_version: str = '',
                     entities: Optional[EntityIndex] = None,
                     config: Optional[EngineConfig] = None,
                     record_views=None, pools=None, ) -> RequestDecision:
    cfg = config or EngineConfig()
    ent = entities or EntityIndex()
    t0 = time.perf_counter()
    pool = list(records or [])
    views = record_views if record_views is not None else build_views(pool)
    if getattr(cfg, 'dual_pool', False):
        if pools is None:
            pools = MatchPools(pool, views=views)
        recalled = recall_std(req, pools, ent, limit=max(4, cfg.std_pool_limit))
    else:
        recalled = recall_candidates(req, views, ent, limit=max(20, cfg.max_candidates * 2))
    req_terms = set()
    try:
        req_terms = {str(t).strip() for t in core._fabric_terms(getattr(req, 'fabric', '') or '') if t}
    except Exception:
        req_terms = set()
    candidates: List[CandidateDecision] = []
    view_by_rid = {v.rid: v for v in views} if getattr(cfg, 'dual_pool', False) else {}
    target = _target(req)
    for view, paths in recalled:
        ev = analyze_candidate(req, view.rec, ent, view=view, req_fabric_terms=req_terms)
        status = _candidate_status(ev)
        peers = 0
        aux_codes: List[str] = []
        if getattr(cfg, 'dual_pool', False) and pools is not None and ev.standard_source:
            peer_views = pools.identity_peers(view, ent)
            peers = len(peer_views)
            # 同厂家同面料同色号的多张卡：若颜色文本互斥，才是真实冲突；
            # 颜色都缺失或完全一致，说明只是同一张卡的多张图片。
            if view.colors_norm:
                if any(p.colors_norm and not (p.colors_norm & view.colors_norm)
                       for p in peer_views):
                    peers_conflict = True
                else:
                    peers_conflict = False
            else:
                peers_conflict = any(p.colors_norm for p in peer_views)
            aux_codes = aux_conflict_codes(view, target, ent, pools)
            if peers_conflict:
                aux_codes.append('identity_peer_color_conflict')
        candidates.append(CandidateDecision(
            rid=view.rid,
            record=view.rec,
            score=_score(ev),
            evidence=ev,
            status=status,
            auto_eligible=status in ('exact_match', 'approved_alias_match'),
            reject_reasons=_candidate_reasons(status, ev),
            recall_paths=list(paths),
            identity_peer_count=peers,
            aux_conflict_codes=tuple(aux_codes),
        ))
    # 稳定排序：证据分降序，rid 升序；绝不使用随机或字典顺序。
    candidates.sort(key=lambda c: (-c.score, c.rid))
    candidates = candidates[:cfg.max_candidates]

    reason_codes: List[str] = []
    decision_reason = ''
    selected_rid = ''
    auto_selected = False
    if not candidates:
        if not pool:
            status = 'coverage_gap'
            decision_reason = 'no_records_in_category'
        else:
            status = 'no_card'
            decision_reason = 'no_candidate_with_any_evidence'
    else:
        auto = decide_v42(candidates, cfg, req=req) if getattr(cfg, 'policy', 'v4') == 'v42' \
            else decide_auto(candidates, cfg)
        status = auto.status
        selected_rid = auto.selected_rid
        auto_selected = auto.auto_selected
        decision_reason = auto.decision_reason
        for code in auto.reason_codes:
            if code not in reason_codes:
                reason_codes.append(code)
    if status in ('exact_match', 'approved_alias_match', 'color_missing_identity_match'):
        reason_codes = []
    elif not reason_codes:
        reason_codes = _candidate_reasons(status, candidates[0].evidence) if candidates else [status]
    elapsed = (time.perf_counter() - t0) * 1000
    return RequestDecision(
        request_id=str(getattr(req, 'request_id', '') or ''),
        raw=str(getattr(req, 'raw', '') or ''),
        product_id=str(getattr(req, 'product_id', '') or ''),
        category=str(category or getattr(req, 'cat', '') or ''),
        color_name=str(getattr(req, 'color', '') or ''),
        target=_target(req),
        manufacturer_text=str(getattr(req, 'brand', '') or getattr(req, 'vendor', '') or ''),
        fabric_text=str(getattr(req, 'fabric', '') or ''),
        code=str(getattr(req, 'code', '') or ''),
        std_code=str(getattr(req, 'std_code', '') or getattr(req, 'seq', '') or ''),
        pattern_type='pattern' if any(
            w in (str(getattr(req, 'fabric', '') or '') + str(getattr(req, 'color', '') or ''))
            for w in ('印花', '条纹', '格子', '波点', '菱')
        ) else 'solid',
        status=status,
        decision_reason=decision_reason,
        selected_rid=selected_rid,
        auto_selected=auto_selected,
        candidates=candidates,
        reason_codes=reason_codes,
        snapshot_version=snapshot_version,
        elapsed_ms=elapsed,
    )


def evaluate_requests(items: Iterable, records: Sequence[dict],
                      snapshot_version: str = '',
                      entities: Optional[EntityIndex] = None,
                      config: Optional[EngineConfig] = None) -> List[RequestDecision]:
    """items 可以是 req 列表，也可以是 (req, category) 列表。"""
    ent = entities or EntityIndex()
    out = []
    for item in items:
        if isinstance(item, (tuple, list)) and len(item) == 2:
            req, cat = item
        else:
            req, cat = item, ''
        out.append(evaluate_request(req, records, category=cat,
                                    snapshot_version=snapshot_version,
                                    entities=ent, config=config))
    return out
