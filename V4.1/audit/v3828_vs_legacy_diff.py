# -*- coding: utf-8 -*-
"""V3.8.28 原版基准  vs  当前 Legacy First（新版口径）逐条对照。

基准：v3828_baseline_records.csv（基线源码 + 生产索引 11,714），按 i 列排序
对照：legacy_first_records.csv（当前代码 legacy 适配层 + 预览索引 11,812），i 列缺失，按行序对齐
       （两份都按 V4.0/data/baseline_cases_all.csv 的顺序生成）

只做统计与差异样本导出，不改任何数据。
"""
import csv
from pathlib import Path

A = Path(r'E:\标准色查找器\new-chat\标准色助手\V4.1\audit\v3828_baseline_records.csv')
B = Path(r'E:\标准色查找器\new-chat\标准色助手\V4.1\audit\legacy_first_records.csv')
OUT = Path(r'E:\标准色查找器\new-chat\标准色助手\V4.1\audit\v3828_vs_legacy_diff.csv')


def truth(v):
    return str(v).strip().lower() in ('true', '1', 'yes')


a = {}
for r in csv.DictReader(open(A, encoding='utf-8-sig')):
    a[int(r['i'])] = r
b = []
for k, r in enumerate(csv.DictReader(open(B, encoding='utf-8-sig'))):
    b.append((k, r))

print('基准 %d 条 | 对照 %d 条' % (len(a), len(b)))
n = min(len(a), len(b))
common = [i for i in range(n) if i in a]

n_top = n_cnt = n_auto = 0
rows = []
for i in common:
    ra, rb = a[i], b[i][1]
    ta = (ra['top_rid'] or '').strip()
    tb = (rb.get('legacy_top_rid') or '').strip()
    ca, cb = int(ra['n_cands']), int(rb.get('legacy_cand_n') or 0)
    aa, ab = int(ra['auto']), int(truth(rb.get('legacy_auto') or rb.get('auto_checkbox')))
    d_top, d_cnt, d_auto = ta != tb, ca != cb, aa != ab
    n_top += d_top
    n_cnt += d_cnt
    n_auto += d_auto
    if d_top or d_cnt or d_auto:
        rows.append({
            'i': i, 'raw': rb.get('raw', ''), 'color': ra.get('color', ''),
            'std_code': ra.get('std_code', ''),
            'base_n': ca, 'base_top': ta, 'base_auto': aa,
            'new_n': cb, 'new_top': tb, 'new_auto': ab,
            'd_top': int(d_top), 'd_cnt': int(d_cnt), 'd_auto': int(d_auto),
        })

ba = sum(int(a[i]['auto']) for i in common)
bb = sum(int(truth(b[i][1].get('legacy_auto'))) for i in common)
print('首选不同 %d | 候选数不同 %d | 自动勾选不同 %d | 有任差异 %d / %d'
      % (n_top, n_cnt, n_auto, len(rows), len(common)))
print('基准自动 %d (%.2f%%) | 新版自动 %d (%.2f%%)' % (ba, 100.0 * ba / len(common), bb, 100.0 * bb / len(common)))
print('基准有候选 %d | 新版有候选 %d'
      % (sum(1 for i in common if int(a[i]['n_cands']) > 0),
         sum(1 for i in common if int(b[i][1].get('legacy_cand_n') or 0) > 0)))

if rows:
    with open(OUT, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print('差异明细已写', OUT)
    for r in rows[:8]:
        print('  #%d %s | 基准 %d 候选/%s/auto=%d | 新版 %d 候选/%s/auto=%d'
              % (r['i'], r['color'][:14], r['base_n'], r['base_top'], r['base_auto'],
                 r['new_n'], r['new_top'], r['new_auto']))