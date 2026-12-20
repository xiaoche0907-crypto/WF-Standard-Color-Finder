# -*- coding: utf-8 -*-
"""逐条核对 4 条新增自动勾选：请求字段 vs 落选记录字段（同一快照）。"""
import csv
import json
import os
import sys

ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))
os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')

import core
import dd
import plugin_index

recs = (dd.load_index() or {}).get('records') or []
plugin_index.enrich(recs)
by_rid = {str(r.get('rid')): r for r in recs}

d = json.load(open(os.path.join(ROOT, 'V4.1', 'audit', 'preview3_regression_10831.json'),
                   encoding='utf-8'))
cases = list(csv.DictReader(open(os.path.join(ROOT, 'V4.0', 'data', 'baseline_cases_all.csv'),
                                 encoding='utf-8-sig')))

for x in d['new_auto']:
    i = x['i']
    c = cases[i]
    r = core.Request(c.get('color', ''), c.get('fabric', ''), '', c.get('raw', ''))
    rec = by_rid.get(x['rid']) or {}
    print('=== case', i, c.get('raw'))
    print('  request: color=%r fabric=%r fabric_name=%r brand=%r code=%r std=%r'
          % (r.color, r.fabric, r.fabric_name, c.get('brand'), c.get('code'), c.get('std_code')))
    print('  record : color=%r fabric_name=%r manufacturer=%r code=%r std_code=%r sheet=%s rid=%s'
          % (rec.get('color'), rec.get('fabric_name'), rec.get('manufacturer'),
             rec.get('code'), rec.get('std_code'), rec.get('sheet'), rec.get('rid')))
    print('  plugin filled:', rec.get('_plugin'))
    print()