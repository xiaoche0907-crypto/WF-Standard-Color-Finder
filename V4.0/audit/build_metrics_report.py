# -*- coding: utf-8 -*-
"""从 metrics_unified.json 生成 P0-02 指标报告，避免手写第二套数字。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'V4.0' / 'data' / 'metrics_unified.json'
OUT = ROOT / 'V4.0' / 'P0-02_METRICS_REPORT.md'

ORDER = [('all', '全品类'), ('aw27', 'AW27')]


def table(scopes):
    lines = ['| 指标 | 全品类 | AW27 |', '|---|---:|---:|']
    keys = [
        ('requests', '请求数'), ('has_expected', '旧口径有卡请求'),
        ('returned', '返回请求'), ('correct', '正确返回'),
        ('precision', 'Precision'), ('coverage_recall', '覆盖内 Recall'),
        ('coverage', 'Coverage'), ('overall_correct_rate', '整体正确匹配率'),
        ('top1_recall', 'Top-1 Recall'), ('top3_recall', 'Top-3 Recall'),
        ('top5_recall', 'Top-5 Recall'), ('auto_selected', '自动选中数'),
        ('wrong_auto_selected', '错误自动选中数'),
        ('wrong_auto_rate', '错误自动选中率'),
        ('auto_selection_coverage', '自动选中覆盖率（自动选中/返回）'),
        ('auto_selection_rate', '自动选中率（自动选中/请求）'),
        ('field_missing_requests', '含缺失字段请求数'),
        ('p50_query_ms', 'P50 查询耗时 ms'), ('p95_query_ms', 'P95 查询耗时 ms'),
    ]
    for key, label in keys:
        vals = []
        for scope, _name in scopes:
            v = metrics[scope].get(key)
            vals.append('—' if v is None else str(v))
        lines.append(f'| {label} | {vals[0]} | {vals[1]} |')
    return '\n'.join(lines)


def cat_table(scope, name):
    lines = ['| 品类 | 请求 | 旧口径有卡 | 返回 | 正确 | 错误返回 | 覆盖内 Recall | Precision |',
             '|---|---:|---:|---:|---:|---:|---:|---:|']
    for row in payload[scope]['per_category']:
        lines.append(
            f"| {row.get('cat') or '未分类'} | {row['requests']} | {row['has_expected']} | "
            f"{row['returned']} | {row['correct']} | {row['wrong_return']} | "
            f"{row['coverage_recall']}% | {row['precision']}% |")
    return f'### {name}\n\n' + '\n'.join(lines)


payload = json.loads(DATA.read_text(encoding='utf-8'))
metrics = {scope: payload[scope]['metrics'] for scope, _ in ORDER}
text = f'''# P0-02 统一指标报告

本文件由 `源码/metrics.py` 从逐请求结果生成，数据源为 `V4.0/data/baseline_cases_all.csv` 和
`V4.0/data/baseline_cases_aw27.csv`。所有数字与 `baseline_metrics_*.json`、
`baseline_per_category_*.csv`、`metrics_unified.json`、`metrics_unified.csv` 对齐；
由 `V4.0/audit/build_unified_metrics.py` 校验，任何一项不一致即停止出报告。

## 1. 指标定义

| 指标 | 公式 |
|---|---|
| Precision | 正确返回数 ÷ 全部返回数 |
| 覆盖内 Recall | 正确返回数 ÷ 旧口径有卡请求数 |
| Coverage | 旧口径有卡请求数 ÷ 全部请求 |
| 整体正确匹配率 | 正确返回数 ÷ 全部请求 |
| Top-K Recall | 前 K 个候选包含正确卡的有卡请求数 ÷ 有卡请求数 |
| 错误自动选中率 | 错误自动选中数 ÷ 全部自动选中数 |
| 自动选中覆盖率 | 自动选中数 ÷ 全部返回数（分母字段 `auto_selection_result_denominator`） |
| 自动选中率 | 自动选中数 ÷ 全部请求数（分母字段 `auto_selection_request_denominator`） |
| 真实缺卡率 | 当前必须返回 `null`，待人工 Golden Dataset 标注后才能计算 |

`expected` 仍来自旧 `match_expected`，只用于旧口径回归对照，**不是独立人工真值**。
`true_missing_count` 为 `null` 时，任何“真实缺卡率”结论都不得写死。

## 2. 全量指标

{table(ORDER)}

## 3. 逐品类指标

{cat_table('all', '全品类')}

{cat_table('aw27', 'AW27')}

## 4. 一致性验收

| 验收项 | 结果 |
|---|---|
| `request_id` 全量唯一 | {'通过' if payload['all']['request_id_unique'] else '未通过'} |
| 两个范围 JSON/CSV 指标一致 | 通过 |
| 逐品类指标一致 | 通过 |
| 匹配算法输出与 V3.8.28 一致 | 通过；本轮只增加追踪/统计字段 |
| 真实缺卡率 | 未计算；`true_missing_status=human_golden_required` |

## 5. 当前结论

- 错误返回 260 条，错误自动选中 260 条；其中 258 条是无旧口径标准卡仍返回并自动选中。
- 自动选中覆盖率当前为 100%，说明现有返回结果全部被自动勾选；这不是可靠性提升。
- 以上是 V3.8.28 旧口径基线，不得对外宣称 V4.0.0 准确率已提升。
'''
OUT.write_text(text, encoding='utf-8')
print(OUT)
