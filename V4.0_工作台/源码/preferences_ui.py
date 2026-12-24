"""V4.0 preference editor. Each editable field is read by the workbench."""
from PySide6 import QtCore as C, QtWidgets as W
from sync_schedule import TIMES
from workspace_ui import fit_window

WINDOW = [
    ('window_mode', '启动方式', ('记住上次窗口', '使用设定尺寸', '最大化')),
    ('width', '窗口宽度', (900, 4096)), ('height', '窗口高度', (600, 2400)),
    ('remember_position', '记住窗口位置', bool), ('always_on_top', '窗口置顶', bool),
    ('remember_sidebar', '记住导航栏状态', bool),
]
APPEARANCE = [
    ('scale', '界面缩放', ('90%', '100%', '110%', '125%')),
    ('font_size', '字体大小', ('小', '标准', '大')),
    ('short_view', '短色单默认结果视图', ('看图', '表格')),
    ('density', '表格密度', ('紧凑', '标准', '宽松')),
    ('thumbnail', '缩略图大小', ('小', '中', '大')),
    ('sidebar_open', '默认展开导航栏', bool),
    ('input_mode', '色单输入高度', ('自动', '固定', '自定义')),
    ('input_height', '自定义高度', (145, 550)),
    ('collapse_input', '查完收起色单', bool),
    ('animation', '显示详情过渡动画', bool),
    ('low_performance', '低性能模式 · 暂停列表缩略图', bool),
]
QUERY = [
    ('scope', '默认查询品类', 'categories'),
    ('test_only', '默认只查标准色集合', bool),
    ('remember_query', '记住上次查询范围', bool),
    ('auto_select', '自动勾选', ('可靠候选', '手动勾选')),
    ('default_order', '结果默认排序', ('原始顺序', '标准色号', '厂家', '状态')),
    ('prefetch_original', '查询时预下载原图', bool),
    ('jump_review', '查询完成后定位首个异常', bool),
]
EXPORT = [
    ('dest_default', '默认保存目录', 'directory'),
    ('remember_dest', '记住上次目录', bool), ('ask_dest', '每次下载前选择目录', bool),
    ('csv', '下载时生成 CSV', bool), ('filename', '文件命名', ('色单命名', '颜色与原图文件名')),
    ('duplicate', '同名文件', ('自动编号', '跳过同名')),
    ('open_after_copy', '下载后打开文件夹', bool), ('copy_notice', '下载完成提醒', bool),
]
SYNC = [('sync_daily', '每天定时同步钉钉色库', bool)]
SHORTCUTS = (
    ('Ctrl + L', '编辑色单'), ('Ctrl + Enter', '执行查询'), ('Ctrl + N', '新建查询'),
    ('Ctrl + F', '搜索当前结果'), ('Ctrl + A', '表格中勾选当前结果'),
    ('Ctrl + C', '表格中复制选中内容'), ('Ctrl + E', '导出清单'),
    ('F2', '修改选中行的条件并重查'),
    ('Ctrl + ,', '打开设置'), ('Esc', '关闭详情或弹窗'),
)


