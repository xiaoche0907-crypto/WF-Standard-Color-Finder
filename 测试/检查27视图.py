# -*- coding: utf-8 -*-
"""检查下单表视图过滤与字段。"""
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd  # noqa: E402

NODE = 'YndMj49yWjwmYDwjUMXlmlnlV3pmz5aA'
SHEET = 'CwyDtSa'
VERSION = 667111


def get(url):
    req = urllib.request.Request(url)
    req.add_header('A-DENTRY-UUID', NODE)
    req.add_header('Referer', 'https://alidocs.dingtalk.com/i/nodes/' + NODE)
    req.add_header('User-Agent', 'Mozilla/5.0')
    req.add_header('Cookie', dd.read_cookies())
    return json.loads(urllib.request.urlopen(req, timeout=60).read().decode('utf-8'))


for suffix in ('', '&viewId=9U74P3i', '&view=9U74P3i'):
    url = f'https://alidocs.dingtalk.com/nt/api/sheets/{SHEET}/records?version={VERSION}&limit=2001{suffix}'
    d = get(url)
    rows = dd.parse_records((d.get('data') or {}).get('records') or '')
    print('SUFFIX', suffix or '(none)', 'ROWS', len(rows))
    if not suffix:
        for row in rows[:3]:
            print('RID', row.get('rid'))
            for k, v in (row.get('cells') or {}).items():
                print('  ', k, repr(v)[:300])
