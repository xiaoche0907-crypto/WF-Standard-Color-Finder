"""离线验证原图来源、缓存、设置、放大和下载。--live 只读验证钉钉附件。"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from io import BytesIO
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent / '源码'))
import app_qt_v2 as ui
import preferences_ui
import sync_schedule
from verify_cards import TestWindow, Q, QTest

dd, core = ui.dd, ui.core


def verify(root):
    live = '--live' in sys.argv
    w = TestWindow()
    w.setAttribute(ui.Qt.WA_DontShowOnScreen)
    w.show()
    assert not w.use_shared
    assert not w.prefs['prefetch_original']
    dlg = preferences_ui.SettingsDialog(w)
    dlg.fields['prefetch_original'].setChecked(True)
    assert dlg.values()['prefetch_original']
    text = '瑞利纺织-彩棉拉架-26(灰色2-WF020)'
    w.editor.setPlainText(text)
    w._query_text, w._query_scope, w._review_scope = text, w._scope_key(), ''
    results = ui.base.search_dd_test_first(core.parse_requests(text), [], w.dd_records)
    rec = results[0]['cands'][0][1]
    assert rec['std_code'] == '26'
    thumb = Path(rec['thumb'])
    original = BytesIO()
    Image.new('RGB', (1200, 1600), '#447799').save(original, 'PNG')
    rec.update(path=str(thumb), quality='200px缓存')
    assert not dd.cached_original(rec)
    with patch.object(dd, '_request', side_effect=OSError('offline')) as blocked:
        try:
            dd.ensure_original(rec, '')
        except OSError:
            pass
        else:
            raise AssertionError('原图失败时不能回退')
        assert blocked.call_count == 1 and blocked.call_args.args[0] == rec['url']
        assert not rec['path']
    with patch.object(dd, '_request', return_value=(thumb.read_bytes(), 'image/jpeg')):
        try:
            dd.ensure_original(rec, '')
        except (RuntimeError, ValueError):
            pass
        else:
            raise AssertionError('接受了缩略图')
    with patch.object(dd, '_request', wraps=dd._request) as request, \
            patch.object(ui.review2, 'record_batch'), patch.object(w, '_refresh_recent'), \
            patch.object(w, '_refresh_review_badge'):
        if not live:
            request.return_value = original.getvalue(), 'image/png'
            w._dd_cookies = 'test'
        w.on_search_done(results)
        request.assert_not_called()
        w.prefs['prefetch_original'] = True
        w.on_search_done(results)
        assert request.call_count == 1
        path = Path(dd.cached_original(rec))
        assert path.is_file(), w.status.text()
        with Image.open(path) as im, Image.open(thumb) as small:
            print('original', im.size, 'thumb', small.size)
            assert im.width > small.width
            size = im.size
        def preview(view):
            source = view.findChild(ui.base.FitImage).source
            assert (source.width(), source.height()) == size
            btn = next(b for b in view.findChildren(Q.QPushButton) if b.text() == '原始大小')
            btn.click()
            assert btn.text() == '适应窗口'
            btn.click()
        with patch.object(ui.base.PreviewDialog, 'exec', preview):
            w.open_preview_for(w.rows[0])
        assert w.copy_btn.text() == '下载已选 1', w.copy_btn.text()
        w.prefs.update(copy_notice=False, prefetch_original=False)
        dest = root / 'out'
        dest.mkdir()
        w.dest_edit.setText(str(dest))
        with patch.object(ui.base, 'dlg_confirm', return_value=True), \
                patch.object(ui.base, 'dlg_error') as error:
            w.do_copy()
            assert w._copy_thread.wait(5000)
            QTest.qWait(50)
            error.assert_not_called()
        assert request.call_count == 1
        saved, = [p for p in dest.iterdir() if p.suffix != '.csv']
        assert saved.read_bytes() == path.read_bytes()
        if not live:
            assert saved.read_bytes() == original.getvalue()
    changed = dict(rec, url=rec['url'] + '?v=2')
    assert not dd.cached_original(changed)
    fresh = dict(changed, path='', thumb='')
    sync_schedule.reuse_images([fresh], [rec])
    assert not fresh['path'] and not fresh['thumb']
    assert not dd.cached_original(dict(rec, rid='different'))
    path.write_bytes(thumb.read_bytes())
    assert not dd.cached_original(rec)
    try:
        core.copy_selected([(1, 'gray', rec)], str(dest))
    except RuntimeError:
        pass
    else:
        raise AssertionError('导出未拦截被替换的缓存')
    w.hide()


if __name__ == '__main__':
    app = Q.QApplication([])
    app.setStyleSheet(ui.base.QSS + ui.V2_QSS)
    with TemporaryDirectory() as tmp:
        settings = ui.QtCore.QSettings(str(Path(tmp) / 'test.ini'), ui.QtCore.QSettings.IniFormat)
        with patch.object(ui.QtCore, 'QSettings', return_value=settings), patch.object(dd, 'DD_IMG_DIR', tmp):
            verify(Path(tmp))
    print('originals PASS')

