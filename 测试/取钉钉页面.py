# -*- coding: utf-8 -*-
import sys, re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

cookies = dd.read_cookies()
raw, ct = dd._request('/i/nodes/' + dd.DOC_NODE, cookies, timeout=30)
text = raw.decode('utf-8', 'ignore')
print('len', len(text), 'ct', ct)
for m in re.finditer(r'<script[^>]+src="([^"]+)"', text):
    print('SCRIPT', m.group(1))
Path(ROOT / '测试' / '_dd_page.html').write_text(text, encoding='utf-8')
for needle in ('fields', 'sheet', 'records'):
    print('occurrences', needle, text.count(needle))
