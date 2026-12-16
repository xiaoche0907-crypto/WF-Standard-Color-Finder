# -*- coding: utf-8 -*-
"""截取 27 年审查面板。"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
os.environ.setdefault('QT_SCALE_FACTOR', '1')

from PySide6 import QtCore, QtWidgets  # noqa: E402

import core  # noqa: E402
import dd  # noqa: E402
import review  # noqa: E402

app = QtWidgets.QApplication(sys.argv)
data = dd.load_index() or {}
records = data.get('records') or []
core.heal_test_fields(records)
core.learn_denim_from_records(records)
panel = review.ReviewPanel(None, records, version='V3.8.19')
panel.resize(1520, 928)
panel.show()
app.processEvents()
QtCore.QTimer.singleShot(800, lambda: (panel.grab().save(str(ROOT / '27新品对色核查' / 'review_27_v3819.png')), app.quit()))
app.exec()

