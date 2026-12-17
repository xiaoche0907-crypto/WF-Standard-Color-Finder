# -*- coding: utf-8 -*-
"""V4.0.0 P0-02 基线测量：固定快照 + 现有 V3.8.28 匹配引擎。

注意：expected 仍使用旧审计脚本的 match_expected，只用于形成“可复现的旧口径基线”，
不是独立人工 Golden Dataset，不能当作 V4.0 的最终验收真值。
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
sys.path.insert(0, str(ROOT / '源码'))
import core  # noqa: E402
import request_ids  # noqa: E402
import metrics as metrics_mod  # noqa: E402

AUDIT_PATH = ROOT / '测试' / '全品类准确度审计.py'
spec = importlib.util.spec_from_file_location('wf_audit_baseline', AUDIT_PATH)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

SNAP = ROOT / '26新品对色核查' / '20261215_全品类审计' / 'data'
OUT = ROOT / 'V4.0' / 'data'


def load_snapshot():
    test_raw = json.loads((SNAP / 'test_records.json').read_text(encoding='utf-8'))
    order_raw = json.loads((SNAP / 'order_requests.json').read_text(encoding='utf-8'))
    return test_raw, order_raw


def prepare_test(test):
    for rec in test:
        rec['sheet'] = '测试表 · 全品类'
        rec['is_std'] = True
        rec['src'] = 'dd'
        rec['fname'] = ''
        rec['folder'] = ''
        rec['sku'] = ''
        rec['fabric'] = rec.get('fabric_name') or rec.get('fabric_note') or ''
        rec['colors'] = [rec['color']] if rec.get('color') else []
    core.heal_test_fields(test)
    core.prepare_fabric_aliases(test)


def make_req(x):
    r = core.Request(x['color'], x['fabric'], x['raw'], x['raw'])
    r.code = x.get('code') or ''
    r.seq = x.get('seq') or ''
    r.std_code = x.get('std_code') or ''
    r.brand = audit.effective_brand(x) or ''
    r.vendor = x.get('vendor') or ''
    r.request_id = x.get('request_id') or ''
    r.business_fingerprint = x.get('business_fingerprint') or ''
    r.request_batch_id = x.get('request_batch_id') or ''
    r.request_ordinal = x.get('request_ordinal') or 0
    r.request_index = x.get('request_index') or -1
    return r


def rec_color_score(rec, req):
    colors = ([rec.get('color')] if rec.get('color') else []) + \
             list(rec.get('colors') or []) + \
             ([rec.get('pic_color')] if rec.get('pic_color') else [])
    target = getattr(req, 'target', '')
    if not target or not colors:
        return None
    return max(core.color_similarity(target, c) for c in colors if c)


def same_code_color_mismatch(rec, req):
    """与 app_qt_v2.same_code_color_mismatch 等价的只读判断，避免导入 PySide6。"""
    if not rec or rec.get('src') != 'dd':
        return False
    if core.is_test_table_standard(rec, req):
        return False
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip()
    if not std or not core.std_code_in_rec(rec, std, include_text=False):
        return False
    score = rec_color_score(rec, req)
    return score is not None and score < 95


def auto_selected(item, req):
    """复刻 app_qt_v2.py 第 2629-2631 行的自动勾选规则。"""
    cands = item.get('cands') or []
    if not cands:
        return False
    top = cands[0][1]
    return (len(cands) == 1 or cands[0][0] >= 150) and not same_code_color_mismatch(top, req)


def run_match(reqs, test):
    by_cat = collections.defaultdict(list)
    for i, req in enumerate(reqs):
        by_cat[req.get('cat') or ''].append((i, req))
    top = {}
    results = {}
    seconds = 0.0
    for cat, items in by_cat.items():
        pool = [rec for rec in test if rec['cat'] == cat] if cat else test
        req_objs = [(i, make_req(x)) for i, x in items]
        t0 = time.perf_counter()
        out = core.match_requests([r for _, r in req_objs], [], dd_recs=pool)
        seconds += time.perf_counter() - t0
        for (i, _r), item in zip(req_objs, out):
            results[i] = item
            cands = item.get('cands') or []
            top[i] = cands[0][1] if cands else None
    return results, top, seconds


def missing_fields(req):
    fields = []
    if not (req.get('target') or req.get('color')):
        fields.append('color')
    if not req.get('brand'):
        fields.append('brand')
    if not req.get('code'):
        fields.append('code')
    if not req.get('fabric'):
        fields.append('fabric')
    return fields


def evaluate(reqs, test, results, top, seconds, tag):
    expected = {}
    for i, req in enumerate(reqs):
        expected[i] = {r['rid'] for r in audit.match_expected(req, test)}
    cases = []
    rows = []
    reasons = collections.Counter()
    field_reasons = collections.Counter()
    for i, req in enumerate(reqs):
        cat = req.get('cat') or '未分类'
        exp = expected[i]
        item = results[i]
        cands = item.get('cands') or []
        t1 = top[i]
        ok = bool(t1 and t1.get('rid') in exp)
        auto = auto_selected(item, req)
        missing = missing_fields(req)
        topk_hits = {
            str(k): bool(exp and any(c[1].get('rid') in exp for c in cands[:k]))
            for k in (1, 3, 5)
        }
        if exp:
            reason = 'rank_wrong' if t1 and not ok else ('correct' if ok else 'recall_or_guard')
        else:
            # 无旧口径卡的三类必须互斥：错误返回优先于字段缺失/覆盖缺口，
            # 否则同一请求会在 false_return 与 field_missing 两处重复出现。
            if t1:
                reason = 'false_return_no_expected'
            elif missing:
                reason = 'field_missing'
            else:
                reason = 'coverage_gap'
        reasons[reason] += 1
        if not exp:
            for f in missing:
                field_reasons[f] += 1
        cases.append({
            'request_id': req.get('request_id') or '',
            'business_fingerprint': req.get('business_fingerprint') or '',
            'cat': cat,
            'expected_n': len(exp),
            'returned': bool(t1),
            'correct': ok,
            'top1_hit': topk_hits['1'],
            'top3_hit': topk_hits['3'],
            'top5_hit': topk_hits['5'],
            'auto_selected': auto,
            'missing_fields': missing,
        })
        rows.append({
            'snapshot': tag,
            'request_id': req.get('request_id') or '',
            'business_fingerprint': req.get('business_fingerprint') or '',
            'request_batch_id': req.get('request_batch_id') or '',
            'request_ordinal': req.get('request_ordinal') or 0,
            'index': i,
            'product_id': req.get('product_id') or '',
            'cat': cat,
            'raw': req.get('raw') or '',
            'color': req.get('color') or '',
            'target': req.get('target') or '',
            'fabric': req.get('fabric') or '',
            'brand': audit.effective_brand(req) or '',
            'code': req.get('code') or '',
            'std_code': req.get('std_code') or '',
            'expected_n': len(exp),
            'returned': bool(t1),
            'top1_rid': (t1 or {}).get('rid') or '',
            'top1_code': (t1 or {}).get('code') or '',
            'top1_fabric': (t1 or {}).get('fabric_name') or '',
            'top1_color': (t1 or {}).get('color') or '',
            'top1_score': cands[0][0] if cands else '',
            'candidate_n': len(cands),
            'auto_selected': auto,
            'correct': ok,
            'reason': reason,
            'missing_fields': '/'.join(missing),
            'top1_hit': topk_hits['1'],
            'top3_hit': topk_hits['3'],
            'top5_hit': topk_hits['5'],
        })
    metrics = metrics_mod.compute_metrics(cases)
    metrics['batch_seconds'] = round(seconds, 2)
    metrics['avg_ms_per_request'] = round(seconds / len(reqs) * 1000, 2) if reqs else 0.0
    metrics['p50_p95_query_ms'] = None
    cat_rows = []
    for row in metrics_mod.compute_by_category(cases):
        cat = row['cat']
        cat_rows.append({
            'cat': cat,
            'cat_label': audit.CAT_LABEL.get(cat, cat),
            'requests': row['requests'],
            'has_expected': row['has_expected'],
            'returned': row['returned'],
            'correct': row['correct'],
            'wrong': row['wrong_return'],
            'none': row['no_result'],
            'precision': row['precision'],
            'coverage_recall': row['coverage_recall'],
            'coverage': row['coverage'],
            'overall_rate': row['overall_correct_rate'],
            'auto_selected': row['auto_selected'],
            'wrong_auto_selected': row['wrong_auto_selected'],
            'wrong_auto_rate': row['wrong_auto_rate'],
            'auto_selection_coverage': row['auto_selection_coverage'],
            'field_missing_requests': row['field_missing_requests'],
            'top1_recall': row['top1_recall'],
            'top3_recall': row['top3_recall'],
            'top5_recall': row['top5_recall'],
        })
    return metrics, rows, cat_rows, dict(reasons), dict(field_reasons)


def write_csv(path, rows, fields):
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scope', choices=['aw27', 'all'], default='aw27')
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    test_raw, order_raw = load_snapshot()
    test = test_raw['records']
    prepare_test(test)
    all_reqs = order_raw['requests']
    reqs = [r for r in all_reqs if str(r.get('product_id') or '').startswith('AW27')] \
        if args.scope == 'aw27' else all_reqs
    audit_batch_id = f'snapshot:{test_raw.get("version")}:{order_raw.get("version")}:{args.scope}'
    request_ids.assign_request_ids(reqs, batch_id=audit_batch_id,
                                   snapshot_version='V3.8.28')
    tag = f'V3.8.28-FIX-20261215-{args.scope}'
    results, top, seconds = run_match(reqs, test)
    metrics, rows, cat_rows, reasons, field_reasons = evaluate(
        reqs, test, results, top, seconds, tag)
    timing_path = OUT / f'timing_sample_{args.scope}.json'
    if timing_path.exists():
        timing = json.loads(timing_path.read_text(encoding='utf-8'))
        metrics['p50_query_ms'] = timing.get('p50_ms')
        metrics['p95_query_ms'] = timing.get('p95_ms')
        metrics['timing_method'] = timing.get('method')
        metrics['timing_sample'] = timing.get('sample')
    payload = {
        'tag': tag,
        'code_version': 'V3.8.28',
        'snapshot': {
            'test_version': test_raw.get('version'),
            'order_version': order_raw.get('version'),
            'test_records': len(test),
            'order_requests_total': len(all_reqs),
            'scope_requests': len(reqs),
            'source_files': [
                str(SNAP.relative_to(ROOT) / 'test_records.json'),
                str(SNAP.relative_to(ROOT) / 'order_requests.json'),
            ],
        },
        'metrics': metrics,
        'reasons': reasons,
        'field_missing': field_reasons,
        'per_category': cat_rows,
        'notes': [
            'expected 使用旧 match_expected，仅用于旧口径回归，不是独立人工 Golden Dataset。',
            'P50/P95 来自 V4.0/audit/time_sample.py 的逐请求抽样，不是 UI 端到端耗时。',
            'auto_selected 按 app_qt_v2.py 第2629-2631行规则复刻，用于估算错误自动选中率；P0-02 不修改该规则。',
            'request_id 由 snapshot batch_id + 业务指纹 + 重复序号生成，同一快照可重复审计。',
        ],
    }
    (OUT / f'baseline_metrics_{args.scope}.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    write_csv(OUT / f'baseline_cases_{args.scope}.csv', rows, list(rows[0].keys()) if rows else [])
    write_csv(OUT / f'baseline_per_category_{args.scope}.csv', cat_rows, list(cat_rows[0].keys()) if cat_rows else [])
    print(json.dumps(payload['metrics'], ensure_ascii=False))
    print('reasons', payload['reasons'])
    print('field_missing', payload['field_missing'])


if __name__ == '__main__':
    main()
