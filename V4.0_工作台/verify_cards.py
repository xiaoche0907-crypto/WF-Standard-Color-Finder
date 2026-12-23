"""使用本机测试表验证分表菜单、选卡及预览，跳过同步、复制与审查写入。"""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / '源码'))
from PySide6.QtTest import QTest
import app_qt_v2 as ui

Qt = ui.Qt
Q = ui.QtWidgets


class TestWindow(ui.MainWindow):
    def _init_tray(self):
        pass

    def _automatic_sync(self):
        pass

    def on_update_clicked(self, *args, **kwargs):
        pass

    def load_index(self):
        self.dd_records = ui.dd.load_index()['records']
        ui.core.heal_test_fields(self.dd_records)


def verify(w):
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(1366, 768)
    w.show()
    QTest.qWait(50)
    combo = w.cat_combo
    combo.showPopup()
    QTest.qWait(30)
    menu = combo._popup_menu
    assert len(menu.actions()) == len(ui.dd.ALL_SHEETS) + 2
    assert all(menu.rect().contains(menu.actionGeometry(item)) for item in menu.actions())
    QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier, menu.actionGeometry(menu.actions()[3]).center())
    assert combo.currentIndex() == 3 and not w.test_only_chk.isChecked()
    combo.setCurrentIndex(1)
    assert w.test_only_chk.isChecked()

    text = '黑色-[大身:宏兴布行-HX6002-39(WF036)]'
    w.editor.setPlainText(text)
    pool = [rec for rec in w.dd_records if rec.get('sheet') == ui.dd.TEST_SHEET[0]]
    w.prefs['short_view'] = '表格'
    w.render(ui.core.match_requests(ui.core.parse_requests(text), [], pool))
    QTest.qWait(80)
    row = w.rows[0]
    assert row.reason == '多卡同分', '本机索引需包含 HX6002 的两张 39 号标准卡'
    assert w.result_model.values(row)[10] == '选卡'
    w.filter_buttons[2].click()
    QTest.qWait(30)

    def click(column, edge=False):
        rect = w.table.visualRect(w.result_proxy.index(0, column))
        point = rect.topLeft() + ui.QtCore.QPoint(1, 4) if edge else rect.center()
        QTest.mouseClick(w.table.viewport(), Qt.LeftButton, Qt.NoModifier, point)

    def choose_second(dialog):
        dialog.choices.setCurrentRow(1)
        return Q.QDialog.Accepted

    with patch.object(w, 'open_preview_for') as preview, patch.object(
            ui.workspace_ui.CardPicker, 'exec', return_value=Q.QDialog.Rejected) as picker:
        for column in (2, 3, 5, 7):
            click(column)
        click(4, edge=True)
        preview.assert_not_called()
        picker.assert_not_called()
        click(4)
        preview.assert_called_once_with(row)
        click(9)
        picker.assert_called_once()
        assert row.current is row.cands[0][1] and not row.checked
    with patch.object(ui.workspace_ui.CardPicker, 'exec', choose_second):
        click(10)
        assert row.current is row.cands[1][1] and row.checked
        assert row.reason == '手动选卡'
    w.hide()


if __name__ == '__main__':
    app = Q.QApplication([])
    app.setStyleSheet(ui.base.QSS + ui.V2_QSS)
    with tempfile.TemporaryDirectory() as tmp:
        settings = ui.QtCore.QSettings(str(Path(tmp) / 'settings.ini'), ui.QtCore.QSettings.IniFormat)
        with patch.object(ui.QtCore, 'QSettings', return_value=settings):
            verify(TestWindow())
    print('PASS')
