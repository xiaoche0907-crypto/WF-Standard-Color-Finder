# -*- coding: utf-8 -*-
"""探测视图元数据接口。"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd  # noqa: E402

NODE = 'YndMj49yWjwmYDwjUMXlmlnlV3pmz5aA'
SHEET = 'CwyDtSa'
VIEW = '9U74P3i'

paths = [
    f'/nt/api/sheets/{SHEET}/views?version=667111',
    f'/nt/api/sheets/{SHEET}/views/{VIEW}?version=667111',
    f'/nt/api/sheets/{SHEET}/view/{VIEW}?version=667111',
    f'/nt/api/sheets/{SHEET}/views/{VIEW}/records?version=667111&limit=2001',
]
for p in paths:
    req = urllib.request.Request('https://alidocs.dingtalk.com' + p)
    req.add_header('A-DENTRY-UUID', NODE)
    req.add_header('Referer', 'https://alidocs.dingtalk.com/i/nodes/' + NODE)
    req.add_header('User-Agent', 'Mozilla/5.0')
    req.add_header('Cookie', dd.read_cookies())
    try:
        d = json.loads(urllib.request.urlopen(req, timeout=30).read().decode('utf-8'))
        print('OK', p, 'keys', list(d.keys()), 'data', type(d.get('data')).__name__)
        print(json.dumps(d.get('data'), ensure_ascii=False)[:1500])
    except Exception as e:
        print('FAIL', p, type(e).__name__, e)
