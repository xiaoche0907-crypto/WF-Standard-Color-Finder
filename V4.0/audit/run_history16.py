# -*- coding: utf-8 -*-
"""历史 16 条错误种子在新引擎上的回归结果（离线、只读）。

历史种子只有“旧版本错误记录”标签，review_status=pending；
本脚本不把旧标签当人工真值，只输出新引擎判定与候选证据。
"""
import collections
import csv
import json
import sys
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'V4.0'))
sys.path.insert(0, str(ROOT / 'V4.0' / 'audit'))
sys.path.insert(0, str(ROOT / '源码'))

import run_baseline as rb  # noqa: E402
import request_ids  # noqa: E402
from matching.engine import EngineConfig, evaluate_request  # noqa: E402
from matching.entities import EntityIndex  # noqa: E402
from matching.record_view import build_views  # noqa: E402

DATA = ROOT / 'V4.0' / 'data'


def write_csv(path, rows):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        if not rows:
            return
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def main():
    seed = list(csv.DictReader(open(ROOT / 'V4.0' / 'golden' / 'golden_seed_history16.csv',
                                   encoding='utf-8-sig', newline='')))
    test_raw, order_raw = rb.load_snapshot()
    test = test_raw['records']
    rb.prepare_test(test)
    orders = list(order_raw['requests'])
    request_ids.assign_request_ids(orders, batch_id='history16:snapshot:70832', snapshot_version='V3.8.28')
    pools = collections.defaultdict(list)
    for rec in test:
        pools[str(rec.get('cat') or '')].append(rec)
    views = build_views(test)
    ent = EntityIndex()
    by_product = collections.defaultdict(list)
    for x in orders:
        by_product[str(x.get('product_id') or '')].append(x)

    rows = []
    for s in seed:
        candidates = [x for x in by_product.get(s['source_product_id'], [])
                      if str(x.get('raw') or '') == s['raw']]
        if not candidates:
            rows.append({'seed_id': s['seed_id'], 'product_id': s['source_product_id'],
                         'category': s['category'], 'raw': s['raw'],
                         'request_id': '', 'status': 'snapshot_not_found',
                         'auto_selected': False, 'selected_rid': '', 'candidate_count': 0,
                         'top1_rid': '', 'top1_code': '', 'top1_color': '',
                         'review_status': s.get('label_status', 'pending_manual_label')})
            continue
        x = candidates[0]
        # 历史种子的 target 是独立标注的颜色语义，不能沿用订单 color 字段；
        # 用只读命名空间包装，避免修改 core.Request 的只读 target property。
        req = SimpleNamespace(
            color=s['color'], target=s['target'], fabric=s['fabric'],
            inner=x.get('inner') or '', raw=s['raw'], part='',
            brand=s['brand'], vendor=x.get('vendor') or '',
            code=s['code'], seq=x.get('seq') or '', std_code=s['std_code'],
            request_id=x.get('request_id') or '',
            business_fingerprint=x.get('business_fingerprint') or '',
            request_batch_id=x.get('request_batch_id') or '',
            request_ordinal=0, request_index=0,
            is_print='印花' in s['fabric'] or '印花' in s['target'],
            is_stripe='条纹' in s['fabric'] or '条纹' in s['target'],
            is_denim='牛仔' in s['fabric'] or str(s['category']) == '10',
        )
        cat = str(s['category'] or '')
        if '-' in cat:
            cat = cat.split('-', 1)[0]
        pool = pools.get(cat, []) if cat.isdigit() else test
        d = evaluate_request(req, pool, category=cat, entities=ent, config=EngineConfig(),
                             record_views=views)
        top = d.candidates[0] if d.candidates else None
        rows.append({
            'seed_id': s['seed_id'],
            'product_id': s['source_product_id'],
            'category': s['category'],
            'raw': s['raw'],
            'request_id': d.request_id,
            'status': d.status,
            'auto_selected': d.auto_selected,
            'selected_rid': d.selected_rid,
            'candidate_count': len(d.candidates),
            'top1_rid': top.rid if top else '',
            'top1_code': (top.record.get('code') or '') if top else '',
            'top1_color': (top.record.get('color') or '') if top else '',
            'top1_status': top.status if top else '',
            'top1_evidence': json.dumps(top.evidence.to_dict(), ensure_ascii=False) if top else '',
            'review_status': s.get('label_status', 'pending_manual_label'),
        })
    write_csv(DATA / 'p0_04_history16_regression.csv', rows)
    (DATA / 'p0_04_history16_summary.json').write_text(json.dumps({
        'total': len(rows),
        'found': sum(1 for r in rows if r['request_id']),
        'auto_selected': sum(1 for r in rows if r['auto_selected']),
        'status_counts': dict(collections.Counter(r['status'] for r in rows)),
        'note': '16 条旧版本错误种子仍为 pending，不作为人工真值；本表只记录新引擎回归状态。',
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'total': len(rows), 'found': sum(1 for r in rows if r['request_id']),
                      'auto_selected': sum(1 for r in rows if r['auto_selected'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
