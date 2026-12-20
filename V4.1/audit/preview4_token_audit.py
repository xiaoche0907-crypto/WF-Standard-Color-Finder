# -*- coding: utf-8 -*-
r"""规范一致性审计（只读）：找出没有走设计令牌的硬编码样式与尺寸。

检查范围：
- 源码\ui_tokens.py 的 QSS 模板之外的散落样式
- 源码\app_qt_v2.py 里 setStyleSheet / setFixedHeight / setContentsMargins /
  setFixedSize / QSize / font-size 的裸数字
输出 V4.1\audit\preview4_token_audit.json 与终端摘要。
"""
import io
import json
import os
import re
from collections import Counter

ROOT = r'E:\标准色查找器\new-chat\标准色助手\源码'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'preview4_token_audit.json')

FILES = ['app_qt_v2.py', 'ui_tokens.py', 'core.py', 'dd.py', 'plugin_index.py']

PATTERNS = {
    'inline_font_size': re.compile(r"font-size:\s*(\d+)px"),
    'inline_hex_color': re.compile(r"#[0-9A-Fa-f]{6}\b"),
    'inline_rgba': re.compile(r"rgba?\([^)]*\)"),
    'fixed_height_int': re.compile(r"setFixedHeight\((\d+)\)"),
    'fixed_width_int': re.compile(r"setFixedWidth\((\d+)\)"),
    'margins_int': re.compile(r"setContentsMargins\(([^)]*)\)"),
    'qsize_int': re.compile(r"QSize\((\d+),\s*(\d+)\)"),
    'fixed_size_int': re.compile(r"setFixedSize\((\d+),\s*(\d+)\)"),
    'set_spacing_int': re.compile(r"setSpacing\((\d+)\)"),
}

report = {}
for fname in FILES:
    path = os.path.join(ROOT, fname)
    if not os.path.exists(path):
        continue
    text = io.open(path, encoding='utf-8').read()
    lines = text.splitlines()
    per = {}
    for key, pat in PATTERNS.items():
        hits = []
        for i, line in enumerate(lines, 1):
            if line.lstrip().startswith('#'):
                continue
            for m in pat.finditer(line):
                hits.append({'line': i, 'text': line.strip()[:160],
                             'value': m.group(0)[:60]})
        if hits:
            per[key] = {'count': len(hits), 'samples': hits[:8]}
    report[fname] = per

json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

for fname, per in report.items():
    if not per:
        continue
    print('==', fname)
    for key, info in sorted(per.items(), key=lambda x: -x[1]['count']):
        print('  %-18s %d' % (key, info['count']))
        for s in info['samples'][:4]:
            print('     L%-5d %s' % (s['line'], s['text']))