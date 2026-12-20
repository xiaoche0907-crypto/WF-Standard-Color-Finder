# -*- coding: utf-8 -*-
"""证据审计（只读）：把「有权威标准色图但未自动勾选」的请求拆成可解释的几类。

口径与 preview4_auto_rate_analysis.py 完全一致：
- 固定快照 V4.0\data\baseline_cases_all.csv（10,831 条）
- dd 索引，不接入插件字段补全（A 组）
- V4 引擎默认 EngineConfig（颜色缺失补偿关闭）

不修改任何阈值、不放宽规则。只额外统计：在「四项证据齐但仍未自动」的请求里，
同一身份（厂家 + 标准色号形态）究竟有几条不同的标准色记录 —— 用来区分
「同身份多图」与「多身份歧义」，为后续是否值得优化提供事实，而不是结论。

输出 V4.1\audit\preview4_evidence_audit.json
"""
import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))

import core  # noqa: E402
import dd  # noqa: E402
from matching.engine import EngineConfig  # noqa: E402
from matching.ui_adapter import run_v2_requests  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'preview4_evidence_audit.json')
CASES = os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv')

recs = (dd.load_index() or {}).get('records') or []
cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))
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
print('records', len(recs), 'requests', len(reqs), flush=True)
res = run_v2_requests(reqs, recs, snapshot_version='evidence-audit', config=EngineConfig())
print('engine done', flush=True)


def compact(s):
    return re.sub(r'[\s_\-—–·,，。.;；:：/\\]+', '', str(s or '')).upper()


def std_forms(std):
    s = compact(std)
    if not s:
        return frozenset()
    forms = {s}
    if s.isdigit() and len(s) >= 3:
        forms.add('E' + s)
    elif s.startswith('E') and s[1:].isdigit():
        forms.add(s[1:])
    return frozenset(forms)


def is_std_rec(rec):
    return rec.get('src') == 'dd' and core.is_standard_record(rec)


def color_score(rec, req):
    colors = ([rec.get('color')] if rec.get('color') else []) + \
        list(rec.get('colors') or []) + ([rec.get('pic_color')] if rec.get('pic_color') else [])
    target = getattr(req, 'target', '')
    if not target or not colors:
        return None
    return max(core.color_similarity(target, c) for c in colors if c)


def ev_flags(rec, req):
    maker = (core.record_maker(rec) or '').strip()
    fabric = (core.record_fabric_name(rec) or '').strip()
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip()
    vendor_ok = bool(maker) and (
        maker in (getattr(req, 'vendor', '') or getattr(req, 'brand', '') or '')
        or (getattr(req, 'vendor', '') or getattr(req, 'brand', '') or '') in maker)
    code_ok = bool(std) and core.std_code_in_rec(rec, std, include_text=True)
    score = color_score(rec, req)
    color_ok = score is not None and score >= 95
    fabric_ok = bool(fabric) and (
        fabric in (getattr(req, 'fabric_name', '') or '')
        or fabric in (getattr(req, 'raw', '') or ''))
    return {'vendor': vendor_ok, 'code': code_ok, 'color': color_ok, 'fabric': fabric_ok}


auto = 0
buckets = Counter()
by_reason = Counter()
identity_shape = Counter()
samples = defaultdict(list)
dup_gain = 0

for item, req, case in zip(res, reqs, cases):
    if item.get('v2_auto_selected'):
        auto += 1
        continue
    std_cands = [r for _s, r in (item.get('cands') or []) if is_std_rec(r)]
    if not std_cands:
        buckets['library_gap'] += 1
        continue

    all_four, fabric_variant, code_color, color_only, mismatch = [], [], [], [], []
    for r in std_cands:
        f = ev_flags(r, req)
        if f['vendor'] and f['code'] and f['color'] and f['fabric']:
            all_four.append(r)
        elif f['vendor'] and f['code'] and f['color']:
            fabric_variant.append(r)
        elif f['code'] and f['color']:
            code_color.append(r)
        elif f['color']:
            color_only.append(r)
        else:
            mismatch.append(r)

    if all_four:
        name = 'evidence_complete_blocked'
    elif fabric_variant:
        name = 'same_identity_fabric_variant'
    elif code_color:
        name = 'code_color_without_vendor'
    elif color_only:
        name = 'color_only_no_identity'
    else:
        name = 'color_mismatch'
    buckets[name] += 1

    if name in ('evidence_complete_blocked', 'same_identity_fabric_variant'):
        reason = item.get('v2_decision_reason') or item.get('v2_status') or ''
        by_reason[(name, reason)] += 1
        pool = all_four or fabric_variant
        groups = defaultdict(list)
        for r in pool:
            key = (compact(core.record_maker(r)), std_forms(r.get('std_code') or r.get('code') or ''))
            groups[key].append(r)
        if len(groups) == 1:
            g = list(groups.values())[0]
            shape = 'same_identity_single_record' if len(g) == 1 else 'same_identity_multiple_images'
            if len(g) > 1:
                dup_gain += 1
        else:
            shape = f'multi_identity_{len(groups)}'
        identity_shape[(name, shape)] += 1
        if len(samples[name]) < 10:
            samples[name].append({
                'raw': case.get('raw', ''),
                'status': item.get('v2_status'),
                'reason': reason,
                'codes': item.get('v2_reason_codes'),
                'std_identity_groups': len(groups),
                'std_records': len(pool),
            })

report = {
    'cases': len(cases),
    'auto': auto,
    'auto_rate_pct': round(auto / max(1, len(cases)) * 100, 2),
    'buckets': dict(buckets),
    'by_reason': {f'{k[0]}|{k[1]}': v for k, v in sorted(by_reason.items(), key=lambda x: -x[1])},
    'identity_shape': {f'{k[0]}|{k[1]}': v for k, v in sorted(identity_shape.items(), key=lambda x: -x[1])},
    'same_identity_multi_image_upper_bound': dup_gain,
    'samples': dict(samples),
    'note': ('buckets 为用户视角分档；same_identity_multiple_images 表示同一厂家+同一标准色号形态下'
             '有多条标准色记录（同卡多图），这不是「放宽阈值」，而是可验证的去重优化空间；'
             'multi_identity_N 表示确实有 N 个不同身份，属真实歧义。'),
}
json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print(json.dumps({k: report[k] for k in ('cases', 'auto', 'auto_rate_pct', 'buckets',
                                         'same_identity_multi_image_upper_bound')},
                 ensure_ascii=False, indent=1))
print('identity_shape')
for k, v in report['identity_shape'].items():
    print(' ', k, v)
print('by_reason top')
for k, v in list(report['by_reason'].items())[:12]:
    print(' ', k, v)