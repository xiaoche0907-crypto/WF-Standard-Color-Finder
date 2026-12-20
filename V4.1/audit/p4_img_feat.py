"""探测 dd 缩略图里「标准色卡」与「产品成图」的像素特征分布。
只用 QImage 采样统计：主色簇占比 p、量化颜色桶数 n、边缘留白率 w。
目的：给用户模式缩略图一个安全判据，产品图不得冒充标准色。
"""
import os, sys, json, random
sys.path.insert(0, r'E:\标准色查找器\new-chat\标准色助手\源码')
APP = os.environ['LOCALAPPDATA']
IDX = os.path.join(APP, '标准色查询助手', 'dd_index.json')

from PySide6 import QtGui, QtCore
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])

recs = json.load(open(IDX, encoding='utf-8')).get('records') or []
std = [r for r in recs if r.get('is_std') and r.get('thumb') and os.path.exists(r['thumb'])]
random.seed(7)
sample = random.sample(std, min(400, len(std)))


def feat(path):
    img = QtGui.QImage(path)
    if img.isNull():
        return None
    img = img.scaled(48, 48, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
    buckets = {}
    keep = 0
    white = 0
    tot = 48 * 48
    for y in range(48):
        for x in range(48):
            c = img.pixelColor(x, y)
            r, g, b = c.red(), c.green(), c.blue()
            if r > 235 and g > 235 and b > 235:
                white += 1
                continue
            if r < 18 and g < 18 and b < 18:
                continue
            keep += 1
            k = (r // 24, g // 24, b // 24)
            buckets[k] = buckets.get(k, 0) + 1
    if keep == 0:
        return (0.0, 0, white / tot)
    p = max(buckets.values()) / keep
    return (round(p, 3), len(buckets), round(white / tot, 3))


rows = []
for r in sample:
    f = feat(r['thumb'])
    if f:
        rows.append((f[0], f[1], f[2], r.get('fname', ''), r['thumb']))
rows.sort()
print('n =', len(rows))
print('p 分位:', [rows[int(len(rows) * q)][0] for q in (0.05, 0.25, 0.5, 0.75, 0.95)])
print('桶数分位:', [rows[int(len(rows) * q)][1] for q in (0.05, 0.25, 0.5, 0.75, 0.95)])
print('--- 主色占比最低 12 张（疑似产品图）---')
for p, n, w, fname, t in rows[:12]:
    print(f'p={p} n={n} w={w} {fname[:40]} | {t}')
print('--- 主色占比最高 8 张（疑似色卡）---')
for p, n, w, fname, t in rows[-8:]:
    print(f'p={p} n={n} w={w} {fname[:40]} | {t}')
json.dump([{'p': p, 'n': n, 'w': w, 'fname': f, 'thumb': t} for p, n, w, f, t in rows],
          open(r'E:\标准色查找器\new-chat\标准色助手\V4.1\audit\p4_img_feat.json', 'w'),
          ensure_ascii=False, indent=1)
