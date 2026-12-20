# -*- coding: utf-8 -*-
"""在测试表池上量化 V4.2 各层放行（只读）。

对比：V4 现状 / T1 / T1+T2 / T1+T2+T3，输出自动数量与派生标签分布。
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
from matching.auto_select import decide_auto  # noqa: E402
from matching.policy_v42 import Policy42Config, decide_v42  # noqa: E402

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 0
POOL = sys.argv[2] if len(sys.argv) > 2 else 'test'
all_records = (dd.load_index() or {}).get('records') or []
records = [r for r in all_records if str(r.get('sheet') or '').startswith('测试表')] \
    if POOL == 'test' else all_records
cases = list(csv.DictReader(open(os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv'),
                                encoding='utf-8-sig')))
if LIMIT:
    cases = cases[:LIMIT]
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
base = EngineConfig()
variants = {
    'V4': (base, decide_auto),
    'T1': (EngineConfig(policy='v42', policy42=Policy42Config(allow_t2=False, allow_t3=False)), decide_v42),
    'T1T2': (EngineConfig(policy='v42', policy42=Policy42Config(allow_t2=True, allow_t3=False)), decide_v42),
    'T1T2T3': (EngineConfig(policy='v42', policy42=Policy42Config(allow_t2=True, allow_t3=True)), decide_v42),
}
st = {k: Counter() for k in variants}
reasons = Counter()
samples = []
for i, req in enumerate(reqs):
    dec = evaluate_request(req, records, category='', entities=ent, config=base, record_views=views)
    case = cases[i]
    labeled = int(case.get('expected_n') or 0) > 0
    correct = str(case.get('correct')).strip().lower() == 'true'
    tag = ('labeled_correct' if correct else 'labeled_wrong') if labeled else 'unlabeled'
    for name, (cfg, fn) in variants.items():
        d = fn(dec.candidates, cfg)
        st[name]['total'] += 1
        st[name][tag + '_if_auto'] += 1 if d.auto_selected else 0
        if d.auto_selected:
            st[name]['auto'] += 1
            if name == 'T1T2T3':
                reasons[d.decision_reason] += 1
                if d.decision_reason != 'single_exact_evidence_chain' and len(samples) < 25:
                    samples.append({'i': i, 'reason': d.decision_reason, 'color': case.get('color'),
                                    'fabric': case.get('fabric'), 'std_code': case.get('std_code'),
                                    'labeled': labeled, 'correct': correct,
                                    'top': {k: dec.candidates[0].record.get(k) for k in
                                            ('std_code', 'color', 'fabric_name', 'manufacturer', 'fname')}})
    if (i + 1) % 2000 == 0:
        print('engine', i + 1, flush=True)

rep = {'pool': POOL, 'records': len(records), 'cases': len(cases),
       'stats': {k: dict(v) for k, v in st.items()},
       't3_reasons': dict(reasons), 'samples': samples}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tier_measure_%s.json' % POOL)
json.dump(rep, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(json.dumps({k: rep[k] for k in ('pool', 'records', 'cases', 'stats', 't3_reasons')},
                 ensure_ascii=False, indent=1))