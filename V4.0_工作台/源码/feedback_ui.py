"""反馈收件箱。文件操作在后台执行，只有用户主动打开时才读共享目录。"""
import csv
import os
from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from PySide6.QtCore import Qt

import feedback_store as store
import feedback_images
import workspace_ui


class _Signals(C.QObject):
    finished = C.Signal(object, str)


class _Job(C.QRunnable):
    def __init__(self, task):
        super().__init__()
        self.task = task
        self.signals = _Signals()

    def run(self):
        try:
            result = self.task()
        except Exception as exc:
            self.signals.finished.emit(None, str(exc) or type(exc).__name__)
        else:
            self.signals.finished.emit(result, '')


class WorkDialog(W.QDialog):
    """操作完成前防止重复点击、退出时丢失状态。"""
    busy = False

    def start_job(self, task, message):
        if self.busy:
            return
        self.busy = True
        self.setEnabled(False)
        self.notice.setText(message)
        job = _Job(task)
        job.signals.finished.connect(self._done, Qt.QueuedConnection)
        C.QThreadPool.globalInstance().start(job)

    @C.Slot(object, str)
    def _done(self, result, error):
        self.busy = False
        self.setEnabled(True)
        if error:
            self.notice.setText('操作失败 · ' + error)
            self.notice.setToolTip(error)
            return
        self.completed(result)

    def reject(self):
        if not self.busy:
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)


FIELDS = (('status', '状态'), ('created_at', '提交时间'), ('type', '类型'),
          ('satisfaction', '满意度'), ('content', '反馈内容'), ('contact', '联系方式'),
          ('app_version', '版本'))


def export_csv(path, records):
    def safe(value):
        text = str(value)
        if text.lstrip().startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠')):
            return "'" + text
        return text

    with open(path, 'w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow([name for _, name in FIELDS] + ['截图数量'])
        for row in records:
            writer.writerow([safe(row[key]) for key, _ in FIELDS] + [len(row.get('screenshots', []))])


class Inbox(WorkDialog):
    def __init__(self, parent, types):
        super().__init__(parent)
        self.setWindowTitle('反馈中心')
        workspace_ui.fit_window(self, 1040, 670)
        self.rows = []
        self.visible_rows = []
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        top = W.QHBoxLayout()
        layout.addLayout(top)
        self.query = W.QLineEdit()
        self.query.setPlaceholderText('搜索内容、联系方式或版本')
        self.query.setClearButtonEnabled(True)
        top.addWidget(self.query, 1)
        self.kind = W.QComboBox()
        self.kind.addItems(['全部类型', *types])
        self.state = W.QComboBox()
        self.state.addItems(['全部状态', *store.STATES])
        for box in (self.kind, self.state):
            top.addWidget(box)
            box.currentIndexChanged.connect(self.filter_rows)
        self.query.textChanged.connect(self.filter_rows)
        for text, fn in [('刷新', self.refresh), ('导出筛选结果', self.export)]:
            button = W.QPushButton(text)
            button.clicked.connect(fn)
            top.addWidget(button)
        self.table = W.QTableWidget(0, len(FIELDS))
        self.table.setHorizontalHeaderLabels([name for _, name in FIELDS])
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        for i, width in enumerate([86, 168, 94, 68, 240, 128, 80]):
            self.table.setColumnWidth(i, width)
        self.table.horizontalHeader().setSectionResizeMode(4, W.QHeaderView.Stretch)
        self.table.currentCellChanged.connect(self.selected)
        layout.addWidget(self.table, 3)
        self.detail = W.QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText('选择一条反馈查看全文')
        details = W.QHBoxLayout()
        layout.addLayout(details, 1)
        details.addWidget(self.detail, 1)
        self.view_images = W.QPushButton('查看截图')
        self.view_images.clicked.connect(self.open_images)
        self.view_images.hide()
        details.addWidget(self.view_images)

        foot = W.QHBoxLayout()
        layout.addLayout(foot)
        self.notice = W.QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        foot.addWidget(self.notice, 1)
        self.next_state = W.QComboBox()
        self.next_state.addItems(store.STATES)
        foot.addWidget(self.next_state)
        self.save = W.QPushButton('保存状态')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.save_status)
        foot.addWidget(self.save)
        self.warning = ''
        self.refresh()

    def refresh(self):
        self.focus_id = None
        self.start_job(store.read_all, '正在读取反馈…')

    def open_images(self):
        row = self.current()
        if row and row.get('screenshots'):
            self.start_job(lambda: store.read_images(row), '正在解密截图…')

    def completed(self, result):
        if isinstance(result, list):
            self.notice.setText(self.summary)
            feedback_images.Viewer(self, result).exec()
            return
        self.rows, self.warning = result
        self.filter_rows()

    def filter_rows(self):
        q = self.query.text().strip().casefold()
        self.visible_rows = [
            r for r in self.rows
            if (not self.kind.currentIndex() or r['type'] == self.kind.currentText())
            and (not self.state.currentIndex() or r['status'] == self.state.currentText())
            and q in ' '.join(r[k] for k, _ in FIELDS).casefold()]
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.visible_rows))
        position = 0
        for i, row in enumerate(self.visible_rows):
            if row['feedback_id'] == self.focus_id:
                position = i
            for j, (key, _) in enumerate(FIELDS):
                value = ' '.join(row[key].splitlines())
                if key == 'content' and row.get('screenshots'):
                    value = f"【截图 {len(row['screenshots'])} 张】 {value}"
                self.table.setItem(i, j, W.QTableWidgetItem(value or '—'))
        if self.visible_rows:
            self.table.setCurrentCell(position, 0)
        self.selected()
        pending = sum(r['status'] == store.STATES[0] for r in self.rows)
        self.summary = f'当前 {len(self.visible_rows)} / {len(self.rows)} 条 · 待处理 {pending} 条' + self.warning
        self.notice.setText(self.summary)

    def current(self):
        i = self.table.currentRow()
        return self.visible_rows[i] if 0 <= i < len(self.visible_rows) else None

    def selected(self):
        row = self.current()
        self.detail.setPlainText((row['content'] + '\n\n联系方式：' + (row['contact'] or '未提供')) if row else '')
        count = len(row.get('screenshots', [])) if row else 0
        self.view_images.setVisible(count > 0)
        self.view_images.setText(f'查看截图（{count}）')
        self.next_state.setEnabled(bool(row))
        if row:
            self.next_state.setCurrentText(row['status'])
        self.save.setEnabled(bool(row))

    def save_status(self):
        row = self.current()
        state = self.next_state.currentText()
        if row and state != row['status']:
            self.focus_id = row['feedback_id']
            self.start_job(lambda: store.change_status(row, state), '正在保存处理状态…')

    def export(self):
        if not self.visible_rows:
            self.notice.setText('当前没有可导出的反馈')
            return
        path, _ = W.QFileDialog.getSaveFileName(
            self, '导出到本机（含反馈内容和联系方式）', str(Path.home() / '反馈汇总.csv'), 'CSV (*.csv)')
        if not path:
            return
        try:
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(str(Path(path).resolve().anchor)) != 3:
                raise ValueError('请选择本机固定磁盘保存反馈汇总。')
            export_csv(path, self.visible_rows)
        except (OSError, ValueError) as exc:
            W.QMessageBox.warning(self, '导出失败', str(exc))
            return
        self.notice.setText(f'已导出 {len(self.visible_rows)} 条反馈到本机')
