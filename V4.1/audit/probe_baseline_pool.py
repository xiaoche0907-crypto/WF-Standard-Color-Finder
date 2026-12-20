# -*- coding: utf-8 -*-
"""基线差异定位：364（V4.0 shadow 口径）vs 394（Preview 3 回归 A 组）。

唯一变量 = 候选池。请求完全复用 preview3_regress_10831 的重建方式（同一 10,831 条），
引擎配置相同（EngineConfig() 默认）。三组：
  P_all  = dd 索引全量（= A 组口径，预期 394，用于自校验）
  P_test = 仅测试表 · 全品类（贴近 V4.0 shadow 的测试表池）
输出各自 exact_match / auto 数量，用于判断差异是否由池大小主导。
"""
import csv
import json
import os
import sys
import time
from collections import Counter

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
SRC = r'E:\标准色查找器\new-chat\标准色助手\源码'
V4 = r'E:\标准色查找器\new-chat\标准色助手\V4.0'
sys.path.insert(0, SRC)
sys.path.insert(0, V4)

import core
import dd
from matching.engine import EngineConfig
from matching.ui_adapter import run_v2_requests

CASES = os.path.join(V4, 'data', 'baseline_cases_all.csv')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'baseline_364_vs_394.json')

recs = (dd.load_index() or {}).get('records') or []
cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))

reqs = []
for c in cases:
    r = core.Request(c.get('color', ''), c.get('fabric', ''), '', c.get('raw', ''))
    if c.get('brand'):
        r.brand = c['brand']
        r.vendor = c['brand']
    if c.get('code'):
        r.code = c['code']
    if c.get('std_code'):
        r.std_code = c['std_code']
    reqs.append(r)

cfg = EngineConfig()
if os.path.exists(OUT):
    report = json.load(open(OUT, encoding='utf-8'))
else:
    report = {'cases': len(cases), 'dd_records': len(recs), 'pools': {}}


def run(label, pool):
    t = time.time()
    res = run_v2_requests(reqs, pool, snapshot_version='baseline-pool-probe', config=cfg)
    st = Counter(i['v2_status'] for i in res)
    auto = sum(1 for i in res if i.get('v2_auto_selected'))
    report['pools'][label] = {'pool_records': len(pool), 'auto': auto,
                              'exact_match': st.get('exact_match', 0),
                              'no_card': st.get('no_card', 0),
                              'coverage_gap': st.get('coverage_gap', 0),
                              'status': dict(st), 'elapsed_s': round(time.time() - t, 1)}
    print(label, 'pool', len(pool), 'auto', auto, 'exact', st.get('exact_match'),
          'no_card', st.get('no_card'), 'coverage_gap', st.get('coverage_gap'),
          '%.1fs' % (time.time() - t), flush=True)


if '--test-only' not in sys.argv:
    run('P_all', recs)
run('P_test', [r for r in recs if str(r.get('sheet') or '') == '测试表 · 全品类'])

json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('saved', OUT)