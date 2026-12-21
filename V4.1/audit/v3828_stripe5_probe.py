# -*- coding: utf-8 -*-
"""用 V3.8.28 基线源码 + 生产索引，实测 5 条佳润泰白条色单。"""
import os
import sys

BASE_SRC = r'E:\标准色查找器\baseline_v3.8.28_src\源码'
sys.path.insert(0, BASE_SRC)

import core        # noqa: E402
import dd          # noqa: E402
import app_qt      # noqa: E402
import app_qt_v2   # noqa: E402

print('源码目录', os.path.dirname(core.__file__))
print('数据目录', core.APP_DIR)
recs = list((dd.load_index() or {}).get('records') or [])
print('索引条数', len(recs))

lines = [('海军蓝白条', '55'), ('黑白条', '2'), ('杏白条', 'TC22905-A'),
         ('咖白条', 'TR037043-D'), ('灰蓝白条', 'Z30097-43')]
reqs = []
for color, code in lines:
    raw = '%s-["大身:佳润泰纺织-Z30097彩棉小卫衣面料-%s"]' % (color, code)
    q = core.Request(color, 'Z30097彩棉小卫衣面料', '', raw)
    q.brand = '佳润泰纺织'
    q.vendor = '佳润泰纺织'
    q.code = code
    q.std_code = code
    reqs.append(q)

out = app_qt.search_dd_test_first(reqs, [], recs)
for q, item in zip(reqs, out):
    cands = item.get('cands') or []
    if cands and (len(cands) == 1 or (cands[0][0] or 0) >= 150):
        auto = not app_qt_v2.same_code_color_mismatch(cands[0][1], q)
    else:
        auto = False
    print('---', q.color, '| 色号', q.std_code, '| 候选', len(cands), '| 自动勾选', auto)
    for s, r in cands[:3]:
        print('    %6.1f' % (s or 0), r.get('rid'), '|', r.get('sheet'), '|',
              r.get('manufacturer') or '(空)', '|', r.get('code'), '|',
              r.get('fabric_name') or '', '|', r.get('color') or '',
              '| std=', r.get('is_std') or r.get('std') or r.get('has_std_image'))