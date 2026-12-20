# -*- coding: utf-8 -*-
"""统计：插件 identify 在漏配快照上的身份命中数（有记录 / 其中有标准色原图）。"""
import csv
import os
import sys
from collections import Counter
from types import SimpleNamespace

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
sys.path.insert(0, r'E:\标准色查找器\new-chat\标准色助手\源码')
sys.path.insert(0, r'E:\标准色查找器\new-chat\标准色助手\V4.0')
import dd
import plugin_index

recs = (dd.load_index() or {}).get('records') or []
plugin_index.enrich(recs)
rows = list(csv.DictReader(open(r'E:\标准色查找器\new-chat\标准色助手\V4.0\data\miss_reason_list.csv',
                               encoding='utf-8-sig')))

kinds = Counter()
by_cat = Counter()
with_std = 0
for row in rows:
    req = SimpleNamespace(
        manufacturer=row.get('brand', ''),
        vendor=row.get('brand', ''),
        fabric_name=row.get('fabric', ''),
        fabric=row.get('fabric', ''),
        code=row.get('code', ''),
        std_code=row.get('std_code', ''),
        target=row.get('target', ''),
    )
    hits = plugin_index.identify(req)
    if not hits:
        kinds['none'] += 1
        continue
    kinds['hit'] += 1
    if any(h.get('has_std') for h in hits):
        with_std += 1
        kinds['hit_with_std'] += 1
    by_cat[row.get('category') or '未分类'] += 1

print('identify', kinds.most_common())
print('命中且有标准色原图', with_std)
print('分品类命中', by_cat.most_common())