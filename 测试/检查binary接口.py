# -*- coding: utf-8 -*-
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
q = (f'/nt/api/sheets/{dd.TEST_SHEET[1]}/records/binary/parallelV2'
     f'?version={version}&limit=2001')
raw, ct = dd._request(q, cookies, timeout=60)
print('len', len(raw), 'ct', ct)
head = raw[:300]
print(head)
try:
    obj = json.loads(raw.decode('utf-8'))
    print('keys', obj.keys())
    d = obj.get('data') or {}
    print('data keys', d.keys())
    for k, v in d.items():
        print(k, type(v), str(v)[:120])
except Exception as e:
    print('not json', e)
