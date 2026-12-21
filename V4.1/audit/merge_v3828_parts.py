# -*- coding: utf-8 -*-
"""合并分段基准结果（a/b/c/d）→ v3828_baseline_records.csv，并重算汇总。"""
import csv
import json
from pathlib import Path

AUD = Path(r'E:\标准色查找器\new-chat\标准色助手\V4.1\audit')
PARTS = [AUD / 'v3828_baseline_records.csv',
         AUD / '_v3828_b.csv', AUD / '_v3828_c.csv', AUD / '_v3828_d.csv']
TARGET = AUD / 'v3828_baseline_records.csv'

rows = {}
for p in PARTS:
    if not p.exists():
        print('缺', p.name)
        continue
    n = 0
    for r in csv.DictReader(open(p, encoding='utf-8-sig')):
        try:
            i = int(r['i'])
        except (KeyError, ValueError):
            continue
        if i not in rows:
            rows[i] = r
            n += 1
    print('%s -> %d 条（新增 %d）' % (p.name, n, n))

total = 10831
have = sorted(rows)
missing = [i for i in range(total) if i not in rows]
print('合并后 %d / %d，缺 %d 条' % (len(have), total, len(missing)))
if missing:
    print('缺失下标（前 20）', missing[:20])
    raise SystemExit(1)

with open(TARGET, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    for i in have:
        w.writerow(rows[i])

auto_n = sum(int(rows[i]['auto']) for i in have)
has_n = sum(1 for i in have if int(rows[i]['n_cands']) > 0)
summary = {
    'baseline_commit': 'd044e14',
    'baseline_src': r'E:\标准色查找器\baseline_v3.8.28_src\源码',
    'app_dir': r'C:\Users\admin\AppData\Local\标准色查询助手',
    'index_records': 11714,
    'requests': len(have),
    'has_candidates': has_n,
    'auto_checked': auto_n,
    'auto_rate': round(auto_n / len(have), 4),
    'note': 'V3.8.28 原版基准（基线源码 + 生产索引 + 基线自带 auto 判据），分段并行跑后合并',
}
(AUD / 'v3828_baseline_summary.json').write_text(
    json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(summary, ensure_ascii=False, indent=2))