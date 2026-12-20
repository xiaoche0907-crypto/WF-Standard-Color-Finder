# -*- coding: utf-8 -*-
"""逐条对齐 394（CSV 重建请求）与 376（快照 order_requests 重建请求）的差异案例。

同一 dd 测试表池、同一引擎，只换请求对象，输出逐条状态，列出精确匹配不一致的前若干条
及其原始文本，用于说明「基线不可混用」的具体原因。
"""
import csv
import json
import os
import sys

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0', 'audit'))

import core
import dd
import run_baseline as rb
from matching.engine import EngineConfig
from matching.ui_adapter import run_v2_requests

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'baseline_case_diff.json')
recs = (dd.load_index() or {}).get('records') or []
pool = [r for r in recs if str(r.get('sheet') or '') == '测试表 · 全品类']
cfg = EngineConfig()

cases = list(csv.DictReader(open(os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv'),
                                encoding='utf-8-sig')))
reqs_csv = []
for c in cases:
    r = core.Request(c.get('color', ''), c.get('fabric', ''), '', c.get('raw', ''))
    if c.get('brand'):
        r.brand = c['brand']
        r.vendor = c['brand']
    if c.get('code'):
        r.code = c['code']
    if c.get('std_code'):
        r.std_code = c['std_code']
    reqs_csv.append(r)

_, order_raw = rb.load_snapshot()
reqs_snap = [rb.make_req(x) for x in order_raw['requests']]
print('reqs', len(reqs_csv), len(reqs_snap), flush=True)

res_csv = run_v2_requests(reqs_csv, pool, snapshot_version='diff-csv', config=cfg)
res_snap = run_v2_requests(reqs_snap, pool, snapshot_version='diff-snap', config=cfg)

diff = []
for i, (a, b) in enumerate(zip(res_csv, res_snap)):
    sa = a['v2_status']
    sb = b['v2_status']
    if sa == sb:
        continue
    diff.append({
        'i': i,
        'raw': cases[i].get('raw', ''),
        'csv': {k: cases[i].get(k, '') for k in ('color', 'fabric', 'brand', 'code', 'std_code')},
        'status_csv': sa,
        'status_snap': sb,
        'rid_csv': str(a.get('v2_selected_rid') or ''),
        'rid_snap': str(b.get('v2_selected_rid') or ''),
        'exact_gain_by_csv': sa == 'exact_match' and sb != 'exact_match',
        'exact_gain_by_snap': sb == 'exact_match' and sa != 'exact_match',
    })

from collections import Counter
trans = Counter('{}->{}'.format(x['status_csv'], x['status_snap']) for x in diff)
report = {
    'exact_csv': sum(1 for x in res_csv if x['v2_status'] == 'exact_match'),
    'exact_snap': sum(1 for x in res_snap if x['v2_status'] == 'exact_match'),
    'diff_cases': len(diff),
    'transitions': dict(trans.most_common(12)),
    'exact_only_by_csv': sum(1 for x in diff if x['exact_gain_by_csv']),
    'exact_only_by_snap': sum(1 for x in diff if x['exact_gain_by_snap']),
    'samples_exact_by_csv': [x for x in diff if x['exact_gain_by_csv']][:3],
    'samples_exact_by_snap': [x for x in diff if x['exact_gain_by_snap']][:3],
}
json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print(json.dumps({k: report[k] for k in ('exact_csv', 'exact_snap', 'diff_cases',
                                         'transitions', 'exact_only_by_csv',
                                         'exact_only_by_snap')}, ensure_ascii=False, indent=1))
print(json.dumps(report['samples_exact_by_csv'], ensure_ascii=False, indent=1))