class SettingsDialog(W.QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle('沃芙 · 设置')
        self.setObjectName('settingsDialog')
        fit_window(self, 820, 624)
        self.setMinimumSize(640, 440)
        self.fields = {}
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        body = W.QHBoxLayout()
        body.setSpacing(18)
        layout.addLayout(body, 1)
        nav = W.QListWidget()
        nav.setFixedWidth(158)
        nav.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        nav.setObjectName("settingsCategories")
        nav.setSpacing(4)
        body.addWidget(nav)
        pages = W.QStackedWidget()
        body.addWidget(pages, 1)
        for title, fields in (
            ('窗口与启动', WINDOW), ('外观与布局', APPEARANCE), ('查询与匹配', QUERY),
            ('保存与导出', EXPORT), ('同步与数据', SYNC), ('快捷键', ()),
        ):
            nav.addItem(title)
            panel = W.QWidget()
            panel.setObjectName('settingsPage')
            form = W.QFormLayout(panel)
            form.setContentsMargins(6, 4, 10, 10)
            form.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
            form.setLabelAlignment(C.Qt.AlignLeft | C.Qt.AlignVCenter)
            form.setVerticalSpacing(10)
            form.setHorizontalSpacing(16)
            heading = W.QLabel(title)
            heading.setObjectName('panelTitle')
            form.addRow(heading)
            for key, label, choice in fields:
                control = self.make_control(key, choice)
                caption = W.QLabel(label)
                caption.setWordWrap(True)
                caption.setFixedWidth(184)
                caption.setMinimumHeight(32)
                control.setAccessibleName(label)
                caption.setBuddy(control)
                form.addRow(caption, control)
            if fields is QUERY:
                tip = W.QLabel('开启后会先下载每行首选色卡的原图，点击可放大查看。查询会稍慢，下载已选始终只保存原图。')
                tip.setWordWrap(True)
                form.addRow(tip)
            if fields is WINDOW:
                presets = W.QHBoxLayout()
                for text, width, height in (('紧凑', 960, 640), ('标准', 1200, 760), ('宽屏', 1440, 900)):
                    button = W.QPushButton(text)
                    button.clicked.connect(lambda _, w=width, h=height: self.set_window(w, h))
                    presets.addWidget(button)
                form.addRow('尺寸预设', presets)
                reset = W.QPushButton('恢复默认窗口')
                reset.clicked.connect(self.reset_window)
                form.addRow(reset)
            if fields is SYNC:

                form.addRow('同步时间', W.QLabel(TIMES + '（电脑本地时间）'))
                note = W.QLabel('请保持钉钉已登录、工作台打开或在托盘运行。错过时点不自动补跑，其他时间可手动同步。')
                note.setWordWrap(True)
                form.addRow(note)
                form.addRow('本地记录', W.QLabel(f'{len(window.dd_records):,} 条'))
                form.addRow('最后成功同步', W.QLabel(window._fmt_sync_time(window._last_sync_ts) or '暂未同步'))
                for label, callback in (('同步色库', window.sync_dingtalk), ('查看本次同步状态', window.show_sync_details), ('打开运行日志', window.open_sync_log),
                                        ('清空内存缩略图缓存', window.clear_thumbnail_cache)):
                    button = W.QPushButton(label)
                    button.clicked.connect(callback)
                    form.addRow(button)
            if not fields:
                for keys, action in SHORTCUTS:
                    form.addRow(keys, W.QLabel(action))
            scroll = W.QScrollArea()
            scroll.setFrameShape(W.QFrame.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
            scroll.setWidget(panel)
            pages.addWidget(scroll)
        nav.currentRowChanged.connect(pages.setCurrentIndex)
        nav.setCurrentRow(0)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Save | W.QDialogButtonBox.Cancel)
        buttons.button(W.QDialogButtonBox.Save).setText('应用设置')
        buttons.button(W.QDialogButtonBox.Cancel).setText('取消')
        buttons.button(W.QDialogButtonBox.Save).setObjectName('primary')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def make_control(self, key, choice):
        value = self.window.prefs[key]
        if choice is bool:
            field = W.QCheckBox()
            field.setChecked(value)
        elif choice == 'directory':
            field = W.QLineEdit(value)
            self.fields[key] = field
            row = W.QWidget()
            layout = W.QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(field)
            pick = W.QPushButton('选择目录')
            pick.clicked.connect(lambda: self.choose(field))
            layout.addWidget(pick)
            return row
        elif isinstance(choice[0], int):
            field = W.QSpinBox()
            field.setRange(*choice)
            field.setValue(value)
        else:
            field = W.QComboBox()
            field.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            field.setMinimumContentsLength(6)
            field.currentTextChanged.connect(field.setToolTip)
            if choice == 'categories':
                categories = self.window.cat_combo
                for index in range(categories.count()):
                    field.addItem(categories.itemText(index), categories.itemData(index))
                field.setCurrentIndex(max(0, field.findData(value)))
            else:
                field.addItems(choice)
                field.setCurrentIndex(max(0, field.findText(value)))
        self.fields[key] = field
        return field

    def choose(self, field):
        path = W.QFileDialog.getExistingDirectory(self, '选择默认保存目录', field.text())
        if path:
            field.setText(path)

    def set_window(self, width, height):
        self.fields['width'].setValue(width)
        self.fields['height'].setValue(height)
        self.fields['window_mode'].setCurrentText('使用设定尺寸')

    def reset_window(self):
        self.set_window(1200, 760)
        self.fields['remember_position'].setChecked(True)
        self.fields['always_on_top'].setChecked(False)
        self.fields['remember_sidebar'].setChecked(True)

    def values(self):
        values = self.window.prefs.copy()
        for key, field in self.fields.items():
            if isinstance(field, W.QCheckBox):
                values[key] = field.isChecked()
            elif isinstance(field, W.QSpinBox):
                values[key] = field.value()
            elif isinstance(field, W.QComboBox):
                values[key] = field.currentData() if key == 'scope' else field.currentText()
            else:
                values[key] = field.text().strip()
        return values

