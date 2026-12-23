"""Native Qt controls for the V4.0 query workspace."""
from collections import OrderedDict
from pathlib import Path
import json
import os
import re

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

Qt = C.Qt
COLUMNS = ('', '行号', '原始色号', '色单颜色', '色卡', '标准色号', '色库颜色',
           '厂家', '来源分表', '匹配状态', '操作')
WIDTHS = (34, 42, 100, 112, 56, 100, 98, 100, 150, 92, 56)
REQUIRED = (0, 2, 5, 9, 10)
DENSITIES = {'紧凑': 36, '标准': 46, '宽松': 60}
DEFAULTS = {
    'window_mode': '记住上次窗口', 'width': 1200, 'height': 760,
    'remember_position': True, 'always_on_top': False, 'remember_sidebar': True,
    'sidebar_open': True, 'scale': '100%', 'font_size': '标准',
    'density': '标准', 'thumbnail': '中', 'input_mode': '自动',
    'input_height': 230, 'collapse_input': True, 'low_performance': False,
    'scope': '', 'test_only': True, 'remember_query': False,
    'auto_select': '可靠候选', 'default_order': '原始顺序', 'jump_review': False,
    'dest_default': '', 'remember_dest': True, 'ask_dest': False, 'csv': True,
    'filename': '色单命名', 'open_after_copy': False, 'copy_notice': True,
    'sync_startup': False, 'sync_minutes': 0, 'freeze': False,
    'duplicate': '自动编号', 'animation': False, 'short_view': '看图',
}


def preferences(settings):
    raw = settings.value('preferences', '')
    try:
        saved = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        saved = {}
    values = DEFAULTS.copy()
    if isinstance(saved, dict):
        for key, default in DEFAULTS.items():
            if type(saved.get(key)) is type(default):
                values[key] = saved[key]
    for key, low, high in (('width', 800, 4096), ('height', 550, 2400),
                           ('input_height', 145, 550), ('sync_minutes', 0, 1440)):
        values[key] = min(high, max(low, values[key]))
    return values


