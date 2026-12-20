# -*- coding: utf-8 -*-
"""V4.2 选择决策层：把「召回 / 身份校验 / 排序 / 选择」拆成四段。

设计目标（对应监工 P3）：
- 吸收 V3.8.28 的召回能力，但不恢复旧版「分数够高就自动」的规则；
- 保留 V4 的硬冲突守卫（同码异色、厂家/面料/款号/标准色号冲突、来源不可靠）；
- 只有「证据充分」或「身份唯一且颜色一致」才自动，其余交人工，但人工只做一次二选一。

三层放行（严格程度递增）：
  T0 exact            : 现有 exact_match / approved_alias_match（唯一）
  T1 identity_complete: 来源可靠 + 厂家一致 + 标准色号一致 + 颜色精确/别名 + 无冲突
                        （面料、花型允许 unknown，但不允许 conflict）
  T2 single_identity  : 来源可靠 + 标准色号一致 + 同一身份在全类别里唯一 +
                        颜色相似度 ≥ min_similar（默认 95，与旧版自动勾选同门槛）
本模块不做匹配、不读图片、不写库，只消费候选证据。
"""
from dataclasses import dataclass
from typing import Sequence

from .auto_select import AutoDecision, _conflict_status, _identity_key


@dataclass(frozen=True)
class Policy42Config:
    min_similar: int = 95
    allow_t1: bool = True
    allow_t2: bool = True
    # T3：记录颜色字段缺失（测试表常见 image.png），但厂家/面料/标准色号已对上且身份唯一。
    allow_t3: bool = True
    # T3 是否要求「完整标准色池内身份唯一」（双池模式下由 engine 计算 identity_peer_count）
    t3_require_full_pool_unique: bool = True
    # T4：颜色只是相似（≥ min_similar 且 <100），但身份与标准色号唯一；默认关闭待验收。
    allow_t4: bool = False
    # T5：色单没有标准色号，但厂家+面料款号+颜色精确且身份唯一；默认关闭待验收。
    allow_t5: bool = False
    # T6：色单第 N 段不是数字色号（如 w400 / CA224 / A 这类写法），
    #     视为「色号不可信」，改用厂家+面料+颜色精确且身份唯一；默认关闭待验收。
    allow_t6: bool = False
    # T7：颜色相似但面料字段未登记（unknown）时也允许，配合 T4 使用；默认关闭。
    allow_t7: bool = False
    # 厂家字段在请求中缺失时，是否允许用「标准色号 + 颜色 + 唯一身份」放行
    allow_missing_manufacturer: bool = False


def _record_identity(candidate) -> tuple:
    """身份键：厂家根词 + 标准色号形式 + 款号。用于判断「同一个色卡身份」。"""
    ev = candidate.evidence
    try:
        key = _identity_key(candidate)
    except Exception:  # noqa: BLE001
        key = (candidate.rid,)
    code = str(candidate.record.get('code') or '').strip().upper()
    return (ev.manufacturer_id or '', key[1] if len(key) > 1 else '', key[-1], code)


def _clean(c) -> bool:
    return not c.evidence.conflict_codes


def _t1_ok(c, cfg: Policy42Config) -> bool:
    ev = c.evidence
    if not _clean(c) or not ev.standard_source:
        return False
    if ev.source_status == 'unreliable':
        return False
    if ev.manufacturer_status not in ('exact', 'alias'):
        if not (cfg.allow_missing_manufacturer and ev.manufacturer_status in ('missing', 'unknown')):
            return False
    if ev.std_code_status != 'exact':
        return False
    if ev.color_status not in ('exact', 'alias'):
        return False
    if ev.fabric_status not in ('exact', 'alias', 'unknown'):
        return False
    return True


def _t2_ok(c, cfg: Policy42Config) -> bool:
    ev = c.evidence
    if not _clean(c) or not ev.standard_source:
        return False
    if ev.source_status != 'reliable':
        return False
    if ev.std_code_status != 'exact':
        return False
    if ev.color_status not in ('similar', 'exact', 'alias'):
        return False
    if ev.color_score < cfg.min_similar:
        return False
    if ev.manufacturer_status not in ('exact', 'alias'):
        return False
    return True


