# -*- coding: utf-8 -*-
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
rows = dd.fetch_sheet_rows(cookies, dd.TEST_SHEET[1], version)
print('rows', len(rows))
for r in rows:
    if 'C-41428' in json.dumps(r, ensure_ascii=False):
        print('rid', r.get('rid'))
        print(json.dumps(r.get('cells'), ensure_ascii=False))
        break
# option id distribution for rows whose filename contains C-41428
from collections import Counter
c = Counter()
for r in rows:
    cells = r.get('cells') or {}
    fid = (cells.get('tVX4fBD') or [''])[0]
    txt = json.dumps(r, ensure_ascii=False)
    if 'C-41428' in txt:
        c[fid] += 1
print('option ids with C-41428', c)