class ResultModel(C.QAbstractTableModel):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.rows = []
        self.thumbs = OrderedDict()
        self.fields = {}

    def reset(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.fields.clear()
        self.endResetModel()

    def rowCount(self, parent=C.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=C.QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLUMNS[section]

    def values(self, row):
        cached = self.fields.get(row.idx)
        if cached is None:
            cached = self.window.result_fields(row)
            self.fields[row.idx] = cached
        return cached

    def thumbnail(self, record):
        if self.window.prefs['low_performance'] or not record:
            return None
        path = str(record.get('thumb') or record.get('path') or '')
        if not path:
            return None
        height = self.window.table.verticalHeader().defaultSectionSize() - 6
        height = min(height, {'小': 28, '中': 42, '大': 54}.get(self.window.prefs['thumbnail'], 42))
        key = path, height
        if key not in self.thumbs:
            loader = G.QImageReader(path)
            size = loader.size()
            if size.isValid():
                size.scale(height, height, Qt.KeepAspectRatio)
                loader.setScaledSize(size)
            image = loader.read()
            self.thumbs[key] = G.QPixmap.fromImage(image) if not image.isNull() else None
            if len(self.thumbs) > 256:
                self.thumbs.popitem(last=False)
        self.thumbs.move_to_end(key)
        return self.thumbs[key]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        col = index.column()
        if role == Qt.UserRole:
            return 'danger' if not row.current else ('warn' if row.reason else 'success')
        if role == Qt.CheckStateRole and col == 0:
            return Qt.Checked if row.checked else Qt.Unchecked
        if role == Qt.DecorationRole and col == 4:
            return self.thumbnail(row.current)
        if role == Qt.ToolTipRole:
            return self.values(row)[col] or row.req.raw
        if role == Qt.DisplayRole:
            return self.values(row)[col]
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignCenter)
        if role == Qt.FontRole and col in (2, 5):
            font = G.QFont('Consolas')
            font.setPixelSize(self.window.table_font_size)
            font.setBold(col == 5)
            return font
        if role == Qt.BackgroundRole and col and self.window.result_proxy.keyword:
            if self.window.result_proxy.keyword in self.values(row)[col].casefold():
                return G.QBrush(G.QColor(self.window.palette_tokens['highlight']))
        if role == Qt.ForegroundRole:
            if col == 10:
                return G.QBrush(G.QColor(self.window.palette_tokens['primary']))
            if col == 9:
                key = 'warn' if row.reason and row.current else ('danger' if not row.current else 'success')
                return G.QBrush(G.QColor(self.window.palette_tokens[key]))

    def flags(self, index):
        flags = super().flags(index)
        if index.isValid() and index.column() == 0 and self.rows[index.row()].current:
            flags |= Qt.ItemIsUserCheckable
        return flags

    def setData(self, index, value, role=Qt.EditRole):
        if (not index.isValid() or index.column() != 0 or role != Qt.CheckStateRole
                or not self.rows[index.row()].current):
            return False
        row = self.rows[index.row()]
        row.checked = value == Qt.Checked or value == Qt.Checked.value
        self.dataChanged.emit(index, index, [Qt.CheckStateRole])
        self.window.update_selection()
        return True

    def refresh(self, row_index):
        if 0 <= row_index < len(self.rows):
            self.fields.pop(row_index, None)
            self.dataChanged.emit(self.index(row_index, 0), self.index(row_index, len(COLUMNS)-1))


def natural_key(value):
    return tuple((0, int(part)) if part.isdigit() else (1, part.casefold())
                 for part in re.split(r'(\d+)', str(value)) if part)


class ResultProxy(C.QSortFilterProxyModel):
    def __init__(self, window):
        super().__init__(window)
        self.mode = 0
        self.keyword = ''
        self.maker = ''
        self.source = ''
        self.order = 0
        self.secondary = 0
        self.descending = False
        self.group = 0
        self.setDynamicSortFilter(False)

    def filterAcceptsRow(self, index, parent):
        model = self.sourceModel()
        row = model.rows[index]
        values = model.values(row)
        if self.mode == 1 and not (row.current and not row.reason):
            return False
        if self.mode == 2 and not (row.current and row.reason):
            return False
        if self.mode == 3 and row.current:
            return False
        if self.maker and values[7] != self.maker:
            return False
        if self.source and values[8] != self.source:
            return False
        return not self.keyword or self.keyword in ' '.join([*values, row.req.raw]).casefold()

    def lessThan(self, left, right):
        model = self.sourceModel()
        a = model.values(model.rows[left.row()])
        b = model.values(model.rows[right.row()])
        group_col = {1: 9, 2: 7, 3: 8}.get(self.group)
        if group_col is not None and a[group_col] != b[group_col]:
            return natural_key(a[group_col]) < natural_key(b[group_col])
        order_col = {1: 5, 2: 7, 3: 9}.get(self.order)
        if order_col is not None and a[order_col] != b[order_col]:
            if self.descending:
                return natural_key(a[order_col]) > natural_key(b[order_col])
            return natural_key(a[order_col]) < natural_key(b[order_col])
        secondary_col = {1: 5, 2: 7, 3: 9}.get(self.secondary)
        if secondary_col is not None and a[secondary_col] != b[secondary_col]:
            return natural_key(a[secondary_col]) < natural_key(b[secondary_col])
        return left.row() < right.row()


class ActiveStack(W.QStackedWidget):
    def sizeHint(self):
        current = self.currentWidget()
        return current.sizeHint() if current else super().sizeHint()

    def minimumSizeHint(self):
        current = self.currentWidget()
        return current.minimumSizeHint() if current else super().minimumSizeHint()




class ResultDelegate(W.QStyledItemDelegate):
    """Paint checks, images and statuses without creating a widget per row."""
    requestPreview = C.Signal(C.QModelIndex)
    def __init__(self, view, colors):
        super().__init__(view)
        self.colors = colors

    def paint(self, painter, option, index):
        column = index.column()
        if column not in (0, 4, 9):
            clean = W.QStyleOptionViewItem(option)
            clean.state &= ~W.QStyle.State_HasFocus
            super().paint(painter, clean, index)
            return
        item = W.QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        item.features &= ~W.QStyleOptionViewItem.HasCheckIndicator
        item.features &= ~W.QStyleOptionViewItem.HasDecoration
        item.text = ''
        item.icon = G.QIcon()
        style = item.widget.style() if item.widget else W.QApplication.style()
        style.drawControl(W.QStyle.CE_ItemViewItem, item, painter, item.widget)

        painter.save()
        painter.setRenderHint(G.QPainter.Antialiasing)
        bounds = option.rect
        if column == 0:
            self.draw_checkbox(painter, bounds, index)
        elif column == 4:
            self.draw_photo(painter, bounds, index)
        else:
            self.draw_status(painter, bounds, index, option.font)
        painter.restore()

    def draw_checkbox(self, painter, bounds, index):
        box = C.QRectF(0, 0, 16, 16)
        box.moveCenter(C.QPointF(bounds.center()))
        checked = index.data(Qt.CheckStateRole) == Qt.Checked
        active = bool(index.flags() & Qt.ItemIsUserCheckable)
        color = self.colors['primary'] if checked else self.colors['border']
        painter.setPen(G.QColor(color))
        bg = self.colors['primary'] if checked else self.colors['panel']
        painter.setBrush(G.QColor(bg))
        if not active:
            painter.setOpacity(.55)
        painter.drawRoundedRect(box, 4, 4)
        if checked:
            painter.setPen(G.QPen(G.QColor(self.colors['panel']), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            path = G.QPainterPath(box.topLeft() + C.QPointF(4, 8))
            path.lineTo(box.topLeft() + C.QPointF(7, 11))
            path.lineTo(box.topLeft() + C.QPointF(12, 5.5))
            painter.drawPath(path)

    def draw_photo(self, painter, bounds, index):
        pixmap = index.data(Qt.DecorationRole)
        if pixmap is None or pixmap.isNull():
            painter.setPen(G.QColor(self.colors['muted']))
            painter.drawText(bounds, Qt.AlignCenter, '—')
            return
        rect = self.thumbnail_rect(bounds, pixmap)
        clip = G.QPainterPath()
        clip.addRoundedRect(C.QRectF(rect), 3, 3)
        painter.setClipPath(clip)
        painter.drawPixmap(rect.topLeft(), pixmap)

    @staticmethod
    def thumbnail_rect(bounds, pixmap):
        rect = pixmap.rect()
        rect.moveCenter(bounds.center())
        return rect

    def draw_status(self, painter, bounds, index, font):
        label = str(index.data() or '')
        state = index.data(Qt.UserRole)
        if state not in ('danger', 'warn', 'success'):
            return
        painter.setFont(font)
        width = min(bounds.width()-6, painter.fontMetrics().horizontalAdvance(label) + 16)
        if width <= 0:
            return
        pill = C.QRectF(0, 0, width, min(24, bounds.height()-4))
        pill.moveCenter(C.QPointF(bounds.center()))
        painter.setPen(Qt.NoPen)
        painter.setBrush(G.QColor(self.colors[state+'_soft']))
        painter.drawRoundedRect(pill, 5, 5)
        painter.setPen(G.QColor(self.colors[state]))
        painter.drawText(pill, Qt.AlignCenter, label)

    def editorEvent(self, event, model, option, index):
        if (index.column() == 4 and event.type() == C.QEvent.MouseButtonRelease
                and event.button() == Qt.LeftButton):
            pixmap = index.data(Qt.DecorationRole)
            if pixmap and self.thumbnail_rect(option.rect, pixmap).contains(event.position().toPoint()):
                self.requestPreview.emit(index)
                return True
        if index.column() != 0 or not index.flags() & Qt.ItemIsUserCheckable:
            return super().editorEvent(event, model, option, index)
        release = event.type() == C.QEvent.MouseButtonRelease and event.button() == Qt.LeftButton
        space = event.type() == C.QEvent.KeyPress and event.key() == Qt.Key_Space
        if release or space:
            state = Qt.Unchecked if index.data(Qt.CheckStateRole) == Qt.Checked else Qt.Checked
            return model.setData(index, state, Qt.CheckStateRole)
        return False


class ReviewGallery(W.QListView):
    """Photo-first review for short batches, using the same result model as the table."""
    requestDetails = C.Signal(C.QModelIndex)
    requestPreview = C.Signal(C.QModelIndex)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setModel(window.result_proxy)
        self.setModelColumn(3)
        self.setObjectName('reviewGallery')
        self.setViewMode(W.QListView.IconMode)
        self.setFlow(W.QListView.LeftToRight)
        self.setWrapping(True)
        self.setMovement(W.QListView.Static)
        self.setResizeMode(W.QListView.Adjust)
        self.setUniformItemSizes(True)
        self.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.viewport().setAttribute(Qt.WA_Hover, True)
        self.viewport().setCursor(Qt.PointingHandCursor)
        self.setItemDelegate(ReviewCardDelegate(self))
        self.photos = OrderedDict()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.layout_cards()

    def showEvent(self, event):
        super().showEvent(event)
        self.layout_cards()

    def layout_cards(self):
        """按可用宽高自适应列数，卡片始终保持 3:4 色卡比例，绝不再把图片压成横条。"""
        if getattr(self, '_laying_out', False):
            return
        vp = self.viewport()
        width, height = max(1, vp.width()), max(1, vp.height())
        model = self.model()
        count = max(1, model.rowCount()) if model else 1
        gap = 12
        min_card = 180 if count <= 4 else 196

        def plan(avail_w):
            max_cols = max(1, min(6, int((avail_w - gap) // (min_card + gap)) or 1))
            if count <= min(4, max_cols):
                # 短色单保持单行，不拆行也不压扁。
                cols = count
            else:
                # 长色单优先接近 300px 宽的卡面，并让两行尽量均衡。
                preferred = max(2, min(5, avail_w // 300))
                cols = max(1, min(max_cols, max(preferred, -(-count // 2))))
            rows = (count + cols - 1) // cols
            cell = max(1, avail_w // cols)
            # 每个网格上下各留半个间距，首尾两端也要计入。
            card_h = height // rows - gap
            floor = 300 if rows > 1 else 244
            return cols, rows, cell, max(floor, min(640, card_h))

        # QListView 换行时还会预留滚动条空间，避免最后一张单独换行。
        bar = max(12, self.verticalScrollBar().sizeHint().width())
        cols, rows, cell_w, card_h = plan(max(1, width - bar - 1))
        new_size = C.QSize(cell_w, card_h + gap)
        if self.gridSize() != new_size:
            self._laying_out = True
            try:
                self.setGridSize(new_size)
                self.scheduleDelayedItemsLayout()
            finally:
                self._laying_out = False

    def photo(self, record):
        if not record or self.window.prefs['low_performance']:
            return None
        path = next((p for p in (record.get('path'), record.get('thumb')) if p and Path(p).is_file()), '')
        if not path:
            return None
        if path not in self.photos:
            reader = G.QImageReader(path)
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                size.scale(450, 450, Qt.KeepAspectRatio)
                reader.setScaledSize(size)
            image = reader.read()
            self.photos[path] = G.QPixmap.fromImage(image) if not image.isNull() else None
            if len(self.photos) > 24:
                self.photos.popitem(last=False)
        self.photos.move_to_end(path)
        return self.photos[path]


class ReviewCardDelegate(W.QStyledItemDelegate):
    """卡片按比例绘制：头部 44 / 色卡区自适应 / 底部信息 76，全部相对定位，窄卡也不裁字。"""
    GAP = 12
    HEAD = 44
    FOOT = 80

    def __init__(self, gallery):
        super().__init__(gallery)
        self.gallery = gallery

    def sizeHint(self, option, index):
        size = self.gallery.gridSize()
        return size if size.isValid() else C.QSize(260, 380)

    def card_rect(self, rect):
        half = self.GAP // 2
        return C.QRectF(rect.adjusted(half, half, -half, -half))

    def check_rect(self, card):
        return C.QRectF(card.left() + 1, card.top(), 44, 44)

    def action_rect(self, card):
        return C.QRectF(card.right() - 68, card.bottom() - 48, 56, 24)

    def photo_frame(self, card):
        return C.QRectF(card.left() + 12, card.top() + self.HEAD,
                        card.width() - 24, max(40.0, card.height() - self.HEAD - self.FOOT))

    def photo_rect(self, frame, pixmap):
        size = pixmap.size()
        size.scale(int(frame.width()), int(frame.height()), Qt.KeepAspectRatio)
        photo = C.QRectF(0, 0, size.width(), size.height())
        photo.moveCenter(frame.center())
        return photo

    def text(self, painter, rect, text, color, size, bold=False, align=Qt.AlignLeft):
        font = G.QFont(self.gallery.font())
        font.setPixelSize(size)
        font.setBold(bold)
        painter.setFont(font)
        painter.setPen(G.QColor(color))
        value = painter.fontMetrics().elidedText(str(text), Qt.ElideRight, int(rect.width()))
        painter.drawText(rect, align | Qt.AlignVCenter, value)

    def pair(self, painter, x, y, width, label, value, colors):
        """同一列内『标签 + 值』，标签灰色 11px，值深色 13px 加粗。"""
        font = G.QFont(self.gallery.font())
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(G.QColor(colors['muted']))
        painter.drawText(C.QRectF(x, y, width, 20), Qt.AlignLeft | Qt.AlignVCenter, label)
        offset = painter.fontMetrics().horizontalAdvance(label) + 5
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(G.QColor(colors['text']))
        room = max(12.0, width - offset)
        text = str(value)
        value_text = painter.fontMetrics().elidedText(text, Qt.ElideRight, int(room))
        painter.drawText(C.QRectF(x + offset, y, room, 20),
                         Qt.AlignLeft | Qt.AlignVCenter, value_text)

    def paint(self, painter, option, index):
        window = self.gallery.window
        source = window.result_proxy.mapToSource(index)
        if not source.isValid():
            return
        row = window.rows[source.row()]
        fields = window.result_model.values(row)
        colors = window.palette_tokens
        card = self.card_rect(option.rect)
        selected = bool(option.state & W.QStyle.State_Selected)
        hover = bool(option.state & W.QStyle.State_MouseOver)
        checked = bool(row.checked)
        painter.save()
        painter.setRenderHint(G.QPainter.Antialiasing)
        edge = colors['primary'] if selected else ('#C7D4EA' if hover else '#DFE6F1')
        painter.setPen(G.QPen(G.QColor(edge), 1))
        painter.setBrush(G.QColor(colors['panel']))
        painter.drawRoundedRect(card, 10, 10)

        # 勾选框：16×16 视觉，44×44 命中
        box = C.QRectF(card.left() + 15, card.top() + 14, 16, 16)
        painter.setPen(G.QColor(colors['primary'] if checked else '#CBD5E1'))
        painter.setBrush(G.QColor(colors['primary'] if checked else '#FFFFFF'))
        painter.drawRoundedRect(box, 4, 4)
        if checked:
            painter.setPen(G.QPen(G.QColor('#FFFFFF'), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            mark = G.QPainterPath(box.topLeft() + C.QPointF(4, 8))
            mark.lineTo(box.topLeft() + C.QPointF(7, 11))
            mark.lineTo(box.topLeft() + C.QPointF(12.5, 5.5))
            painter.drawPath(mark)

        # 状态胶囊：宽度按文字自适应，右对齐
        status = fields[9] or '—'
        tone = 'danger' if not row.current else ('warn' if row.reason else 'success')
        badge_font = G.QFont(self.gallery.font())
        badge_font.setPixelSize(12)
        painter.setFont(badge_font)
        badge_w = max(62, min(116, painter.fontMetrics().horizontalAdvance(status) + 16))
        badge = C.QRectF(card.right() - 12 - badge_w, card.top() + 11, badge_w, 24)
        painter.setPen(Qt.NoPen)
        painter.setBrush(G.QColor(colors[tone + '_soft']))
        painter.drawRoundedRect(badge, 6, 6)
        self.text(painter, badge.adjusted(6, 0, -6, 0), status, colors[tone], 12,
                  align=Qt.AlignHCenter)

        name = fields[3] if fields[3] != '—' else row.req.display
        name_rect = C.QRectF(card.left() + 40, card.top() + 8,
                             max(20.0, badge.left() - card.left() - 44), 28)
        title = name or '色单颜色未标'
        size = max(12, min(15, int(name_rect.width() / len(title))))
        self.text(painter, name_rect, title, colors['text'], size, True)

        # 色卡区：等比、居中、白底浮起，不再出现整条灰色空带
        frame = self.photo_frame(card)
        pixmap = self.gallery.photo(row.current)
        if pixmap and not pixmap.isNull() and frame.width() > 20 and frame.height() > 20:
            photo = self.photo_rect(frame, pixmap)
            painter.setRenderHint(G.QPainter.SmoothPixmapTransform)
            clip = G.QPainterPath()
            clip.addRoundedRect(photo, 8, 8)
            painter.setClipPath(clip)
            painter.drawPixmap(photo, pixmap, C.QRectF(pixmap.rect()))
            painter.setClipping(False)
            painter.setPen(G.QPen(G.QColor('#E1E8F2'), 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(photo, 8, 8)
        else:
            painter.setPen(Qt.NoPen)
            painter.setBrush(G.QColor('#F5F8FC'))
            painter.drawRoundedRect(frame, 8, 8)
            caption = '尚未找到色卡' if not row.current else (
                '低性能模式暂停预览' if window.prefs['low_performance'] else '暂无本地预览')
            self.text(painter, frame, caption, colors['muted'], 13,
                      align=Qt.AlignHCenter)

        # 底部信息区：两列色号 + 来源 + 详情
        first_y = card.bottom() - 68
        half = (card.width() - 24) / 2
        self.pair(painter, card.left() + 12, first_y, half - 8, '原始色号', fields[2], colors)
        self.pair(painter, card.left() + 12 + half, first_y, half - 8, '标准色号', fields[5],
                  colors)

        if not row.current:
            source_text = '无候选' if card.width() < 250 else '当前查询范围无候选'
        elif card.width() < 250:
            source_text = fields[7] if fields[7] != '—' else fields[8]
        else:
            source_text = '  ·  '.join(v for v in (fields[7], fields[8]) if v and v != '—')
        self.text(painter, C.QRectF(card.left() + 12, card.bottom() - 44,
                                    card.width() - 96, 16),
                  source_text, colors['muted'], 12)
        self.text(painter, self.action_rect(card), fields[10], colors['primary'], 12,
                  align=Qt.AlignRight)
        painter.restore()

    def editorEvent(self, event, model, option, index):
        if not index.isValid():
            return False
        box = self.card_rect(option.rect)
        if event.type() == C.QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            point = event.position()
            window = self.gallery.window
            row = window.rows[model.mapToSource(index).row()]
            if (self.action_rect(box).contains(point) or
                    (len(row.cands) > 1 and not self.check_rect(box).contains(point)
                     and point.y() < box.top() + self.HEAD)):
                self.gallery.requestDetails.emit(index)
                return True
            frame = self.photo_frame(box)
            if frame.contains(point):
                pixmap = self.gallery.photo(row.current)
                if pixmap and self.photo_rect(frame, pixmap).contains(point):
                    self.gallery.requestPreview.emit(index)
                    return True
            if not self.check_rect(box).contains(point):
                return False
        elif not (event.type() == C.QEvent.KeyPress and event.key() == Qt.Key_Space):
            return False
        checkbox = index.siblingAtColumn(0)
        if not checkbox.flags() & Qt.ItemIsUserCheckable:
            return False
        state = Qt.Unchecked if checkbox.data(Qt.CheckStateRole) == Qt.Checked else Qt.Checked
        return model.setData(checkbox, state, Qt.CheckStateRole)
