# -*- coding: utf-8 -*-
"""V4.2 选择策略分层量化（只读）。

同一次引擎运行里，对每条请求分别用三套选择规则算结果：
  V4     : Preview 4 现行 decide_auto
  T1     : policy_v42 的 identity_complete（允许面料/花型未登记）
  T1+T2  : 再加 single_identity_color_similar（颜色相似 ≥95 且身份唯一）
统计自动勾选数量、派生标签正确/错误、被拦下的旧版正确条数。
真值：baseline_cases_all.csv 的 correct（旧规则派生，仅作回归对照）。

输出 V4.1\audit\policy_sweep.json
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

import argparse  # noqa: E402
_ap = argparse.ArgumentParser()
_ap.add_argument('--limit', type=int, default=0)
_ap.add_argument('--out', default='policy_sweep.json')
_args = _ap.parse_args()

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, _args.out)
CASES = os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv')
LEGACY = os.path.join(HERE, 'match_audit_old_vs_new.json')

records = (dd.load_index() or {}).get('records') or []
cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))
if _args.limit:
    cases = cases[:_args.limit]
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

legacy_auto = {}
if os.path.exists(LEGACY):
    rep = json.load(open(LEGACY, encoding='utf-8'))
    for row in rep.get('rows') or []:
        legacy_auto[int(row['i'])] = row
print('legacy rows', len(legacy_auto), flush=True)

views = build_views(records)
ent = EntityIndex()
cfg = EngineConfig()
policies = {
    'V4': (EngineConfig(), decide_auto),
    'T1': (EngineConfig(policy='v42', policy42=Policy42Config(allow_t2=False)), decide_v42),
    'T1T2': (EngineConfig(policy='v42', policy42=Policy42Config(allow_t1=True, allow_t2=True)), decide_v42),
}
stats = {k: Counter() for k in policies}
reasons = Counter()
wrong_samples = []
gain_samples = []

for i, req in enumerate(reqs):
    dec = evaluate_request(req, records, category='', snapshot_version='policy-sweep',
                           entities=ent, config=cfg, record_views=views)
    case = cases[i]
    labeled = int(case.get('expected_n') or 0) > 0
    correct = str(case.get('correct')).strip().lower() == 'true'
    tag = ('labeled_correct' if correct else 'labeled_wrong') if labeled else 'unlabeled'
    for name, (pcfg, fn) in policies.items():
        auto = fn(dec.candidates, pcfg)
        stats[name]['total'] += 1
        stats[name][tag + '_if_auto'] += 1 if auto.auto_selected else 0
        if auto.auto_selected:
            stats[name]['auto'] += 1
            if name != 'V4':
                reasons[auto.decision_reason] += 1
            if name == 'T1T2' and auto.decision_reason in ('identity_complete_color_exact',
                                                           'single_identity_color_similar'):
                if labeled and not correct and len(wrong_samples) < 40:
                    wrong_samples.append({**{'i': i}, **{k: case.get(k) for k in
                                        ('color', 'fabric', 'brand', 'code', 'std_code', 'raw',
                                         'correct', 'top1_rid')}})
                if labeled and correct and len(gain_samples) < 20:
                    gain_samples.append({k: case.get(k) for k in ('color', 'fabric', 'brand', 'code', 'raw')})
    if (i + 1) % 1000 == 0:
        print('engine', i + 1, flush=True)

report = {
    'cases': len(cases),
    'legacy_rows': len(legacy_auto),
    'policies': {k: dict(v) for k, v in stats.items()},
    'v42_reasons': dict(reasons),
    't1t2_wrong_samples': wrong_samples,
    't1t2_labeled_correct_samples': gain_samples,
    'note': ('标签为固定快照的旧规则派生值（expected_n>0 才判定），只用于回归对照；'
             '未标注记录无法给出对错，必须靠 Golden 人工抽样。'),
}
json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print(json.dumps({k: report[k] for k in ('cases', 'policies', 'v42_reasons')}, ensure_ascii=False, indent=1))