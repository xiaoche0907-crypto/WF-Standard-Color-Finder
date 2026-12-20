# -*- coding: utf-8 -*-
"""26 年精确卡已存在但算法没返回/返回错的诊断。"""
import collections, csv, importlib.util, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import core
AUDIT_PATH = ROOT / '测试' / '全品类准确度审计.py'
spec = importlib.util.spec_from_file_location('wf_audit', AUDIT_PATH)
audit = importlib.util.module_from_spec(spec); spec.loader.exec_module(audit)
OUT = ROOT / '26新品对色核查' / 'data'; OUT.mkdir(parents=True, exist_ok=True)

def main():
    _ver, test = audit.fetch_test()
    for rec in test:
        rec['sheet'] = '测试表 · 全品类'; rec['is_std'] = True; rec['src'] = 'dd'
        rec['fname'] = ''; rec['folder'] = ''; rec['sku'] = ''
        rec['fabric'] = rec.get('fabric_name') or rec.get('fabric_note') or ''
        rec['colors'] = [rec['color']] if rec.get('color') else []
    core.heal_test_fields(test); core.prepare_fabric_aliases(test)
    order_ver, reqs, rows = audit.fetch_order()
    reqs = [r for r in reqs if str(r.get('product_id') or '').startswith('AW26')]
    rows = [r for r in rows if str(r.get('product_id') or '').startswith('AW26')]
    print('version', order_ver, 'rows', len(rows), 'reqs', len(reqs))

    by_cat = collections.defaultdict(list)
    for i, req in enumerate(reqs): by_cat[req.get('cat') or ''].append((i, req))
    top1 = {}
    for cat, items in by_cat.items():
        pool = [rec for rec in test if rec['cat'] == cat] if cat else test
        objs = []
        for i, x in items:
            r = core.Request(x['color'], x['fabric'], x['raw'], x['raw'])
            r.code = x.get('code') or ''; r.seq = x.get('seq') or ''; r.std_code = x.get('std_code') or ''
            r.brand = audit.effective_brand(x) or ''; r.vendor = x.get('vendor') or ''
            objs.append((i, r))
        res = core.match_requests([r for _i, r in objs], [], dd_recs=pool)
        for (i, _r), item in zip(objs, res):
            top1[i] = (item.get('cands') or [[None, None]])[0][1]

    stats = collections.Counter()
    rows_out = []
    for i, req in enumerate(reqs):
        exp = audit.match_expected(req, test)
        top = top1.get(i)
        if exp and not top: kind = 'exact_none'
        elif exp and top.get('rid') not in {r['rid'] for r in exp}: kind = 'exact_wrong'
        elif top: kind = 'returned_noexact'
        else: kind = 'none_noexact'
        stats[kind] += 1
        if kind not in ('exact_none', 'exact_wrong'): continue
        ex = exp[0] if exp else {}
        rows_out.append({
            'kind': kind, 'product_id': req.get('product_id') or '', 'cat': audit.CAT_LABEL.get(req.get('cat') or '', req.get('cat') or ''),
            'raw': req.get('raw') or '', 'color': req.get('color') or '', 'target': req.get('target') or '',
            'fabric': req.get('fabric') or '', 'code': req.get('code') or '', 'seq': req.get('seq') or '',
            'std_code': req.get('std_code') or '', 'brand': audit.effective_brand(req) or '',
            'exp_rid': ex.get('rid') or '', 'exp_fabric': ex.get('fabric_name') or '', 'exp_code': ex.get('code') or '',
            'exp_color': ex.get('color') or '', 'exp_note': ex.get('fabric_note') or '',
            'top_rid': (top or {}).get('rid') or '', 'top_fabric': (top or {}).get('fabric_name') or '',
            'top_code': (top or {}).get('code') or '', 'top_color': (top or {}).get('color') or '',
            'top_note': (top or {}).get('fabric_note') or '',
        })
    with (OUT / 'diagnose_exact.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()) if rows_out else ['kind'])
        w.writeheader(); w.writerows(rows_out)
    print('stats', dict(stats), 'diagnosed', len(rows_out))
    for r in rows_out[:30]:
        print(r['kind'], '|', r['raw'], '| EXP', r['exp_fabric'], r['exp_code'], r['exp_color'], '| TOP', r['top_fabric'], r['top_code'], r['top_color'])

if __name__ == '__main__': main()
