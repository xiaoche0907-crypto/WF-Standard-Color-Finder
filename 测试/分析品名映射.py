# -*- coding: utf-8 -*-
import sys, re
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd
from core import extract_fabric_name

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
rows = dd.fetch_sheet_rows(cookies, dd.TEST_SHEET[1], version)
by_opt = defaultdict(Counter)
for r in rows:
    note = dd._test_row_note(r)
    if not note:
        continue
    opt = ((r.get('cells') or {}).get('tVX4fBD') or [''])[0]
    if not opt:
        continue
    p = dd._test_note_product(note)
    by_opt[opt][p] += 1

for opt in ['SwVFmlfIwr', 'VRPPPK08CH', 'ZzJKjiblFT', 'R36bQpfxu6', 'FRnhjvPSeC', 'o0DUWyPLUB', '9JjdifjzzR', 'SPsdR75Ned', 'UCUpAVE1Na', 'VX3lTOSw3f']:
    print('\nOPT', opt, 'total', sum(by_opt[opt].values()))
    for p, n in by_opt[opt].most_common(8):
        print(' ', repr(p), n)
