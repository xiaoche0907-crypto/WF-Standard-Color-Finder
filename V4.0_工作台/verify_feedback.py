"""离线验证反馈中心。不读取真实反馈和管理凭据。"""
from concurrent.futures import ThreadPoolExecutor
import csv
import os
from pathlib import Path
import tempfile
import time
import uuid
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import init_feedback
import feedback_store as store
import feedback_ui as view
import app_qt_v2 as ui


def finish(dlg):
    until = time.monotonic() + 45
    while dlg.busy and time.monotonic() < until:
        app.processEvents()
        time.sleep(.02)
    assert not dlg.busy and '操作失败' not in dlg.notice.text(), dlg.notice.text()


def verify(root):
    init_feedback.initialize()
    dlg = ui.FeedbackDialog()
    dlg.show()
    assert not dlg.allow_contact.isChecked()
    dlg.editor.setPlainText('=核对 A9#-A\n下一行')
    dlg.contact.setText('未授权')
    dlg.on_save()
    assert dlg.busy
    finish(dlg)
    assert dlg.result() == ui.QtWidgets.QDialog.Accepted and not store.has_pending()
    file, = store.ROOT.glob('*.cms')
    assert b'A9#-A' not in file.read_bytes()
    rows, warning = store.read_all()
    assert len(rows) == 1 and not warning and rows[0]['contact'] == ''
    # 断网后只保留本机密文，恢复后重试同一文件。
    with patch.object(store, 'ROOT', root/'offline'/'missing'):
        record = dict(dlg.record, feedback_id=uuid.uuid4().hex, allow_contact=True,
                      contact='测试人员', type='优化建议', content='加快查询')
        count, error = store.submit(record)
        assert error and not count and store.has_pending()
    pending, = store.OUTBOX.glob('*.cms')
    cached = pending.read_bytes()
    assert store.retry() == (1, '')
    pending.write_bytes(cached)
    assert store.retry() == (1, '') and not store.has_pending()
    assert len(list(store.ROOT.glob('*.cms'))) == 2
    # 两个客户端同时提交，不共享待发送队列。
    def write_one(i):
        row = dict(record, feedback_id=uuid.uuid4().hex, contact='', content=f'并发反馈{i}')
        store._write_once(store.ROOT / (row['feedback_id'] + '.cms'), store._seal(row))

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(write_one, range(2)))
    rows, warning = store.read_all()
    assert not warning and len(rows) == 4
    assert {'并发反馈0', '并发反馈1'} <= {row['content'] for row in rows}

    (store.ROOT/(uuid.uuid4().hex+'.cms')).write_bytes(b'invalid')
    w = view.Inbox(None, ui.FeedbackDialog.TYPES)
    w.show()
    finish(w)
    assert len(w.visible_rows) == 4 and '1 条无法读取' in w.notice.text()
    w.query.setText('测试人员')
    assert len(w.visible_rows) == 1 and '加快查询' in w.detail.toPlainText()
    w.next_state.setCurrentText('处理中')
    w.save.click()
    finish(w)
    assert w.current()['status'] == '处理中'
    w.query.setText('A9#-A')
    w.state.setCurrentText('待处理')
    assert len(w.visible_rows) == 1
    view.export_csv(root/'out.csv', w.visible_rows)
    with (root/'out.csv').open(encoding='utf-8-sig', newline='') as f:
        header, data = csv.reader(f)
        assert data[4] == "'=核对 A9#-A\n下一行"
    w.close()
    # 其他管理凭据不能读取已加密的反馈。
    with patch.multiple(store, ADMIN_FILE=root/'other-key', PUBLIC_FILE=root/'other-cert'):
        init_feedback.initialize()
        rows, warning = store.read_all()
        assert not rows and '5 条无法读取' in warning
    with patch.object(store, 'ADMIN_FILE', root/'absent'):
        try:
            store.read_all()
        except PermissionError:
            pass
        else:
            raise AssertionError('缺少管理凭据仍可读取')


if __name__ == '__main__':
    app = ui.QtWidgets.QApplication([])
    app.setStyleSheet(ui.base.QSS + ui.V2_QSS)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with patch.multiple(store, ADMIN_FILE=root/'private', PUBLIC_FILE=root/'public',
                            OUTBOX=root/'queue', ROOT=root/'feedback'):
            verify(root)
    print('feedback PASS')
