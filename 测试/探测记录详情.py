# -*- coding: utf-8 -*-
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
rid = '2BgZbgetbt'
paths = [
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}/records/{rid}?version={version}',
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}/records/{rid}',
    f'/nt/api/records/{rid}?version={version}',
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}/record/{rid}?version={version}',
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}/records/{rid}/detail?version={version}',
]
for p in paths:
    try:
        raw, ct = dd._request(p, cookies, timeout=10)
        obj = json.loads(raw.decode('utf-8'))
        print('OK', p, 'keys', obj.keys(), 'data', str(obj.get('data'))[:400])
    except Exception as e:
        print('ERR', p, type(e).__name__, str(e)[:80])
