# -*- coding: utf-8 -*-
import re, urllib.request
urls = [
 'https://g.alicdn.com/alidocs/common-static/0.0.8/prod.dingdoc-portal-pc.js',
 'https://g.alicdn.com/alidocs/dingdoc-portal-pc/2.148.0/static/js/4986.c3fcdc34.js',
 'https://g.alicdn.com/alidocs/dingdoc-portal-pc/2.148.0/static/js/node-ssr.a0d4413c.js',
]
for u in urls:
    body = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent':'Mozilla/5.0'}), timeout=30).read().decode('utf-8','ignore')
    print('\nURL', u, len(body))
    for pat in (r'["\'][^"\']*sheets/[^"\']{0,80}["\']', r'["\'][^"\']*records[^"\']{0,60}["\']', r'["\'][^"\']*fields[^"\']{0,60}["\']'):
        ms = set(re.findall(pat, body))
        print('PAT', pat, len(ms))
        for s in list(ms)[:30]:
            print(' ', s[:160])
