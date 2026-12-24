from pathlib import Path
import sys, tempfile, json
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent / '源码'))
import app_qt_v2 as ui
from app_qt_v2 import core, dd, QtWidgets, QtCore

ORDER = '''黑色-["大身:林胜纺织-B530-2#（AD5497-B）(WF007)/(黑色)"]
卡其色-["大身:林胜纺织-B530-3#（AD5957-B）(WF006)/(卡其色)"]'''


def check_named_wf(w):
    text = '''瑞利纺织-彩棉拉架-26(灰色2-WF020)
瑞利纺织-瑞利180g彩棉拉架-61(蓝灰色-WF045)
瑞利纺织-瑞利180g彩棉拉架-28(咖色3-WF022)
瑞利纺织-瑞利180g彩棉拉架-53(黄色2-WF038)
瑞利纺织-瑞利180g彩棉拉架-33(珊瑚粉-WF069)
瑞利纺织-瑞利180g彩棉拉架-T-36111-A 橘红(橘红色-WF067)
瑞利纺织-瑞利180g彩棉拉架-89(军绿色2-WF060)
瑞利纺织-瑞利180g彩棉拉架-A90-B(红色2-WF075)
瑞利纺织-瑞利180g彩棉拉架-A88(棕色-WF074)"'''
    expected = list(zip('26 61 28 53 33 T-36111-A 89 A90-B A88'.split(),
                        '灰色2 蓝灰色 咖色3 黄色2 珊瑚粉 橘红色 军绿色2 红色2 棕色'.split(),
                        'WF020 WF045 WF022 WF038 WF069 WF067 WF060 WF075 WF074'.split()))
    for sample in (text, '"' + text.replace('(', '（').replace(')', '）').replace('\n', '\n\n')):
        reqs = core.parse_requests(sample)
        assert [(r.std_display, r.target, r.wf_code) for r in reqs] == expected
        assert all(r.vendor == '瑞利纺织' and r.fabric_name == r.code == '彩棉拉架' for r in reqs)
    w.editor.setPlainText(text)
    w.update_parsed()
    assert '9 条' in w.parsed_chip.text() and '9 个颜色' in w.parsed_chip.text()
    w.editor._highlighter.rehighlight()
    for i, line in enumerate(text.splitlines()):
        spans = w.editor.document().findBlockByNumber(i).layout().formats()
        assert [line[f.start:f.start + f.length] for f in spans] == [expected[i][0]]


def check_sync():
    name, sid = dd.TEST_SHEET
    assert name == '标准色集合'
    rows = [{'rid': str(i), 'cells': {'yJ1lLT1': (code, []),
             'tVX4fBD': ('renWofbSZR', []),
             'photo': ('', [{'url': 'https://example.invalid/image.jpg', 'name': 'image.jpg'}])}}
            for i, code in enumerate(['3', 'AD5497-B'])]
    with patch.object(dd, '_request', return_value=(b'{"data":{"records":"fixture"}}', {})), \
         patch.object(dd, 'parse_records', return_value=rows), \
         patch.object(dd, 'fetch_std_info', return_value={}):
        cards = dd.sheet_items(name, sid, dd.fetch_sheet_rows({}, sid, 1))
        assert [x['std_code'] for x in cards] == ['3', 'AD5497-B']
        assert all(x['is_std'] and x['fabric_name'] == 'B530' for x in cards)
        for row in rows:
            del row['cells']['yJ1lLT1']
        try:
            dd.fetch_sheet_rows({}, sid, 1)
        except RuntimeError as exc:
            assert name in str(exc)
        else:
            raise AssertionError('缺失色号列时应终止同步')
    return cards


