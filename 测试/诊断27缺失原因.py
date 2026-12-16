# -*- coding: utf-8 -*-
import collections, csv, importlib.util, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import core, dd
spec = importlib.util.spec_from_file_location('a', ROOT / '测试' / '全品类准确度审计.py')
a = importlib.util.module_from_spec(spec); spec.loader.exec_module(a)
_, test = a.fetch_test()
for rec in test:
    rec['sheet'] = '测试表 · 全品类'; rec['is_std'] = True; rec['src'] = 'dd'
    rec['fname'] = ''; rec['folder'] = ''; rec['sku'] = ''
    rec['fabric'] = rec.get('fabric_name') or rec.get('fabric_note') or ''
    rec['colors'] = [rec['color']] if rec.get('color') else []
core.heal_test_fields(test); core.prepare_fabric_aliases(test)
_, reqs, _ = a.fetch_order()
reqs = [r for r in reqs if str(r.get('product_id') or '').startswith('AW27')]
miss = {r['raw']: r for r in csv.DictReader(open(ROOT/'27新品对色核查'/'data'/'missing.csv', encoding='utf-8-sig'))}
rows = [r for r in reqs if r['raw'] in miss]
print('missing', len(rows))
counts = collections.Counter(); samples = collections.defaultdict(list)
for x in rows:
    r = core.Request(x['color'], x['fabric'], x['raw'], x['raw'])
    r.code = x.get('code') or ''; r.seq = x.get('seq') or ''; r.std_code = x.get('std_code') or ''
    r.brand = a.effective_brand(x) or ''; r.vendor = x.get('vendor') or ''
    std = (r.std_code or r.seq or '').strip()
    hits = [rec for rec in test if rec.get('cat') == x.get('cat') and core.test_table_code_exact(rec, std)]
    if not hits:
        counts['no_code_card'] += 1; continue
    bhits = [rec for rec in hits if core._test_record_brand_match(r, rec)]
    if not bhits:
        counts['brand_guard'] += 1; continue
    # color score
    color_hits = []
    for rec in bhits:
        try:
            cs = core.record_text_color_score(rec, r)
        except Exception:
            cs = 0
        if cs >= 90: color_hits.append(rec)
    if not color_hits:
        counts['color_guard'] += 1; continue
    prods = [rec for rec in color_hits if core._test_record_product_evidence(r, rec)]
    if not prods:
        counts['product_guard'] += 1
        for rec in color_hits[:2]:
            counts['name:'+str(rec.get('fabric_name'))+' <=> '+str(core.extract_fabric_name(r.fabric))] += 1
        samples['product'].append((x['raw'], x['fabric'], [(rec.get('fabric_name'), rec.get('manufacturer'), rec.get('code'), rec.get('color')) for rec in color_hits[:4]]))
        continue
    counts['product_ok_but_no_result'] += 1
    samples['ok'].append((x['raw'], x['fabric'], [(rec.get('fabric_name'), rec.get('manufacturer'), rec.get('code'), rec.get('color')) for rec in prods[:3]]))
print(counts.most_common(15))
print('product examples')
for s in samples['product'][:12]: print(s)
print('ok examples')
for s in samples['ok'][:8]: print(s)
