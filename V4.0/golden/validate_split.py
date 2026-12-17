# -*- coding: utf-8 -*-
"""校验 dev150/holdout232：数量、唯一性、实体组隔离、pending 标签。"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
G = ROOT / 'V4.0' / 'golden'
DEV = G / 'golden_dev_150.csv'
HOLD = G / 'golden_holdout_232.csv'


def group(r):
    return (r.get('manufacturer_id') or '', r.get('fabric_id') or '',
            r.get('standard_color_code') or '')


def load(path):
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def main():
    dev = load(DEV)
    hold = load(HOLD)
    dev_keys = {group(r) for r in dev}
    hold_keys = {group(r) for r in hold}
    checks = {
        'dev_count_150': len(dev) == 150,
        'holdout_count_232': len(hold) == 232,
        'dev_ids_unique': len({r['request_id'] for r in dev}) == len(dev),
        'holdout_ids_unique': len({r['request_id'] for r in hold}) == len(hold),
        'id_overlap_zero': len({r['request_id'] for r in dev} & {r['request_id'] for r in hold}) == 0,
        'entity_group_overlap_zero': len(dev_keys & hold_keys) == 0,
        'dev_all_pending': all((r.get('review_status') or 'pending') == 'pending' for r in dev),
        'holdout_all_pending': all((r.get('review_status') or 'pending') == 'pending' for r in hold),
    }
    payload = {
        'ok': all(checks.values()),
        'checks': checks,
        'dev_sha256': sha(DEV),
        'holdout_sha256': sha(HOLD),
        'dev_entity_groups': len(dev_keys),
        'holdout_entity_groups': len(hold_keys),
        'group_key': 'manufacturer_id + fabric_id + standard_color_code',
    }
    (G / 'split_validation.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
