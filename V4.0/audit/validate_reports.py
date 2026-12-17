# -*- coding: utf-8 -*-
"""P0-02B 报告一致性：Markdown 只允许引用统一指标，不允许第二套数字。

这是轻量但可执行的校验：关键值必须同时出现在统一 JSON 与 Markdown 中。
整表比对由 build_unified_metrics.py 负责（JSON/CSV/逐品类）。
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'V4.0' / 'data'
V4 = ROOT / 'V4.0'

canonical = json.loads((DATA / 'metrics_unified.json').read_text(encoding='utf-8'))
allm = canonical['all']['metrics']
awm = canonical['aw27']['metrics']


def fmt(value, pct=False):
    if value is None:
        return 'null'
    text = f'{value:.2f}'.rstrip('0').rstrip('.')
    return text + ('%' if pct else '')


checks = []
def need(path, text, label):
    body = (V4 / path).read_text(encoding='utf-8')
    checks.append({'file': path, 'label': label, 'value': text,
                   'ok': text in body or text.rstrip('%') in body})


need('P0-02_METRICS_REPORT.md', fmt(allm['precision'], True), 'all.precision')
need('P0-02_METRICS_REPORT.md', fmt(allm['coverage_recall'], True), 'all.coverage_recall')
need('P0-02_METRICS_REPORT.md', fmt(allm['wrong_auto_rate'], True), 'all.wrong_auto_rate')
need('P0-02_METRICS_REPORT.md', fmt(awm['precision'], True), 'aw27.precision')
need('P0-02_METRICS_REPORT.md', fmt(awm['coverage_recall'], True), 'aw27.coverage_recall')
need('P0-02_METRICS_REPORT.md', fmt(allm['p95_query_ms']), 'all.p95')
need('V4.0_BASELINE.md', '93.73%', 'baseline.precision')
need('V4.0_BASELINE.md', '83.56%', 'baseline.recall')
need('V4.0_BASELINE.md', '6.27%', 'baseline.wrong_auto')
need('CATEGORY_ACCURACY_REPORT.md', '99.83%', 'cat2.precision')
need('CATEGORY_ACCURACY_REPORT.md', '1.32%', 'cat4.recall')
need('CATEGORY_ACCURACY_REPORT.md', '66.74%', 'cat7.precision')
need('MISS_REASON_LIST.md', '6,944', 'miss.total')
need('MISS_REASON_LIST.md', '5,677', 'miss.coverage_gap')

result = {'ok': all(c['ok'] for c in checks), 'checks': checks}
(DATA / 'report_consistency.json').write_text(
    json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(result, ensure_ascii=False, indent=2))
raise SystemExit(0 if result['ok'] else 1)
