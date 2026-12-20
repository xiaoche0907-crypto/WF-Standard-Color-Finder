# -*- coding: utf-8 -*-
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
version = dd.fetch_version(cookies)
q = f'/nt/api/sheets/{dd.TEST_SHEET[1]}/records/binary/parallelV2?version={version}&limit=2001'
raw, ct = dd._request(q, cookies, timeout=60)
text = raw.decode('utf-8', 'ignore')
for needle in ('彩棉拉架', 'C-41428', '面料品名', 'label', 'displayName', 'option'):
    print(needle, text.count(needle))
idx = text.find('彩棉拉架')
if idx >= 0:
    print(repr(text[max(0, idx-200):idx+200]))
idx = text.find('C-41428')
if idx >= 0:
    print('C41428 ctx', repr(text[max(0, idx-300):idx+200]))
