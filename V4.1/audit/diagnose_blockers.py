# -*- coding: utf-8 -*-
"""诊断：V4 未自动勾选的请求，到底卡在哪一层证据（只读）。

输出每一档的请求数、其中有多少条「候选里存在来源可靠的标准色原图」，
以及 top 组合。用于判断是召回不足、字段缺失还是规则过严。
"""
import csv
import json
import os
import sys
from collections import Counter

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))

import core  # noqa: E402
import dd  # noqa: E402
from matching.engine import evaluate_request, build_views, EngineConfig  # noqa: E402
from matching.entities import EntityIndex  # noqa: E402

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 800
POOL = sys.argv[2] if len(sys.argv) > 2 else 'all'
all_records = (dd.load_index() or {}).get('records') or []
records = [r for r in all_records if str(r.get('sheet') or '').startswith('测试表')] \
    if POOL == 'test' else all_records
cases = list(csv.DictReader(open(os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv'),
                                encoding='utf-8-sig')))[:LIMIT]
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
ent = EntityIndex()
cfg = EngineConfig()
combo = Counter()
stage = Counter()
samples = {}
for i, req in enumerate(reqs):
    dec = evaluate_request(req, records, category='', entities=ent, config=cfg, record_views=views)
    case = cases[i]
    if dec.auto_selected:
        stage['already_auto'] += 1
        continue
    if not dec.candidates:
        stage['no_candidate'] += 1
        key = 'no_candidate'
    else:
        top = dec.candidates[0]
        ev = top.evidence
        has_std = any(c.evidence.standard_source for c in dec.candidates)
        key = '|'.join([ev.manufacturer_status, ev.fabric_status, ev.std_code_status,
                        ev.color_status, ev.source_status,
                        'conf' if ev.conflict_codes else 'clean', str(len(dec.candidates))])
        if has_std:
            stage['has_std_candidate'] += 1
        else:
            stage['no_std_candidate'] += 1
    combo[key] += 1
    if key not in samples:
        samples[key] = {'i': i, 'color': case.get('color'), 'fabric': case.get('fabric'),
                        'brand': case.get('brand'), 'code': case.get('code'),
                        'std_code': case.get('std_code'), 'status': dec.status,
                        'reasons': list(dec.reason_codes)}

print(json.dumps({'limit': LIMIT, 'stage': dict(stage),
                  'top_combos': combo.most_common(15)}, ensure_ascii=False, indent=1))
for key, n in combo.most_common(8):
    print(n, key, json.dumps(samples.get(key), ensure_ascii=False))