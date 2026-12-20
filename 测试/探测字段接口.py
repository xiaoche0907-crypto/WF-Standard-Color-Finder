# -*- coding: utf-8 -*-
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
paths = [
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}?version={version}',
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}/fields?version={version}',
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}/fields',
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}/meta?version={version}',
    f'/nt/api/sheets/{dd.TEST_SHEET[1]}/columns?version={version}',
    f'/nt/api/docs/{dd.DOC_NODE}/sheets/{dd.TEST_SHEET[1]}?version={version}',
    f'/nt/api/docs/{dd.DOC_NODE}/sheets/{dd.TEST_SHEET[1]}/fields?version={version}',
]
for p in paths:
    try:
        raw, ct = dd._request(p, cookies, timeout=10)
        obj = json.loads(raw.decode('utf-8'))
        print('OK', p, 'ct', ct, 'keys', list(obj.keys()), 'code', obj.get('code'), 'data_keys', list((obj.get('data') or {}).keys())[:20])
    except Exception as e:
        print('ERR', p, type(e).__name__, str(e)[:120])
