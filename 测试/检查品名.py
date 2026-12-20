# -*- coding: utf-8 -*-
import sys, json, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd, core

records = (dd.load_index() or {}).get('records') or []
core.heal_test_fields(records)
print('records', len(records))
for k in ('fabric', 'fabric_name', 'fname', 'std_name', 'std_code'):
    vals = collections.Counter(str(r.get(k) or '') for r in records)
    print('\nFIELD', k, 'distinct', len(vals))
    for v, n in vals.most_common(30):
        print(repr(v), n)

print('\nMATCH RUI LI')
for r in records:
    if '瑞利' not in str(r.get('manufacturer') or ''):
        continue
    if str(r.get('std_code') or r.get('code') or '') in {'61','69','59','20','A88','T-36111-A','27','12','56','33'}:
        print(json.dumps({k: r.get(k) for k in ('code','codes','color','colors','fabric','fabric_name','fname','manufacturer','std_code','std_name','sku','print_code','text','path')}, ensure_ascii=False))
