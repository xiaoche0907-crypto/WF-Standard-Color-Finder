# -*- coding: utf-8 -*-
"""统计“严格期望存在但算法没返回”的请求，定位守护过严的面料/厂家模式。"""
import collections
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import core

BASE = ROOT / '26新品对色核查' / '20261215_全品类审计' / 'data'
spec = importlib.util.spec_from_file_location('audit', ROOT / '测试' / '全品类准确度审计.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def prep(records):
    for r in records:
        r['sheet'] = '测试表 · 全品类'
        r['is_std'] = True
        r['src'] = 'dd'
        r['fname'] = ''
        r['folder'] = ''
        r['sku'] = ''
        r['fabric'] = r.get('fabric_name') or r.get('fabric_note') or ''
        r['colors'] = [r['color']] if r.get('color') else []


def main():
    test = json.loads((BASE / 'test_records.json').read_text(encoding='utf-8'))['records']
    reqs = json.loads((BASE / 'order_requests.json').read_text(encoding='utf-8'))['requests']
    prep(test)
    misses = []
    bycat = collections.defaultdict(list)
    for idx, x in enumerate(reqs):
        bycat[x.get('cat') or ''].append((idx, x))
    tops = {}
    for cat, items in bycat.items():
        pool = [r for r in test if r['cat'] == cat] if cat else test
        objs = []
        for idx, x in items:
            r = core.Request(x['color'], x['fabric'], x['raw'], x['raw'])
            r.code = x.get('code') or ''
            r.seq = x.get('seq') or ''
            r.std_code = x.get('std_code') or ''
            r.brand = audit.effective_brand(x) or ''
            r.vendor = x.get('vendor') or ''
            objs.append((idx, r))
        results = core.match_requests([r for _i, r in objs], [], dd_recs=pool)
        for (idx, _r), res in zip(objs, results):
            tops[idx] = res
    for idx, x in enumerate(reqs):
        expected = audit.match_expected(x, test)
        if not expected:
            continue
        res = tops.get(idx) or {}
        cands = res.get('cands') or []
        top = cands[0] if cands else None
        exp_ids = {y['rid'] for y in expected}
        if top and top[1].get('rid') in exp_ids:
            continue
        misses.append({
            'idx': idx, 'req': x, 'expected': len(expected),
            'exp_ids': list(exp_ids)[:8],
            'exp_recs': [{k: r.get(k) for k in ('rid', 'manufacturer', 'fabric_name',
                                               'fabric_note', 'code', 'color')} for r in expected[:3]],
            'top': {k: top[1].get(k) for k in ('rid', 'manufacturer', 'fabric_name',
                                              'fabric_note', 'code', 'color')} if top else None,
        })
    print('misses', len(misses))
    print('miss by cat', collections.Counter(x['req']['cat'] for x in misses))
    print('miss with top', sum(1 for x in misses if x['top']))
    print('miss brand', collections.Counter(x['req']['brand'] for x in misses).most_common(15))
    print('\nSAMPLES')
    for x in misses[:30]:
        print(json.dumps({'cat': x['req']['cat'], 'brand': x['req']['brand'], 'code': x['req']['code'],
                          'std': x['req']['std_code'], 'target': x['req']['target'],
                          'fabric': x['req']['fabric'], 'exp': x['exp_recs'], 'top': x['top']},
                         ensure_ascii=False))
    (BASE / 'miss_expected.json').write_text(json.dumps(misses, ensure_ascii=False, indent=1),
                                             encoding='utf-8')


if __name__ == '__main__':
    main()
