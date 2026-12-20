# -*- coding: utf-8 -*-
"""V4.2 Match Preview 2：双池独立召回 + T3 全池查重的全量实测（只读）。

统一口径：
- 请求集合：baseline_cases_all.csv 全 10,831 条（不抽样、不筛）
- 标准色池：测试表 + is_std + 有图（1,496 条量级）
- 旧版口径：快照 returned / top1_rid（V3.8.28 在固定快照上的决定）
- 新版：同一批请求、同一份钉钉索引、同一 EntityIndex
- 标签：快照派生标签（expected_n>0 才有 correct），只作回归对照

输出：
- V4.1/audit/preview2_metrics.json（分档汇总）
- V4.1/audit/preview2_records.csv（逐条：旧版/Preview4/Preview2 的选中与状态）
"""
import csv
import json
import os
import sys
import time
from collections import Counter

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))

import core  # noqa: E402
import dd  # noqa: E402
from matching.engine import evaluate_request, build_views, EngineConfig  # noqa: E402
from matching.entities import EntityIndex  # noqa: E402
from matching.policy_v42 import Policy42Config  # noqa: E402
from matching.pools import MatchPools  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv')
records = (dd.load_index() or {}).get('records') or []
cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))
reqs = []
for c in cases:
    r = core.Request(c.get('color', ''), c.get('fabric', ''), '', c.get('raw', ''))
    if c.get('brand'):
        r.brand = c['brand']
        r.vendor = c['brand']
    if c.get('code'):
        r.code = c['code']
    if c.get('std_code'):
        r.std_code = c['std_code']
    reqs.append(r)

views = build_views(records)
pools = MatchPools(records, views=views)
print('records %d  std_pool %d  aux_pool %d' % (len(records), len(pools.std), len(pools.aux)), flush=True)

ent = EntityIndex()
cfg_v4 = EngineConfig()
cfg_p4 = EngineConfig(policy='v42', policy42=Policy42Config(allow_t1=True, allow_t2=False,
                                                           allow_t3=True))
cfg_p2 = EngineConfig(policy='v42', dual_pool=True,
                      policy42=Policy42Config(allow_t1=True, allow_t2=False, allow_t3=True))

stats = {k: Counter() for k in ('old', 'v4', 'p4', 'p2')}
rows = []
t0 = time.time()
for i, req in enumerate(reqs):
    case = cases[i]
    labeled = int(case.get('expected_n') or 0) > 0
    correct = str(case.get('correct')).strip().lower() == 'true'
    old_ret = str(case.get('returned')).strip().lower() == 'true'
    old_rid = str(case.get('top1_rid') or '')

    d4 = evaluate_request(req, records, category='', entities=ent, config=cfg_v4, record_views=views)
    dp4 = evaluate_request(req, records, category='', entities=ent, config=cfg_p4, record_views=views)
    dp2 = evaluate_request(req, records, category='', entities=ent, config=cfg_p2,
                           record_views=views, pools=pools)

    def tag(name, rid):
        if not rid:
            return
        stats[name]['auto'] += 1
        if labeled:
            stats[name]['labeled_correct' if correct else 'labeled_wrong'] += 1
        else:
            stats[name]['unlabeled'] += 1
        if old_rid and rid == old_rid:
            stats[name]['same_as_old'] += 1

    stats['old']['auto'] += 1 if old_ret else 0
    tag('v4', d4.selected_rid)
    tag('p4', dp4.selected_rid)
    tag('p2', dp2.selected_rid)

    if dp2.selected_rid:
        stats['p2']['auto_std_only'] += 1
    st = dp2.status
    stats['p2'][('status_' + st)] += 1
    # 标准色召回覆盖：请求在本池内是否有任何标准色候选
    if dp2.candidates:
        stats['p2']['has_std_candidate'] += 1
        top = dp2.candidates[0]
        if labeled and top.rid == old_rid:
            stats['p2']['top1_matches_old_label'] += 1
        if labeled and correct and top.rid == old_rid:
            stats['p2']['top1_labeled_correct'] += 1
        if top.status == 'color_missing_identity_candidate' and top.identity_peer_count:
            stats['p2']['t3_blocked_by_full_pool_peers'] += 1
        if top.aux_conflict_codes:
            stats['p2']['t3_blocked_by_aux_color_conflict'] += 1
        stats['p2']['top1_' + top.status] += 1
    else:
        stats['p2']['no_std_candidate'] += 1

    rows.append({
        'i': i, 'raw': case.get('raw', ''), 'color': case.get('color', ''),
        'brand': case.get('brand', ''), 'code': case.get('code', ''),
        'std_code': case.get('std_code', ''),
        'labeled': int(labeled), 'correct': int(correct),
        'old_returned': int(old_ret), 'old_rid': old_rid,
        'v4_rid': d4.selected_rid, 'v4_status': d4.status,
        'p4_rid': dp4.selected_rid, 'p4_status': dp4.status,
        'p2_rid': dp2.selected_rid, 'p2_status': dp2.status,
        'p2_reason': dp2.decision_reason,
        'p2_cand_n': len(dp2.candidates),
        'p2_top_rid': dp2.candidates[0].rid if dp2.candidates else '',
        'p2_top_peers': dp2.candidates[0].identity_peer_count if dp2.candidates else 0,
    })
    if (i + 1) % 2000 == 0:
        print('engine %d  %.0fs' % (i + 1, time.time() - t0), flush=True)

with open(os.path.join(HERE, 'preview2_records.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

# 归因：旧版选中 vs 新版
for r in rows:
    if r['old_returned'] and r['p2_rid'] and r['p2_rid'] == r['old_rid']:
        stats['p2']['agree_with_old'] += 1
    if r['old_returned'] and r['p2_rid'] and r['p2_rid'] != r['old_rid']:
        stats['p2']['diff_from_old'] += 1
    if r['old_returned'] and not r['p2_rid']:
        stats['p2']['old_but_blocked'] += 1

report = {
    'cases': len(cases), 'records': len(records),
    'std_pool': len(pools.std), 'aux_pool': len(pools.aux),
    'stats': {k: dict(v) for k, v in stats.items()},
    'elapsed_s': round(time.time() - t0, 1),
    'note': ('old=快照 returned 口径；v4=Preview4；p4=Preview1（混池+T3）；'
             'p2=双池+T3全池查重。标签为派生值，非人工真值。'),
}
json.dump(report, open(os.path.join(HERE, 'preview2_metrics.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=2)
print(json.dumps(report, ensure_ascii=False, indent=1))