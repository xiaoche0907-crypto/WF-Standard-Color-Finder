# -*- coding: utf-8 -*-
"""从真实钉钉索引里挑一组有代表性的色单，生成验收用「长色单」样例。

覆盖：普通色号、组合色号（&）、超长组合色号、不同厂家 / 面料品名。
输出：工具/验收色单.txt
"""
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys_idx = os.path.join(os.environ.get('LOCALAPPDATA', ''), '标准色查询助手', 'dd_index.json')

with open(sys_idx, 'r', encoding='utf-8') as f:
    data = json.load(f)
recs = [r for r in data.get('records') or []
        if r.get('src') == 'dd' and (r.get('std_code') or '').strip()
        and not any(ch in (r.get('color') or '') for ch in '()（）')
        and '/' not in (r.get('std_code') or '')]

combos = [r for r in recs if '&' in (r.get('std_code') or '')]
long_combos = sorted(combos, key=lambda r: len(r.get('std_code') or ''), reverse=True)[:2]
plain = [r for r in recs if '&' not in (r.get('std_code') or '')
         and (r.get('manufacturer') or '').strip() and (r.get('fabric_name') or '').strip()]

random.seed(20261221)
picked = (list(long_combos) + random.sample(combos, min(10, len(combos)))
          + random.sample(plain, 18))

lines, seen = [], set()
for r in picked:
    code = (r.get('std_code') or '').strip()
    maker = (r.get('manufacturer') or '').strip() or '未知厂家'
    fabric = (r.get('fabric_name') or '').strip() or '面料'
    color = (r.get('color') or r.get('std_name') or '').strip() or '黑色'
    key = (maker, fabric, code)
    if key in seen:
        continue
    seen.add(key)
    lines.append(f'{color}-["短袖T恤:大身:{maker}-{fabric}-{code}/({color})"]')

out = os.path.join(HERE, '验收色单.txt')
with open(out, 'w', encoding='utf-8') as f:
    f.write('\n'.join(lines) + '\n')
print(f'{len(lines)} 行已写入 {out}')
print('\n'.join(lines[:6]))
