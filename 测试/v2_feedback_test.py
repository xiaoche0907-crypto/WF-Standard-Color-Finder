# -*- coding: utf-8 -*-
"""V2 反馈暂存与图片下载状态回归。"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '源码'))
from PySide6 import QtWidgets
import app_qt as base
import app_qt_v2 as v2


def main():
    app = QtWidgets.QApplication(sys.argv)
    base.force_light(app)
    app.setStyleSheet(base.QSS + v2.V2_QSS)

    tmp = tempfile.mkdtemp(prefix='v2_feedback_')
    path = os.path.join(tmp, 'feedback.jsonl')
    old = v2.FEEDBACK_FILE
    v2.FEEDBACK_FILE = path
    try:
        w = v2.MainWindow()
        w.resize(1500, 940)
        w.show()
        app.processEvents()

        # 四种下载状态都必须能正确落到状态栏提示
        for state, text in (
                ('ok', '图片下载正常'),
                ('no_cookie', '图片下载需登录'),
                ('login', '图片下载登录失效'),
                ('throttle', '图片下载被挡'),
                ('checking', '图片下载：检查中…')):
            w.set_download_state(state)
            assert w.download_chip.text() == text, (state, w.download_chip.text())
            assert w.download_chip.toolTip()

        dlg = v2.FeedbackDialog(w, {'分类': '全品 · 先查测试表', '结果条数': 18})
        dlg.type_combo.setCurrentText('优化建议')
        dlg.sat_combo.setCurrentIndex(4)
        dlg.editor.setPlainText('复制完成后的弹窗希望增加“直接打开文件夹”快捷入口。')
        dlg.contact.setText('测试用户')
        dlg.on_save()
        assert dlg.record is not None
        assert dlg.result() == QtWidgets.QDialog.Accepted

        items = v2.load_feedback(path)
        assert len(items) == 1, len(items)
        rec = items[0]
        assert rec['type'] == '优化建议'
        assert rec['satisfaction'] == '4'
        assert rec['status'] == '待同步'
        assert rec['table_record_id'] == ''
        assert rec['context']['结果条数'] == 18
        assert rec['app_version'] == 'V2'
        assert rec['feedback_id']
        assert os.path.getsize(path) > 0

        raw = open(path, encoding='utf-8').read().strip()
        assert json.loads(raw)['contact'] == '测试用户'

        print('V2_FEEDBACK_TEST PASS')
        print('feedback=1 states=5 path=%s' % path)
        w.close()
    finally:
        v2.FEEDBACK_FILE = old
    app.quit()


if __name__ == '__main__':
    main()
