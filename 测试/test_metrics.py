# -*- coding: utf-8 -*-
"""P0-02B 统计公式回归：避免 JSON/CSV/Markdown 各自计算。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import metrics  # noqa: E402


def case(expected, returned, correct, auto, top1=False, top3=False, missing=None):
    return {
        'expected_n': expected, 'returned': returned, 'correct': correct,
        'auto_selected': auto, 'top1_hit': top1, 'top3_hit': top3,
        'missing_fields': missing or [],
    }


class MetricsTests(unittest.TestCase):
    def test_formula_denominators_are_separate(self):
        cases = [
            case(1, True, True, True, True, True),
            case(1, True, False, True, False, True),
            case(0, False, False, False, missing=['code']),
            case(0, True, False, True),
        ]
        m = metrics.compute_metrics(cases)
        self.assertEqual(m['requests'], 4)
        self.assertEqual(m['has_expected'], 2)
        self.assertEqual(m['returned'], 3)
        self.assertEqual(m['correct'], 1)
        self.assertEqual(m['precision'], 33.33)
        self.assertEqual(m['coverage_recall'], 50.0)
        self.assertEqual(m['coverage'], 50.0)
        self.assertEqual(m['overall_correct_rate'], 25.0)
        self.assertEqual(m['auto_selected'], 3)
        self.assertEqual(m['wrong_auto_selected'], 2)
        self.assertEqual(m['wrong_auto_rate'], 66.67)
        self.assertEqual(m['false_return_no_expected'], 1)
        self.assertEqual(m['auto_selection_coverage'], 100.0)
        self.assertEqual(m['auto_selection_rate'], 75.0)
        self.assertIsNone(m['true_missing_rate'])
        self.assertEqual(m['true_missing_status'], 'human_golden_required')

    def test_true_missing_requires_label(self):
        cases = [case(0, False, False, False), case(0, False, False, False)]
        cases[0]['true_missing'] = True
        m = metrics.compute_metrics(cases)
        self.assertEqual(m['true_missing_count'], 1)
        self.assertEqual(m['true_missing_rate'], 50.0)
        self.assertEqual(m['true_missing_status'], 'labeled')

    def test_topk_uses_expected_denominator(self):
        cases = [case(1, True, False, True, False, True),
                 case(0, True, False, True)]
        m = metrics.compute_metrics(cases)
        self.assertEqual(m['top1_recall'], 0.0)
        self.assertEqual(m['top3_recall'], 100.0)

    def test_consistency_delta_detects_change(self):
        delta = metrics.consistency_delta({'precision': 93.73}, {'precision': 93.72})
        self.assertEqual(delta, {'precision': [93.73, 93.72]})


if __name__ == '__main__':
    unittest.main()
