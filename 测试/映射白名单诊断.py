# -*- coding: utf-8 -*-
import sys, re, difflib
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
sys.path.insert(0, str(ROOT / '测试'))
import dd
from core import extract_fabric_name
from 测试表面料品名白名单 import NAMES

def norm(s):
    s = str(s or '').strip()
    s = s.replace('（', '(').replace('）', ')').replace('_', '/')
    s = re.sub(r'\s+', '', s)
    return s.lower()

wh = {norm(x): x for x in NAMES}
for x in NAMES:
    wh.setdefault(norm(x).rstrip(')'), x)

cookies = dd.read_cookies(); version = dd.fetch_version(cookies)
rows = dd.fetch_sheet_rows(cookies, dd.TEST_SHEET[1], version)
by_opt = defaultdict(Counter)
total = Counter()
maker_by_opt = defaultdict(Counter)
for r in rows:
    cells = r.get('cells') or {}
    opt = (cells.get('tVX4fBD') or [''])[0]
    if not opt:
        continue
    total[opt] += 1
    maker = (cells.get('v8KYsRO') or [''])[0]
    note = dd._test_row_note(r)
    if note:
        p = extract_fabric_name(note)
        if p:
            by_opt[opt][p] += 1
    if maker:
        maker_by_opt[opt][maker] += 1

print('options', len(total), 'whitelist', len(NAMES))
out = []
for opt, n in total.most_common():
    vals = by_opt[opt]
    label = dd._test_option_maps(rows)[1].get(opt, '')
    exact = wh.get(norm(label))
    match = exact
    how = 'current'
    if not match and vals:
        for cand, c in vals.most_common():
            if norm(cand) in wh:
                match = wh[norm(cand)]; how = 'cand'; break
        if not match:
            best = difflib.get_close_matches(norm(vals.most_common(1)[0][0]), list(wh), n=1, cutoff=0.55)
            if best:
                match = wh[best[0]]; how = 'fuzzy'
    out.append((n, opt, label, match, how, vals.most_common(4)))
    print(f'{n:4d} {opt:12s} cur={label!r:20s} match={match!r:24s} how={how:8s} cand={vals.most_common(3)}')

un = [x for x in out if not x[3]]
print('\nUNMAPPED', len(un))
for x in un:
    print(x)
