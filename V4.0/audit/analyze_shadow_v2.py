# -*- coding: utf-8 -*-
"""P0-03 影子对照分析：把 run_shadow_v2 的 decisions 转成可审计的分母、差异和专项召回报告。

不把旧 match_expected 当人工真值；所有 old_* 字段仅作 V3.8.28 审计口径对照。
"""
import argparse
import csv
import json
import os
import statistics
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
BASE = os.path.join(DATA, 'baseline_cases_all.csv')
DECISIONS = os.path.join(DATA, 'shadow_v2_decisions_all.jsonl')
SPECIAL = {
    'yungan': '云感绒/包芯纱',
    'kongtiao': '坑条',
    'rib': '日本棉',
    'denim': '牛仔',
}


def load_old():
    with open(BASE, encoding='utf-8-sig') as f:
        return {r['request_id']: r for r in csv.DictReader(f)}


def load_decisions():
    out = {}
    with open(DECISIONS, encoding='utf-8') as f:
        for line in f:
            d = json.loads(line)
            out[d['request_id']] = d
    return out


def as_bool(v):
    return str(v).lower() in ('1', 'true', 'yes')


def percentile(values, p):
    if not values:
        return 0.0
    values = sorted(values)
    i = min(len(values) - 1, int(len(values) * p))
    return round(values[i], 2)


def selected(d):
    if not d.get('selected_rid'):
        return None
    for c in d.get('candidates') or []:
        if c['rid'] == d['selected_rid']:
            return c
    return None


def top(d):
    return (d.get('candidates') or [None])[0]


def row_base(d, o, c):
    c = c or {'rid': '', 'evidence': {}}
    e = c['evidence']
    return {
        'request_id': d['request_id'],
        'category': d.get('category'),
        'target': d.get('target'),
        'brand': d.get('manufacturer_text'),
        'fabric': d.get('fabric_text'),
        'std_code': d.get('std_code'),
        'status': d.get('status'),
        'auto_selected': d.get('auto_selected'),
        'selected_rid': d.get('selected_rid'),
        'candidate_count': d.get('candidate_count'),
        'candidate_rid': c['rid'],
        'candidate_code': c.get('code'),
        'candidate_color': c.get('color'),
        'candidate_maker': c.get('manufacturer'),
        'candidate_fabric': c.get('fabric_name'),
        'candidate_score': c.get('score'),
        'candidate_status': c.get('status'),
        'manufacturer_status': e.get('manufacturer_status'),
        'fabric_status': e.get('fabric_status'),
        'product_status': e.get('product_status'),
        'std_code_status': e.get('std_code_status'),
        'color_status': e.get('color_status'),
        'pattern_status': e.get('pattern_status'),
        'source_status': e.get('source_status'),
        'conflict_codes': '|'.join(e.get('conflict_codes') or []),
        'old_reason': o.get('reason'),
        'old_returned': o.get('returned'),
        'old_correct': o.get('correct'),
        'old_auto_selected': o.get('auto_selected'),
        'old_top1_rid': o.get('top1_rid'),
        'old_top1_code': o.get('top1_code'),
        'old_top1_color': o.get('top1_color'),
    }


def write_csv(path, rows, fields):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, '') for k in fields})


