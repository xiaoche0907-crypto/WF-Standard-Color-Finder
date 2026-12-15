# -*- coding: utf-8 -*-
"""占位图防线回归：钉钉新版“暂无权限访问”图必须被识别，且不能进目标目录。"""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '源码'))
import core
import dd

HERE = os.path.dirname(os.path.abspath(__file__))
PH = os.path.join(HERE, '样本_钉钉占位图_17918.jpg')
DST = r'C:\Users\admin\AppData\Local\Temp\v2_placeholder_guard'


def main():
    data = open(PH, 'rb').read()
    assert len(data) == 17918
    assert dd.is_placeholder(data), '新版 400×307 占位图未识别'
    assert dd.is_placeholder_file(PH)

    # 不同 URL 返回同一张占位图：审计应同时拦下两条
    shutil.rmtree(DST, ignore_errors=True)
    os.makedirs(DST)
    a = os.path.join(DST, 'a.jpg')
    b = os.path.join(DST, 'b.jpg')
    shutil.copy(PH, a)
    shutil.copy(PH, b)
    items = [{'path': a, 'url': 'https://a', 'fname': 'a.jpg'},
             {'path': b, 'url': 'https://b', 'fname': 'b.jpg'}]
    bad = dd.audit_placeholder_items(items)
    assert len(bad) == 2, bad
    assert all('占位图' in reason for _, reason in bad)

    # 复制层也要兜底，即使绕过 UI 直接调 core，也不能写出占位图
    probe = os.path.join(DST, 'probe.jpg')
    shutil.copy(PH, probe)
    try:
        core.copy_selected([(1, '测试', {'path': probe, 'fname': 'probe.jpg',
                                         'folder': '测试'})], DST)
        raise AssertionError('core.copy_selected 未拦截占位图')
    except RuntimeError as e:
        assert '占位图' in str(e), str(e)
    assert not [f for f in os.listdir(DST) if 'probe' in f and f != 'probe.jpg']
    print('PLACEHOLDER_GUARD_TEST PASS')


if __name__ == '__main__':
    main()
