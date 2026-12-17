# -*- coding: utf-8 -*-
"""从统一逐请求结果重建漏配原因清单，保证 request_id 与统计口径一致。"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'V4.0' / 'data'
CASES = DATA / 'baseline_cases_all.csv'

ACTIONS = {
    'coverage_gap': '人工核对测试表是否真实缺卡；不得用放宽算法代替补卡',
    'field_missing': '补色名/厂家/色号或从面料备注恢复；不得用放宽算法代替字段',
    'recall_or_guard': '定位召回/守卫失败层级；不得为提升召回直接放宽守卫',
    'false_return_no_expected': '人工确认无真实标准卡；错误自动选中必须为零',
    'rank_wrong': '人工对照正确标准卡，定位排序证据；不得用近似图冒充',
}


def b(v):
    return str(v).strip().lower() in ('true', '1', 'yes', 'y')


def reason(row):
    expected = int(row.get('expected_n') or 0)
    returned = b(row.get('returned'))
    correct = b(row.get('correct'))
    missing = bool((row.get('missing_fields') or '').strip())
    if correct:
        return ''
    if expected > 0:
        return 'rank_wrong' if returned else 'recall_or_guard'
    if returned:
        return 'false_return_no_expected'
    if missing:
        return 'field_missing'
    return 'coverage_gap'


def main():
    with CASES.open('r', encoding='utf-8-sig', newline='') as f:
        cases = list(csv.DictReader(f))
    rows = []
    for c in cases:
        r = reason(c)
        if not r:
            continue
        rows.append({
            'request_id': c.get('request_id') or '',
            'business_fingerprint': c.get('business_fingerprint') or '',
            'category': c.get('cat') or '未分类',
            'product_id': c.get('product_id') or '',
            'brand': c.get('brand') or '',
            'code': c.get('code') or '',
            'std_code': c.get('std_code') or '',
            'target': c.get('target') or c.get('color') or '',
            'fabric': c.get('fabric') or '',
            'expected_n': c.get('expected_n') or 0,
            'returned': c.get('returned') or False,
            'auto_selected': c.get('auto_selected') or False,
            'correct': c.get('correct') or False,
            'reason': r,
            'action': ACTIONS[r],
            'top1_code': c.get('top1_code') or '',
            'top1_fabric': c.get('top1_fabric') or '',
            'top1_color': c.get('top1_color') or '',
            'top1_rid': c.get('top1_rid') or '',
        })
    fields = list(rows[0].keys())
    with (DATA / 'miss_reason_list.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    summary = Counter((r['category'], r['reason']) for r in rows)
    with (DATA / 'miss_reason_summary.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['category', 'reason', 'count'])
        for (cat, r), n in sorted(summary.items()):
            w.writerow([cat, r, n])
    print('miss_total', len(rows), 'reasons', dict(Counter(r['reason'] for r in rows)))


if __name__ == '__main__':
    main()
