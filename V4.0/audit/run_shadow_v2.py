# -*- coding: utf-8 -*-
"""P0-03 Shadow Testing：固定快照上运行新引擎并生成逐请求差异与专项报告。

只读：
- 读取固定快照 test_records/order_requests；
- 不修改任何记录、不写审查库、不调用 UI；
- 输出到 V4.0/data，供监工审计。
"""
import argparse
import collections
import csv
import importlib.util
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'V4.0'))
sys.path.insert(0, str(ROOT / 'V4.0' / 'audit'))
sys.path.insert(0, str(ROOT / '源码'))

import run_baseline as rb  # noqa: E402
import request_ids  # noqa: E402
from matching.engine import EngineConfig, evaluate_request  # noqa: E402
from matching.entities import EntityIndex  # noqa: E402
from matching.record_view import build_views  # noqa: E402

OUT = ROOT / 'V4.0' / 'data'
SPECIAL = {
    'yungan': ('special_yungan_cases.csv', '云感绒/包芯纱'),
    'kongtiao': ('special_kongtiao_cases.csv', '坑条'),
    'rib': ('special_rib_cases.csv', '日本棉'),
    'denim': ('special_denim_cases.csv', '牛仔'),
}


def load_cases(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields=None):
    rows = list(rows)
    fields = fields or (list(rows[0].keys()) if rows else [])
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(r)


