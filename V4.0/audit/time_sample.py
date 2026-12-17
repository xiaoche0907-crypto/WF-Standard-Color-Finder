# -*- coding: utf-8 -*-
"""对固定快照做逐请求计时抽样，补 P50/P95 的近似值。"""
import argparse
import collections
import importlib.util
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RB_PATH = ROOT / 'V4.0' / 'audit' / 'run_baseline.py'
spec = importlib.util.spec_from_file_location('rb_time', RB_PATH)
rb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb)
sys.path.insert(0, str(ROOT / '源码'))
import core  # noqa: E402


def percentile(values, p):
    if not values:
        return None
    k = (len(values) - 1) * p
    f = int(k)
    c = min(f + 1, len(values) - 1)
    if f == c:
        return values[int(k)]
    return values[f] * (c - k) + values[c] * (k - f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scope', choices=['aw27', 'all'], default='aw27')
    ap.add_argument('--sample', type=int, default=200)
    args = ap.parse_args()
    test_raw, order_raw = rb.load_snapshot()
    test = test_raw['records']
    rb.prepare_test(test)
    all_reqs = order_raw['requests']
    reqs = [r for r in all_reqs if str(r.get('product_id') or '').startswith('AW27')] \
        if args.scope == 'aw27' else all_reqs
    random.seed(42)
    sample = random.sample(reqs, min(args.sample, len(reqs)))
    pools = {}
    by_cat = collections.defaultdict(list)
    for r in reqs:
        by_cat[r.get('cat') or ''].append(r)
    for cat, items in by_cat.items():
        pools[cat] = [rec for rec in test if rec['cat'] == cat] if cat else test
    times = []
    no_result = 0
    for x in sample:
        cat = x.get('cat') or ''
        r = rb.make_req(x)
        pool = pools[cat]
        t0 = time.perf_counter()
        out = core.match_requests([r], [], dd_recs=pool)
        times.append((time.perf_counter() - t0) * 1000)
        if out and not out[0].get('cands'):
            no_result += 1
    times_sorted = sorted(times)
    result = {
        'scope': args.scope,
        'sample': len(sample),
        'sampled_no_result': no_result,
        'p50_ms': round(percentile(times_sorted, 0.50), 2),
        'p95_ms': round(percentile(times_sorted, 0.95), 2),
        'mean_ms': round(statistics.mean(times_sorted), 2),
        'min_ms': round(times_sorted[0], 2),
        'max_ms': round(times_sorted[-1], 2),
        'method': '逐请求单次 match_requests（含该品类池初始化），非 UI 事件循环端到端耗时',
    }
    out = ROOT / 'V4.0' / 'data' / f'timing_sample_{args.scope}.json'
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
