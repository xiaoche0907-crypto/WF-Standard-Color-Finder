# -*- coding: utf-8 -*-
"""V2 UI 回归：只验证表现层与选择联动，不改业务数据。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '源码'))
from PySide6 import QtWidgets
import core
import dd
import app_qt as base
import app_qt_v2 as v2


def main():
    app = QtWidgets.QApplication(sys.argv)
    base.force_light(app)
    app.setStyleSheet(base.QSS + v2.V2_QSS)
    w = v2.MainWindow()
    w.resize(1500, 940)
    w.show()
    app.processEvents()

    text = open(r'C:\Users\admin\AppData\Local\Temp\v2_sel2.txt', encoding='utf-8').read()
    reqs = core.parse_requests(text)
    recs = dd.load_index()['records']
    results = base.search_dd_test_first(reqs, [], recs, '', topn=6)
    w.render(results)
    app.processEvents()

    assert len(w.rows) == 18, len(w.rows)
    assert w.table.rowCount() == 18
    assert sum(1 for r in w.rows if r.checked) == 18
    assert w.copy_btn.text() == '复制已选 (18)', w.copy_btn.text()

    w.rows[0].widgets['chk'].click()
    app.processEvents()
    assert w.copy_btn.text() == '复制已选 (17)', w.copy_btn.text()
    w.rows[0].widgets['chk'].click()
    app.processEvents()
    assert w.copy_btn.text() == '复制已选 (18)', w.copy_btn.text()

    w.table.setCurrentCell(1, 3)
    app.processEvents()
    assert w.d_title.text() == '大身·杏色'
    assert w.d_type.text() == '标准色卡'
    std_before = int(w.std_chip.text().split()[-1])
    # 切到同组普通记录，类型与标准色计数必须同步变化
    if len(w.rows[1].cands) > 1:
        item = w.cand_list.item(1)
        w.cand_list.itemClicked.emit(item)
        app.processEvents()
        assert w.d_type.text() != '标准色卡'
        std_after = int(w.std_chip.text().split()[-1])
        assert std_after == std_before - 1, (std_before, std_after)

    assert w.detail_panel.isVisible()
    w.toggle_detail(False)
    app.processEvents()
    assert not w.detail_panel.isVisible()
    assert w.detail_toggle.text() == '展开详情'
    w.toggle_detail(True)
    app.processEvents()
    assert w.detail_panel.isVisible()

    w._detail_pinned = False
    w.resize(1280, 720)
    app.processEvents()
    assert not w.detail_panel.isVisible(), '1280 宽应自动收起详情'
    w.resize(1500, 940)
    app.processEvents()
    assert w.detail_panel.isVisible(), '1500 宽应自动展开详情'

    print('V2_UI_TEST PASS')
    print('rows=18 checked=18 standard=%s' % w.std_chip.text())
    app.quit()


if __name__ == '__main__':
    main()
