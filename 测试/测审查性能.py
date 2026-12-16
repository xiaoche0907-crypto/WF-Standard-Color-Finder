# -*- coding: utf-8 -*-
import os, sys, time
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
from PySide6 import QtWidgets
import dd, review

app = QtWidgets.QApplication([])
d = dd.load_index() or {}
recs = d.get('records') or []
t0 = time.time()
p = review.ReviewPanel(dd_records=recs, version='perf-test')
print('open_ms', round((time.time() - t0) * 1000))
print('events', len(p.events), 'groups', len(p.groups), 'rows', p.listw.count())
t1 = time.time(); p.search_edit.setText('黑'); p._apply_filter(); print('filter_ms', round((time.time() - t1) * 1000))
p.close()
