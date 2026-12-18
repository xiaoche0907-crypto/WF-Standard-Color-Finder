# -*- coding: utf-8 -*-
"""L5 自动勾选决策：只消费已通过证据判定的候选，不再做新的匹配。

硬规则：
- 只有 exact_match / approved_alias_match 可以自动；
- 多个 exact 同时存在时默认不自动，等待人工；
- 相似候选、单候选证据不足、字段冲突一律不自动；
- 不会用分数绕过硬守卫。
"""
import re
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

def _compact(s) -> str:
    return re.sub(r'[\s_\-—–·,，。.;；:：/\\]+', '', str(s or '')).upper()


def _std_forms(std: str) -> set:
    s = _compact(std)
    if not s:
        return set()
    forms = {s}
    if s.isdigit() and len(s) >= 3:
        forms.add('E' + s)
    elif s.startswith('E') and s[1:].isdigit():
        forms.add(s[1:])
    return forms


def _identity_key(candidate) -> tuple:
    ev = candidate.evidence
    std = candidate.record.get('std_code') or candidate.record.get('code') or ''
    return (ev.manufacturer_id, ev.fabric_id, tuple(sorted(_std_forms(std))))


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

    # 颜色字段缺失的补偿层：只有唯一身份候选才允许进入人工确认队列；
    # 默认 config 不允许自动，避免把“缺失”当“一致”。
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
        if getattr(config, 'allow_color_missing_identity_auto', False):
            return AutoDecision('color_missing_identity_match', chosen.rid, True,
                                'unique_identity_color_missing_compensation',
                                ())
        return AutoDecision('color_missing_identity_candidate', '', False,
                            'identity_complete_but_color_missing_requires_human',
                            ('color_missing_identity_candidate',))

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
