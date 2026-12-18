# -*- coding: utf-8 -*-
"""V4.1 phase-1 static layout mock. This is a design preview, not a screenshot."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'V4.1' / 'V4.1_design_preview.png'
IMG_DIR = Path(r'C:\Users\admin\AppData\Local\标准色查询助手\dd_images')
IMAGES = [
    IMG_DIR / 't_Hkt23W8_2QBDBebYE2.png',
    IMG_DIR / 't_Hkt23W8_0W4Ck6WUaS.jpg',
    IMG_DIR / 't_Hkt23W8_0tghdiulG7.jpg',
    IMG_DIR / 't_Hkt23W8_0EKpPUB8xz.png',
]

W, H = 1600, 1000
C = {
    'bg': '#F4F5F7', 'panel': '#FFFFFF', 'border': '#DDE1E7', 'soft': '#EEF1F4',
    'text': '#161A22', 'muted': '#6B7280', 'faint': '#98A2B3',
    'blue': '#2563EB', 'blueSoft': '#EEF4FF', 'hover': '#F8F9FB',
    'green': '#14804A', 'greenSoft': '#ECFDF3',
    'amber': '#B45309', 'amberSoft': '#FFF7ED',
    'red': '#B42318', 'redSoft': '#FEF3F2',
    'head': '#FAFBFC', 'row': '#FFFFFF', 'sel': '#F9FAFB', 'grid': '#E8EBF0'
}
UI = 'C:/Windows/Fonts/msyh.ttc'
BOLD = 'C:/Windows/Fonts/msyhbd.ttc'
MONO = 'C:/Windows/Fonts/consola.ttf'
F = {k: ImageFont.truetype(UI, v) for k, v in {'9': 9, '10': 10, '11': 11, '12': 12, '13': 13, '14': 14, '15': 15, '16': 16}.items()}
FB = {k: ImageFont.truetype(BOLD, v) for k, v in {'9': 9, '10': 10, '11': 11, '12': 12, '13': 13, '14': 14, '15': 15, '16': 16}.items()}
FM = {k: ImageFont.truetype(MONO, v) for k, v in {'10': 10, '11': 11, '12': 12, '13': 13}.items()}

img = Image.new('RGB', (W, H), C['bg'])
d = ImageDraw.Draw(img)


def r(x, y, w, h, fill, rad=6, outline=None, width=1):
    d.rounded_rectangle([x, y, x + w, y + h], radius=rad, fill=fill,
                        outline=outline, width=width)


def txt(x, y, s, font, fill, anchor='la', maxw=None):
    if maxw:
        truncated = False
        while s and d.textlength(s, font=font) > maxw:
            s = s[:-1]
            truncated = True
        if truncated and s and s[-1:] not in '…':
            s += '…'
    d.text((x, y), s, font=font, fill=fill, anchor=anchor)


def check(cx, cy, on=True):
    r(cx - 7, cy - 7, 14, 14, C['blue'] if on else '#FFFFFF', 3,
      C['border'] if not on else None, 1)
    if on:
        d.line([cx - 3, cy, cx - 1, cy + 2], fill='#FFFFFF', width=1)
        d.line([cx - 1, cy + 2, cx + 3, cy - 3], fill='#FFFFFF', width=1)


def fit(path, x, y, w, h, bg='#F7F8FA'):
    im = Image.open(path).convert('RGB')
    im = ImageOps.contain(im, (w, h))
    px = x + (w - im.width) // 2
    py = y + (h - im.height) // 2
    d.rectangle([px, py, px + im.width, py + im.height], fill=bg)
    img.paste(im, (px, py))


# shell
d.rectangle([0, 0, W, H], fill=C['bg'])
r(0, 0, W, 56, C['panel'], 0)
d.line([0, 55, W, 55], fill=C['border'], width=1)

# topbar
r(16, 14, 28, 28, C['blue'], 7)
txt(30, 28, 'WF', FB['10'], '#FFFFFF', 'mm')
txt(52, 12, 'WF 标准色查询助手', FB['13'], C['text'])
txt(52, 31, 'Color Workspace', F['9'], C['faint'])
txt(430, 37, '标准色查询', FB['12'], C['blue'], 'lm')
d.line([430, 50, 500, 50], fill=C['blue'], width=2)
txt(536, 37, '异常审查', F['12'], C['muted'], 'lm')
r(602, 25, 52, 24, C['amberSoft'], 4)
txt(614, 37, '1,600', F['9'], C['amber'], 'lm')
r(930, 25, 92, 24, C['amberSoft'], 4)
txt(976, 37, 'V4 本地测试', F['9'], C['amber'], 'ma')
d.ellipse([1090, 26, 1096, 32], fill=C['green'])
txt(1102, 37, '钉钉已连接', F['10'], C['muted'], 'lm')
txt(1190, 37, '11,714 标准色', F['10'], C['muted'], 'lm')
txt(1296, 37, '13:53 同步', F['10'], C['faint'], 'lm')
r(1390, 15, 68, 26, C['panel'], 4, C['border'])
txt(1424, 28, '帮助', F['10'], C['muted'], 'ma')
r(1468, 15, 112, 26, C['blueSoft'], 4)
txt(1524, 28, '同步钉钉', FB['10'], C['blue'], 'ma')

# panels
d.rectangle([0, 56, 320, H - 75], fill=C['panel'])
d.line([319, 56, 319, H - 75], fill=C['border'], width=1)
d.rectangle([320, 56, 1210, H - 75], fill=C['panel'])
d.line([1209, 56, 1209, H - 75], fill=C['border'], width=1)
d.rectangle([1210, 56, 1600, H - 75], fill=C['panel'])

# left input
txt(16, 72, '色单输入', FB['13'], C['text'])
txt(88, 75, '4 条', F['10'], C['faint'])
for x in (267, 293):
    r(x, 69, 20, 20, C['panel'], 4, C['border'])
txt(277, 79, '↺', F['13'], C['muted'], 'mm')
txt(303, 79, '×', F['13'], C['muted'], 'mm')
r(16, 96, 288, 220, '#FFFFFF', 6, C['border'])
for i, y in enumerate([102, 134, 166, 198], 1):
    txt(28, y, str(i), F['9'], C['faint'], 'ma')
    d.line([44, y + 18, 298, y + 18], fill=C['soft'], width=1)
lines = [
    '黑色-["大身:中正纺织-99308-4/(黑色)"]',
    '鹅黄-["大身:佳润泰纺织-31018-9/(鹅黄)"]',
    '米色-["大身:瑞利纺织-RL062-92/(米色)"]',
    '卡其色-["大身:天壹-2/28S 高弹包芯纱-9547/(卡其色)"]',
]
for i, s in enumerate(lines):
    txt(48, 108 + i * 32, s, F['9'], C['text'], 'la', 238)
txt(16, 326, '填入示例', F['10'], C['blue'], 'la')
txt(73, 326, '清空', F['10'], C['muted'], 'la')
txt(278, 326, 'Ctrl + Enter 查找', F['9'], C['faint'], 'ra')
txt(16, 356, '查询设置', FB['13'], C['text'])
txt(68, 359, '严格模式', F['9'], C['faint'])
txt(302, 359, '⌄', F['14'], C['muted'], 'ra')
r(16, 382, 288, 36, C['panel'], 5, C['border'])
txt(28, 400, '全品类 · 只查测试表', F['11'], C['text'], 'lm')
txt(284, 400, '⌄', F['12'], C['muted'], 'mm')
for i, (label, on) in enumerate([('先确认色号', True), ('有印花', False), ('只查测试表', True)]):
    xx = 16 + i * 96
    check(xx + 7, 448, on)
    txt(xx + 19, 448, label, F['10'], C['text'], 'lm')
r(16, 470, 72, 26, C['panel'], 4, C['border'])
txt(52, 483, '包含共享盘', F['9'], C['muted'], 'ma')
r(92, 470, 72, 26, C['panel'], 4, C['border'])
txt(128, 483, '重建索引', F['9'], C['faint'], 'ma')
r(16, 506, 288, 38, C['blue'], 5)
txt(160, 525, '查找标准色', FB['12'], '#FFFFFF', 'ma')
txt(16, 552, '只查测试表；测试表没有时再手动放开兜底。', F['9'], C['faint'], 'la', 288)
r(16, 590, 288, 96, '#FBFCFD', 6, C['soft'])
txt(28, 602, '本批信息', FB['10'], C['text'])
txt(28, 622, '4 条 · 严格模式 · 每行最多 12 候选', F['9'], C['muted'], 'la', 260)
d.line([28, 640, 302, 640], fill=C['soft'], width=1)
txt(28, 650, 'Ctrl+Enter 查找（已有快捷键）', F['9'], C['muted'], 'la', 260)
txt(28, 672, '自动勾选只来自“精确”；待核对保持未选。', F['9'], C['amber'], 'la', 260)

# center header
txt(340, 72, '匹配结果', FB['14'], C['text'])
txt(406, 76, '4 / 4', F['10'], C['green'])
txt(448, 76, '候选记录 4', F['10'], C['muted'])
txt(514, 76, '已选 3 / 4', F['10'], C['muted'])
r(604, 68, 54, 20, C['blueSoft'], 10)
d.ellipse([611, 76, 615, 80], fill=C['blue'])
txt(619, 78, '全部 4', F['9'], C['blue'], 'lm')
for i, (label, n) in enumerate([('精确', 3), ('待核对', 1), ('缺失', 0)]):
    x = 666 + i * 74
    r(x, 68, 68, 20, C['panel'], 10, C['border'])
    txt(x + 9, 78, label, F['9'], C['muted'], 'lm')
    txt(x + 55, 78, str(n), F['9'], C['faint'], 'rm')
for i, label in enumerate(['全选', '取消全选', '只选高置信']):
    txt(895 + i * 66, 78, label, F['9'], C['muted'], 'lm')

# table header
d.rectangle([340, 108, 1210, 142], fill=C['head'])
d.line([340, 142, 1210, 142], fill=C['border'], width=1)
cols = [(340, 32, '□'), (372, 32, '#'), (404, 60, '预览'),
        (464, 546, '色单 / 面料 / 来源'), (1010, 82, '标准色号'), (1092, 118, '状态')]
for x, w, s in cols:
    if s == '□':
        continue
    if s == '#':
        txt(x + w / 2, 128, s, F['10'], C['faint'], 'ma')
    else:
        txt(x + 10, 128, s, F['10'], C['muted'], 'lm')
    if x + w < 1208:
        d.line([x + w, 108, x + w, 142], fill=C['grid'], width=1)

row_y = [142, 206, 270, 334]
data = [
    ('01', '大身 · 黑色', '品名 99308 · 中正纺织 · 钉钉', '4', '精确', '12 候选', True, 'green'),
    ('02', '大身 · 鹅黄', '品名 31018 · 佳润泰纺织 · 钉钉', '9', '精确', '12 候选', True, 'green'),
    ('03', '大身 · 米色', '品名 RL062 · 瑞利纺织 · 钉钉', '92', '精确', '12 候选', True, 'green'),
    ('04', '大身 · 卡其色', '品名 2/28S 高弹包芯纱 · 天壹毛纺', '9547', '待核对', '12 候选', False, 'amber'),
]
for i, (no, title, sub, code, status, cand, auto, tone) in enumerate(data):
    y = row_y[i]
    d.rectangle([340, y, 1210, y + 64], fill=C['sel'] if i == 3 else C['row'])
    d.line([340, y + 63, 1210, y + 63], fill=C['soft'], width=1)
    if i == 3:
        d.rectangle([340, y, 343, y + 64], fill=C['blue'])
    check(357, y + 32, auto)
    txt(388, y + 38, no, F['9'], C['faint'], 'mm')
    r(404, y + 6, 52, 52, '#F7F8FA', 4)
    fit(IMAGES[i], 408, y + 7, 40, 50)
    txt(464, y + 13, title, FB['12'], C['text'], 'la', 520)
    txt(464, y + 37, sub, F['9'], C['muted'], 'la', 520)
    code_bg = C['greenSoft'] if tone == 'green' else C['amberSoft']
    code_fg = C['green'] if tone == 'green' else C['amber']
    r(1010, y + 20, 74, 24, code_bg, 4)
    txt(1047, y + 32, code, FM['11'], code_fg, 'ma')
    sw = 72 if status == '精确' else 78
    r(1096, y + 11, sw, 22, C['greenSoft'] if tone == 'green' else C['amberSoft'], 11)
    d.ellipse([1105, y + 18, 1109, y + 22], fill=C['green'] if tone == 'green' else C['amber'])
    txt(1113, y + 22, status, FB['9'], C['green'] if tone == 'green' else C['amber'], 'lm')
    txt(1098, y + 43, cand, F['9'], C['faint'], 'lm')

txt(340, 420, '当前批次共 4 条；每个结果只展示首选候选，展开后查看全部 12 条。', F['9'], C['faint'], 'la', 830)

# detail
txt(1226, 72, '记录详情  #04', FB['13'], C['text'])
txt(1468, 75, '改条件', F['10'], C['blue'], 'lm')
txt(1578, 75, '×', F['15'], C['muted'], 'mm')
r(1226, 96, 358, 280, '#F7F8FA', 6, C['soft'])
fit(IMAGES[3], 1229, 99, 352, 274, '#F7F8FA')
txt(1226, 390, '大身 · 卡其色', FB['16'], C['text'])
txt(1226, 416, '9547 · 天壹毛纺', F['10'], C['muted'])
r(1226, 438, 66, 22, C['amberSoft'], 11)
d.ellipse([1234, 445, 1238, 449], fill=C['amber'])
txt(1242, 449, '待核对', FB['9'], C['amber'], 'lm')
txt(1300, 449, '颜色字段缺失', F['9'], C['amber'], 'lm')
txt(1226, 474, '匹配证据', FB['10'], C['text'])
d.line([1226, 492, 1584, 492], fill=C['soft'], width=1)
evidence = [
    ('厂家', '天壹毛纺', '一致', True),
    ('面料', '2/28S 高弹包芯纱', '一致', True),
    ('标准色号', '9547', '一致', True),
    ('颜色', '—', '缺失', False),
]
for i, (k, v, s, ok) in enumerate(evidence):
    y = 504 + i * 28
    txt(1226, y, k, F['9'], C['faint'], 'lm')
    txt(1300, y, v, F['10'], C['text'], 'lm')
    if ok:
        d.ellipse([1542, y - 4, 1550, y + 4], fill=C['greenSoft'])
        txt(1546, y, '✓', F['9'], C['green'], 'mm')
        txt(1564, y, s, F['9'], C['green'], 'lm')
    else:
        d.ellipse([1542, y - 4, 1550, y + 4], fill=C['amberSoft'])
        txt(1546, y, '!', F['9'], C['amber'], 'mm')
        txt(1564, y, s, F['9'], C['amber'], 'lm')
d.line([1226, 622, 1584, 622], fill=C['soft'], width=1)
txt(1226, 634, '候选记录', FB['10'], C['text'])
txt(1548, 634, '12', F['9'], C['faint'], 'rm')
r(1226, 652, 358, 78, '#FBFCFD', 6, C['soft'])
fit(IMAGES[3], 1234, 658, 40, 66, '#F7F8FA')
txt(1284, 664, '首选候选', FB['9'], C['text'])
txt(1284, 682, '9547 · 天壹毛纺', F['9'], C['muted'])
txt(1284, 698, '厂家 / 面料 / 色号一致，颜色缺失', F['9'], C['amber'], 'la', 290)
r(1226, 738, 358, 30, C['panel'], 4, C['border'])
txt(1405, 753, '展开全部 12 个候选', FB['10'], C['blue'], 'ma')
txt(1226, 778, '未勾选不会进入复制；人工确认后再选择。', F['9'], C['faint'], 'la', 358)

# footer
d.rectangle([0, 925, W, 975], fill=C['panel'])
d.line([0, 925, W, 925], fill=C['border'], width=1)
txt(16, 950, '保存到', F['10'], C['muted'], 'lm')
r(70, 936, 1040, 30, '#FFFFFF', 4, C['border'])
txt(82, 951, r'E:\WF工作内容\标准色导出\2026-12-18', F['10'], C['text'], 'lm', 1000)
r(1122, 936, 52, 30, C['panel'], 4, C['border'])
txt(1148, 951, '更改', F['9'], C['muted'], 'ma')
txt(1184, 951, '清单 CSV', F['9'], C['muted'], 'lm')
r(1316, 936, 150, 30, C['blue'], 4)
txt(1391, 951, '复制已选 3', FB['10'], '#FFFFFF', 'ma')

# status
d.rectangle([0, 975, W, 1000], fill=C['head'])
txt(16, 988, '4 条 · 候选记录 4 · 精确 3 · 待核对 1 · 已选 3 / 4', F['9'], C['muted'], 'lm')
txt(1120, 988, '图片下载 点此检测', F['9'], C['muted'], 'lm')
txt(1272, 988, '只读复制 · 源文件不改动', F['9'], C['faint'], 'lm')
r(1430, 980, 154, 16, '#F3F5F9', 3)
txt(1507, 988, 'V4.1 DESIGN PREVIEW', F['9'], C['faint'], 'ma')
r(16, 985, 210, 13, '#FFF7ED', 3)
txt(22, 991, '设计示意 · 非真实软件截图', F['9'], C['amber'], 'lm')

img.save(OUT, quality=95)
print(OUT, img.size)
