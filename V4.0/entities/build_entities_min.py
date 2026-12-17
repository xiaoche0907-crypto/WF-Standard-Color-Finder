# -*- coding: utf-8 -*-
"""V4.0.0 最小厂家/面料实体表（只用于审计与 Golden，不接入匹配规则）。

完整知识库管理、别名审核、跨厂家关系仍留到 V4.2。
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / 'V4.0' / 'data' / 'baseline_cases_all.csv'
OUT = ROOT / 'V4.0' / 'entities'
OUT.mkdir(parents=True, exist_ok=True)


def norm(s):
    return ' '.join(str(s or '').replace('　', ' ').split()).strip()


def mid(name):
    return 'mfr-' + hashlib.sha1(norm(name).lower().encode('utf-8')).hexdigest()[:12]


def fid(manufacturer_id, code):
    material = f'{manufacturer_id}|{norm(code).lower()}'
    return 'fab-' + hashlib.sha1(material.encode('utf-8')).hexdigest()[:12]


with CASES.open('r', encoding='utf-8-sig', newline='') as f:
    rows = list(csv.DictReader(f))

manufacturers = defaultdict(lambda: {'names': Counter(), 'codes': set(), 'count': 0})
fabrics = defaultdict(lambda: {'names': Counter(), 'count': 0})
for row in rows:
    brand = norm(row.get('brand'))
    vendor = norm(row.get('vendor'))
    code = norm(row.get('code'))
    if not brand and not vendor:
        continue
    m = manufacturers[brand or vendor]
    if brand:
        m['names'][brand] += 1
    if vendor:
        m['names'][vendor] += 1
    m['count'] += 1
    if code:
        m['codes'].add(code)
    if brand and code:
        key = (mid(brand), code)
        fabrics[key]['names'][norm(row.get('fabric'))] += 1
        fabrics[key]['count'] += 1

out_manufacturers = []
for name, m in sorted(manufacturers.items(), key=lambda kv: (-kv[1]['count'], kv[0])):
    aliases = [x for x, _n in m['names'].most_common()]
    out_manufacturers.append({
        'manufacturer_id': mid(name),
        'canonical_name': aliases[0] if aliases else name,
        'aliases': aliases,
        'request_count': m['count'],
        'fabric_code_count': len(m['codes']),
        'source': 'V3.8.28:20261215',
    })
out_fabrics = []
for (manufacturer_id, code), f in sorted(fabrics.items(), key=lambda kv: (kv[0][0], kv[0][1])):
    names = [x for x, _n in f['names'].most_common() if x]
    out_fabrics.append({
        'fabric_id': fid(manufacturer_id, code),
        'manufacturer_id': manufacturer_id,
        'code': code,
        'fabric_names': names,
        'request_count': f['count'],
        'source': 'V3.8.28:20261215',
    })

payload = {
    'version': 'V4.0.0-minimal-entities',
    'scope': '审计/Golden 使用；不自动替代匹配规则',
    'manufacturers': out_manufacturers,
    'fabrics': out_fabrics,
}
(OUT / 'entities_min.json').write_text(
    json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
print('manufacturers', len(out_manufacturers), 'fabrics', len(out_fabrics))