def category_pools(records):
    pools = collections.defaultdict(list)
    for rec in records:
        pools[str(rec.get('cat') or '')].append(rec)
    return pools


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scope', choices=['all', 'aw27'], default='all')
    ap.add_argument('--out-prefix', default='shadow_v2')
    ap.add_argument('--allow-color-missing-identity-auto', action='store_true',
                    help='仅用于离线补偿模拟；默认关闭，生产不得使用')
    args = ap.parse_args()
    prefix = args.out_prefix
    cfg = EngineConfig(allow_color_missing_identity_auto=args.allow_color_missing_identity_auto)
    test_raw, order_raw = rb.load_snapshot()
    test = test_raw['records']
    rb.prepare_test(test)
    reqs = list(order_raw['requests'])
    if args.scope == 'aw27':
        reqs = [r for r in reqs if str(r.get('product_id') or '').startswith('AW27')]
    batch_id = f'snapshot:{test_raw.get("version")}:{order_raw.get("version")}:{args.scope}'
    request_ids.assign_request_ids(reqs, batch_id=batch_id, snapshot_version='V3.8.28')
    base_rows = {r['request_id']: r for r in load_cases(OUT / 'baseline_cases_all.csv')} \
        if (OUT / 'baseline_cases_all.csv').exists() else {}
    ent = EntityIndex()
    pools = category_pools(test)
    views = build_views(test)
    decisions = []
    t0 = time.perf_counter()
    for idx, x in enumerate(reqs):
        cat = str(x.get('cat') or '')
        pool = pools.get(cat, []) if cat else test
        req = rb.make_req(x)
        d = evaluate_request(req, pool, category=cat, snapshot_version='V3.8.28', entities=ent,
                             config=cfg, record_views=views)
        d.product_id = str(x.get('product_id') or '')
        decisions.append(d)
        if (idx + 1) % 1000 == 0:
            print(f'progress {idx + 1}/{len(reqs)}', flush=True)
    seconds = time.perf_counter() - t0
    jsonl = OUT / f'{prefix}_decisions_{args.scope}.jsonl'
    with open(jsonl, 'w', encoding='utf-8') as f:
        for d in decisions:
            f.write(json.dumps(d.to_dict(), ensure_ascii=False) + '\n')

    # 逐请求对照：旧基线字段 + 新引擎字段 + 证据拒绝原因。
    cases = []
    status_counts = collections.Counter()
    auto_counts = collections.Counter()
    old_auto_wrong = 0
    old_auto_correct = 0
    v2_auto_correct = 0
    v2_auto_wrong = 0
    blocked = 0
    regression = 0
    new_candidates = 0
    for d in decisions:
        b = base_rows.get(d.request_id, {})
        old_auto = str(b.get('auto_selected') or 'False').lower() == 'true'
        old_correct = str(b.get('correct') or 'False').lower() == 'true'
        old_returned = str(b.get('returned') or 'False').lower() == 'true'
        old_wrong_auto = bool(old_auto and not old_correct)
        if old_wrong_auto:
            old_auto_wrong += 1
        if old_auto and old_correct:
            old_auto_correct += 1
        top = d.candidates[0] if d.candidates else None
        status_counts[d.status] += 1
        if d.auto_selected:
            auto_counts[d.status] += 1
        # 旧口径的真值只作对照，不作为人工真值。
        if d.auto_selected and b:
            if old_correct and b.get('top1_rid') == d.selected_rid:
                v2_auto_correct += 1
            elif not old_correct and old_returned and b.get('top1_rid') != d.selected_rid:
                v2_auto_wrong += 1
            elif not old_correct and not old_returned:
                v2_auto_wrong += 1
        if old_wrong_auto and not d.auto_selected:
            blocked += 1
        if old_correct and b.get('top1_rid') and (not top or top.rid != b.get('top1_rid')):
            regression += 1
        if not old_returned and top:
            new_candidates += 1
        cases.append({
            'request_id': d.request_id,
            'product_id': d.product_id,
            'cat': d.category,
            'raw': d.raw,
            'target': d.target,
            'brand': d.manufacturer_text,
            'fabric': d.fabric_text,
            'code': d.code,
            'std_code': d.std_code,
            'v2_status': d.status,
            'v2_decision_reason': d.decision_reason,
            'v2_selected_rid': d.selected_rid,
            'v2_auto_selected': d.auto_selected,
            'v2_result_count': len(d.candidates),
            'v2_top1_rid': top.rid if top else '',
            'v2_top1_code': (top.record.get('code') or '') if top else '',
            'v2_top1_color': (top.record.get('color') or '') if top else '',
            'v2_top1_score': top.score if top else '',
            'v2_top1_evidence_status': top.status if top else '',
            'v2_reject_reasons': '|'.join(d.reason_codes),
            'old_expected_n': b.get('expected_n', ''),
            'old_returned': b.get('returned', ''),
            'old_correct': b.get('correct', ''),
            'old_auto_selected': b.get('auto_selected', ''),
            'old_top1_rid': b.get('top1_rid', ''),
            'old_reason': b.get('reason', ''),
        })
    write_csv(OUT / f'{prefix}_cases_{args.scope}.csv', cases)

    metrics = {
        'scope': args.scope,
        'snapshot': {
            'test_version': test_raw.get('version'),
            'order_version': order_raw.get('version'),
            'test_records': len(test),
            'requests': len(reqs),
            'batch_id': batch_id,
        },
        'seconds': round(seconds, 2),
        'avg_ms_per_request': round(seconds / len(reqs) * 1000, 2) if reqs else 0.0,
        'status_counts': dict(status_counts),
        'auto_counts': dict(auto_counts),
        'auto_total': sum(auto_counts.values()),
        'auto_rate': round(sum(auto_counts.values()) / len(reqs) * 100, 2) if reqs else 0.0,
        'old_auto_wrong': old_auto_wrong,
        'old_auto_correct': old_auto_correct,
        'v2_auto_correct_proxy': v2_auto_correct,
        'v2_auto_wrong_proxy': v2_auto_wrong,
        'blocked_old_wrong_auto': blocked,
        'regression_vs_old_top1': regression,
        'new_candidates_where_old_empty': new_candidates,
        'notes': [
            'old_* 字段来自 V3.8.28 旧 match_expected 审计口径，只是对照，不是人工真值。',
            'v2 自动选中仅允许 exact_match / approved_alias_match；本批 approved_alias 为空。',
            '颜色缺失补偿仅在显式 --allow-color-missing-identity-auto 下进入模拟，默认关闭。',
            '相似、单候选证据不足、同码异色、厂家/面料/花型冲突、来源不可靠均不自动。',
        ],
    }
    (OUT / f'{prefix}_metrics_{args.scope}.json').write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')

    # 专项：按 request_id 对照新引擎状态与候选。
    for key, (fn, label) in SPECIAL.items():
        rows = load_cases(OUT / fn)
        by_id = {d.request_id: d for d in decisions}
        spec = []
        for x in rows:
            d = by_id.get(x.get('request_id'))
            if not d:
                continue
            top = d.candidates[0] if d.candidates else None
            spec.append({
                'request_id': d.request_id,
                'product_id': x.get('product_id', ''),
                'target': d.target,
                'brand': d.manufacturer_text,
                'fabric': d.fabric_text,
                'code': d.code,
                'std_code': d.std_code,
                'old_reason': x.get('reason', ''),
                'old_returned': x.get('returned', ''),
                'old_correct': x.get('correct', ''),
                'v2_status': d.status,
                'v2_candidate_count': len(d.candidates),
                'v2_top1_rid': top.rid if top else '',
                'v2_top1_code': (top.record.get('code') or '') if top else '',
                'v2_top1_color': (top.record.get('color') or '') if top else '',
                'v2_top1_score': top.score if top else '',
                'v2_top1_status': top.status if top else '',
                'v2_auto_selected': d.auto_selected,
                'v2_reject_reasons': '|'.join(d.reason_codes),
                'v2_evidence': json.dumps(top.evidence.to_dict(), ensure_ascii=False) if top else '',
            })
        write_csv(OUT / f'{prefix}_special_{key}.csv', spec)
        summary = collections.Counter(d['v2_status'] for d in spec)
        summary['total'] = len(spec)
        summary['candidate_returned'] = sum(1 for d in spec if d['v2_candidate_count'])
        summary['auto_selected'] = sum(1 for d in spec if str(d['v2_auto_selected']).lower() == 'true')
        (OUT / f'{prefix}_special_{key}_summary.json').write_text(
            json.dumps({'label': label, 'total': len(spec), 'status_counts': dict(summary)},
                       ensure_ascii=False, indent=2), encoding='utf-8')

    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
