# -*- coding: utf-8 -*-
"""对齐 364（V4.0 shadow 冻结口径）与本轮 394（Preview 3 回归 A 组）的状态分布差异来源。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
d = json.loads((ROOT / 'V4.1/audit/preview3_regression_10831.json').read_text(encoding='utf-8'))
shadow = json.loads((ROOT / 'V4.0/data/shadow_v2_analysis.json').read_text(encoding='utf-8'))
sc = shadow['status_counts']
A, B = d['A']['status'], d['B']['status']

print('{:<34}{:>8}{:>8}{:>8}'.format('status', 'shadow364', 'A(补全前)', 'B(补全后)'))
for k in sorted(set(sc) | set(A) | set(B)):
    print('{:<34}{:>8}{:>8}{:>8}'.format(k, sc.get(k, 0), A.get(k, 0), B.get(k, 0)))
print('{:<34}{:>8}{:>8}{:>8}'.format('SUM', sum(sc.values()), sum(A.values()), sum(B.values())))
print()
print('shadow auto_selected =', shadow['auto_selected'], ' exact =', sc.get('exact_match'), ' ambiguous_exact =', sc.get('ambiguous_exact'))
print('A auto =', d['A']['auto'], ' B auto =', d['B']['auto'])

# 分品类：shadow special_* 与本轮 A 的对照（本轮未分品类，仅打印 shadow 侧）
for k, v in shadow.get('special_recall', {}).items():
    print('special', k, 'total', v['total'], 'auto', v['auto_selected'], v['status_counts'])