# -*- coding: utf-8 -*-
import sys, json, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

ui = dict(json.loads((ROOT / '测试' / 'rid_fabric_ui.json').read_text(encoding='utf-8')))
cookies = dd.read_cookies(); version = dd.fetch_version(cookies)
rows = dd.fetch_sheet_rows(cookies, dd.TEST_SHEET[1], version)
by_opt = collections.defaultdict(collections.Counter)
total = collections.Counter()
for r in rows:
    opt = ((r.get('cells') or {}).get('tVX4fBD') or [''])[0]
    if not opt:
        continue
    total[opt] += 1
    fab = ui.get(r.get('rid'))
    if fab:
        by_opt[opt][fab] += 1
print('api_rows', len(rows), 'ui_matched', sum(1 for r in rows if r.get('rid') in ui))
print('options', len(total))
out = {}
conflicts = 0
for opt, n in total.most_common():
    vals = by_opt[opt]
    if not vals:
        out[opt] = ''
        print(f'{n:4d} {opt:12s} [NO UI SAMPLE] -> blank')
        continue
    top = vals.most_common(2)
    label = top[0][0]
    out[opt] = label
    if len(top) > 1 and top[1][1] == top[0][1]:
        conflicts += 1
    print(f'{n:4d} {opt:12s} {label!r} top={top[:3]}')
print('conflicts', conflicts, 'mapped', sum(1 for v in out.values() if v))
(ROOT / '测试' / 'option_fabric_ui.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
