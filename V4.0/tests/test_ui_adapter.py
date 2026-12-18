# -*- coding: utf-8 -*-
"""P0-05 UI 适配层的只读单元测试。"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (os.path.join(ROOT, 'V4.0'), os.path.join(ROOT, '源码')):
    if p not in sys.path:
        sys.path.insert(0, p)

from matching.engine import EngineConfig  # noqa: E402
from matching.ui_adapter import run_v2_requests  # noqa: E402
from test_matching_engine import make_rec, make_req  # noqa: E402


class P0UIAdapterTests(unittest.TestCase):
    def test_exact_auto_exposes_selected_card(self):
        items = run_v2_requests([make_req()], [make_rec()], config=EngineConfig())
        assert len(items) == 1
        item = items[0]
        assert item['engine'] == 'v2'
        assert item['v2_status'] == 'exact_match'
        assert item['v2_auto_selected'] is True
        assert item['cands'][0][1]['rid'] == 'r1'
        assert item['v2_selected_rid'] == 'r1'

    def test_color_missing_stays_manual(self):
        rec = make_rec(color='', text='100 image.png')
        items = run_v2_requests([make_req()], [rec], config=EngineConfig())
        item = items[0]
        assert item['v2_status'] == 'color_missing_identity_candidate'
        assert item['v2_auto_selected'] is False
        assert item['v2_selected_rid'] == ''

    def test_default_config_does_not_enable_compensation(self):
        cfg = EngineConfig()
        assert cfg.allow_color_missing_identity_auto is False


if __name__ == '__main__':
    unittest.main(verbosity=2)
