# -*- coding: utf-8 -*-
"""专项分析：10,831 条里自动勾选只有 3.67%，是「缺真实证据」还是「规则过度保守」。

做法（只读）：
- 用 A 组口径（dd 索引、不补全）跑一遍，逐条拿到候选与其证据；
- 对每条未自动勾选的请求，检查候选里有没有「带标准色原图」的记录，
  并按厂家 / 标准色号 / 颜色 / 面料四项分别判定一致与否；
- 归类：
    std_vendor_code_color_ok  = 厂家+色号+颜色都对、仅面料未对上（规则保守嫌疑，需人工确认）
    std_code_color_ok         = 色号+颜色对、厂家没对上
    std_color_only            = 只有颜色对（身份证据不足）
    std_no_color_match        = 有标准色原图但颜色对不上
    no_std_candidate          = 候选里没有任何标准色原图（真实缺口）
输出分状态的交叉表，供产品化时判断「请选择色卡」的实际可用上限。
"""
import csv
import json
import os
import sys
from collections import Counter, defaultdict

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))

import core
import dd
from matching.engine import EngineConfig
from matching.ui_adapter import run_v2_requests

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'preview4_auto_rate_analysis.json')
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
res = run_v2_requests(reqs, recs, snapshot_version='auto-rate-analysis', config=EngineConfig())
print('engine done', flush=True)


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


def classify(item, req):
    cands = item.get('cands') or []
    std_cands = [(s, r) for s, r in cands if is_std_rec(r)]
    if not std_cands:
        return 'no_std_candidate', 0, None
    best = None
    tags = set()
    for s, r in std_cands:
        f = ev_flags(r, req)
        if f['vendor'] and f['code'] and f['color']:
            tags.add('std_vendor_code_color_ok' if not f['fabric'] else 'std_all_four_ok')
        elif f['code'] and f['color']:
            tags.add('std_code_color_ok')
        elif f['color']:
            tags.add('std_color_only')
        else:
            tags.add('std_no_color_match')
        if best is None and f['color']:
            best = {'score': s, 'rid': r.get('rid'), 'flags': f}
    for t in ('std_all_four_ok', 'std_vendor_code_color_ok', 'std_code_color_ok',
              'std_color_only', 'std_no_color_match'):
        if t in tags:
            return t, len(std_cands), best
    return 'std_no_color_match', len(std_cands), best


auto = 0
by_status = defaultdict(Counter)
usable = Counter()
max_usable = 0
samples = defaultdict(list)
for item, req, case in zip(res, reqs, cases):
    st = item.get('v2_status') or ''
    if item.get('v2_auto_selected'):
        auto += 1
        continue
    tag, n_std, best = classify(item, req)
    by_status[st][tag] += 1
    by_status[st]['_total'] += 1
    if tag in ('std_all_four_ok', 'std_vendor_code_color_ok', 'std_code_color_ok'):
        usable[tag] += 1
        max_usable += 1
        if len(samples[tag]) < 5:
            samples[tag].append({'status': st, 'raw': case.get('raw', ''),
                                 'std_cands': n_std, 'best': best})
    elif tag == 'std_color_only':
        usable[tag] += 1

report = {
    'cases': len(cases),
    'auto': auto,
    'auto_rate_pct': round(auto / max(1, len(cases)) * 100, 2),
    'blocked_but_evidence_complete': max_usable,
    'potential_user_selectable': max_usable + usable['std_color_only'],
    'bucket_counts': dict(usable),
    'by_status': {k: dict(v) for k, v in sorted(by_status.items())},
    'samples': dict(samples),
    'note': ('std_vendor_code_color_ok = 厂家/色号/颜色全对上、只有面料名称没对上；'
             '这类在人工确认后可作为「请选择色卡」候选，但不得自动勾选。'),
}
json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print(json.dumps({k: report[k] for k in ('cases', 'auto', 'auto_rate_pct',
                                         'blocked_but_evidence_complete',
                                         'potential_user_selectable',
                                         'bucket_counts')}, ensure_ascii=False, indent=1))
for st, c in report['by_status'].items():
    print(st, dict(c))