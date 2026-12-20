# -*- coding: utf-8 -*-
import sys, json, re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
q = f'/nt/api/sheets/{dd.TEST_SHEET[1]}/records/binary/parallelV2?version={version}&limit=2001'
raw, ct = dd._request(q, cookies, timeout=60)

def cell_raws(rec):
    out = {}
    for f2, wt2, v2 in dd._fields(rec):
        if f2 != 2 or wt2 != 2:
            continue
        colid = ''
        buf = b''
        for f3, wt3, v3 in dd._fields(v2):
            if f3 == 5 and wt3 == 2:
                colid = v3.decode('utf-8', 'ignore')
            elif f3 == 3 and wt3 == 2:
                buf = v3
        if colid:
            out[colid] = buf
    return out

found = 0
for f, wt, val in dd._fields(raw):
    if f != 1 or wt != 2:
        continue
    rid = ''
    for f2, wt2, v2 in dd._fields(val):
        if f2 == 1 and wt2 == 2:
            rid = v2.decode('utf-8', 'ignore')
    cells = cell_raws(val)
    # find tVX4fBD label in raw via outer record? just scan cells
    txt = val.decode('utf-8', 'ignore')
    if 'SwVFmlfIwr' in txt and '彩棉拉架' in txt:
        print('RID', rid)
        for cid, buf in cells.items():
            st = buf.decode('utf-8', 'ignore')
            if cid == 'tVX4fBD' or 'SwVFmlfIwr' in st or '彩棉拉架' in st:
                print('CELL', cid, 'len', len(buf))
                print(repr(st[:2000]))
        found += 1
        if found >= 2:
            break
