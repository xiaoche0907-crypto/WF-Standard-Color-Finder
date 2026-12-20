# -*- coding: utf-8 -*-
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
raw, _ = dd._request('/nt/api/docs/preset?version=0', cookies)
data = json.loads(raw.decode('utf-8'))
print('top', data.keys())
d = data.get('data') or {}
print('data keys', d.keys())
sp = d.get('sheetPreset') or {}
print('sheetPreset keys', sp.keys())
for k, v in sp.items():
    if isinstance(v, (str, int, float, bool)) or v is None:
        print(k, repr(v)[:200])
    else:
        print(k, type(v), str(v)[:200])
