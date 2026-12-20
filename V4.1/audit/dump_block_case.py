# -*- coding: utf-8 -*-
"""抽样查看阻塞案例的请求与候选字段（只读）。"""
import csv
import json
import os
import sys

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))

import core  # noqa: E402
import dd  # noqa: E402
from matching.engine import evaluate_request, build_views, EngineConfig  # noqa: E402
from matching.entities import EntityIndex  # noqa: E402

STATUS = sys.argv[1] if len(sys.argv) > 1 else 'color_missing_identity_candidate'
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 600
SHOW = int(sys.argv[3]) if len(sys.argv) > 3 else 8
all_records = (dd.load_index() or {}).get('records') or []
records = [r for r in all_records if str(r.get('sheet') or '').startswith('测试表')]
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
n = 0
for i, req in enumerate(reqs):
    dec = evaluate_request(req, records, category='', entities=ent, config=cfg, record_views=views)
    if dec.auto_selected or dec.status != STATUS or not dec.candidates:
        continue
    top = dec.candidates[0]
    rec = top.record
    print(json.dumps({
        'i': i,
        'req': {'color': req.color, 'target': req.target, 'fabric': req.fabric,
                'brand': getattr(req, 'brand', ''), 'code': req.code,
                'std_code': req.std_code, 'seq': getattr(req, 'seq', '')},
        'ev': top.evidence.to_dict(),
        'top_rec': {k: rec.get(k) for k in ('sheet', 'is_std', 'std_code', 'code', 'codes',
                                            'color', 'colors', 'pic_color', 'fabric_name',
                                            'manufacturer', 'text', 'fname')},
        'cand_n': len(dec.candidates),
    }, ensure_ascii=False))
    n += 1
    if n >= SHOW:
        break