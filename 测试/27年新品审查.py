# -*- coding: utf-8 -*-
"""27 年新品全量下单色核查，并重建审查记录。

筛选口径：下单表 CwyDtSa 中款号（DMVsQHJ）以 AW27 开头的行。
输出：27新品对色核查/data 下的 summary.json、missing.csv、missing_unique.csv。
"""
import collections
import csv
import importlib.util
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import core  # noqa: E402
import dd  # noqa: E402
import review  # noqa: E402
import request_ids  # noqa: E402
import audit_index  # noqa: E402

AUDIT_PATH = ROOT / '测试' / '全品类准确度审计.py'
spec = importlib.util.spec_from_file_location('wf_audit', AUDIT_PATH)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

OUT = ROOT / '27新品对色核查'
DATA = OUT / 'data'
DATA.mkdir(parents=True, exist_ok=True)


def main():
    t0 = time.time()
    print('读取测试表...')
    test_ver, test = audit.fetch_test()
    print('测试表记录', len(test))

    print('读取下单表...')
    order_ver, all_reqs, all_rows = audit.fetch_order()
    reqs = [r for r in all_reqs if str(r.get('product_id') or '').startswith('AW27')]
    rows = [x for x in all_rows if str(x.get('product_id') or '').startswith('AW27')]
    print('下单表版本', order_ver, '27年行', len(rows), '下单色', len(reqs))
    audit_batch_id = f'snapshot:{test_ver}:{order_ver}:aw27'
    request_ids.assign_request_ids(reqs, batch_id=audit_batch_id, snapshot_version='V3.8.28')

    for rec in test:
        rec['sheet'] = '测试表 · 全品类'
        rec['is_std'] = True
        rec['src'] = 'dd'
        rec['fname'] = ''
        rec['folder'] = ''
        rec['sku'] = ''
        rec['fabric'] = rec.get('fabric_name') or rec.get('fabric_note') or ''
        rec['colors'] = [rec['color']] if rec.get('color') else []
    core.heal_test_fields(test)
    core.prepare_fabric_aliases(test)

    by_cat = collections.defaultdict(list)
    for i, req in enumerate(reqs):
        by_cat[req.get('cat') or ''].append((i, req))

    top1 = {}
    results_by_request = {}
    for cat, items in by_cat.items():
        pool = [rec for rec in test if rec['cat'] == cat] if cat else test
        req_objs = []
        for i, x in items:
            r = core.Request(x['color'], x['fabric'], x['raw'], x['raw'])
            r.code = x.get('code') or ''
            r.seq = x.get('seq') or ''
            r.std_code = x.get('std_code') or ''
            r.brand = audit.effective_brand(x) or ''
            r.vendor = x.get('vendor') or ''
            r.request_id = x.get('request_id') or ''
            r.business_fingerprint = x.get('business_fingerprint') or ''
            r.request_batch_id = audit_batch_id
            r.request_ordinal = x.get('request_ordinal') or 0
            r.request_index = i
            req_objs.append((i, r))
        results = core.match_requests([r for _i, r in req_objs], [], dd_recs=pool)
        for (i, _r), item in zip(req_objs, results):
            if _r.request_id:
                results_by_request[_r.request_id] = item
            cands = item.get('cands') or []
            top1[i] = cands[0][1] if cands else None

    exact = {}
    for i, req in enumerate(reqs):
        exact[i] = {r['rid'] for r in audit.match_expected(req, test)}

    correct = returned = wrong = none = 0
    cat_stats = collections.defaultdict(lambda: {'requests': 0, 'found': 0, 'returned': 0,
                                                 'correct': 0, 'wrong': 0, 'none': 0})
    missing = []
    wrong_list = []
    for i, req in enumerate(reqs):
        cat = req.get('cat') or '未分类'
        st = cat_stats[cat]
        st['requests'] += 1
        if exact[i]:
            st['found'] += 1
        top = top1.get(i)
        if not top:
            none += 1
            st['none'] += 1
            missing.append(req)
            continue
        returned += 1
        st['returned'] += 1
        if top.get('rid') in exact[i]:
            correct += 1
            st['correct'] += 1
        else:
            wrong += 1
            st['wrong'] += 1
            missing.append(req)
            wrong_list.append({
                'request_id': req.get('request_id') or '',
                'business_fingerprint': req.get('business_fingerprint') or '',
                'product_id': req.get('product_id') or '',
                'cat': audit.CAT_LABEL.get(cat, cat),
                'color': req.get('color') or '',
                'target': req.get('target') or '',
                'fabric': req.get('fabric') or '',
                'brand': audit.effective_brand(req) or '',
                'code': req.get('code') or '',
                'seq': req.get('seq') or '',
                'std_code': req.get('std_code') or '',
                'raw': req.get('raw') or '',
                'top_rid': top.get('rid') or '',
                'top_fabric': top.get('fabric_name') or '',
                'top_manufacturer': top.get('manufacturer') or '',
                'top_code': top.get('code') or '',
                'top_color': top.get('color') or '',
            })

    # 重建审查记录：按用户要求只保留最新一轮，不再保留旧记录备份。
    store = review.ReviewStore()
    store.clear()

    now = time.strftime('%Y-%m-%d %H:%M:%S')
    events = []
    seen = set()
    # 关键修复：missing 是筛选后的列表，不能再用 enumerate(missing) 去索引
    # 原始全量 results_by_index。这里按每条请求的 request_id 取结果。
    for req in missing:
        rid = req.get('request_id') or ''
        item = audit_index.result_for_request(req, results_by_request)
        r = item.get('req')
        if not r:
            r = core.Request(req['color'], req['fabric'], req['raw'], req['raw'])
            r.code = req.get('code') or ''
            r.seq = req.get('seq') or ''
            r.std_code = req.get('std_code') or ''
            r.brand = audit.effective_brand(req) or ''
            r.vendor = req.get('vendor') or ''
            r.request_id = rid
            r.business_fingerprint = req.get('business_fingerprint') or ''
            r.request_batch_id = audit_batch_id
            r.request_ordinal = req.get('request_ordinal') or 0
        snap = review._snapshot(r)
        fp = '|'.join([review._display_color(snap), review._brand_of(snap),
                       review._code_of(snap), snap.get('fabric') or ''])
        seen_key = rid or fp
        if seen_key in seen:
            continue
        seen.add(seen_key)
        quick_key, quick_label = review._quick_reason(snap)
        events.append({
            'id': uuid.uuid4().hex[:12],
            'query_id': 'audit27:' + audit_batch_id,
            'request_id': rid,
            'business_fingerprint': req.get('business_fingerprint') or '',
            'request_batch_id': audit_batch_id,
            'request_ordinal': req.get('request_ordinal') or 0,
            'created_at': now,
            'date': now[:10],
            'version': 'V3.8.28',
            'scope': '27年新品',
            'status': 'open',
            'snap': snap,
            'product_id': req.get('product_id') or '',
            'cat_order': req.get('cat_order') or '',
            'candidate_count': len(item.get('cands') or []),
            'reason_key': quick_key,
            'reason_label': quick_label,
        })
    # 每个颜色组只诊断最近一条，结果随事件落盘：
    # 面板打开时不需要再对 1,423 条测试卡 × 125 个颜色做全量扫描。
    by_color = collections.defaultdict(list)
    for e in events:
        by_color[review._display_color(e.get('snap') or {})].append(e)
    group_reasons = collections.Counter()
    for _color, evs in by_color.items():
        latest = max(evs, key=lambda x: x.get('created_at') or '')
        diag = review.diagnose_event(latest, test)
        diag.pop('example_records', None)
        latest['diag'] = diag
        latest['reason_key'] = diag['reason_key']
        latest['reason_label'] = diag['reason_label']
        group_reasons[diag['reason_key']] += 1
    store.save(events)

    by_cat_rows = []
    for cat, st in sorted(cat_stats.items(), key=lambda kv: -kv[1]['requests']):
        by_cat_rows.append({
            'cat': audit.CAT_LABEL.get(cat, cat),
            'cat_code': cat,
            'requests': st['requests'],
            'found': st['found'],
            'returned': st['returned'],
            'correct': st['correct'],
            'wrong': st['wrong'],
            'none': st['none'],
            'coverage': round(st['found'] / st['requests'] * 100, 2) if st['requests'] else 0,
            'precision': round(st['correct'] / st['returned'] * 100, 2) if st['returned'] else 0,
        })
    exact_n = sum(1 for i in range(len(reqs)) if exact[i])

    summary = {
        'generated_at': now,        'version': 'V3.8.28',
        'scope': '27年新品（款号前缀 AW27）',
        'audit_batch_id': audit_batch_id,
        'order_version': order_ver,
        'test_version': test_ver,
        'order_rows': len(rows),
        'order_requests': len(reqs),
        'exact_found': exact_n,
        'algorithm_returned': returned,
        'algorithm_correct': correct,
        'algorithm_wrong': wrong,
        'algorithm_none': none,
        'precision': round(correct / returned * 100, 2) if returned else 0,
        'coverage_recall': round(correct / exact_n * 100, 2) if exact_n else 0,
        'recall_legacy': round(correct / len(reqs) * 100, 2) if reqs else 0,
        'overall_correct_rate': round(correct / len(reqs) * 100, 2) if reqs else 0,
        'review_events': len(events),
        'reasons': dict(group_reasons),
        'seconds': round(time.time() - t0, 2),
        'categories': by_cat_rows,
    }
    (DATA / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')

    fields = ['request_id', 'business_fingerprint', 'product_id', 'cat_order', 'cat', 'color', 'target', 'fabric', 'brand',
              'vendor', 'code', 'seq', 'std_code', 'raw']
    with (DATA / 'missing.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for req in missing:
            w.writerow({**{k: req.get(k, '') for k in fields},
                        'brand': audit.effective_brand(req)})

    wrong_fields = ['request_id', 'business_fingerprint', 'product_id', 'cat', 'color', 'target', 'fabric', 'brand',
                    'code', 'seq', 'std_code', 'raw', 'top_rid', 'top_fabric',
                    'top_manufacturer', 'top_code', 'top_color']
    with (DATA / 'wrong.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=wrong_fields)
        w.writeheader()
        for row in wrong_list:
            w.writerow(row)

    # 按“颜色 + 厂家 + 面料 + 色号”聚合，方便人工逐个确认缺多少数据。
    grouped = collections.OrderedDict()
    for req in missing:
        color = req.get('target') or req.get('color') or '未识别颜色'
        brand = audit.effective_brand(req)
        fabric = req.get('fabric') or ''
        code = req.get('std_code') or req.get('seq') or req.get('code') or ''
        key = (color, brand, fabric, code)
        g = grouped.setdefault(key, {'color': color, 'brand': brand, 'fabric': fabric,
                                     'code': code, 'count': 0, 'products': set(), 'rows': set()})
        g['count'] += 1
        g['products'].add(req.get('product_id') or '')
        g['rows'].add(req.get('row_rid') or '')
    with (DATA / 'missing_unique.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['颜色', '厂家', '面料', '色号', '下单色条数', '涉及款号', '款号数'])
        for g in sorted(grouped.values(), key=lambda x: (-x['count'], x['color'])):
            w.writerow([g['color'], g['brand'], g['fabric'], g['code'], g['count'],
                        ' / '.join(sorted(x for x in g['products'] if x)),
                        len([x for x in g['products'] if x])])

    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()


