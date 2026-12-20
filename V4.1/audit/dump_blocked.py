# -*- coding: utf-8 -*-
"""抽样：旧版选中、V4.2 仍被拦下的案例明细（只读）。"""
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

STATUS = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 6
all_records = (dd.load_index() or {}).get('records') or []
records = [r for r in all_records if str(r.get('sheet') or '').startswith('测试表')]
cases = list(csv.DictReader(open(os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv'),
                                encoding='utf-8-sig')))
diag = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   'full_diag_test.json'), encoding='utf-8'))
want = [r['i'] for r in diag['rows']
        if not r['v42'] and str(cases[r['i']].get('returned')).lower() == 'true'
        and r['status'] == STATUS]
print('match', len(want))

views = build_views(records)
ent = EntityIndex()
cfg = EngineConfig()


def build(i):
    c = cases[i]
    r = core.Request(c.get('color', ''), c.get('fabric', ''), '', c.get('raw', ''))
    if c.get('brand'):
        r.brand = c['brand']
        r.vendor = c['brand']
    if c.get('code'):
        r.code = c['code']
    if c.get('std_code'):
        r.std_code = c['std_code']
    return r


for i in want[:N]:
    req = build(i)
    dec = evaluate_request(req, records, category='', entities=ent, config=cfg, record_views=views)
    top = dec.candidates[0] if dec.candidates else None
    print(json.dumps({
        'i': i,
        'req': {'color': req.color, 'target': getattr(req, 'target', ''),
                'fabric': req.fabric, 'brand': getattr(req, 'brand', ''),
                'code': req.code, 'std_code': req.std_code},
        'status': dec.status,
        'top': None if not top else {
            'ev': top.evidence.to_dict(),
            'std_code': top.record.get('std_code'), 'code': top.record.get('code'),
            'color': top.record.get('color'), 'fabric_name': top.record.get('fabric_name'),
            'manufacturer': top.record.get('manufacturer'),
            'text': top.record.get('text'), 'is_std': top.record.get('is_std')},
        'std_n': sum(1 for c in dec.candidates if c.evidence.standard_source),
    }, ensure_ascii=False))