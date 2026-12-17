# -*- coding: utf-8 -*-
"""审查记录取结果：按 request_id 关联，禁止用筛选后列表下标反查全量结果。"""


def request_id_of(req):
    if isinstance(req, dict):
        return str(req.get('request_id') or '')
    return str(getattr(req, 'request_id', '') or '')


def result_for_request(req, results_by_request):
    rid = request_id_of(req)
    if not rid:
        return {}
    return (results_by_request or {}).get(rid) or {}
