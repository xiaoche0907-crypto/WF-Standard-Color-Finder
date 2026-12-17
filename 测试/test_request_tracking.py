# -*- coding: utf-8 -*-
"""P0-02A 回归：request_id 稳定/唯一，审查结果按 request_id 关联。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))

import audit_index  # noqa: E402
import core  # noqa: E402
import request_ids  # noqa: E402
import review  # noqa: E402


def make_dict(raw, target='黑色', code='W109'):
    return {'raw': raw, 'target': target, 'color': target, 'code': code,
            'fabric': '佳润泰纺织-25-W109-23(WF003)', 'brand': '佳润泰',
            'vendor': '佳润泰纺织', 'seq': '23', 'std_code': '23'}


class RequestTrackingTests(unittest.TestCase):
    def test_same_batch_same_order_stable(self):
        first = [make_dict('黑色-A'), make_dict('黑色-B')]
        second = [make_dict('黑色-A'), make_dict('黑色-B')]
        request_ids.assign_request_ids(first, 'snapshot:70832:667111:all', 'V3.8.28')
        request_ids.assign_request_ids(second, 'snapshot:70832:667111:all', 'V3.8.28')
        self.assertEqual([r['request_id'] for r in first],
                         [r['request_id'] for r in second])
        self.assertNotEqual(first[0]['request_id'], first[1]['request_id'])

    def test_duplicate_lines_get_independent_ids(self):
        reqs = [make_dict('黑色-A'), make_dict('黑色-A')]
        request_ids.assign_request_ids(reqs, 'query:abc', 'V3.8.28')
        self.assertNotEqual(reqs[0]['request_id'], reqs[1]['request_id'])
        self.assertEqual(reqs[0]['business_fingerprint'], reqs[1]['business_fingerprint'])
        self.assertEqual([r['request_ordinal'] for r in reqs], [0, 1])

    def test_business_fingerprint_distinguishes_fields(self):
        a = make_dict('黑色-A', target='黑色', code='W109')
        b = make_dict('黑色-A', target='藏青', code='W109')
        self.assertNotEqual(request_ids.business_fingerprint(a),
                            request_ids.business_fingerprint(b))

    def test_match_result_carries_request_id(self):
        req = core.Request('黑色', '佳润泰纺织-25-W109-23(WF003)',
                           '佳润泰纺织-25-W109-23(WF003)/(黑色)',
                           '黑色-[大身:佳润泰纺织-25-W109-23(WF003)/(黑色)]')
        req.request_id = 'req-test'
        out = core.match_requests([req], [], dd_recs=[])
        self.assertEqual(out[0]['req'].request_id, 'req-test')

    def test_filtered_missing_uses_request_id_not_index(self):
        # 模拟旧 bug：missing 只剩第二条，若按 enumerate 下标取结果会拿到第一条。
        missing = [{'request_id': 'REQ-B', 'raw': 'B'}]
        by_request = {
            'REQ-B': {'marker': 'B'},
            'REQ-A': {'marker': 'A'},
        }
        self.assertEqual(audit_index.result_for_request(missing[0], by_request),
                         {'marker': 'B'})
        self.assertEqual(audit_index.result_for_request(
            {'request_id': 'REQ-MISSING'}, by_request), {})

    def test_review_keeps_duplicate_requests_independently(self):
        def req(rid, ordinal):
            return SimpleNamespace(
                color='黑色', target='黑色', fabric='佳润泰纺织-25-W109-23(WF003)',
                inner='', brand='佳润泰', vendor='佳润泰纺织', code='W109',
                seq='23', std_code='23', part='', raw='黑色-A',
                request_id=rid, business_fingerprint='biz-same',
                request_batch_id='query:abc', request_ordinal=ordinal,
            )
        results = [{'req': req('REQ-A', 0), 'cands': []},
                   {'req': req('REQ-B', 1), 'cands': []}]
        captured = []
        store = mock.Mock()
        store.append.side_effect = lambda events: captured.extend(events)
        with mock.patch.object(review, 'ReviewStore', return_value=store):
            count = review.record_results(results, [], scope='test',
                                         query_id='query:abc', version='V3.8.28')
        self.assertEqual(count, 2)
        self.assertEqual([e['request_id'] for e in captured], ['REQ-A', 'REQ-B'])


if __name__ == '__main__':
    unittest.main()
