# -*- coding: utf-8 -*-
"""分析测试表回测中的错误 TOP1 候选，找出误匹配模式。"""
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
    wrong = []
    correct = []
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
        res = tops.get(idx) or {}
        cands = res.get('cands') or []
        top = cands[0] if cands else None
        toprec = top[1] if top else None
        exp_ids = {y['rid'] for y in expected}
        item = {'idx': idx, 'req': x, 'score': top[0] if top else None,
                'top': {k: toprec.get(k) for k in ('rid', 'cat', 'manufacturer', 'fabric_name',
                                                   'fabric_note', 'code', 'color', 'fabric', 'is_std')} if toprec else None,
                'expected': len(expected),
                'exp_ids': list(exp_ids)[:10]}
        if not toprec:
            continue
        if toprec.get('rid') in exp_ids:
            correct.append(item)
        else:
            wrong.append(item)
    print('wrong', len(wrong), 'correct sample', len(correct))
    print('wrong by cat', collections.Counter(x['req']['cat'] for x in wrong))
    print('wrong with expected', sum(1 for x in wrong if x['expected']))
    print('wrong score buckets', collections.Counter(round((x['score'] or 0) / 50) * 50 for x in wrong))
    print('wrong top code', collections.Counter(str(x['top'].get('code')) for x in wrong).most_common(20))
    print('\nSAMPLES')
    for x in wrong[:25]:
        print(json.dumps({
            'cat': x['req']['cat'], 'brand': x['req']['brand'], 'code': x['req']['code'],
            'seq': x['req']['seq'], 'std': x['req']['std_code'], 'target': x['req']['target'],
            'fabric': x['req']['fabric'], 'expected': x['expected'], 'score': x['score'],
            'top': x['top']}, ensure_ascii=False))
    (BASE / 'wrong_top1.json').write_text(json.dumps(wrong, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
