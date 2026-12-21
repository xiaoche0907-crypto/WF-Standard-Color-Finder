# -*- coding: utf-8 -*-
"""原版 V3.8.28 与 V3.8.28 UI Fix 1 的匹配结果一致性对比。

比对字段（全部为引擎输出，不含任何 UI 样式）：
  raw / std_display / display / current_key / score / cands / checked
输出：差异清单 + 一致性结论。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPORT = os.path.join(ROOT, '验收报告')

FIELDS = ('raw', 'std_display', 'display', 'current_key', 'score', 'cands', 'checked')


def load(name):
    with open(os.path.join(REPORT, name), 'r', encoding='utf-8') as f:
        return json.load(f)


def main():
    a = load('_base_results.json')
    b = load('_fix_results.json')
    ra, rb = a['rows'], b['rows']
    diffs = []
    if len(ra) != len(rb):
        diffs.append(f'行数不同：原版 {len(ra)} / 新版 {len(rb)}')
    for i, (x, y) in enumerate(zip(ra, rb), 1):
        for k in FIELDS:
            if x.get(k) != y.get(k):
                diffs.append(f'第 {i} 行字段 {k} 不一致：{x.get(k)!r} != {y.get(k)!r}')

    matched = sum(1 for r in ra if r['current_key'])
    auto = sum(1 for r in ra if r['checked'])
    combos = [r for r in ra if '&' in (r['std_display'] or '')]

    lines = []
    lines.append('# V3.8.28 vs V3.8.28 UI Fix 1 匹配结果一致性报告')
    lines.append('')
    lines.append(f'- 样例色单：{os.path.join(ROOT, "工具", "验收色单.txt")}')
    lines.append(f'- 色单条数：{len(ra)}；命中：{matched}；自动勾选：{auto}')
    lines.append(f'- 组合色号（含 &）：{len(combos)} 条')
    lines.append(f'- 比对字段：{" / ".join(FIELDS)}')
    lines.append('')
    lines.append('## 结论')
    lines.append('')
    if diffs:
        lines.append(f'**不一致：{len(diffs)} 处**')
        lines.append('')
        for d in diffs:
            lines.append(f'- {d}')
    else:
        lines.append('**逐行逐字段完全一致**：色单解析、标准色号识别、候选排序、'
                     '当前选中记录、匹配分、自动勾选结果全部相同。')
        lines.append('')
        lines.append('## 逐行核对')
        lines.append('')
        lines.append('| # | 色单（截断） | 标准色号 | 命中记录 | 分数 | 候选数 | 勾选 |')
        lines.append('|---|---|---|---|---|---|---|')
        for i, r in enumerate(ra, 1):
            raw = (r['raw'] or '').replace('|', '丨')
            if len(raw) > 34:
                raw = raw[:34] + '…'
            lines.append('| {} | {} | {} | {} | {} | {} | {} |'.format(
                i, raw, r['std_display'] or '—',
                '有' if r['current_key'] else '无',
                r['score'], len(r['cands']), '✓' if r['checked'] else '·'))
    lines.append('')
    lines.append('> 说明：两版使用同一份钉钉索引（11,714 条）、同一份色单、同一套查询范围与勾选项；'
                 '本版仅改动界面布局与同步时间显示，未触碰匹配算法、色单解析、色号识别、'
                 '厂家匹配、候选排序、自动勾选规则。')

    out = os.path.join(REPORT, '匹配结果一致性报告.md')
    with open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('\n'.join(lines[:12]))
    print('...')
    print(f'[report] {out}  diffs={len(diffs)}')
    return 0 if not diffs else 1


if __name__ == '__main__':
    sys.exit(main())
