# -*- coding: utf-8 -*-
"""定位 364 vs 394 的第二个变量：请求对象来源。

同一 dd 索引、同一引擎：
  R_snapshot = 用 V3.8.28 快照 order_requests.json 重建请求（shadow_v2 口径）
  R_csv      = 用 baseline_cases_all.csv 重建请求（Preview 3 回归口径，已知 394）
分别跑 dd 测试表池与 dd 全量池，看精确匹配落点。
"""
import json
import os
import sys
import time
from collections import Counter

os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')
ROOT = r'E:\标准色查找器\new-chat\标准色助手'
sys.path.insert(0, os.path.join(ROOT, '源码'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0'))
sys.path.insert(0, os.path.join(ROOT, 'V4.0', 'audit'))

import core
import dd
import run_baseline as rb
from matching.engine import EngineConfig
from matching.ui_adapter import run_v2_requests

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'baseline_req_vs_pool.json')
recs = (dd.load_index() or {}).get('records') or []
test_pool = [r for r in recs if str(r.get('sheet') or '') == '测试表 · 全品类']

_, order_raw = rb.load_snapshot()
reqs_snap = [rb.make_req(x) for x in order_raw['requests']]
print('快照请求', len(reqs_snap), flush=True)

cfg = EngineConfig()
report = {'dd_records': len(recs), 'test_pool': len(test_pool), 'runs': {}}


def run(label, reqs, pool):
    t = time.time()
    res = run_v2_requests(reqs, pool, snapshot_version='req-vs-pool-probe', config=cfg)
    st = Counter(i['v2_status'] for i in res)
    auto = sum(1 for i in res if i.get('v2_auto_selected'))
    report['runs'][label] = {'auto': auto, 'exact_match': st.get('exact_match', 0),
                             'no_card': st.get('no_card', 0),
                             'coverage_gap': st.get('coverage_gap', 0),
                             'status': dict(st), 'elapsed_s': round(time.time() - t, 1)}
    print(label, 'auto', auto, 'exact', st.get('exact_match'), 'no_card', st.get('no_card'),
          '%.1fs' % (time.time() - t), flush=True)


run('R_snapshot__P_test', reqs_snap, test_pool)
json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
run('R_snapshot__P_all', reqs_snap, recs)
json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('saved', OUT)