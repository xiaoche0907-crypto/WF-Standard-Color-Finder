# -*- coding: utf-8 -*-
"""复核历史 9,203 / 84.97% 这个自动勾选率。

发现：`V4.1/audit/legacy_first_regress.py` 里的 legacy_auto() 调用
`core.same_code_color_mismatch`，但该函数实际定义在 `app_qt_v2.py`，core 里没有。
`try/except` 把 AttributeError 吞掉后 return True，于是"同码异色"闸门从来没生效，
自动勾选数被系统性高估。

本脚本用**基线 app_qt_v2 自己的判据**，按 legacy_first_records.csv 记录的 rid
重新算一遍 auto，得到可对比的真实值。
"""
import csv
import sys
from pathlib import Path

BASE_SRC = r'E:\标准色查找器\baseline_v3.8.28_src\源码'
sys.path.insert(0, BASE_SRC)
import core        # noqa: E402
import dd          # noqa: E402
import app_qt_v2   # noqa: E402

ROOT = Path(r'E:\标准色查找器\new-chat\标准色助手')
CASES = ROOT / 'V4.0' / 'data' / 'baseline_cases_all.csv'
RECORDS = ROOT / 'V4.1' / 'audit' / 'legacy_first_records.csv'

cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))
rows = list(csv.DictReader(open(RECORDS, encoding='utf-8-sig')))
print('cases %d | records %d | 索引 %s' % (len(cases), len(rows), core.APP_DIR))

# 用预览索引（新版脚本当时用的那份）——基线 dd 没有环境变量开关，直接改模块级路径
import os
dd.DD_INDEX = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手_V4.1Preview', 'dd_index.json')
recs = list((dd.load_index() or {}).get('records') or [])
by_rid = {str(r.get('rid')): r for r in recs}
print('预览索引 %s -> %d 条' % (dd.DD_INDEX, len(recs)))

n = min(len(cases), len(rows))
old_auto = fixed_auto = both = only_old = only_fixed = 0
samples = []
for k in range(n):
    c, r = cases[k], rows[k]
    q = core.Request(c.get('color', ''), c.get('fabric', ''), '', c.get('raw', ''))
    if c.get('brand'):
        q.brand = c['brand']
        q.vendor = c['brand']
    if c.get('code'):
        q.code = c['code']
    if c.get('std_code'):
        q.std_code = c['std_code']
    rid = (r.get('legacy_top_rid') or '').strip()
    sc = float(r.get('legacy_top_score') or 0)
    cn = int(r.get('legacy_cand_n') or 0)
    oa = str(r.get('legacy_auto')).strip().lower() == 'true'
    rec = by_rid.get(rid)
    if cn == 0 or not rec:
        fa = False
    elif cn == 1 or sc >= 150:
        fa = not app_qt_v2.same_code_color_mismatch(rec, q)
    else:
        fa = False
    old_auto += int(oa)
    fixed_auto += int(fa)
    both += int(oa and fa)
    only_old += int(oa and not fa)
    only_fixed += int(fa and not oa)
    if oa and not fa and len(samples) < 8:
        samples.append((k, c.get('color', ''), rid, sc, cn, (rec or {}).get('sheet') or '(不在预览索引)'))

print('抽样 %d 条：' % n)
print('  历史口径 legacy_auto = %d (%.2f%%)' % (old_auto, 100.0 * old_auto / n))
print('  修正口径 fixed_auto  = %d (%.2f%%)' % (fixed_auto, 100.0 * fixed_auto / n))
print('  两者都真 %d | 仅历史真 %d | 仅修正真 %d | 净高估 %d' % (both, only_old, only_fixed, only_old - only_fixed))
for s in samples:
    print('    #%d %s | %s | %.0f | %d | %s' % s)