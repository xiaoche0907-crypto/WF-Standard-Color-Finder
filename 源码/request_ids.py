# -*- coding: utf-8 -*-
"""P0-02 请求追踪：稳定的 request_id 与业务去重指纹。

设计边界：
- request_id 回答“这一次请求是哪一条”，同一批次内重复色单也各自唯一；
- business_fingerprint 回答“业务上是不是同一条色单”，用于去重/聚合；
- 审计批次传入固定 snapshot batch_id，重跑同一快照得到相同 request_id；
- 运行期批次传入本次查询 query_id，重复色单仍可独立追溯。
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict


def _get(req, key, default=''):
    if isinstance(req, dict):
        return req.get(key) or default
    return getattr(req, key, default) or default


def _set(req, key, value):
    if isinstance(req, dict):
        req[key] = value
    else:
        setattr(req, key, value)


def normalize_text(value):
    text = unicodedata.normalize('NFKC', str(value or ''))
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def business_fingerprint(req):
    """按业务字段生成去重指纹，不包含行号/批次。"""
    parts = [
        normalize_text(_get(req, 'raw')),
        normalize_text(_get(req, 'target') or _get(req, 'color')),
        normalize_text(_get(req, 'brand') or _get(req, 'vendor')),
        normalize_text(_get(req, 'fabric')),
        normalize_text(_get(req, 'code')),
        normalize_text(_get(req, 'seq')),
        normalize_text(_get(req, 'std_code')),
        normalize_text(_get(req, 'part')),
    ]
    material = '|'.join(parts).lower()
    return 'biz-' + hashlib.sha256(material.encode('utf-8')).hexdigest()[:16]


def make_request_id(batch_id, raw, ordinal, fingerprint=''):
    material = '|'.join([
        normalize_text(batch_id),
        normalize_text(raw),
        business_fingerprint({'raw': raw}) if not fingerprint else fingerprint,
        str(int(ordinal)),
    ]).lower()
    return 'req-' + hashlib.sha256(material.encode('utf-8')).hexdigest()[:16]


def assign_request_ids(reqs, batch_id, snapshot_version=''):
    """给一批请求写入 request_id / business_fingerprint / 批次字段。

    同一批次内完全相同的业务请求按出现顺序编号，保证重复色单可独立追踪；
    同一 batch_id + 同一顺序重跑，request_id 不变。
    """
    batch_id = normalize_text(batch_id) or 'adhoc'
    snapshot_version = normalize_text(snapshot_version)
    seen = defaultdict(int)
    for index, req in enumerate(reqs):
        fingerprint = business_fingerprint(req)
        raw = normalize_text(_get(req, 'raw'))
        key = raw + '|' + fingerprint
        ordinal = seen[key]
        seen[key] += 1
        request_id = make_request_id(batch_id, raw, ordinal, fingerprint)
        _set(req, 'request_id', request_id)
        _set(req, 'business_fingerprint', fingerprint)
        _set(req, 'request_batch_id', batch_id)
        _set(req, 'request_ordinal', ordinal)
        _set(req, 'request_index', index)
        _set(req, 'snapshot_version', snapshot_version)
    return reqs


def request_ids(reqs):
    return [ _get(r, 'request_id') for r in reqs ]
