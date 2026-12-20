# -*- coding: utf-8 -*-
import sys, re, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
html = (ROOT / '测试' / '_dd_page.html').read_text(encoding='utf-8')
srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
paths = set()
for src in srcs:
    if src.startswith('//'):
        src = 'https:' + src
    if not src.startswith('http'):
        continue
    try:
        req = urllib.request.Request(src, headers={'User-Agent': 'Mozilla/5.0'})
        body = urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'ignore')
    except Exception as e:
        print('ERR', src, e)
        continue
    print('JS', src, len(body))
    for m in re.finditer(r'/nt/api[^"\'`\\ ]{3,160}', body):
        paths.add(m.group(0))
for p in sorted(paths):
    print(p)
print('total', len(paths))
