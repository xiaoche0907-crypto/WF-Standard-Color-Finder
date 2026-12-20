# -*- coding: utf-8 -*-
"""10,831 条全量固定快照回归：字段补全前后对比，重点看退化与新增自动勾选安全性。

口径：
- A 组 = 现有 dd 索引（不补全）
- B 组 = 插件补全后的 dd 索引（同一引擎、同一批请求）
- 退化 = A 自动勾选、B 未自动勾选或选中记录不同
- 新增自动勾选 = A 未勾选、B 勾选；逐条用「厂家+面料+色号」硬证据判断安全性
"""
import csv
import json
import os
import sys
import time
from collections import Counter

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
SRC = r'E:\标准色查找器\new-chat\标准色助手\源码'
V4 = r'E:\标准色查找器\new-chat\标准色助手\V4.0'
sys.path.insert(0, SRC)
sys.path.insert(0, V4)

import core
import dd
import plugin_index
from matching.engine import EngineConfig
from matching.ui_adapter import run_v2_requests

CASES = os.path.join(V4, 'data', 'baseline_cases_all.csv')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'preview3_regression_10831.json')

t0 = time.time()
recs = (dd.load_index() or {}).get('records') or []
print('dd 索引', len(recs))

cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))
print('快照请求', len(cases))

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

cfg = EngineConfig()
t1 = time.time()
a = run_v2_requests(reqs, recs, snapshot_version='snapshot-all-10831', config=cfg)
print('A 组 %.1fs' % (time.time() - t1))
t2 = time.time()
filled = plugin_index.enrich(recs)
print('补全', filled)
b = run_v2_requests(reqs, recs, snapshot_version='snapshot-all-10831', config=cfg)
print('B 组 %.1fs' % (time.time() - t2))
b_aug = plugin_index.augment_results(b)

by_rid = {str(r.get('rid')): r for r in recs}


def pick(item):
    return str(item.get('v2_selected_rid') or ''), bool(item.get('v2_auto_selected'))


regressions, new_auto, new_no_std = [], [], []
for i, (x, y) in enumerate(zip(a, b_aug)):
    rid_a, auto_a = pick(x)
    rid_b, auto_b = pick(y)
    if auto_a and not auto_b:
        regressions.append({'i': i, 'req': cases[i].get('raw', ''),
                            'kind': 'lost_auto', 'rid_a': rid_a, 'status_a': x['v2_status'],
                            'status_b': y['v2_status']})
    elif auto_a and auto_b and rid_a != rid_b:
        regressions.append({'i': i, 'req': cases[i].get('raw', ''),
                            'kind': 'changed_rid', 'rid_a': rid_a, 'rid_b': rid_b,
                            'status_a': x['v2_status'], 'status_b': y['v2_status']})
    if auto_b and not auto_a:
        rec = by_rid.get(rid_b) or {}
        ev = {
            'vendor': str(rec.get('manufacturer') or ''),
            'fabric': str(rec.get('fabric_name') or ''),
            'code': str(rec.get('code') or rec.get('std_code') or ''),
        }
        req = reqs[i]
        match = {
            'vendor': bool(ev['vendor']) and ev['vendor'] in (req.vendor or req.brand or ''),
            'fabric': bool(ev['fabric']) and ev['fabric'] in (req.fabric_name or req.fabric or ''),
            'code': bool(ev['code']) and ev['code'] in (req.code or '', req.std_code or ''),
        }
        new_auto.append({'i': i, 'req': cases[i].get('raw', ''), 'rid': rid_b,
                         'status_b': y['v2_status'], 'evidence': ev, 'match': match,
                         'safe': all(match.values())})
    if y['v2_status'] == 'identified_no_std':
        new_no_std.append({'i': i, 'req': cases[i].get('raw', '')})


def summarize(res):
    st = Counter(i['v2_status'] for i in res)
    return {'auto': sum(1 for i in res if i.get('v2_auto_selected')),
            'status': dict(st)}


report = {
    'cases': len(cases),
    'filled': filled,
    'A': summarize(a),
    'B': summarize(b_aug),
    'regressions': regressions,
    'new_auto': new_auto,
    'new_auto_safe': sum(1 for x in new_auto if x['safe']),
    'new_auto_unsafe': [x for x in new_auto if not x['safe']],
    'new_identified_no_std': len(new_no_std),
    'elapsed_s': round(time.time() - t0, 1),
}
json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

print(json.dumps({
    'cases': report['cases'],
    'A_auto': report['A']['auto'],
    'B_auto': report['B']['auto'],
    'regressions': len(regressions),
    'new_auto': len(new_auto),
    'new_auto_safe': report['new_auto_safe'],
    'new_identified_no_std': report['new_identified_no_std'],
    'elapsed_s': report['elapsed_s'],
}, ensure_ascii=False, indent=2))
print('regression detail', json.dumps(regressions[:5], ensure_ascii=False))
print('unsafe new_auto', json.dumps(report['new_auto_unsafe'][:5], ensure_ascii=False))