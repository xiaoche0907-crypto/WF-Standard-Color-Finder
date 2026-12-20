# -*- coding: utf-8 -*-
"""Preview 3 数据层回归：字段补全 + 新状态判定（不启动 GUI）"""
import csv
import os
import sys
import time

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
os.environ.setdefault('LOCALAPPDATA', os.environ.get('LOCALAPPDATA', ''))
SRC = r'E:\标准色查找器\new-chat\标准色助手\源码'
V4 = r'E:\标准色查找器\new-chat\标准色助手\V4.0'
sys.path.insert(0, SRC)
sys.path.insert(0, V4)

import core
import dd
import plugin_index

t0 = time.time()
data = dd.load_index() or {}
recs = data.get('records') or []
print(f'dd 索引 {len(recs)} 条 · built {data.get("built_at")}')

ms = plugin_index.meta()
print('插件', plugin_index.health_text(), '载入', ms['load_ms'], 'ms')

before = {
    'vendor': sum(1 for r in recs if str(r.get('manufacturer') or '').strip()),
    'fabric': sum(1 for r in recs if str(r.get('fabric_name') or '').strip()),
    'code': sum(1 for r in recs if str(r.get('code') or '').strip() or str(r.get('std_code') or '').strip()),
}
filled = plugin_index.enrich(recs)
after = {
    'vendor': sum(1 for r in recs if str(r.get('manufacturer') or '').strip()),
    'fabric': sum(1 for r in recs if str(r.get('fabric_name') or '').strip()),
    'code': sum(1 for r in recs if str(r.get('code') or '').strip() or str(r.get('std_code') or '').strip()),
}
print('补全前', before)
print('补全后', after)
print('本次写入', filled)

# 用真实漏配样本跑 V4 引擎，看新状态
from matching.engine import EngineConfig
from matching.ui_adapter import run_v2_requests

miss = r'E:\标准色查找器\new-chat\标准色助手\V4.0\data\miss_reason_list.csv'
rows = []
with open(miss, 'r', encoding='utf-8-sig', newline='') as fh:
    for i, row in enumerate(csv.DictReader(fh)):
        if i >= 300:
            break
        rows.append(row)

reqs = []
for row in rows:
    raw = f"{row.get('brand', '')}-{row.get('fabric', '')}-{row.get('code', '')}"
    r = core.Request(row.get('target', ''), row.get('fabric', ''), '', raw)
    r.code = row.get('code', '') or r.code
    r.std_code = row.get('std_code', '') or r.std_code
    reqs.append(r)

res = run_v2_requests(reqs, recs, snapshot_version='test', config=EngineConfig())
before_status = {}
for item in res:
    before_status[item['v2_status']] = before_status.get(item['v2_status'], 0) + 1
res = plugin_index.augment_results(res)
after_status = {}
for item in res:
    after_status[item['v2_status']] = after_status.get(item['v2_status'], 0) + 1
print('补状态前', before_status)
print('补状态后', after_status)
print('新增 identified_no_std',
      after_status.get('identified_no_std', 0))
auto = sum(1 for i in res if i.get('v2_auto_selected'))
print('自动勾选条数', auto, '（新状态不得计入）')
print('总耗时 %.1fs' % (time.time() - t0))