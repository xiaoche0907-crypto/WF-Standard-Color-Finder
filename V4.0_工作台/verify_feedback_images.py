"""真实 Qt 拖放、剪贴板和选图路径，临时目录验证图片反馈的加密、补传及查看。"""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import verify_feedback as test
from verify_feedback import ui, store, view, init_feedback
from PySide6 import QtCore as C, QtWidgets as W, QtGui as G
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


def verify(root):
    init_feedback.initialize()
    app = test.app
    dlg = ui.FeedbackDialog()
    dlg.show()
    QTest.qWait(40)
    panel = dlg.attachments
    app.clipboard().setText('普通文字')
    QTest.keyClick(dlg.editor, Qt.Key_V, Qt.ControlModifier)
    assert dlg.editor.toPlainText() == '普通文字' and not panel.images
    dlg.editor.clear()
    shot = dlg.grab().toImage()
    app.clipboard().setImage(shot)
    QTest.keyClick(dlg.editor, Qt.Key_V, Qt.ControlModifier)
    assert len(panel.images) == 1 and dlg.editor.toPlainText() == ''
    path = root / '本机图片.png'
    assert shot.save(str(path))
    mime = C.QMimeData()
    mime.setUrls([C.QUrl.fromLocalFile(str(path))])
    enter = G.QDragEnterEvent(C.QPoint(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(panel, enter)
    assert enter.isAccepted()
    drop = G.QDropEvent(C.QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(panel, drop)
    assert drop.isAccepted() and len(panel.images) == 2
    with patch.object(W.QFileDialog, 'getOpenFileNames', return_value=([str(path)], '')):
        panel.add_btn.click()
    assert len(panel.images) == 3 and not panel.add_btn.isEnabled()
    with patch.object(W.QMessageBox, 'warning') as warning:
        panel.add_mime(mime)
        assert warning.called and len(panel.images) == 3
    panel.line.itemAt(0).widget().findChildren(W.QToolButton)[1].click()
    assert len(panel.images) == 2 and panel.add_btn.isEnabled()
    with patch.object(W.QMessageBox, 'warning') as warning:
        panel.add_files([str(root / 'missing.png')])
        assert warning.called and len(panel.images) == 2
    # 模拟高分辨率、难压缩的屏幕区域，验证超过旧版 256 KB 限制。
    pixels = os.urandom(1920 * 1080 * 3)
    img = G.QImage(pixels, 1920, 1080, G.QImage.Format_RGB888)
    app.clipboard().setImage(img)
    QTest.keyClick(dlg.editor, Qt.Key_V, Qt.ControlModifier)
    assert store.LIMIT < len(panel.images[-1]) <= store.IMAGE_LIMIT
    images = panel.images.copy()
    with patch.object(store, 'ROOT', root/'offline'/'missing'), patch.object(W.QMessageBox, 'warning'):
        dlg.on_save()
        test.finish(dlg)
        assert store.has_pending() and dlg.delivery_warning
    queued, = store.OUTBOX.glob('*.cms')
    encrypted = queued.read_bytes()
    assert images[0][:30] not in encrypted and b'PNG\r\n' not in encrypted
    assert store.retry() == (1, '') and not store.has_pending()
    assert (store.ROOT/queued.name).read_bytes() == encrypted
    w = view.Inbox(None, ui.FeedbackDialog.TYPES)
    w.show()
    test.finish(w)
    assert w.view_images.isVisible() and '截图 3 张' in w.table.item(0, 4).text()
    with patch.object(ui.feedback_images.Viewer, 'exec', return_value=0) as show:
        w.view_images.click()
        test.finish(w)
        assert show.called
    assert store.read_images(w.current()) == images
    viewer = ui.feedback_images.Viewer(w, images)
    viewer.show()
    QTest.qWait(25)
    viewer.move_image(-1)
    assert viewer.index == 2 and viewer.scene.width() == 1920
    viewer.close()
    w.next_state.setCurrentText('已解决')
    w.save.click()
    test.finish(w)
    assert w.current()['status'] == '已解决'
    assert store.read_images(w.current()) == images
    w.close()
    app.clipboard().clear()
    app.processEvents()
    print('images PASS', len(encrypted))


if __name__ == '__main__':
    test.app = W.QApplication([])
    test.app.setStyleSheet(ui.base.QSS + ui.V2_QSS)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with patch.multiple(store, ADMIN_FILE=root/'private', PUBLIC_FILE=root/'public',
                            OUTBOX=root/'queue', ROOT=root/'feedback'):
            verify(root)
