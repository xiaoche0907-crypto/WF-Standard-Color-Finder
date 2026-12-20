# -*- coding: utf-8 -*-
"""Preview 3 增益对照：同一快照、同一 V4 引擎，字段补全前 vs 补全后。

- 输入：V4.0 固定漏配快照（6,944 条）
- A 组：原始 dd 索引（不补全）
- B 组：插件只读索引补全后的 dd 索引
- 输出：状态分布、自动勾选、已识别·缺标准图、状态迁移矩阵、分品类明细
"""
import csv
import json
import os
import sys
import time
from collections import Counter, defaultdict

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
SRC = r'E:\标准色查找器\new-chat\标准色助手\源码'
V4 = r'E:\标准色查找器\new-chat\标准色助手\V4.0'
sys.path.insert(0, SRC)
sys.path.insert(0, V4)

import core
import dd
import plugin_index
from matching.engine import EngineConfig
from matching.ui_adapter import run_v2_requests

MISS = os.path.join(V4, 'data', 'miss_reason_list.csv')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'preview3_gain_compare.json')

t0 = time.time()
data = dd.load_index() or {}
recs = data.get('records') or []
print(f'索引 {len(recs)} 条')

rows = []
with open(MISS, 'r', encoding='utf-8-sig', newline='') as fh:
    rows = list(csv.DictReader(fh))
print(f'漏配快照 {len(rows)} 条')

reqs = []
for row in rows:
    raw = f"{row.get('brand', '')}-{row.get('fabric', '')}-{row.get('code', '')}"
    r = core.Request(row.get('target', ''), row.get('fabric', ''), '', raw)
    r.code = row.get('code', '') or r.code
    r.std_code = row.get('std_code', '') or r.std_code
    reqs.append(r)

cfg = EngineConfig()
t1 = time.time()
res_a = run_v2_requests(reqs, recs, snapshot_version='test', config=cfg)
print('A 组（补全前）%.1fs' % (time.time() - t1))

filled = plugin_index.enrich(recs)
print('补全写入', filled)
t2 = time.time()
res_b = run_v2_requests(reqs, recs, snapshot_version='test', config=cfg)
print('B 组（补全后）%.1fs' % (time.time() - t2))
# 先固化引擎原始输出，再做状态增强（augment 会就地改写结果字典）
raw_b = [dict(i) for i in res_b]
res_b2 = plugin_index.augment_results(res_b)


def summarize(res):
    st = Counter(i['v2_status'] for i in res)
    auto = sum(1 for i in res if i.get('v2_auto_selected'))
    with_img = sum(1 for i in res if i.get('v2_selected_rid'))
    return {'status': dict(st), 'auto_selected': auto, 'selected_rid': with_img}


A = summarize(res_a)
B_raw = summarize(raw_b)
B = summarize(res_b2)

mig = Counter()
gain_by_cat = defaultdict(lambda: {'total': 0, 'gain': 0, 'no_std': 0})
for i, (a, b) in enumerate(zip(res_a, res_b2)):
    cat = rows[i].get('category') or '未分类'
    gain_by_cat[cat]['total'] += 1
    if a['v2_status'] != b['v2_status']:
        mig[f"{a['v2_status']} -> {b['v2_status']}"] += 1
        if b['v2_status'] == 'identified_no_std':
            gain_by_cat[cat]['no_std'] += 1
        if b.get('v2_auto_selected') and not a.get('v2_auto_selected'):
            gain_by_cat[cat]['gain'] += 1

report = {
    'snapshot': 'V4.0 miss_reason_list.csv',
    'records': len(rows),
    'index_records': len(recs),
    'filled': filled,
    'A_before': A,
    'B_raw': B_raw,
    'B_after_augment': B,
    'migrations': dict(mig.most_common(20)),
    'by_category': {k: v for k, v in sorted(
        gain_by_cat.items(), key=lambda kv: -kv[1]['no_std'])},
    'elapsed_s': round(time.time() - t0, 1),
}

with open(OUT, 'w', encoding='utf-8') as fh:
    json.dump(report, fh, ensure_ascii=False, indent=2)

print(json.dumps({k: report[k] for k in (
    'records', 'A_before', 'B_raw', 'B_after_augment', 'migrations', 'elapsed_s')},
    ensure_ascii=False, indent=2))
print('by_category', json.dumps(report['by_category'], ensure_ascii=False))