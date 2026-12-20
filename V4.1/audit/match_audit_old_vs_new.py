# -*- coding: utf-8 -*-
"""旧版（V3.8.28 查色链）与新引擎逐请求对账。

用途：为「新版是否退化」提供逐条证据，而不是只比总数。
- 旧版：直接调用 app_qt.search_dd_test_first（V3.8.28 的查色链），
  自动勾选按旧版 UI 规则：cands 非空 and (唯一候选 or 首位分≥150) and 非同码异色。
- 新版：V4 matching（A 组，不接插件补全）。
- 真值：固定快照里的 baseline 结果（旧规则派生标签，只作回归对照，不是人工真值）。

输出 V4.1\audit\match_audit_old_vs_new.json
"""
import argparse
import csv
import json
import os
import sys
from collections import Counter, defaultdict

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))

import core  # noqa: E402
import dd  # noqa: E402
import app_qt  # noqa: E402
from matching.engine import EngineConfig  # noqa: E402
from matching.ui_adapter import run_v2_requests  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'match_audit_old_vs_new.json')
CASES = os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv')

ap = argparse.ArgumentParser()
ap.add_argument('--limit', type=int, default=0)
ap.add_argument('--pool', default='test', choices=['test', 'all'])
args = ap.parse_args()

all_records = (dd.load_index() or {}).get('records') or []
if args.pool == 'test':
    records = [r for r in all_records if str(r.get('sheet') or '').startswith('测试表')]
else:
    records = all_records
cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))
if args.limit:
    cases = cases[:args.limit]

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

old = app_qt.search_dd_test_first(reqs, [], records, category='', topn=6, dd_topn=5)
print('legacy done', flush=True)
new = run_v2_requests(reqs, records, snapshot_version='remediation-audit', config=EngineConfig())
print('v4 done', flush=True)


def rec_color_score(rec, req):
    colors = ([rec.get('color')] if rec.get('color') else []) + \
        list(rec.get('colors') or []) + ([rec.get('pic_color')] if rec.get('pic_color') else [])
    target = str(getattr(req, 'target', '') or '')
    if not target or not colors:
        return None
    vals = [core.color_similarity(target, c) for c in colors if c]
    return max(vals) if vals else None


def same_code_color_mismatch(rec, req):
    if not rec or rec.get('src') != 'dd':
        return False
    if core.is_test_table_standard(rec, req):
        return False
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip()
    if not std or not core.std_code_in_rec(rec, std, include_text=False):
        return False
    s = rec_color_score(rec, req)
    return s is not None and s < 95


rows = []
cnt = Counter()
for i, (o, n, case, req) in enumerate(zip(old, new, cases, reqs)):
    oc = o.get('cands') or []
    o_top = oc[0][1] if oc else None
    o_score = oc[0][0] if oc else 0
    o_auto = bool(oc) and (len(oc) == 1 or o_score >= 150) and not same_code_color_mismatch(o_top, req)
    n_auto = bool(n.get('v2_auto_selected'))
    exp_ok = str(case.get('correct')).strip().lower() == 'true'
    labeled = int(case.get('expected_n') or 0) > 0
    base_rid = case.get('top1_rid') or ''
    o_rid = str(o_top.get('rid') or '') if o_top else ''
    n_rid = str(n.get('v2_selected_rid') or '')
    o_std = bool(o_top is not None and core.is_standard_record(o_top))
    n_std = False
    if n_rid:
        for _s, rec in (n.get('cands') or []):
            if str(rec.get('rid') or '') == n_rid:
                n_std = bool(core.is_standard_record(rec))
                break

    kind = []
    if o_auto and n_auto:
        kind.append('both_auto_same' if o_rid == n_rid else 'both_auto_diff')
    elif o_auto and not n_auto:
        kind.append('old_auto_new_blocked')
    elif n_auto and not o_auto:
        kind.append('new_auto_only')
    else:
        kind.append('neither')
    cnt['|'.join(kind)] += 1
    if o_auto != n_auto:
        cnt[('old_auto' if o_auto else 'new_auto') + '_' + ('correct' if exp_ok else 'wrong')] += 1
    rows.append({
        'i': i, 'raw': case.get('raw', ''), 'kind': '|'.join(kind),
        'old_auto': o_auto, 'new_auto': n_auto,
        'old_rid': o_rid, 'new_rid': n_rid, 'old_score': o_score,
        'old_std_image': o_std, 'new_std_image': n_std,
        'baseline_correct': exp_ok, 'labeled': labeled, 'baseline_top1_rid': base_rid,
        'old_same_as_baseline': (o_rid == base_rid) if base_rid else None,
        'new_status': n.get('v2_status'), 'new_reason': n.get('v2_decision_reason'),
    })

old_auto_n = sum(1 for r in rows if r['old_auto'])
new_auto_n = sum(1 for r in rows if r['new_auto'])
old_auto_std = [r for r in rows if r['old_auto'] and r['old_std_image']]
old_auto_std_labeled = [r for r in old_auto_std if r['labeled']]
old_auto_std_ok = [r for r in old_auto_std_labeled if r['baseline_correct']]
old_auto_std_bad = [r for r in old_auto_std_labeled if not r['baseline_correct']]
old_auto_correct = sum(1 for r in rows if r['old_auto'] and r['baseline_correct'])
old_auto_wrong = old_auto_n - old_auto_correct
blocked_old_correct = [r for r in rows if r['old_auto'] and not r['new_auto'] and r['labeled'] and r['baseline_correct']]
blocked_old_wrong = [r for r in rows if r['old_auto'] and not r['new_auto'] and r['labeled'] and not r['baseline_correct']]
old_auto_nonstd = sum(1 for r in rows if r['old_auto'] and not r['old_std_image'])

report = {
    'cases': len(rows),
    'labeled_cases': sum(1 for r in rows if r['labeled']),
    'legacy_auto': old_auto_n,
    'legacy_auto_std_image': len(old_auto_std),
    'legacy_auto_with_product_image': old_auto_nonstd,
    'legacy_auto_std_labeled': len(old_auto_std_labeled),
    'legacy_auto_std_correct': len(old_auto_std_ok),
    'legacy_auto_std_wrong': len(old_auto_std_bad),
    'legacy_auto_correct_by_baseline': old_auto_correct,
    'legacy_auto_wrong_by_baseline': old_auto_wrong,
    'v4_auto': new_auto_n,
    'kinds': dict(cnt),
    'old_correct_but_new_blocked': len(blocked_old_correct),
    'old_wrong_but_new_blocked': len(blocked_old_wrong),
    'samples_blocked_correct': blocked_old_correct[:15],
    'samples_blocked_wrong': blocked_old_wrong[:8],
    'note': ('baseline_correct 来自固定快照的旧规则派生标签，只用于回归对照；'
             '真正准确率仍需人工 Golden。old_std_image 表示旧版选中记录是否被表内标为标准色。'),
}
json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print(json.dumps({k: report[k] for k in ('cases', 'labeled_cases', 'legacy_auto', 'legacy_auto_std_image',
                                         'legacy_auto_with_product_image', 'legacy_auto_std_correct',
                                         'legacy_auto_std_wrong', 'v4_auto',
                                         'old_correct_but_new_blocked', 'old_wrong_but_new_blocked')},
                 ensure_ascii=False, indent=1))
print('kinds', dict(cnt))