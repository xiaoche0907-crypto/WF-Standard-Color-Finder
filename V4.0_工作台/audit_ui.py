"""本地真实 Qt 布局检查。截图含本机业务信息，只保存在 build 下。"""
import sys
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'源码'))
import app_qt_v2 as a
from PySide6 import QtWidgets as W, QtCore as C
from PySide6.QtCore import Qt
from verify_cards import TestWindow
import review as legacy_review
failures = []

run = sys.argv[1] if len(sys.argv) > 1 else 'local'
if not run or Path(run).name != run or run in ('.', '..'):
    raise ValueError('请指定单个截图目录名')
out = root / 'build' / 'ui-audit' / run
out.mkdir(parents=True,exist_ok=True)
app=W.QApplication([])
a.base.force_light(app)
app.setStyleSheet(a.base.QSS+a.V2_QSS)
font=app.font()
font.setFamily('Microsoft YaHei UI')
font.setPointSize(9)
app.setFont(font)
settings=C.QSettings(str(out/'prefs.ini'),C.QSettings.IniFormat)
settings.clear()
C.QSettings = lambda *args: settings
w=TestWindow()
w.setAttribute(Qt.WA_DontShowOnScreen)
w.show()
def pump():
    for _ in range(6):app.processEvents()

def snap(obj,tag):
    pump()
    assert obj.grab().save(str(out/(tag+'.png')))
    warnings=set()
    for el in obj.findChildren(W.QWidget):
        if W.QWidget.window(el)!=obj or not el.isVisible() or el.parentWidget() is None:continue
        if isinstance(el,(W.QPushButton,W.QCheckBox,W.QLabel,W.QToolButton,W.QComboBox,W.QLineEdit)):
            r=el.geometry()
            if not el.parentWidget().rect().adjusted(-2,-2,2,2).contains(r):
                warnings.add('outside '+(el.objectName() or type(el).__name__))
            if isinstance(el,W.QAbstractButton) and el.text() and el.width()+3<el.fontMetrics().horizontalAdvance(el.text().replace('&','')):
                warnings.add('short '+(el.objectName() or el.text()[:6]))
    scroll=w.table.horizontalScrollBar().maximum() if obj==w and w.table.isVisible() else 0
    if warnings or scroll:
        failures.append(tag)
    if isinstance(obj,a.FeedbackDialog):
        assert obj.editor.geometry().bottom() < obj.contact.geometry().top()
    print(tag,obj.width(),obj.height(),'min',obj.minimumSizeHint().width(),obj.minimumSizeHint().height(),'hscroll',scroll,' '.join(sorted(warnings))[:180],flush=True)

def show(obj,tag,width=900,height=550,close=True):
    obj.setAttribute(Qt.WA_DontShowOnScreen)
    obj.resize(min(obj.width(),width),min(obj.height(),height))
    obj.show()
    snap(obj,tag)
    if obj.width() > width or obj.height() > height:
        failures.append(tag + ' 超出窗口')
    if close:obj.hide()
    return obj

def mode(big):
    w.prefs.update(scale='125%' if big else '100%',font_size='大' if big else '标准',short_view='表格',sidebar_open=True,animation=False,freeze=True)
    w.apply_preferences()
    w._sidebar_open=True
    w._update_sidebar()
    pump()

def render():
    text='\n'.join(f'{color}-[大身:宏兴布行-HX6002-{code}(WF036)]' for code,color in [('39','黑色'),('3','白色'),('999','棕底白波点'),('998','白底黑波点')])
    w.editor.setPlainText(text)
    reqs=a.core.parse_requests(text)
    records=[r for r in w.dd_records if r.get('sheet')==a.dd.TEST_SHEET[0]]
    w.render(a.core.match_requests(reqs, [], records))
    pump()
    return reqs

mode(False)
w.resize(1366,768)
snap(w,'home')
mode(True)
w.resize(900,600)
snap(w,'home900-big')
mode(False)
reqs=render()
for big in (False,True):
    mode(big)
    for width,height in [(900,600),(960,640),(1080,700),(1366,768),(1440,800),(1600,900),(1920,1080),(2560,1440)]:
        w.resize(width,height)
        pump()
        tag=str(width)+('-big' if big else '')
        snap(w,'table'+tag)
        w._toggle_result_view()
        snap(w,'cards'+tag)
        w._toggle_result_view()
    w.resize(960,640)
    pump()
    suffix='-big' if big else ''
    s=show(a.SettingsDialog(w),'settings'+suffix,close=False)
    nav=s.findChild(W.QListWidget,'settingsCategories')
    for i in range(nav.count()):
        nav.setCurrentRow(i)
        snap(s,'settings'+str(i)+suffix)
    s.hide()
    show(a.base.ParseConfirmDialog(reqs,w),'confirm'+suffix)
    show(a.base.ParseConfirmDialog(reqs,w,True),'confirmPrint'+suffix)
    show(a.base.PrintSearchDialog(w,w),'print'+suffix)
    show(a.base.PreviewDialog(w.rows[0].current,'黑色',w),'preview'+suffix)
    show(a.base.FixSearchDialog(w.rows[-1],w),'fix'+suffix)
    picker=show(a.workspace_ui.CardPicker(w,w.rows[0]),'picker'+suffix,close=False)
    choices=picker.choices
    assert choices.count() > 1 and not choices.item(0).icon().isNull(), '需本地 HX6002 黑色 39 号双卡和缩略图'

    def sample(row):
        choices.setCurrentRow(row)
        pump()
        return choices.viewport().grab(C.QRect(32, 25, 48, 54)).toImage()

    assert sample(0) == sample(1), '选中高亮改变了色卡'
    picker.hide()
    show(a.base.UiDialog(w,'确认复制','部分色卡有多个候选，请先核对。',detail='黑色 · 39',cancel='取消'),'message'+suffix)
    show(legacy_review.ReviewPanel(w,w.dd_records,a.APP_VERSION),'legacy'+suffix)
    show(a.FeedbackDialog(w),'feedback'+suffix)
    show(a.ContactAuthorDialog(w),'contact'+suffix)
    with patch.object(a.VideoHelpDialog,'_embed_player',lambda dlg:None):
        show(a.VideoHelpDialog(w),'video'+suffix)
    review=show(a.review2.ReviewDialog(w,w.dd_records,version=a.APP_VERSION),'review'+suffix,close=False)
    for i in range(review.tabs.count()):
        review.tabs.setCurrentIndex(i)
        snap(review,'review'+str(i)+suffix)
    review.hide()
    for tag,func in [('library',w.browse_library),('sort',w._show_sort)]:
        def capture(dialog):
            show(dialog,tag+suffix)
            return W.QDialog.Rejected
        with patch.object(W.QDialog,'exec',capture):func()
    w.edit_order()
    snap(w,'edit'+suffix)
    w._editing=False
    w._update_workspace()
w.hide()
assert not failures, failures
print('PASS',len(list(out.glob('*.png'))))

