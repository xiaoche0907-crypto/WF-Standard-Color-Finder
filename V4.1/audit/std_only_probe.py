# -*- coding: utf-8 -*-
"""量化「只在标准色原图候选里做判定」能恢复多少自动勾选（只读）。

V4 现状会把产品图候选排进前 12 并参与冲突判定，导致本来有一张干净的
标准色原图、却因为产品图的 conflict 被整条挡下。这里对比：
  A 现状 decide_auto(全部候选)
  B 现状 decide_auto(仅 standard_source 候选)
  C decide_v42(仅 standard_source 候选)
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

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 800
records = (dd.load_index() or {}).get('records') or []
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
v42 = EngineConfig(policy='v42', policy42=Policy42Config())
st = {k: Counter() for k in ('A', 'B', 'C', 'C2')}
diff = []
for i, req in enumerate(reqs):
    dec = evaluate_request(req, records, category='', entities=ent, config=cfg, record_views=views)
    std = [c for c in dec.candidates if c.evidence.standard_source]
    a = decide_auto(dec.candidates, cfg)
    b = decide_auto(std, cfg)
    c = decide_v42(std, v42)
    c2 = decide_v42(dec.candidates, v42)
    case = cases[i]
    labeled = int(case.get('expected_n') or 0) > 0
    correct = str(case.get('correct')).strip().lower() == 'true'
    tag = ('labeled_correct' if correct else 'labeled_wrong') if labeled else 'unlabeled'
    for name, d in (('A', a), ('B', b), ('C', c), ('C2', c2)):
        st[name]['total'] += 1
        if d.auto_selected:
            st[name]['auto'] += 1
            st[name][tag] += 1
    if c.auto_selected and not a.auto_selected and len(diff) < 12:
        diff.append({'i': i, 'color': case.get('color'), 'fabric': case.get('fabric'),
                     'brand': case.get('brand'), 'std_code': case.get('std_code'),
                     'reason': c.decision_reason, 'labeled': labeled, 'correct': correct})

rep = {'limit': LIMIT, 'stats': {k: dict(v) for k, v in st.items()},
       'C_gain_samples': diff,
       'legend': 'A=全部候选+V4判据 B=仅标准色候选+V4判据 C=仅标准色候选+V4.2分层 C2=全部候选+V4.2分层'}
print(json.dumps(rep, ensure_ascii=False, indent=1))