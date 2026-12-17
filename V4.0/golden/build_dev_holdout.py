# -*- coding: utf-8 -*-
"""生成 Golden 开发集 150 与独立验收集 232，按实体组隔离。

实体组键 = manufacturer_id + fabric_id + standard_color_code。
同组行只进入一个集合；未使用的同组行不进入另一集合。
开发集批次：16 历史错误、40 云感绒/包芯纱、30 坑条未召回、30 正确匹配、34 边界。
坑条批次从全量基线取 30 条「有旧口径卡但未返回」样本；其余批次取 golden_v1。
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
G = ROOT / 'V4.0' / 'golden'
GOLD = G / 'golden_v1.csv'
HIST = G / 'golden_history16_regression.csv'
CASES = ROOT / 'V4.0' / 'data' / 'baseline_cases_all.csv'
ENTITIES = ROOT / 'V4.0' / 'entities' / 'entities_min.json'
OUT = G


def group_key(r):
    return (r.get('manufacturer_id') or '', r.get('fabric_id') or '',
            r.get('standard_color_code') or '')


def load(path):
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write(path, rows, fields):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def truth(value):
    return str(value).strip().lower() in ('1', 'true', 'yes', 'y', '是')


def stable(prefix, text):
    return prefix + hashlib.sha1((text or '').encode('utf-8')).hexdigest()[:12]


def build_entity_maps():
    data = json.loads(ENTITIES.read_text(encoding='utf-8'))
    mfr = {}
    fab = {}
    for m in data.get('manufacturers', []):
        for name in [m.get('canonical_name')] + list(m.get('aliases') or []):
            if name:
                mfr[str(name).strip()] = m['manufacturer_id']
    for f in data.get('fabrics', []):
        for name in f.get('fabric_names') or []:
            if name:
                fab[str(name).strip()] = (f['fabric_id'], f['manufacturer_id'])
    return mfr, fab


def case_to_row(case, mfr_map, fab_map):
    brand = (case.get('brand') or '').strip()
    fabric = (case.get('fabric') or '').strip()
    fid, mid = fab_map.get(fabric, (stable('fab-', fabric), stable('mfr-', brand or fabric)))
    return {
        'request_id': case['request_id'],
        'raw_input': case.get('raw') or '',
        'manufacturer_id': mid,
        'manufacturer_name': brand,
        'fabric_id': fid,
        'fabric_name': fabric,
        'standard_color_code': case.get('std_code') or '',
        'color_name': case.get('color') or '',
        'pattern_type': '',
        'expected_record_ids': '',
        'expected_status': 'pending',
        'evidence_source': 'snapshot_v3.8.28_20261215',
        'reviewer': '',
        'review_status': 'pending',
        'review_reason': '',
        'snapshot_version': 'V3.8.28:20261215',
        'selection_bucket': 'kongtiao_miss',
        'split': 'dev',
    }


def main():
    golden = load(GOLD)
    hist = load(HIST)
    cases_rows = load(CASES)
    cases = {r['request_id']: r for r in cases_rows}
    mfr_map, fab_map = build_entity_maps()
    fields = list(golden[0].keys())
    for r in golden:
        c = cases.get(r['request_id'], {})
        r['_cat'] = c.get('cat') or ''
        r['_expected_n'] = int(float(c.get('expected_n') or 0))
        r['_correct'] = truth(c.get('correct'))

    selected = []
    selected_ids = set()
    selected_groups = set()
    batch_counts = Counter()

    def add(rows, label):
        for r in rows:
            if r['request_id'] in selected_ids or group_key(r) in selected_groups:
                continue
            selected.append(r)
            selected_ids.add(r['request_id'])
            selected_groups.add(group_key(r))
        batch_counts[label] += len(rows)

    def pick(pool, n, label, predicate=None, seed=0, preferred_bucket=None):
        candidates = [r for r in pool
                      if r['request_id'] not in selected_ids
                      and group_key(r) not in selected_groups
                      and (predicate is None or predicate(r))]
        if preferred_bucket:
            candidates.sort(key=lambda r: (r['selection_bucket'] != preferred_bucket,
                                           hashlib.sha1(r['request_id'].encode()).hexdigest()))
        else:
            random.Random(seed).shuffle(candidates)
        picked = []
        for r in candidates:
            if group_key(r) in {group_key(x) for x in picked}:
                continue
            picked.append(r)
            if len(picked) == n:
                break
        if len(picked) < n:
            raise SystemExit(f'{label} 样本不足: need={n}, got={len(picked)}')
        add(picked, label)

    # 16 条历史错误全量纳入开发集；同一实体组内的多条历史错误允许一起进入 dev。
    for r in hist:
        selected.append(r)
        selected_ids.add(r['request_id'])
        selected_groups.add(group_key(r))
    batch_counts['history16_regression'] = len(hist)

    # 40 条云感绒/包芯纱，品类 7 且属于错误返回桶。
    pick(golden, 40, 'yungan_error_return',
         lambda r: r['_cat'] == '7' and r['selection_bucket'] == 'error_return_260',
         20261218)

    # 30 条坑条未召回：从 golden 中先取已有的 10 条，再从全量基线补 20 条。
    kong_pool = [r for r in golden
                 if r['_cat'] == '4' and r['_expected_n'] > 0 and not r['_correct']]
    pick(kong_pool, min(10, len(kong_pool)), 'kongtiao_miss', None, 20261219)
    extra_pool = [case_to_row(c, mfr_map, fab_map) for c in cases_rows
                  if c.get('cat') == '4' and int(float(c.get('expected_n') or 0)) > 0
                  and not truth(c.get('correct'))]
    need = 30 - batch_counts['kongtiao_miss']
    pick(extra_pool, need, 'kongtiao_miss', None, 20261222,
         preferred_bucket='kongtiao_miss')

    pick(golden, 30, 'correct_match',
         lambda r: r['selection_bucket'] == 'correct_match_150', 20261220)
    pick(golden, 34, 'complex_boundary',
         lambda r: r['selection_bucket'] == 'complex_boundary_90', 20261221)

    if len(selected) != 150:
        raise SystemExit(f'dev count {len(selected)} != 150')

    # 验收集优先复用原 holdout 中、且实体组未进入 dev 的样本；不足再从剩余补足。
    old_hold = [r for r in golden if r['split'] == 'holdout']
    remaining = [r for r in golden
                 if r['request_id'] not in selected_ids
                 and group_key(r) not in selected_groups]
    hold = []
    hold_ids = set()
    for r in sorted(old_hold, key=lambda x: hashlib.sha1(x['request_id'].encode()).hexdigest()):
        if r['request_id'] in selected_ids or group_key(r) in selected_groups:
            continue
        hold.append(r)
        hold_ids.add(r['request_id'])
        if len(hold) == 232:
            break
    if len(hold) < 232:
        for r in sorted(remaining, key=lambda x: hashlib.sha1(x['request_id'].encode()).hexdigest()):
            if r['request_id'] in hold_ids:
                continue
            hold.append(r)
            hold_ids.add(r['request_id'])
            if len(hold) == 232:
                break
    if len(hold) != 232:
        raise SystemExit(f'holdout count {len(hold)} != 232')

    dev_keys = {group_key(r) for r in selected}
    hold_keys = {group_key(r) for r in hold}
    leak = dev_keys & hold_keys
    if leak:
        raise SystemExit(f'dev/holdout 实体组泄漏: {len(leak)}')

    for r in selected + hold:
        for k in ('_cat', '_expected_n', '_correct'):
            r.pop(k, None)
    write(OUT / 'golden_dev_150.csv', selected, fields)
    write(OUT / 'golden_holdout_232.csv', hold, fields)

    manifest = {
        'version': 'P0-02C-dev150-holdout232',
        'dev_count': len(selected),
        'holdout_count': len(hold),
        'dev_sha256': sha(OUT / 'golden_dev_150.csv'),
        'holdout_sha256': sha(OUT / 'golden_holdout_232.csv'),
        'dev_batch_counts': dict(batch_counts),
        'dev_selection_bucket_counts': dict(Counter(r['selection_bucket'] for r in selected)),
        'holdout_bucket_counts': dict(Counter(r['selection_bucket'] for r in hold)),
        'dev_entity_groups': len(dev_keys),
        'holdout_entity_groups': len(hold_keys),
        'dev_holdout_group_overlap': len(leak),
        'group_key': 'manufacturer_id + fabric_id + standard_color_code',
        'label_status': 'all_pending_manual_label',
        'policy': '同实体组不跨 dev/holdout；未使用的同组行不进入另一集合',
    }
    (OUT / 'golden_split_v1.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
