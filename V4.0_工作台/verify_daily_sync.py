"""离线检查定时同步和手动入口，使用临时设置、临时索引及真实 Qt 线程。"""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).parent / '源码'))
import app_qt_v2 as ui
from app_qt_v2 import QtCore, QtWidgets, dd, sync_schedule as daily


def wait_for_sync(w):
    end = time.monotonic() + 10
    while w._sync_thread and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    assert not w._sync_thread and not w._sync_lock.isLocked()


def verify(tmp):
    slots = [daily.current_slot(datetime(2026, 12, 24, h, m))
             for h in range(24) for m in range(60)]
    assert [key for key in slots if key] == ['2026-12-24 09:00', '2026-12-24 18:00']
    settings = QtCore.QSettings(str(tmp / 'prefs.ini'), QtCore.QSettings.IniFormat)
    settings.setValue('preferences', json.dumps({'sync_startup': True, 'sync_minutes': 1}))
    path = tmp / 'local.json'
    rows = [{'rid': 'one', 'cells': {'yJ1lLT1': ('3', []), 'tVX4fBD': ('renWofbSZR', []),
             'photo': ('', [{'url': 'https://example.invalid/card.png', 'name': 'image.png'}])}}]
    with (patch.object(QtCore, 'QSettings', return_value=settings),
          patch.multiple(dd, APP_DIR=str(tmp), DD_INDEX=str(path), ALL_SHEETS=[dd.TEST_SHEET]),
          patch.object(dd, 'read_cookies', return_value='fixture') as cookies,
          patch.object(dd, 'check_login', return_value=True),
          patch.object(dd, 'open_login', side_effect=AssertionError),
          patch.object(dd, 'fetch_version', return_value=1) as fetch,
          patch.object(dd, 'fetch_sheet_rows', return_value=rows) as sheet,
          patch.object(dd, 'download_thumbs'),
          patch.object(dd, 'clear_cookie_cache') as clear,
          patch.object(ui.MainWindow, '_init_tray'),
          patch.object(ui.MainWindow, 'on_update_clicked'),
          patch.object(ui.core, 'load_cache', side_effect=AssertionError),
          patch.object(daily, 'datetime') as clock):
        def at(hour, minute=0, second=0, day=24):
            clock.now.return_value = datetime(2026, 12, day, hour, minute, second)

        at(8, 59)
        w = ui.MainWindow()
        app.processEvents()
        assert w.prefs['sync_daily'] and 'sync_minutes' not in w.prefs
        assert w._sync_timer.isActive() and not w.use_shared
        assert '09:00' in w.sync_btn.toolTip() and '18:00' in w.sync_btn.toolTip()
        dialog = ui.SettingsDialog(w)
        assert dialog.values()['sync_daily']
        assert not fetch.called
        w.editor.setPlainText('保留正在核对的内容')
        with patch.object(w, 'do_search') as search:
            at(9)
            w._sync_timer.timeout.emit()
            w._sync_timer.timeout.emit()
            wait_for_sync(w)
            assert w._sync_state == 'ok' and len(w.dd_records) == 1
            assert w.dd_records[0]['std_code'] == '3'
            at(9, 0, 59)
            w._automatic_sync()
            at(9, 1)
            w._automatic_sync()
            at(17, 59)
            w._automatic_sync()
            assert fetch.call_count == 1
            at(18)
            w._automatic_sync()
            wait_for_sync(w)
            assert fetch.call_count == 2 and not search.called
            assert w.editor.toPlainText() == '保留正在核对的内容'
            w._configure_sync_timer()
            app.processEvents()
            assert fetch.call_count == 2
            at(18, 35)
            w.sync_btn.click()
            wait_for_sync(w)
            assert fetch.call_count == 3 and search.called
            before = path.read_bytes()
            w._dd_cookies = ''
            cookies.return_value = ''
            at(9, day=25)
            w._automatic_sync()
            assert w._sync_state == 'failed' and fetch.call_count == 3
            assert not w._sync_lock.isLocked()
            cookies.return_value = 'fixture'
            at(18, day=25)
            sheet.side_effect = OSError('test offline')
            w._automatic_sync()
            wait_for_sync(w)
            assert w._sync_state == 'failed' and path.read_bytes() == before
            assert fetch.call_count == 4 and not clear.called
            # 错过时点后再唤醒，不自动补跑。运行中切换设置也不重复触发。
            at(9, 2, day=26)
            w._automatic_sync()
            assert fetch.call_count == 4
            at(18, day=26)
            sheet.side_effect = None
            other = QtCore.QLockFile(str(tmp / 'library-sync.lock'))
            assert other.tryLock(0)
            w._automatic_sync()
            assert fetch.call_count == 4
            other.unlock()
            w._automatic_sync()
            wait_for_sync(w)
            assert fetch.call_count == 5 and w._sync_state == 'ok'
            # 重新打开工作台，在同一分钟内仍只同步一次。
            w2 = ui.MainWindow()
            app.processEvents()
            assert w2._sync_thread is None and fetch.call_count == 5
            w2._sync_timer.stop()
            w2.hide()
            w.prefs['sync_daily'] = False
            at(9, day=27)
            w._configure_sync_timer()
            w._automatic_sync()
            assert not w._sync_timer.isActive() and fetch.call_count == 5
        w.hide()


if __name__ == '__main__':
    app = QtWidgets.QApplication([])
    app.setStyleSheet(ui.base.QSS + ui.V2_QSS)
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp))
    print('daily sync PASS')