def _t3_ok(c, cfg: Policy42Config) -> bool:
    """记录没有颜色文本（image.png），但身份与标准色号都唯一命中。

    安全前提（监工 P0 复核项）：
    - 厂家、面料、标准色号三项都必须 exact（面料不许 unknown）；
    - 唯一性按完整标准色池复核（identity_peer_count==0），不是按截断后的候选列表；
    - 辅助证据池里同厂家同色号若存在明显不同颜色，视为冲突，不放行；
    - 来源必须可靠、无任何硬冲突。
    """
    ev = c.evidence
    hard = [x for x in ev.conflict_codes if x != 'color_missing']
    if hard or not ev.standard_source:
        return False
    if ev.source_status != 'reliable':
        return False
    if ev.color_status != 'missing':
        return False
    if ev.std_code_status != 'exact':
        return False
    if ev.manufacturer_status != 'exact':
        return False
    if ev.fabric_status != 'exact':
        return False
    if getattr(c, 'aux_conflict_codes', ()):
        return False
    # 即使厂家+面料+色号完全相同，也不能凭「同身份多图」放行：
    # 实测存在同厂家同面料同色号但颜色完全不同的记录（举证：宏兴布行 HX6002-3
    # iyXrbJ0Jia 白色模特图 vs 2qs0I3RFoe 粉色模特图，两条颜色字段都为空）。
    # 颜色文本缺失时无法证明两张卡同色，只能要求全池身份唯一。
    if cfg.t3_require_full_pool_unique and getattr(c, 'identity_peer_count', 0):
        return False
    return True


def _t4_ok(c, cfg: Policy42Config) -> bool:
    """颜色只是「相似」但不是字面一致：身份 + 标准色号唯一时才允许。"""
    ev = c.evidence
    if ev.conflict_codes or not ev.standard_source:
        return False
    if ev.source_status != 'reliable':
        return False
    if ev.std_code_status != 'exact':
        return False
    if ev.manufacturer_status not in ('exact', 'alias'):
        return False
    if ev.fabric_status not in ('exact', 'alias'):
        return False
    if ev.color_status != 'similar':
        return False
    return ev.color_score >= cfg.min_similar


def _t5_ok(c, cfg: Policy42Config) -> bool:
    """色单没有标准色号：只能靠厂家+面料款号+颜色精确，且全类别内身份唯一。"""
    ev = c.evidence
    if ev.conflict_codes or not ev.standard_source:
        return False
    if ev.source_status != 'reliable':
        return False
    if ev.std_code_status != 'missing':
        return False
    if ev.manufacturer_status not in ('exact', 'alias'):
        return False
    if ev.fabric_status not in ('exact', 'alias'):
        return False
    if ev.color_status not in ('exact', 'alias'):
        return False
    return True


_STD_NUM_RE = None


def std_token_usable(token) -> bool:
    """色单里的“色号”是否像一个真色号（允许 E 前缀、纯数字、1-4 位）。

    w400 / CA224 / C-56528-B / A 这类写法其实是款号或花号被解析到了色号位，
    不能拿它去判定「标准色号冲突」。
    """
    import re
    s = str(token or '').strip().upper()
    if not s:
        return False
    return bool(re.fullmatch(r'E?\d{1,4}', s))


def _t6_ok(c, cfg: Policy42Config) -> bool:
    """色号不可信时，用厂家 + 面料 + 颜色精确 + 身份唯一来放行。"""
    ev = c.evidence
    hard = [x for x in ev.conflict_codes if x not in ('std_code_conflict',)]
    if hard or not ev.standard_source:
        return False
    if ev.source_status != 'reliable':
        return False
    if ev.std_code_status not in ('conflict', 'missing'):
        return False
    if ev.manufacturer_status not in ('exact', 'alias'):
        return False
    if ev.fabric_status not in ('exact', 'alias'):
        return False
    if ev.color_status not in ('exact', 'alias'):
        return False
    return True


def _unique(candidates, predicate):
    hits = [c for c in candidates if predicate(c)]
    if not hits:
        return None, 0
    ids = {_record_identity(c) for c in hits}
    return (hits[0] if len(ids) == 1 else None), len(ids)


