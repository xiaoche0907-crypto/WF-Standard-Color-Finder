# -*- coding: utf-8 -*-
"""导出命名回归：必须按用户色单输入里的颜色/厂家/面料/色号命名。"""
import os, sys, tempfile, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import core

LINE = '黑色撞白色-["大身:杰盛毛纱-2/28S 高弹包芯纱-E660(WF001)/(黑色撞白色)", "口袋:杰盛毛纱-2/28S 高弹包芯纱-E660(WF001)/(白色)"]'
req = core.parse_requests(LINE)[0]
name = core.export_name_for_request(req)
print('name=', name)
assert name.startswith('黑色撞白色-'), name
assert '杰盛毛纱' in name, name
assert 'E660' in name, name
assert '/' not in name, name
assert ':' not in name and '"' not in name, name

# 用一张真实 JPG 走完复制流程，确认落盘文件名和清单一致
tmp = Path(tempfile.mkdtemp(prefix='wf_name_'))
try:
    from PIL import Image
    src = tmp / 'src.jpg'
    im = Image.new('RGB', (320, 320), (20, 20, 20))
    for x in range(0, 320, 8):
        for y in range(0, 320, 8):
            im.putpixel((x, y), (200, 120, 60))
    im.save(src, quality=92)
    out = tmp / 'out'
    rec = {'path': str(src), 'fname': 'E660.png', 'folder': '测试', 'src': 'local'}
    rows = core.copy_selected([(1, req.color, rec, name)], str(out), make_manifest=True, filename_mode='color')
    files = [p.name for p in out.iterdir() if p.suffix.lower() == '.jpg']
    print('files=', files)
    assert len(files) == 1 and files[0].startswith('黑色撞白色-杰盛毛纱-'), files
    assert rows[0][4] == files[0], rows
    print('OK')
finally:
    shutil.rmtree(tmp, ignore_errors=True)
