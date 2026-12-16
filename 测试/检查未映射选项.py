# -*- coding: utf-8 -*-
import sys, json, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
sys.path.insert(0, str(ROOT / '测试'))
import dd
from core import extract_fabric_name
from 测试表面料品名白名单 import NAMES

ui_map = json.loads((ROOT / '测试' / 'option_fabric_ui.json').read_text(encoding='utf-8'))
cookies = dd.read_cookies(); version = dd.fetch_version(cookies)
rows = dd.fetch_sheet_rows(cookies, dd.TEST_SHEET[1], version)
by_opt = collections.defaultdict(list)
for r in rows:
    opt = ((r.get('cells') or {}).get('tVX4fBD') or [''])[0]
    if opt: by_opt[opt].append(r)

blank = [o for o, v in ui_map.items() if not v]
for opt in blank:
    recs = by_opt[opt]
    notes = collections.Counter()
    makers = collections.Counter()
    for r in recs:
        note = dd._test_row_note(r)
        if note:
            p = extract_fabric_name(note)
            if p: notes[p] += 1
        m = (r.get('cells') or {}).get('v8KYsRO') or ['']
        makers[m[0]] += 1
    print(f'\nOPT {opt} n={len(recs)}')
    print(' notes', notes.most_common(6))
    print(' makers', makers.most_common(6))
    for r in recs[:4]:
        c = r.get('cells') or {}
        print('  ', {k: (v[0] if v else '')[:70] for k, v in c.items() if k in ('yJ1lLT1','u13eVj5','U9Tq7iS','jqdZe4F','ud2xlhC','VmmVKKH','v8KYsRO','tVX4fBD')})
