# -*- coding: utf-8 -*-
"""逐请求比较 V3.8.28 与当前 core.py 的候选 ID、排序、得分与模拟自动勾选。"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'V4.0' / 'data'
OLD = DATA / 'engine_v3828.jsonl'
CUR = DATA / 'engine_current.jsonl'
CASES = DATA / 'baseline_cases_all.csv'

FIELDS = [
    'index', 'request_id', 'cat', 'raw',
    'old_auto', 'cur_auto', 'old_candidate_n', 'cur_candidate_n',
    'diff_kind', 'old_top1_rid', 'cur_top1_rid', 'old_top1_score', 'cur_top1_score',
]


def load(path):
    rows = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row['i']] = row
    return rows


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def main():
    old = load(OLD)
    cur = load(CUR)
    with CASES.open('r', encoding='utf-8-sig', newline='') as f:
        cases = {int(r['index']): r for r in csv.DictReader(f)}

    diffs = []
    for i in sorted(set(old) | set(cur)):
        a, b = old.get(i), cur.get(i)
        ca, cb = cases.get(i, {}), cases.get(i, {})
        a_cands = (a or {}).get('cand') or []
        b_cands = (b or {}).get('cand') or []
        kinds = []
        if not a or not b:
            kinds.append('missing_row')
        if (a or {}).get('cat') != (b or {}).get('cat'):
            kinds.append('category')
        if (a or {}).get('raw') != (b or {}).get('raw'):
            kinds.append('raw')
        if (a or {}).get('auto') != (b or {}).get('auto'):
            kinds.append('auto')
        if len(a_cands) != len(b_cands):
            kinds.append('candidate_count')
        if [c.get('rid') for c in a_cands] != [c.get('rid') for c in b_cands]:
            kinds.append('candidate_order')
        if [c.get('score') for c in a_cands] != [c.get('score') for c in b_cands]:
            kinds.append('score')
        if kinds:
            diffs.append({
                'index': i,
                'request_id': ca.get('request_id') or '',
                'cat': ca.get('cat') or '',
                'raw': ca.get('raw') or '',
                'old_auto': (a or {}).get('auto'),
                'cur_auto': (b or {}).get('auto'),
                'old_candidate_n': len(a_cands),
                'cur_candidate_n': len(b_cands),
                'diff_kind': '|'.join(kinds),
                'old_top1_rid': a_cands[0].get('rid') if a_cands else '',
                'cur_top1_rid': b_cands[0].get('rid') if b_cands else '',
                'old_top1_score': a_cands[0].get('score') if a_cands else '',
                'cur_top1_score': b_cands[0].get('score') if b_cands else '',
            })

    with (DATA / 'per_request_diff_all.csv').open(
            'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(diffs)

    old_auto = sum(1 for x in old.values() if x.get('auto'))
    cur_auto = sum(1 for x in cur.values() if x.get('auto'))
    old_cand = sum(len(x.get('cand') or []) for x in old.values())
    cur_cand = sum(len(x.get('cand') or []) for x in cur.values())
    digest = {
        'old_file_sha256': sha(OLD),
        'current_file_sha256': sha(CUR),
        'byte_identical': sha(OLD) == sha(CUR),
        'old_rows': len(old),
        'current_rows': len(cur),
        'diff_rows': len(diffs),
        'old_auto_selected': old_auto,
        'current_auto_selected': cur_auto,
        'old_candidate_total': old_cand,
        'current_candidate_total': cur_cand,
        'case_rows': len(cases),
        'scope': 'all: 10,831 requests, same 20261215 snapshot',
        'fields_compared': [
            'request order', 'category', 'candidate count', 'candidate rid order',
            'candidate score', 'simulated auto check',
        ],
    }
    (DATA / 'per_request_diff_summary.json').write_text(
        json.dumps(digest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(digest, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
