# -*- coding: utf-8 -*-
import sys, json, base64
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
rid = '2BgZbgetbt'
raw, ct = dd._request(f'/nt/api/sheets/{dd.TEST_SHEET[1]}/record/{rid}?version={version}', cookies, timeout=15)
obj = json.loads(raw.decode('utf-8'))
rec_b64 = (obj.get('data') or {}).get('record') or ''
b = base64.b64decode(rec_b64 + '==')
print('len', len(b))
text = b.decode('utf-8', 'ignore')
print('text len', len(text))
print(text[:1000])
print('--- parse_records ---')
rows = dd.parse_records(rec_b64)
print(json.dumps(rows, ensure_ascii=False)[:2000])
for needle in ('彩棉拉架', 'C-41428', 'SwVFmlfIwr'):
    print(needle, text.count(needle))
