# -*- coding: utf-8 -*-
"""全量（10,831）诊断 + V4.2 分层量化 + 与旧版自动勾选交叉（只读）。

输出 V4.1\audit\full_diag.json：
- tiers: V4 / T1 / T1T2 / T1T2T3 的自动数与派生标签分布
- blocked_by: 旧版自动但新版未自动的 5,073 条卡在哪一层
- recall_gap: 其中新版根本没有任何标准色原图候选的条数
- rows: 逐条紧凑记录（i/legacy_auto/v4_auto/v42_auto/std_cand_n/block_reason/labeled/correct）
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

HERE = os.path.dirname(os.path.abspath(__file__))
POOL = sys.argv[1] if len(sys.argv) > 1 else 'test'
all_records = (dd.load_index() or {}).get('records') or []
records = [r for r in all_records if str(r.get('sheet') or '').startswith('测试表')] \
    if POOL == 'test' else all_records
cases = list(csv.DictReader(open(os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv'),
                                encoding='utf-8-sig')))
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
print('records', len(records), 'cases', len(cases), flush=True)

legacy = {}
if os.path.exists(os.path.join(HERE, 'match_audit_old_vs_new.json')):
    rep = json.load(open(os.path.join(HERE, 'match_audit_old_vs_new.json'), encoding='utf-8'))
    for row in rep.get('rows') or []:
        legacy[int(row['i'])] = row
print('legacy rows', len(legacy), flush=True)

views = build_views(records)
ent = EntityIndex()
base = EngineConfig()
variants = {
    'V4': (base, decide_auto),
    'T3': (EngineConfig(policy='v42', policy42=Policy42Config(allow_t1=False, allow_t2=False,
                                                              allow_t3=True)), decide_v42),
    'T3T6': (EngineConfig(policy='v42', policy42=Policy42Config(allow_t1=False, allow_t2=False,
                                                                allow_t3=True, allow_t6=True)), decide_v42),
    'T3T6T7': (EngineConfig(policy='v42', policy42=Policy42Config(allow_t1=False, allow_t2=False,
                                                                  allow_t3=True, allow_t6=True,
                                                                  allow_t7=True)), decide_v42),
}
st = {k: Counter() for k in variants}
blocked = Counter()
rows = []
reasons42 = Counter()

for i, req in enumerate(reqs):
    dec = evaluate_request(req, records, category='', snapshot_version='full-diag',
                           entities=ent, config=base, record_views=views)
    case = cases[i]
    labeled = int(case.get('expected_n') or 0) > 0
    correct = str(case.get('correct')).strip().lower() == 'true'
    tag = ('labeled_correct' if correct else 'labeled_wrong') if labeled else 'unlabeled'
    std = [c for c in dec.candidates if c.evidence.standard_source]
    out = {}
    for name, (cfg, fn) in variants.items():
        src = std if name != 'V4' else dec.candidates
        d = fn(src, cfg)
        out[name] = d.selected_rid if d.auto_selected else ''
        if d.auto_selected:
            st[name]['auto'] += 1
            st[name][tag] += 1
            if name == 'T3T6T7':
                reasons42[d.decision_reason] += 1
    leg = bool(legacy.get(i, {}).get('old_auto'))
    if leg and not out['T3T6T7']:
        if not std:
            blocked['recall_gap_no_std_candidate'] += 1
        else:
            top = std[0].evidence
            key = '|'.join([top.manufacturer_status, top.fabric_status, top.std_code_status,
                            top.color_status, top.source_status,
                            ','.join(top.conflict_codes) or 'clean'])
            blocked[key] += 1
    rows.append({'i': i, 'legacy': leg, 'v4': out['V4'], 'v42': out['T3T6T7'],
                 'std_n': len(std), 'cand_n': len(dec.candidates),
                 'status': dec.status, 'labeled': labeled, 'correct': correct,
                 'color': case.get('color'), 'fabric': case.get('fabric'),
                 'std_code': case.get('std_code')})
    if (i + 1) % 2000 == 0:
        print('engine', i + 1, flush=True)

rep_out = {
    'pool': POOL, 'records': len(records), 'cases': len(cases),
    'tiers': {k: dict(v) for k, v in st.items()},
    'v42_reasons': dict(reasons42),
    'legacy_auto_but_v42_blocked': sum(blocked.values()),
    'blocked_by': blocked.most_common(25),
    'rows': rows,
}
json.dump(rep_out, open(os.path.join(HERE, 'full_diag_%s.json' % POOL), 'w', encoding='utf-8'),
          ensure_ascii=False)
print(json.dumps({k: rep_out[k] for k in ('pool', 'tiers', 'v42_reasons',
                                          'legacy_auto_but_v42_blocked', 'blocked_by')},
                 ensure_ascii=False, indent=1))