def special_recall(label, decisions, old):
    path = os.path.join(DATA, f'shadow_v2_special_{label}.csv')
    with open(path, encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    ids = [r['request_id'] for r in rows]
    ds = [decisions[i] for i in ids if i in decisions]
    status = Counter(d['status'] for d in ds)
    auto = [d for d in ds if d['auto_selected']]
    old_top_contained = 0
    old_top_same = 0
    std_exact_same_maker = 0
    for d in ds:
        o = old.get(d['request_id'], {})
        ot = o.get('top1_rid')
        rids = {c['rid'] for c in d.get('candidates') or []}
        if ot:
            old_top_contained += int(ot in rids)
            old_top_same += int(d.get('selected_rid') == ot)
        if any(c['evidence'].get('std_code_status') == 'exact'
               and c['evidence'].get('manufacturer_status') == 'exact'
               for c in d.get('candidates') or []):
            std_exact_same_maker += 1
    return {
        'label': SPECIAL[label],
        'total': len(ds),
        'old_top1_count': sum(1 for d in ds if old.get(d['request_id'], {}).get('top1_rid')),
        'old_top1_contained': old_top_contained,
        'old_top1_same_as_selected': old_top_same,
        'std_code_exact_same_maker': std_exact_same_maker,
        'candidate_returned': sum(1 for d in ds if d.get('candidate_count', 0) > 0),
        'auto_selected': len(auto),
        'status_counts': dict(status),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', default='shadow_v2')
    args = ap.parse_args()
    old = load_old()
    decisions = load_decisions()
    reqs = list(decisions.values())
    n = len(reqs)
    returned = [d for d in reqs if d.get('candidate_count', 0) > 0]
    auto = [d for d in reqs if d.get('auto_selected')]
    ms = [d.get('elapsed_ms', 0) for d in reqs]
    status = Counter(d['status'] for d in reqs)

    old_correct_auto = [d for d in reqs
                        if old.get(d['request_id'], {}).get('correct') == 'True'
                        and old.get(d['request_id'], {}).get('auto_selected') == 'True']
    old_empty = [d for d in reqs if old.get(d['request_id'], {}).get('returned') == 'False']
    old_wrong_auto = [d for d in reqs
                      if old.get(d['request_id'], {}).get('correct') == 'False'
                      and old.get(d['request_id'], {}).get('auto_selected') == 'True']

    auto_correct_proxy = sum(1 for d in auto if old.get(d['request_id'], {}).get('correct') == 'True')
    auto_false_proxy = sum(1 for d in auto if old.get(d['request_id'], {}).get('correct') == 'False')
    auto_top_same = sum(1 for d in auto
                        if old.get(d['request_id'], {}).get('top1_rid') == d.get('selected_rid'))
    blocked_old_wrong = sum(1 for d in old_wrong_auto if not d.get('auto_selected'))
    old_wrong_still_auto = [d for d in old_wrong_auto if d.get('auto_selected')]
    regressions = [d for d in old_correct_auto if not d.get('auto_selected')]

    analysis = {
        'snapshot_scope': 'all',
        'requests': n,
        'candidate_returned': len(returned),
        'auto_selected': len(auto),
        'auto_selection_coverage_pct': round(100 * len(auto) / len(returned), 4) if returned else None,
        'auto_selection_rate_pct': round(100 * len(auto) / n, 4) if n else None,
        'status_counts': dict(status),
        'latency_ms': {
            'p50': percentile(ms, 0.50),
            'p95': percentile(ms, 0.95),
            'p99': percentile(ms, 0.99),
        },
        'old_proxy': {
            'old_auto_wrong': len(old_wrong_auto),
            'old_auto_correct': len(old_correct_auto),
            'v2_auto_old_correct': auto_correct_proxy,
            'v2_auto_old_false': auto_false_proxy,
            'v2_auto_top1_same': auto_top_same,
            'blocked_old_wrong_auto': blocked_old_wrong,
            'old_wrong_still_auto': len(old_wrong_still_auto),
            'old_correct_not_auto': len(regressions),
            'old_empty': len(old_empty),
            'old_empty_with_v2_candidates': sum(1 for d in old_empty if d.get('candidate_count', 0) > 0),
            'note': 'old_* 来自 V3.8.28 match_expected 审计口径，不是人工真值。',
        },
        'special_recall': {k: special_recall(k, decisions, old) for k in SPECIAL},
        'denominators': {
            'auto_selection_coverage': '自动选中数 / 返回候选请求数',
            'auto_selection_rate': '自动选中数 / 全部请求数',
            'status_auto_rate': '自动选中数 / 全部请求数',
            'not_used': '不能用 100% 覆盖所有返回候选来宣称准确率',
        },
    }

    fields = list(row_base(reqs[0], old.get(reqs[0]['request_id'], {}),
                           top(reqs[0]) or selected(reqs[0])).keys())
    write_csv(os.path.join(DATA, f'{args.prefix}_auto_all.csv'),
              [row_base(d, old.get(d['request_id'], {}), selected(d)) for d in auto], fields)
    write_csv(os.path.join(DATA, f'{args.prefix}_old_wrong_still_auto.csv'),
              [row_base(d, old.get(d['request_id'], {}), selected(d)) for d in old_wrong_still_auto], fields)
    write_csv(os.path.join(DATA, f'{args.prefix}_legacy_conflicts.csv'),
              [row_base(d, old.get(d['request_id'], {}), selected(d)) for d in auto
               if old.get(d['request_id'], {}).get('correct') != 'True'], fields)
    write_csv(os.path.join(DATA, f'{args.prefix}_regressions.csv'),
              [row_base(d, old.get(d['request_id'], {}), top(d)) for d in regressions], fields)
    with open(os.path.join(DATA, f'{args.prefix}_analysis.json'), 'w', encoding='utf-8') as f:
        json.dump(analysis, f, ensure_ascii=False, indent=2)
    print(json.dumps(analysis, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
