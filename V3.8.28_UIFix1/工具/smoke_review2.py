# -*- coding: utf-8 -*-
"""审查面板冒烟：造一个批次 → 落盘 → 打开面板 → 截图。"""
import os
import sys
import tempfile

sys.path.insert(0, r'E:\标准色查找器\new-chat\标准色助手\V3.8.28_UIFix1\源码')
GUI = '--gui' in sys.argv
if not GUI:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import json
from PySide6 import QtWidgets, QtCore

import core
import review2

IDX = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手', 'dd_index.json')
recs = json.load(open(IDX, encoding='utf-8')).get('records') or []

TEXT = """佳润泰纺织31018棉氨-#6活性黑
佳润泰纺织31018棉氨-#10花灰
佳润泰纺织31018棉氨-#8白色
佳润泰纺织31018棉氨-#7蓝色
佳润泰纺织31018棉氨-#9浅黄色
佳润泰纺织31018棉氨-#1粉色
佳润泰纺织31018棉氨-#2深蓝
佳润泰纺织31018棉氨-3#焦糖色
莲花粉-E936-高弹包芯纱
杏色-F3317-棉氨-千汇"""

reqs = core.parse_requests(TEXT)
results = core.match_requests(reqs, [], dd_recs=recs, topn=6)


class FakeRow:
    def __init__(self, item):
        self.req = item['req']
        self.cands = item['cands']
        self.current = self.cands[0][1] if self.cands else None
        score = self.cands[0][0] if self.cands else 0
        self.checked = bool(self.cands) and (len(self.cands) == 1 or score >= 150)


rows = [FakeRow(it) for it in results]
tmp = tempfile.mkdtemp(prefix='wf_review_')
store = review2.BatchStore(root=os.path.join(tmp, 'query_batches'))
b = review2.record_batch(rows, raw_text=TEXT, scope='测试表 · 只查测试表（严格）',
                         flags=['先确认色号', '只查测试表'], recs=recs,
                         version='V3.8.28', store=store)
print('batch id', b['id'], b['stat'])
for it in b['lines']:
    print('  ln=%-2s %-28s std=%-4s n=%-2s state=%-7s %s' % (
        it['ln'], it['color'], it['std'] or it['seq'], it['n'], it['state'], it['reason_label']))

app = QtWidgets.QApplication(sys.argv)
dlg = review2.ReviewDialog(None, recs, version='V3.8.28', on_requery=lambda t: print('requery', len(t)))
dlg.store = store
dlg.reload()
dlg.resize(1280, 820)
dlg.show()
app.processEvents()
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tmp, 'review2.png')


def shoot():
    app.processEvents()
    print('table rows', dlg.detail.table.rowCount(),
          'first', dlg.detail.table.item(0, 1).text() if dlg.detail.table.item(0, 1) else None)
    dlg.grab().save(out)
    print('shot', out)
    for i in range(3):
        dlg.tabs.setCurrentIndex(i)
        app.processEvents()
        dlg.grab().save(out.replace('.png', f'_{i}.png'))
    print('miss rows', dlg.miss_table.rowCount(), 'abnormal rows', dlg.ab_table.rowCount(),
          'list items', dlg.list.count())
    app.quit()


app.processEvents()
if GUI:
    QtCore.QTimer.singleShot(900, shoot)
    app.exec()
else:
    shoot()
