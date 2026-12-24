"""反馈截图输入与内存预览。上传前只保留像素，不携带原路径及文件元数据。"""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt

import feedback_store as store
import workspace_ui


def _encode(image):
    if image.isNull():
        raise ValueError('无法读取图片。')
    if max(image.width(), image.height()) > store.MAX_EDGE:
        image = image.scaled(store.MAX_EDGE, store.MAX_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    clean = G.QImage(image.size(), G.QImage.Format_RGB32)
    clean.fill(Qt.white)
    painter = G.QPainter(clean)
    painter.drawImage(clean.rect(), image)
    painter.end()
    for fmt, quality in [('PNG', -1), ('JPEG', 90), ('JPEG', 78)]:
        buf = C.QBuffer()
        buf.open(C.QIODevice.WriteOnly)
        if clean.save(buf, fmt, quality) and buf.size() <= store.IMAGE_LIMIT:
            return bytes(buf.data())
    raise ValueError('截图过大，请裁剪后重试。')


def _file_image(path):
    reader = G.QImageReader(path)
    reader.setAutoTransform(True)
    if bytes(reader.format()).lower() not in (b'png', b'jpg', b'jpeg', b'webp', b'bmp'):
        raise ValueError('请选择 PNG、JPG、WebP 或 BMP 图片。')
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > 40_000_000:
        raise ValueError('图片尺寸异常或超过 4000 万像素，请先裁剪。')
    return reader.read()


class Viewer(W.QDialog):
    def __init__(self, parent, images, index=0):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.images = images
        self.index = index
        self.setWindowTitle('查看截图')
        workspace_ui.fit_window(self, 1080, 740)
        layout = W.QVBoxLayout(self)
        self.scene = W.QGraphicsScene(self)
        self.view = W.QGraphicsView(self.scene)
        self.view.setRenderHint(G.QPainter.SmoothPixmapTransform)
        self.view.setDragMode(W.QGraphicsView.ScrollHandDrag)
        self.view.setBackgroundBrush(G.QColor('#eef2f7'))
        layout.addWidget(self.view, 1)
        tools = W.QHBoxLayout()
        layout.addLayout(tools)
        self.counter = W.QLabel()
        tools.addWidget(self.counter)
        tools.addStretch()
        for label, action in [('上一张', lambda: self.move_image(-1)), ('下一张', lambda: self.move_image(1)),
                              ('适应窗口', self.fit), ('原始大小', self.view.resetTransform),
                              ('关闭', self.accept)]:
            button = W.QPushButton(label)
            button.clicked.connect(action)
            button.setAutoDefault(False)
            if label in ('上一张', '下一张'):
                button.setVisible(len(images) > 1)
            tools.addWidget(button)
        self.move_image(0)

    def move_image(self, offset):
        self.index = (self.index + offset) % len(self.images)
        pixmap = G.QPixmap()
        if not pixmap.loadFromData(self.images[self.index]):
            W.QMessageBox.warning(self, '查看截图', '截图无法显示。')
            return
        self.scene.clear()
        self.scene.addPixmap(pixmap)
        self.scene.setSceneRect(self.scene.itemsBoundingRect())
        self.counter.setText(f'截图 {self.index + 1} / {len(self.images)}   ·   {pixmap.width()} × {pixmap.height()}')
        self.fit()

    def fit(self):
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def showEvent(self, event):
        super().showEvent(event)
        C.QTimer.singleShot(0, self.fit)


class Attachments(W.QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.images = []
        self.line = W.QHBoxLayout(self)
        self.line.setContentsMargins(0, 0, 0, 0)
        self.line.setSpacing(6)
        self.add_btn = W.QPushButton()
        self.add_btn.setAutoDefault(False)
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.setFixedHeight(64)
        self.add_btn.setStyleSheet("""
            QPushButton { color:#2458bd; background:#f6f9ff; border:1px dashed #91ace1;
                          min-height:62px; max-height:62px; border-radius:7px; font-size:13px; padding:0 5px; }
            QPushButton:hover { background:#eaf1ff; border-color:#275ed2; }
            QPushButton:disabled { color:#556987; background:#f6f8fc; }
        """)
        self.add_btn.clicked.connect(self.choose)
        self.line.addWidget(self.add_btn, 1)
        self.refresh()
        self.setAcceptDrops(True)
        self.setFixedHeight(64)

    def refresh(self):
        while self.line.count() > 1:
            old = self.line.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for i, data in enumerate(self.images):
            card = W.QWidget()
            card.setFixedSize(88, 64)
            thumb = W.QToolButton(card)
            thumb.setGeometry(0, 0, 88, 64)
            thumb.setStyleSheet('background:#f6f9ff;border:1px solid #ccd9ee;border-radius:6px')
            image = G.QPixmap()
            image.loadFromData(data)
            thumb.setIcon(G.QIcon(image))
            thumb.setIconSize(C.QSize(82, 58))
            thumb.installEventFilter(self.parentWidget())
            thumb.setToolTip('点击预览截图')
            thumb.setAccessibleName(f'预览截图 {i + 1}')
            thumb.clicked.connect(lambda checked=False, n=i: Viewer(self, self.images, n).exec())
            remove = W.QToolButton(card)
            remove.installEventFilter(self.parentWidget())
            remove.setText('×')
            remove.setToolTip('移除此图')
            remove.setAccessibleName(f'移除截图 {i + 1}')
            remove.setGeometry(66, 2, 20, 20)
            remove.setStyleSheet('background:#334766;color:white;border:0;border-radius:10px;font-size:15px;')
            remove.clicked.connect(lambda checked=False, n=i: self.remove(n))
            self.line.insertWidget(i, card)
        count = len(self.images)
        self.add_btn.setEnabled(count < store.MAX_IMAGES)
        if not count:
            self.add_btn.setText('＋ 点击添加截图，或拖拽、Ctrl+V 粘贴\n最多 3 张')
        elif count < store.MAX_IMAGES:
            self.add_btn.setText(f'＋ 添加截图  {count}/{store.MAX_IMAGES}')
        else:
            self.add_btn.setText('已满 3 张')

    def remove(self, index):
        self.images.pop(index)
        self.refresh()

    def choose(self):
        paths, _ = W.QFileDialog.getOpenFileNames(
            self, '添加截图', '', '图片 (*.png *.jpg *.jpeg *.webp *.bmp)')
        if paths:
            self.add_files(paths)

    def add_files(self, paths):
        self._add(len(paths), (_file_image(path) for path in paths))

    def _add(self, count, images):
        try:
            if count + len(self.images) > store.MAX_IMAGES:
                raise ValueError(f'最多添加 {store.MAX_IMAGES} 张截图，请先移除或减少选图数量。')
            encoded = [_encode(image) for image in images]
        except ValueError as exc:
            W.QMessageBox.warning(self, '无法添加截图', str(exc))
            return
        self.images.extend(encoded)
        self.refresh()

    @staticmethod
    def accepts(mime):
        return mime is not None and (mime.hasImage() or
               (mime.hasUrls() and any(url.isLocalFile() for url in mime.urls())))

    def add_mime(self, mime):
        if mime.hasUrls() and all(url.isLocalFile() for url in mime.urls()):
            self.add_files([url.toLocalFile() for url in mime.urls()])
        elif mime.hasImage():
            image = mime.imageData()
            if isinstance(image, G.QPixmap):
                image = image.toImage()
            if not isinstance(image, G.QImage):
                W.QMessageBox.warning(self, '无法添加截图', '请重新复制图片或点击选图。')
                return
            self._add(1, [image])
        else:
            W.QMessageBox.warning(self, '无法添加截图', '请拖入本机图片文件。')

    def dragEnterEvent(self, event):
        if self.accepts(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.accepts(event.mimeData()):
            self.add_mime(event.mimeData())
            event.setDropAction(Qt.CopyAction)
            event.accept()


class FeedbackEditor(W.QPlainTextEdit):
    def __init__(self, attachments):
        super().__init__()
        self.attachments = attachments

    def dropEvent(self, event):
        if self.attachments.accepts(event.mimeData()):
            self.attachments.dropEvent(event)
        else:
            super().dropEvent(event)

    def canInsertFromMimeData(self, mime):
        return self.attachments.accepts(mime) or super().canInsertFromMimeData(mime)

    def insertFromMimeData(self, mime):
        if self.attachments.accepts(mime):
            self.attachments.add_mime(mime)
        else:
            super().insertFromMimeData(mime)