def decide_v42(candidates: Sequence, config, req=None) -> AutoDecision:
    cfg = getattr(config, 'policy42', None) or Policy42Config()

    if not candidates:
        return AutoDecision('no_card', '', False, 'no_candidate_with_any_evidence', ())

    # T0：现有精确层，行为不变。
    exact = [c for c in candidates if c.status in ('exact_match', 'approved_alias_match')]
    if len(exact) == 1:
        return AutoDecision(exact[0].status, exact[0].rid, True, 'single_exact_evidence_chain', ())
    if len(exact) > 1 and getattr(config, 'allow_ambiguous_exact_auto', False):
        return AutoDecision(exact[0].status, exact[0].rid, True, 'explicit_ambiguous_exact_auto', ())

    top_conflict = _conflict_status(candidates[0])
    if top_conflict:
        return AutoDecision(top_conflict, '', False, top_conflict, (top_conflict,))

    # T1：身份完整（厂家 + 标准色号 + 颜色一致），面料/花型视为未登记而非冲突。
    if cfg.allow_t1:
        chosen, n = _unique(candidates, lambda c: _t1_ok(c, cfg))
        if chosen is not None:
            return AutoDecision('exact_match', chosen.rid, True,
                                'identity_complete_color_exact', ())
        if n > 1:
            return AutoDecision('ambiguous_exact', '', False,
                                'multiple_identity_complete_candidates', ('ambiguous_exact_candidates',))

    # T2：同一身份唯一 + 颜色相似度达标（吸收旧版 150 分门槛的语义，但仍要求来源可靠）。
    if cfg.allow_t2:
        chosen, n = _unique(candidates, lambda c: _t2_ok(c, cfg))
        if chosen is not None:
            return AutoDecision('approved_alias_match', chosen.rid, True,
                                'single_identity_color_similar', ())
        if n > 1:
            return AutoDecision('ambiguous_similar', '', False,
                                'multiple_similar_identity_candidates',
                                ('ambiguous_similar_candidates',))

    # T3：颜色字段缺失但身份与色号唯一（测试表 image.png 类记录）。
    if cfg.allow_t3:
        chosen, n = _unique(candidates, lambda c: _t3_ok(c, cfg))
        if chosen is not None:
            return AutoDecision('color_missing_identity_match', chosen.rid, True,
                                'identity_unique_record_color_missing', ())
        if n > 1:
            return AutoDecision('ambiguous_color_missing_identity', '', False,
                                'multiple_identity_candidates_without_color',
                                ('ambiguous_color_missing_identity',))

    # T4：颜色相似（≥min_similar）但身份与标准色号唯一。
    if cfg.allow_t4:
        chosen, n = _unique(candidates, lambda c: _t4_ok(c, cfg))
        if chosen is not None:
            return AutoDecision('similar_match', chosen.rid, True,
                                'identity_unique_color_similar_%d' % chosen.evidence.color_score, ())
        if n > 1:
            return AutoDecision('ambiguous_similar', '', False,
                                'multiple_similar_identity_candidates',
                                ('ambiguous_similar_candidates',))

    # T5：色单没有标准色号，靠厂家+款号+颜色唯一。
    if cfg.allow_t5:
        chosen, n = _unique(candidates, lambda c: _t5_ok(c, cfg))
        if chosen is not None:
            return AutoDecision('exact_match', chosen.rid, True,
                                'identity_unique_without_std_code', ())
        if n > 1:
            return AutoDecision('ambiguous_exact', '', False,
                                'multiple_identity_candidates_without_std_code',
                                ('ambiguous_exact_candidates',))

    # T6：色单“色号”不是数字（款号/花号被解析到色号位），不按色号冲突处理。
    if cfg.allow_t6 and req is not None:
        token = str(getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '')
        if token and not std_token_usable(token):
            chosen, n = _unique(candidates, lambda c: _t6_ok(c, cfg))
            if chosen is not None:
                return AutoDecision('exact_match', chosen.rid, True,
                                    'unusable_std_token_identity_unique', ())
            if n > 1:
                return AutoDecision('ambiguous_exact', '', False,
                                    'multiple_identity_candidates_unusable_std_token',
                                    ('ambiguous_exact_candidates',))

    # T7：颜色相似 + 面料未登记，但厂家与标准色号唯一。
    if cfg.allow_t7:
        def _t7(c):
            ev = c.evidence
            if ev.conflict_codes or not ev.standard_source:
                return False
            if ev.source_status != 'reliable' or ev.std_code_status != 'exact':
                return False
            if ev.manufacturer_status not in ('exact', 'alias'):
                return False
            if ev.fabric_status not in ('exact', 'alias', 'unknown'):
                return False
            return ev.color_status == 'similar' and ev.color_score >= cfg.min_similar

        chosen, n = _unique(candidates, _t7)
        if chosen is not None:
            return AutoDecision('similar_match', chosen.rid, True,
                                'identity_unique_color_similar_%d_fabric_unverified'
                                % chosen.evidence.color_score, ())

    # 其余沿用现有「交给人工」的分档，保持前端三态语言不变。
    compensated = [c for c in candidates if c.status == 'color_missing_identity_candidate']
    if compensated:
        if len(compensated) > 1:
            return AutoDecision('ambiguous_color_missing_identity', '', False,
                                'multiple_color_missing_identity_candidates',
                                ('ambiguous_color_missing_identity',))
        chosen = compensated[0]
        same_identity = [c for c in candidates if _identity_key(c) == _identity_key(chosen)]
        if len(same_identity) > 1:
            return AutoDecision('ambiguous_color_missing_identity', '', False,
                                'multiple_candidates_share_identity_without_color',
                                ('ambiguous_color_missing_identity',))
        return AutoDecision('color_missing_identity_candidate', '', False,
                            'identity_complete_but_color_missing_requires_human',
                            ('color_missing_identity_candidate',))

    if len(candidates) == 1:
        return AutoDecision('single_candidate_insufficient', '', False,
                            'single_candidate_but_evidence_insufficient',
                            tuple(candidates[0].reject_reasons or ('single_candidate_insufficient',)))
    if any(c.evidence.color_status in ('exact', 'alias', 'similar') for c in candidates):
        status = 'similar_candidate'
    else:
        status = 'single_candidate_insufficient'
    return AutoDecision(status, '', False, 'display_only_no_auto_evidence',
                        tuple(candidates[0].reject_reasons or (status,)))