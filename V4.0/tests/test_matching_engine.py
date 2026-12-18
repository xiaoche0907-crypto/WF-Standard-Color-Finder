# -*- coding: utf-8 -*-
"""P0-03 匹配引擎离线单元测试：不写生产数据，不启动 UI。"""
import os
import sys
import unittest
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (os.path.join(ROOT, 'V4.0'), os.path.join(ROOT, '源码')):
    if p not in sys.path:
        sys.path.insert(0, p)

from matching.engine import EngineConfig, evaluate_request  # noqa: E402
from matching.entities import EntityIndex  # noqa: E402
from matching.record_view import build_views  # noqa: E402


def make_req(**kw):
    base = dict(cat='7', vendor='测试布行', brand='测试布行',
                fabric='测试布行-测试面料-100(WF001)', code='测试面料',
                std_code='100', target='黑色', color='黑色',
                is_print=False, is_stripe=False, inner='')
    base.update(kw)
    return SimpleNamespace(**base)


def make_rec(**kw):
    base = dict(rid='r1', cat='7', code='100', codes=None,
                color='黑色', colors=None, pic_color='',
                fabric_name='测试面料', fabric_note='image.png',
                manufacturer='测试布行', sheet='测试表P0', is_std=True,
                image_url='/x.png', text='100 黑色')
    base.update(kw)
    return base


def run(req, recs, cfg=None):
    views = build_views(recs)
    return evaluate_request(req, recs, category=req.cat, entities=EntityIndex(),
                            config=cfg or EngineConfig(), record_views=views)


class P0MatchingTests(unittest.TestCase):
    def test_exact_single_auto(self):
        d = run(make_req(), [make_rec()])
        assert d.status == 'exact_match'
        assert d.auto_selected is True
        assert d.selected_rid == 'r1'

    def test_single_candidate_without_color_not_auto(self):
        rec = make_rec(color='', text='100 image.png')
        d = run(make_req(), [rec])
        assert d.status in ('single_candidate_insufficient', 'color_missing_identity_candidate')
        assert d.auto_selected is False

    def test_color_missing_identity_is_proposal_not_auto(self):
        rec = make_rec(color='', text='100 image.png')
        d = run(make_req(), [rec])
        assert d.status == 'color_missing_identity_candidate'
        assert d.auto_selected is False
        assert 'color_missing_identity_candidate' in d.reason_codes
        assert d.candidates[0].status == 'color_missing_identity_candidate'

    def test_color_missing_identity_auto_requires_explicit_config(self):
        rec = make_rec(color='', text='100 image.png')
        d = run(make_req(), [rec], EngineConfig(allow_color_missing_identity_auto=True))
        assert d.status == 'color_missing_identity_match'
        assert d.auto_selected is True
        assert d.selected_rid == 'r1'

    def test_duplicate_color_missing_identity_not_auto(self):
        recs = [make_rec(rid='r1', color='', text='100 image.png'),
                make_rec(rid='r2', color='', text='100 image.png')]
        d = run(make_req(), recs)
        assert d.status == 'ambiguous_color_missing_identity'
        assert d.auto_selected is False

    def test_similar_color_not_auto(self):
        rec = make_rec(color='米杏')
        d = run(make_req(target='白杏', color='白杏'), [rec])
        self.assertIn(d.status, ('similar_candidate', 'same_code_diff_color'))
        self.assertFalse(d.auto_selected)

    def test_manufacturer_conflict_not_auto(self):
        rec = make_rec(manufacturer='其他布行', fabric_note='其他布行-测试面料-100(WF009).png')
        d = run(make_req(), [rec])
        assert d.status == 'manufacturer_conflict'
        assert d.auto_selected is False

    def test_std_code_conflict_not_auto(self):
        rec = make_rec(code='101')
        d = run(make_req(std_code='100'), [rec])
        assert d.status == 'std_code_conflict'
        assert d.auto_selected is False

    def test_code_suffix_is_not_exact(self):
        rec = make_rec(code='34')
        d = run(make_req(std_code='34A'), [rec])
        assert d.status == 'std_code_conflict'
        assert d.auto_selected is False

    def test_ambiguous_exact_not_auto(self):
        recs = [make_rec(rid='r1'), make_rec(rid='r2')]
        d = run(make_req(), recs)
        assert d.status == 'ambiguous_exact'
        assert d.auto_selected is False

    def test_pattern_conflict_not_auto(self):
        rec = make_rec(fabric_name='测试面料印花', text='100 印花 黑色')
        d = run(make_req(fabric='测试布行-测试面料-100(WF001)'), [rec])
        assert d.status == 'pattern_conflict'
        assert d.auto_selected is False

    def test_same_code_diff_color_not_auto(self):
        rec = make_rec(color='白色')
        d = run(make_req(target='黑色', color='黑色'), [rec])
        assert d.status == 'same_code_diff_color'
        assert d.auto_selected is False

    def test_color_suffix_is_exact(self):
        rec = make_rec(color='黑色')
        d = run(make_req(target='黑色'), [rec])
        assert d.status == 'exact_match'
        assert d.auto_selected is True

    def test_color_source_missing_not_auto(self):
        rec = make_rec(color='', text='100 黑色')
        d = run(make_req(), [rec])
        assert d.auto_selected is False

    def test_generic_vendor_falls_back_to_brand(self):
        req = make_req(vendor='大身口袋', brand='测试布行')
        d = run(req, [make_rec()])
        assert d.status == 'exact_match'
        assert d.auto_selected is True
        assert d.manufacturer_text == '测试布行'


if __name__ == '__main__':
    unittest.main(verbosity=2)
