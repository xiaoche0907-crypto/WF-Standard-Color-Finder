# -*- coding: utf-8 -*-
"""P0-02B 统一指标汇总：从逐请求结果重新计算，不与任何报告各算一套。"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '源码'))
import metrics as metrics_mod  # noqa: E402

OUT = ROOT / 'V4.0' / 'data'


def _bool(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes', 'y')


def read_cases(scope):
    path = OUT / f'baseline_cases_{scope}.csv'
    cases = []
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            cases.append({
                'request_id': row.get('request_id') or '',
                'business_fingerprint': row.get('business_fingerprint') or '',
                'cat': row.get('cat') or '未分类',
                'expected_n': int(row.get('expected_n') or 0),
                'returned': _bool(row.get('returned')),
                'correct': _bool(row.get('correct')),
                'top1_hit': _bool(row.get('top1_hit')),
                'top3_hit': _bool(row.get('top3_hit')),
                'top5_hit': _bool(row.get('top5_hit')),
                'auto_selected': _bool(row.get('auto_selected')),
                'missing_fields': [x for x in (row.get('missing_fields') or '').split('/') if x],
            })
    return cases


def load_timing(scope):
    path = OUT / f'baseline_metrics_{scope}.json'
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding='utf-8'))
    m = raw.get('metrics') or {}
    return {k: m.get(k) for k in ('p50_query_ms', 'p95_query_ms', 'timing_method', 'timing_sample')
            if k in m}


def build_scope(scope):
    cases = read_cases(scope)
    if not cases:
        raise SystemExit(f'没有逐请求结果：{scope}')
    m = metrics_mod.compute_metrics(cases)
    timing = load_timing(scope)
    m.update(timing)
    per_cat = metrics_mod.compute_by_category(cases)
    return cases, m, per_cat


def write_csv(path, rows):
    fields = list(rows[0].keys()) if rows else []
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for row in rows:
            w.writerow(row)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scope', choices=['all', 'aw27'], default=None,
                    help='只校验某一范围；默认两个范围都处理')
    args = ap.parse_args()
    scopes = [args.scope] if args.scope else ['all', 'aw27']
    OUT.mkdir(parents=True, exist_ok=True)
    canonical = {'metric_version': 'P0-02B', 'formula_source': '源码/metrics.py'}
    consistency = {'metric_version': 'P0-02B', 'checks': {}, 'ok': True}
    for scope in scopes:
        cases, m, per_cat = build_scope(scope)
        canonical[scope] = {'metrics': m, 'per_category': per_cat,
                            'case_count': len(cases),
                            'request_id_unique': len({c['request_id'] for c in cases}) == len(cases)
                            and all(c['request_id'] for c in cases)}
        old_path = OUT / f'baseline_metrics_{scope}.json'
        old = json.loads(old_path.read_text(encoding='utf-8')) if old_path.exists() else {}
        delta = metrics_mod.consistency_delta(old.get('metrics') or {}, m)
        # batch_seconds / avg 不在逐请求 CSV 里，单独从旧 JSON 继承说明，不作为统计口径。
        for k in ('batch_seconds', 'avg_ms_per_request'):
            delta.pop(k, None)
        old_cat_path = OUT / f'baseline_per_category_{scope}.csv'
        cat_delta = []
        if old_cat_path.exists():
            with old_cat_path.open('r', encoding='utf-8-sig', newline='') as f:
                old_rows = list(csv.DictReader(f))
            by_cat = {r['cat']: r for r in per_cat}
            for old_row in old_rows:
                cat = old_row.get('cat') or ''
                new = by_cat.get(cat)
                if not new:
                    cat_delta.append({'cat': cat, 'missing_in_new': True})
                    continue
                for key, new_key in (('requests', 'requests'), ('has_expected', 'has_expected'),
                                     ('returned', 'returned'), ('correct', 'correct'),
                                     ('wrong', 'wrong_return'), ('none', 'no_result'),
                                     ('precision', 'precision'),
                                     ('coverage_recall', 'coverage_recall'),
                                     ('coverage', 'coverage')):
                    if key in old_row and str(old_row[key]) not in ('', None):
                        try:
                            ov = float(old_row[key])
                            nv = float(new.get(new_key, 0))
                            if abs(ov - nv) > 0.01:
                                cat_delta.append({'cat': cat, 'key': key, 'old': ov, 'new': nv})
                        except ValueError:
                            pass
        ok = not delta and not cat_delta
        consistency['checks'][scope] = {
            'ok': ok,
            'metric_delta': delta,
            'per_category_delta': cat_delta,
            'case_count': len(cases),
            'request_id_unique': canonical[scope]['request_id_unique'],
        }
        if not ok:
            consistency['ok'] = False
        print(scope, 'ok=', ok, 'delta=', delta, 'cat_delta=', len(cat_delta))
    (OUT / 'metrics_unified.json').write_text(
        json.dumps(canonical, ensure_ascii=False, indent=2), encoding='utf-8')
    (OUT / 'consistency_check.json').write_text(
        json.dumps(consistency, ensure_ascii=False, indent=2), encoding='utf-8')
    rows = []
    for scope in scopes:
        row = {'scope': scope, 'requests': canonical[scope]['metrics']['requests']}
        row.update({k: v for k, v in canonical[scope]['metrics'].items()
                    if k not in ('requests', 'true_missing_status', 'timing_method')})
        rows.append(row)
    write_csv(OUT / 'metrics_unified.csv', rows)
    if not consistency['ok']:
        raise SystemExit('统一指标不一致，禁止生成报告')
    print('统一指标一致：metrics_unified.json')


if __name__ == '__main__':
    main()
