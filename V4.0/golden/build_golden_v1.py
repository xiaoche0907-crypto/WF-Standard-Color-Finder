# -*- coding: utf-8 -*-
"""生成 P0-02C 的 golden_v1 待标注清单。

只生成“待人工标注”的样本，不写入 expected 答案，也不暴露算法 top-1。
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'V4.0' / 'data'
GOLDEN = ROOT / 'V4.0' / 'golden'
CASES = DATA / 'baseline_cases_all.csv'
HIST = GOLDEN / 'golden_seed_history16.csv'
ENTITIES = ROOT / 'V4.0' / 'entities' / 'entities_min.json'

AUDIT_PATH = ROOT / '测试' / '全品类准确度审计.py'
spec = importlib.util.spec_from_file_location('wf_golden_audit', AUDIT_PATH)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

ENTITY_PAYLOAD = json.loads(ENTITIES.read_text(encoding='utf-8'))
MANUFACTURER_BY_ALIAS = {}
for m in ENTITY_PAYLOAD['manufacturers']:
    for alias in m.get('aliases') or []:
        MANUFACTURER_BY_ALIAS[alias.strip().lower()] = m['manufacturer_id']
FABRIC_BY_KEY = {
    (f['manufacturer_id'], f['code'].strip().lower()): f['fabric_id']
    for f in ENTITY_PAYLOAD['fabrics']
}


def _mid(name):
    return 'mfr-' + hashlib.sha1(str(name or '').strip().lower().encode('utf-8')).hexdigest()[:12]


def _fid(manufacturer_id, code):
    key = (manufacturer_id, str(code or '').strip().lower())
    if key in FABRIC_BY_KEY:
        return FABRIC_BY_KEY[key]
    return 'fab-' + hashlib.sha1(f'{manufacturer_id}|{key[1]}'.encode('utf-8')).hexdigest()[:12]


FIELDS = [
    'request_id', 'raw_input', 'manufacturer_id', 'manufacturer_name', 'fabric_id',
    'fabric_name', 'standard_color_code',
    'color_name', 'pattern_type', 'expected_record_ids', 'expected_status',
    'evidence_source', 'reviewer', 'review_status', 'review_reason',
    'snapshot_version', 'selection_bucket', 'split',
]


def _bool(value):
    return str(value).strip().lower() in ('1', 'true', 'yes', 'y')


def _norm_raw(value):
    return ' '.join(str(value or '').split())


def _split(rid):
    n = int(hashlib.sha256(rid.encode('utf-8')).hexdigest()[:8], 16) % 100
    return 'dev' if n < 70 else 'holdout'


def _pattern(row):
    text = f"{row.get('target') or ''} {row.get('fabric') or ''} {row.get('raw') or ''}"
    if '牛仔' in text or str(row.get('cat') or '') == '10':
        return '牛仔'
    if '印花' in text:
        return '印花'
    if '格' in text:
        return '格纹'
    if '条纹' in text or '条' in text:
        return '条纹'
    return '纯色'


def _case(row, bucket):
    rid = row.get('request_id') or ''
    brand = row.get('brand') or ''
    mid = MANUFACTURER_BY_ALIAS.get(brand.strip().lower()) or _mid(brand or row.get('vendor') or '')
    code = row.get('code') or ''
    return {
        'request_id': rid,
        'raw_input': row.get('raw') or '',
        'manufacturer_id': mid,
        'manufacturer_name': brand or row.get('vendor') or '',
        'fabric_id': _fid(mid, code),
        'fabric_name': row.get('fabric') or '',
        'standard_color_code': row.get('std_code') or '',
        'color_name': row.get('target') or row.get('color') or '',
        'pattern_type': _pattern(row),
        'expected_record_ids': '',
        'expected_status': 'pending',
        'evidence_source': 'snapshot_v3.8.28_20261215',
        'reviewer': '',
        'review_status': 'pending',
        'review_reason': '',
        'snapshot_version': 'V3.8.28:20261215',
        'selection_bucket': bucket,
        'split': _split(rid),
    }


def _pick(pool, n, selected, bucket, seed):
    candidates = [r for r in pool if (r.get('request_id') or '') not in selected]
    rng = random.Random(seed)
    rng.shuffle(candidates)
    picked = candidates[:n]
    if len(picked) < n:
        raise SystemExit(f'{bucket} 样本不足：需要 {n}，只有 {len(picked)}')
    selected.update(r['request_id'] for r in picked)
    return [_case(r, bucket) for r in picked]


def main():
    with CASES.open('r', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    rows = [r for r in rows if r.get('request_id')]
    history_raw = set()
    with HIST.open('r', encoding='utf-8-sig', newline='') as f:
        hist = list(csv.DictReader(f))
    for h in hist:
        history_raw.add(_norm_raw(h.get('raw')))

    all_rows = list(rows)
    # 16 条历史错误同时保留在独立回归文件；允许与 golden_v1 的 260 条错误返回重叠，
    # 但两份清单分别冻结、分别追踪，不能互相替代。
    wrong = [r for r in all_rows if _bool(r.get('returned')) and not _bool(r.get('correct'))]
    correct = [r for r in all_rows if _bool(r.get('correct'))]
    not_recalled = [r for r in all_rows if int(r.get('expected_n') or 0) > 0
                    and not _bool(r.get('returned'))]
    missing = [r for r in all_rows if int(r.get('expected_n') or 0) == 0
               and not _bool(r.get('returned')) and not (r.get('missing_fields') or '')]
    complex_pool = [r for r in all_rows if str(r.get('cat') or '') in ('4', '6', '7', '10')
                    or _pattern(r) != '纯色']

    selected = set()
    picked = []
    picked += _pick(wrong, 260, selected, 'error_return_260', 20261217)
    picked += _pick(correct, 150, selected, 'correct_match_150', 20261218)
    picked += _pick(not_recalled, 100, selected, 'expected_not_recalled_100', 20261219)
    picked += _pick(missing, 100, selected, 'true_missing_100', 20261220)
    picked += _pick(complex_pool, 90, selected, 'complex_boundary_90', 20261221)
    if len(picked) != 700:
        raise SystemExit(f'golden_v1 不是 700 条：{len(picked)}')
    if len({r['request_id'] for r in picked}) != 700:
        raise SystemExit('golden_v1 request_id 不唯一')

    picked.sort(key=lambda r: r['request_id'])
    out = GOLDEN / 'golden_v1.csv'
    with out.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(picked)

    # 历史 16 条独立永久回归，不与 golden_v1 混在一起，避免重复计入首批 700。
    history_rows = []
    for h in hist:
        rid = 'hist16-' + (h.get('seed_id') or '')
        brand = h.get('brand') or ''
        mid = MANUFACTURER_BY_ALIAS.get(brand.strip().lower()) or _mid(brand)
        code = h.get('code') or ''
        history_rows.append({
            'request_id': rid,
            'raw_input': h.get('raw') or '',
            'manufacturer_id': mid,
            'manufacturer_name': brand,
            'fabric_id': _fid(mid, code),
            'fabric_name': h.get('fabric') or '',
            'standard_color_code': h.get('std_code') or '',
            'color_name': h.get('target') or h.get('color') or '',
            'pattern_type': _pattern({'target': h.get('target'), 'fabric': h.get('fabric'),
                                      'raw': h.get('raw'), 'cat': ''}),
            'expected_record_ids': '',
            'expected_status': 'pending',
            'evidence_source': 'history_v3.8.22_wrong_seed',
            'reviewer': '',
            'review_status': 'pending',
            'review_reason': '',
            'snapshot_version': 'V3.8.22',
            'selection_bucket': 'history16_regression',
            'split': 'regression_holdout',
        })
    hist_out = GOLDEN / 'golden_history16_regression.csv'
    with hist_out.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(history_rows)

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest().upper()

    manifest = {
        'version': 'P0-02C-golden-v1',
        'golden_v1_count': len(picked),
        'golden_v1_sha256': sha(out),
        'history16_count': len(history_rows),
        'history16_sha256': sha(hist_out),
        'selection_counts': {bucket: sum(1 for r in picked if r['selection_bucket'] == bucket)
                             for bucket in ('error_return_260', 'correct_match_150',
                                            'expected_not_recalled_100', 'true_missing_100',
                                            'complex_boundary_90')},
        'split_counts': {split: sum(1 for r in picked if r['split'] == split)
                         for split in ('dev', 'holdout')},
        'label_status': 'all_pending_manual_label',
        'source_snapshot': '26新品对色核查/20261215_全品类审计/data',
        'history_seed_count': len(history_raw),
        'history_overlap_policy': 'history16 独立回归；与 golden_v1 可重叠，不混为同一真值',
    }
    (GOLDEN / 'golden_v1_manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
