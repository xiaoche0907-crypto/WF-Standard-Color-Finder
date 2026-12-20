# -*- coding: utf-8 -*-
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
print('cookies_len', len(cookies))
version = dd.fetch_version(cookies)
print('version', version)
q = f'/nt/api/sheets/{dd.TEST_SHEET[1]}/records?version={version}&limit=10'
raw, ct = dd._request(q, cookies)
data = json.loads(raw.decode('utf-8'))
print('top keys', data.keys())
d = data.get('data') or {}
print('data keys', d.keys())
for k, v in d.items():
    if isinstance(v, str):
        print(k, 'str', len(v), v[:80])
    else:
        print(k, type(v), str(v)[:80])
