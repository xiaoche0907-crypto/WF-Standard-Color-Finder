# -*- coding: utf-8 -*-
"""P0-02B 统一统计引擎。

所有审计报告只从这里取指标，避免 Markdown、JSON、CSV 各算一套。
输入是逐请求 case 字典，兼容固定快照审计和后续 Golden Dataset。
"""
from __future__ import annotations

import math
from collections import defaultdict


def _rate(n, d):
    return round(n / d * 100, 2) if d else 0.0


def _pct(values, p):
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * p
    f = int(math.floor(k))
    c = min(f + 1, len(values) - 1)
    if f == c:
        return round(values[f], 2)
    return round(values[f] * (c - k) + values[c] * (k - f), 2)


def _has_expected(case):
    if 'expected_n' in case:
        return int(case.get('expected_n') or 0) > 0
    return bool(case.get('has_expected'))


def _returned(case):
    if 'returned' in case:
        return bool(case.get('returned'))
    return bool(case.get('top1_rid') or case.get('top1'))


def _correct(case):
    return bool(case.get('correct'))


def _topk_hit(case, k):
    if case.get('topk_hits'):
        return bool(case['topk_hits'].get(str(k)) or case['topk_hits'].get(k))
    return bool(case.get(f'top{k}_hit'))


def _fields(case):
    value = case.get('missing_fields') or []
    if isinstance(value, str):
        return [x for x in value.replace('、', '/').split('/') if x]
    return list(value)


def compute_metrics(cases, timings=None):
    """计算一组 case 的全套指标；timings 为可选的逐请求毫秒数。"""
    cases = list(cases or [])
    total = len(cases)
    has_expected = sum(1 for c in cases if _has_expected(c))
    returned = sum(1 for c in cases if _returned(c))
    correct = sum(1 for c in cases if _correct(c))
    wrong = returned - correct
    no_result = total - returned
    auto_n = sum(1 for c in cases if c.get('auto_selected'))
    wrong_auto = sum(1 for c in cases if c.get('auto_selected') and not _correct(c))
    right_auto = auto_n - wrong_auto
    wrong_auto_expected = sum(
        1 for c in cases if c.get('auto_selected') and not _correct(c) and _has_expected(c))
    wrong_auto_no_expected = wrong_auto - wrong_auto_expected
    false_return = sum(
        1 for c in cases if _returned(c) and not _has_expected(c) and not _correct(c))
    top = {k: sum(1 for c in cases if _has_expected(c) and _topk_hit(c, k))
           for k in (1, 3, 5)}
    field_missing = sum(1 for c in cases if _fields(c))
    # 真实缺卡只能来自人工标注；没有标注时必须返回 None，不能拿旧口径冒充真值。
    true_missing = [c.get('true_missing') for c in cases if c.get('true_missing') is not None]
    true_missing_count = sum(1 for x in true_missing if x is True) if true_missing else None
    metrics = {
        'requests': total,
        'has_expected': has_expected,
        'returned': returned,
        'correct': correct,
        'wrong_return': wrong,
        'no_result': no_result,
        'precision': _rate(correct, returned),
        'coverage_recall': _rate(correct, has_expected),
        'coverage': _rate(has_expected, total),
        'overall_correct_rate': _rate(correct, total),
        'top1_recall': _rate(top[1], has_expected),
        'top3_recall': _rate(top[3], has_expected),
        'top5_recall': _rate(top[5], has_expected),
        'auto_selected': auto_n,
        'correct_auto_selected': right_auto,
        'wrong_auto_selected': wrong_auto,
        'wrong_auto_rate': _rate(wrong_auto, auto_n),
        'wrong_auto_with_expected': wrong_auto_expected,
        'wrong_auto_without_expected': wrong_auto_no_expected,
        'false_return_no_expected': false_return,
        'auto_selection_coverage': _rate(auto_n, returned),
        'auto_selection_rate': _rate(auto_n, total),
        'auto_selection_result_denominator': returned,
        'auto_selection_request_denominator': total,
        'auto_selected_over_returned': _rate(auto_n, returned),
        'auto_selected_over_requests': _rate(auto_n, total),
        'field_missing_requests': field_missing,
        'data_gap_rate': _rate(total - has_expected, total),
        'legacy_no_expected_rate': _rate(total - has_expected, total),
        'true_missing_count': true_missing_count,
        'true_missing_rate': _rate(true_missing_count, total)
        if true_missing_count is not None else None,
        'true_missing_status': 'human_golden_required' if true_missing_count is None else 'labeled',
    }
    if timings:
        metrics['p50_query_ms'] = _pct(timings, 0.50)
        metrics['p95_query_ms'] = _pct(timings, 0.95)
        metrics['timing_sample'] = len(timings)
    return metrics


def compute_by_category(cases, category_key='cat'):
    groups = defaultdict(list)
    for case in cases or []:
        groups[str(case.get(category_key) or '未分类')].append(case)
    out = []
    for cat in sorted(groups, key=lambda c: (-len(groups[c]), c)):
        m = compute_metrics(groups[cat])
        m['cat'] = cat
        out.append(m)
    return out


def consistency_delta(expected, actual, keys=None):
    """比较两个指标字典，返回不一致项；仅比较两边都存在的数值/字符串字段。"""
    keys = keys or sorted(set(expected) & set(actual))
    delta = {}
    for key in keys:
        a, b = expected.get(key), actual.get(key)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            if abs(float(a) - float(b)) > 0.01:
                delta[key] = [a, b]
        elif a != b:
            delta[key] = [a, b]
    return delta
