# -*- coding: utf-8 -*-
"""校验 golden_v1 的结构、数量和“未伪造标注”状态。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / 'V4.0' / 'golden'
SCHEMA = json.loads((GOLDEN / 'golden_v1_schema.json').read_text(encoding='utf-8'))
BUCKETS = {
    'error_return_260': 260,
    'correct_match_150': 150,
    'expected_not_recalled_100': 100,
    'true_missing_100': 100,
    'complex_boundary_90': 90,
}


def load(name):
    with (GOLDEN / name).open('r', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def main():
    rows = load('golden_v1.csv')
    errors = []
    required = SCHEMA['required_fields']
    if list(rows[0].keys()) != required:
        errors.append({'field_order': [list(rows[0].keys()), required]})
    if len(rows) != 700:
        errors.append({'count': len(rows)})
    ids = [r['request_id'] for r in rows]
    if len(set(ids)) != len(ids):
        errors.append({'duplicate_request_id': True})
    if any(not rid for rid in ids):
        errors.append({'empty_request_id': True})
    if any(r.get('expected_status') != 'pending' for r in rows):
        errors.append({'not_pending_expected_status': True})
    if any(r.get('review_status') != 'pending' for r in rows):
        errors.append({'not_pending_review_status': True})
    if any(r.get('reviewer') for r in rows):
        errors.append({'reviewer_should_be_empty': True})
    if any(r.get('expected_record_ids') for r in rows):
        errors.append({'expected_record_ids_should_be_empty': True})
    forbidden = {'top1_rid', 'match_expected', 'algorithm_answer', 'expected_n'}
    if forbidden & set(rows[0].keys()):
        errors.append({'forbidden_columns': sorted(forbidden & set(rows[0].keys()))})
    counts = {b: sum(1 for r in rows if r['selection_bucket'] == b) for b in BUCKETS}
    if counts != BUCKETS:
        errors.append({'bucket_counts': counts})
    splits = {s: sum(1 for r in rows if r['split'] == s) for s in ('dev', 'holdout')}
    if not splits.get('dev') or not splits.get('holdout'):
        errors.append({'split_counts': splits})
    history = load('golden_history16_regression.csv')
    if len(history) != 16:
        errors.append({'history_count': len(history)})
    if any(r.get('expected_status') != 'pending' for r in history):
        errors.append({'history_not_pending': True})
    result = {
        'ok': not errors,
        'errors': errors,
        'golden_v1_count': len(rows),
        'history16_count': len(history),
        'bucket_counts': counts,
        'split_counts': splits,
        'label_status': 'all_pending_manual_label',
        'note': '校验通过只代表结构合法，不代表已经有人工真值。',
    }
    (GOLDEN / 'golden_v1_validation.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
