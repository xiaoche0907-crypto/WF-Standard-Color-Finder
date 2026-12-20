# -*- coding: utf-8 -*-
"""V4 匹配引擎的 Qt 适配层（最小接入，不改 UI 结构）。

输入 core.Request 列表与 dd/共享盘记录，输出现有 ResultsTable 需要的：
    {'req': req, 'cands': [(score, record), ...], ...}
额外字段只用于自动勾选与详情诊断，不改变原结果结构。
"""
from typing import Iterable, List, Sequence

from .engine import EngineConfig, evaluate_request
from .entities import EntityIndex
from .record_view import build_views


def run_v2_requests(reqs: Iterable, records: Sequence[dict],
                    snapshot_version: str = '',
                    config: EngineConfig = None) -> List[dict]:
    """一次性构建 RecordView，再逐请求判定；只读，不写库、不下载图片。"""
    req_list = list(reqs or [])
    pool = list(records or [])
    cfg = config or EngineConfig()
    views = build_views(pool)
    entities = EntityIndex()
    pools = None
    if getattr(cfg, 'dual_pool', False):
        from .pools import MatchPools
        pools = MatchPools(pool, views=views)
    out: List[dict] = []
    for req in req_list:
        decision = evaluate_request(
            req, pool, category=str(getattr(req, 'cat', '') or ''),
            snapshot_version=snapshot_version,
            entities=entities, config=cfg, record_views=views, pools=pools,
        )
        by_rid = {c.rid: c for c in decision.candidates}
        ordered = list(decision.candidates)
        selected = by_rid.get(decision.selected_rid)
        if selected is not None:
            ordered = [selected] + [c for c in ordered if c.rid != selected.rid]
        out.append({
            'req': req,
            'cands': [(c.score, c.record) for c in ordered],
            'engine': 'v2',
            'v2_status': decision.status,
            'v2_decision_reason': decision.decision_reason,
            'v2_reason_codes': list(decision.reason_codes),
            'v2_selected_rid': decision.selected_rid,
            'v2_auto_selected': bool(decision.auto_selected),
            'v2_candidate_count': len(decision.candidates),
            'v2_elapsed_ms': decision.elapsed_ms,
        })
    return out
