# -*- coding: utf-8 -*-
"""Legacy First 一致性验证：新版工程里的旧引擎 vs 直接调用旧入口。

验证三件事：
1. 适配层输出与原入口 `app_qt.search_dd_test_first` 逐条完全一致（rid、分数、候选数）；
2. 旧版自动勾选判据下的自动条数（这是"旧版能力"的真实值）；
3. 与固定快照 4,147 基线在"基线有候选"的请求上首位是否一致。

用法：python -u V4.1/audit/legacy_first_regress.py [--limit N]
"""
import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '源码'))
sys.path.insert(0, str(ROOT / 'V4.0'))

import core  # noqa: E402
import dd  # noqa: E402
from matching.legacy_adapter import run_legacy_requests  # noqa: E402

AUDIT = ROOT / 'V4.1' / 'audit'
CASES = ROOT / 'V4.0' / 'data' / 'baseline_cases_all.csv'
SNAP = ROOT / '26新品对色核查' / '20261215_全品类审计' / 'data'


def legacy_auto(row):
    cands = row.get('cands') or []
    if not cands:
        return False
    if len(cands) == 1 or (cands[0][0] or 0) >= 150:
        try:
            return not core.same_code_color_mismatch(cands[0][1], row['req'])
        except Exception:
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()

    cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))
    if args.limit:
        cases = cases[:args.limit]
    reqs = []
    for c in cases:
        q = core.Request(c.get('color', ''), c.get('fabric', ''), '', c.get('raw', ''))
        if c.get('brand'):
            q.brand = c['brand']
            q.vendor = c['brand']
        if c.get('code'):
            q.code = c['code']
        if c.get('std_code'):
            q.std_code = c['std_code']
        reqs.append(q)

    recs = list((dd.load_index() or {}).get('records') or [])

    t0 = time.perf_counter()
    via_adapter = run_legacy_requests(reqs, recs)
    elapsed = time.perf_counter() - t0

    import app_qt
    direct = app_qt.search_dd_test_first(reqs, [], recs)

    mismatch = 0
    for a, b in zip(via_adapter, direct):
        ra = [str(r.get('rid')) for _, r in (a.get('cands') or [])]
        rb = [str(r.get('rid')) for _, r in (b.get('cands') or [])]
        sa = [round(float(s or 0), 4) for s, _ in (a.get('cands') or [])]
        sb = [round(float(s or 0), 4) for s, _ in (b.get('cands') or [])]
        if ra != rb or sa != sb:
            mismatch += 1

    auto = 0
    rows = []
    for c, row in zip(cases, via_adapter):
        cands = row.get('cands') or []
        rid = str(cands[0][1].get('rid') or '') if cands else ''
        is_auto = legacy_auto(row)
        auto += 1 if is_auto else 0
        base_rid = (c.get('top1_rid') or '').strip()
        base_ret = (c.get('returned') or '').lower() in ('1', 'true', 'yes')
        rows.append({
            'i': c.get('i', ''), 'raw': c.get('raw', ''),
            'legacy_top_rid': rid,
            'legacy_top_score': cands[0][0] if cands else '',
            'legacy_cand_n': len(cands),
            'legacy_auto': is_auto,
            'base_returned': base_ret, 'base_top_rid': base_rid,
            'same_as_base': (not base_ret) or (base_rid == rid),
            'auto_checkbox': is_auto,
        })

    same_base = sum(1 for r in rows if r['same_as_base'])
    base_ret_n = sum(1 for r in rows if r['base_returned'])
    result = {
        'requests': len(reqs),
        'pool_records': len(recs),
        'adapter_vs_direct_mismatch': mismatch,
        'legacy_auto': auto,
        'legacy_has_candidate': sum(1 for r in rows if r['legacy_cand_n']),
        'baseline_returned': base_ret_n,
        'baseline_top1_same': same_base,
        'baseline_top1_diff': base_ret_n - same_base,
        'elapsed_s': round(elapsed, 1),
        'per_request_ms': round(elapsed * 1000 / max(1, len(reqs)), 2),
        'note': ('legacy_auto 用旧版界面判据（候选唯一或首位分>=150，且非同码异色）；'
                 'baseline_returned 是固定快照 4,147 口径（有候选），两者定义不同，'
                 '对比时只看 baseline 有候选的请求首位是否一致。'),
    }
    (AUDIT / 'legacy_first_regress.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    with open(AUDIT / 'legacy_first_records.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()