def verify(tmp):
    cards = check_sync()
    index = tmp / 'index.json'
    for card in cards:
        card['manufacturer'] = '林胜纺织'
        card['sheet'] = '测试表 · 全品类'
    index.write_text(json.dumps({'doc': dd.DOC_NODE, 'records': cards}), encoding='utf-8')
    settings = QtCore.QSettings(str(tmp / 'settings.ini'), QtCore.QSettings.IniFormat)
    settings.setValue('preferences', json.dumps({'scope': '测试表 · 全品类'}))
    with patch.object(QtCore, 'QSettings', return_value=settings), \
         patch.object(dd, 'DD_INDEX', str(index)), \
         patch.object(core, 'load_cache', return_value={'records': [{}]}) as cache, \
         patch.object(ui.MainWindow, '_init_tray'), \
         patch.object(ui.MainWindow, '_automatic_sync'), \
         patch.object(ui.MainWindow, 'on_update_clicked'):
        w = ui.MainWindow()
        w.show()
        assert w.cat_combo.currentData() == '标准色集合'
        assert len(w.dd_records) == 2 and all(c['sheet'] == '标准色集合' for c in w.dd_records)
        assert not w.shared_chip.isChecked() and not w.use_shared and not w.rebuild_btn.isEnabled()
        cache.assert_not_called()
        check_named_wf(w)
        w.shared_chip.click()
        assert w.use_shared and w.records
        w.shared_chip.click()
        assert not w.use_shared
        for color, code, wf in [('黑色', '1', 'WF003'), ('米色', 'A9#-A', 'WF008'),
                                ('黑色', '1420#-B', 'WF003')]:
            line = f'{color}-["大身:左右时尚-18287-{code}({wf})/({color})"]'
            req, = core.parse_requests(line)
            assert (req.code, req.std_display, req.seq) == ('18287', code, code)
            assert not core.dye_tips(line)
            if '#-' in code:
                assert core.extract_wf_color_code(line) == code
                assert not core.test_table_code_exact({'std_code': code.replace('#', '')}, code)
            w.editor.setPlainText(line)
            w.editor._highlighter.rehighlight()
            spans = w.editor.document().firstBlock().layout().formats()
            assert code in [line[f.start:f.start + f.length] for f in spans]
        line = '中花灰：德永佳纺织 SC-SJ240841409-G（棉拉架平纹200g ）-BC14中花灰'
        req, = core.parse_requests(line)
        assert (req.code, req.std_display, req.seq, req.target) == (
            'SJ240841409-G', 'BC14', 'BC14', '中花灰')
        w.editor.setPlainText(line)
        w.editor._highlighter.rehighlight()
        spans = w.editor.document().firstBlock().layout().formats()
        assert [line[f.start:f.start + f.length] for f in spans] == ['BC14']
        card = dict(src='dd', code='BC14', is_std=True, color='中花灰',
                    fabric=line.replace('200g ', '220g') + '.jpg')
        assert ui.review_reason(req, [(180, card)]) == '克重待核'
        assert not ui.can_auto_select(req, [(180, card)])
        assert core.fabric_weight_conflict(req, dict(card, fabric=line)) is None
        assert core.fabric_weight_conflict(req, dict(card, fabric='')) is None
        other, = core.parse_requests(line.replace('BC14中花灰', 'F26123397-B红色'))
        assert (other.code, other.std_display) == ('SJ240841409-G', 'F26123397-B')
        w.editor.setPlainText(ORDER)
        w.update_parsed()
        QtWidgets.QApplication.processEvents()
        assert '打色色号' in w.dye_hint.text() and 'AD5957-B' in w.dye_hint.toolTip()
        assert w.dye_hint.isVisible() and w.dye_hint.height() >= w.dye_hint.heightForWidth(w.dye_hint.width())
        reqs = core.parse_requests(ORDER)
        assert [(r.code, r.std_display) for r in reqs] == [('B530', '2'), ('B530', '3')]
        for strict in (True, False):
            results, errors = [], []
            worker = ui.base.SearchThread(reqs, [], w.dd_records, test_only=strict)
            worker.done.connect(results.extend)
            worker.failed.connect(errors.append)
            worker.run()
            assert not errors and len(results) == 2, errors
            assert not results[0]['cands']
            assert results[1]['cands'][0][1]['std_code'] == '3'
        for i, r in enumerate(reqs):
            row = ui.ResultRow(i, {'req': r, 'cands': []}, w)
            with patch.object(w, 'current_row', return_value=row):
                w.refresh_detail()
                assert f'-{i+2}#' in w.d_dye.text() and not w.d_dye.isHidden()
        for code in ('AD5497-B', '2#'):
            text = ORDER.splitlines()[0].replace('2#（AD5497-B）', code)
            w.editor.setPlainText(text)
            w.update_parsed()
            assert w.dye_hint.isHidden()
            assert core.parse_requests(text)[0].std_display == code.rstrip('#')
        with patch.object(core, 'fill_missing_std_from_share') as fill, patch.object(ui.base, 'SearchThread') as worker:
            w.do_search(reqs)
            fill.assert_not_called()
            assert worker.call_args.args[1] == []
            w._search_timer.stop()
        w.hide()


if __name__ == '__main__':
    app = QtWidgets.QApplication([])
    app.setStyleSheet(ui.base.QSS + ui.V2_QSS)
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp))
    print('PASS')
