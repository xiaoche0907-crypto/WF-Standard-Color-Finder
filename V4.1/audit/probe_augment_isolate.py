# -*- coding: utf-8 -*-
"""隔离验证：引擎本身不会产出 identified_no_std，只有 augment 会。"""
import csv
import os
import sys
from collections import Counter

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
sys.path.insert(0, r'E:\标准色查找器\new-chat\标准色助手\源码')
sys.path.insert(0, r'E:\标准色查找器\new-chat\标准色助手\V4.0')

import core
import dd
import plugin_index
from matching.engine import EngineConfig
from matching.ui_adapter import run_v2_requests

recs = (dd.load_index() or {}).get('records')
rows = list(csv.DictReader(open(r'E:\标准色查找器\new-chat\标准色助手\V4.0\data\miss_reason_list.csv',
                               encoding='utf-8-sig')))[:200]
reqs = []
for row in rows:
    raw = f"{row.get('brand','')}-{row.get('fabric','')}-{row.get('code','')}"
    r = core.Request(row.get('target', ''), row.get('fabric', ''), '', raw)
    r.code = row.get('code', '') or r.code
    r.std_code = row.get('std_code', '') or r.std_code
    reqs.append(r)

a = run_v2_requests(reqs, recs, snapshot_version='test', config=EngineConfig())
print('A no-augment', Counter(i['v2_status'] for i in a).most_common())

filled = plugin_index.enrich(recs)
print('filled', filled)
b = run_v2_requests(reqs, recs, snapshot_version='test', config=EngineConfig())
print('B enriched no-augment', Counter(i['v2_status'] for i in b).most_common())

c = plugin_index.augment_results(b)
print('C after augment', Counter(i['v2_status'] for i in c).most_common())