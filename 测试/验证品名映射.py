# -*- coding: utf-8 -*-
import sys, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd, core
from fabric_names import TEST_FABRIC_NAMES

cookies = dd.read_cookies(); version = dd.fetch_version(cookies)
rows = dd.fetch_sheet_rows(cookies, dd.TEST_SHEET[1], version)
items = dd.sheet_items(dd.TEST_SHEET[0], dd.TEST_SHEET[1], rows)
print('rows', len(rows), 'items', len(items))
c = collections.Counter(i.get('fabric_name') or '(空)' for i in items)
print('fabric nonempty', sum(v for k, v in c.items() if k != '(空)'), 'empty', c.get('(空)', 0))
print('top', c.most_common(20))
bad = [i for i in items if i.get('fabric_name') and i['fabric_name'] not in TEST_FABRIC_NAMES]
print('bad', len(bad), [b.get('fabric_name') for b in bad[:10]])
for rid in ('g8aPu7gmz0',):
    r = next((i for i in items if i['rid'] == rid), None)
    print('sample', r)
