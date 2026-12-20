# -*- coding: utf-8 -*-
import sys, json, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
rows = dd.fetch_sheet_rows(cookies, dd.TEST_SHEET[1], version, max_pages=1)
print('rows', len(rows))
for r in rows[:8]:
    print('rid', r.get('rid'), 'cells', json.dumps(r.get('cells'), ensure_ascii=False)[:800])
print('tVX4fBD values')
c = collections.Counter(str((r.get('cells') or {}).get('tVX4fBD') or '') for r in rows)
for v, n in c.most_common(20):
    print(repr(v), n)
