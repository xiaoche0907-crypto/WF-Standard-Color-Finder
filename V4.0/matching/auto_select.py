# -*- coding: utf-8 -*-
"""L5 自动勾选决策：只消费已通过证据判定的候选，不再做新的匹配。

硬规则：
- 只有 exact_match / approved_alias_match 可以自动；
- 多个 exact 同时存在时默认不自动，等待人工；
- 相似候选、单候选证据不足、字段冲突一律不自动；
- 不会用分数绕过硬守卫。
"""
from dataclasses import dataclass
from typing import List, Sequence

from .model import CandidateDecision


@dataclass(frozen=True)
class AutoDecision:
    status: str
    selected_rid: str
    auto_selected: bool
    decision_reason: str
    reason_codes: tuple


_AUTO_STATUS = ('exact_match', 'approved_alias_match')


def decide_auto(candidates: Sequence[CandidateDecision], config) -> AutoDecision:
    if not candidates:
        return AutoDecision('no_card', '', False, 'no_candidate_with_any_evidence', ())

    exact = [c for c in candidates if c.status in _AUTO_STATUS]
    if len(exact) == 1 or (len(exact) > 1 and getattr(config, 'allow_ambiguous_exact_auto', False)):
        chosen = exact[0]
        reason = 'single_exact_evidence_chain' if len(exact) == 1 else 'explicit_ambiguous_exact_auto'
        return AutoDecision(chosen.status, chosen.rid, True, reason, ())
    if len(exact) > 1:
        return AutoDecision('ambiguous_exact', '', False,
                            'multiple_exact_candidates_require_human_review',
                            ('ambiguous_exact_candidates',))

    top = candidates[0]
    conflict = _conflict_status(top)
    if conflict:
        return AutoDecision(conflict, '', False, conflict, (conflict,))
    if len(candidates) == 1:
        return AutoDecision('single_candidate_insufficient', '', False,
                            'single_candidate_but_evidence_insufficient',
                            tuple(top.reject_reasons or ('single_candidate_insufficient',)))
    if any(c.evidence.color_status in ('exact', 'alias', 'similar') for c in candidates):
        status = 'similar_candidate'
    else:
        status = 'single_candidate_insufficient'
    return AutoDecision(status, '', False, 'display_only_no_auto_evidence',
                        tuple(top.reject_reasons or (status,)))


def _conflict_status(candidate: CandidateDecision) -> str:
    priority = (
        'same_code_diff_color',
        'manufacturer_conflict',
        'fabric_conflict',
        'code_conflict',
        'std_code_conflict',
        'pattern_conflict',
        'source_unreliable',
    )
    for code in priority:
        if code in candidate.evidence.conflict_codes:
            return code
    return ''
