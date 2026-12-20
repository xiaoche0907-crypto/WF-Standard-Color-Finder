# -*- coding: utf-8 -*-
"""生成 V3.8.25 的 30 秒重点版视频素材：4 张幻灯片 + 短旁白。"""
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'
SHOT = os.path.join(ROOT, '测试')
OUT = os.path.join(ROOT, '视频讲解_V3.8.25_30s')
os.makedirs(os.path.join(OUT, 'slides'), exist_ok=True)
os.makedirs(os.path.join(OUT, 'voice'), exist_ok=True)

W, H = 1920, 1080
NAVY = (0, 20, 89)
BLUE = (49, 93, 231)
GREEN = (17, 133, 88)
MUTED = (100, 106, 120)
BG = (247, 248, 250)
WHITE = (255, 255, 255)
LIGHT_BLUE = (235, 241, 255)
FONT = r'C:\Windows\Fonts\msyh.ttc'
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'


def f(size, bold=False):
    return ImageFont.truetype(FONT_BD if bold else FONT, size)


def text(d, xy, s, size=24, color=NAVY, bold=False, anchor=None):
    d.text(xy, s, font=f(size, bold), fill=color, anchor=anchor)


def header(d, section, page):
    d.rounded_rectangle((48, 30, 92, 74), 9, fill=BLUE)
    text(d, (70, 52), 'W', 28, WHITE, True, anchor='mm')
    text(d, (108, 34), '沃芙 · 标准色查询助手', 18, NAVY, True)
    text(d, (108, 58), 'V3.8.25 · 30 秒重点版', 13, MUTED)
    text(d, (1872, 34), section, 14, MUTED, anchor='ra')
    d.line((48, 88, 1872, 88), fill=(226, 230, 238), width=1)
    text(d, (1872, 1024), f'{page:02d} / 04', 13, MUTED, anchor='ra')


def footer(d):
    d.line((48, 1018, 1872, 1018), fill=(226, 230, 238), width=1)
    text(d, (48, 1025), 'WF沃芙 · 标准色查询助手 · 使用说明 V3.8.25', 13, MUTED)


def paste_crop(im, name, box, xy, size, border=True):
    pic = Image.open(os.path.join(SHOT, name)).convert('RGB').crop(box)
    pic = pic.resize(size, Image.LANCZOS)
    im.paste(pic, xy)
    if border:
        ImageDraw.Draw(im).rectangle((xy[0] - 1, xy[1] - 1, xy[0] + size[0], xy[1] + size[1]),
                                     outline=(210, 216, 228), width=1)


def pill(d, xy, s, size=18, fill=BLUE, color=WHITE, padx=16, pady=8):
    font = f(size, True)
    box = d.textbbox((0, 0), s, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    d.rounded_rectangle((xy[0], xy[1], xy[0] + w + padx * 2, xy[1] + h + pady * 2), 7, fill=fill)
    text(d, (xy[0] + padx, xy[1] + pady - 2), s, size, color, True)


# ---------- 01 封面 ----------
im = Image.new('RGB', (W, H), (8, 16, 34))
d = ImageDraw.Draw(im)
d.rectangle((0, 0, 20, H), fill=BLUE)
d.rectangle((20, 0, 29, H), fill=(27, 43, 86))
d.ellipse((1520, -340, 2340, 480), fill=(20, 35, 72))
d.ellipse((1650, 690, 2290, 1330), fill=(11, 25, 54))
text(d, (86, 112), 'WF沃芙 · V3.8.25', 22, (160, 190, 255), True)
text(d, (86, 176), '30 秒', 118, WHITE, True)
text(d, (86, 315), '讲完标准色查询', 76, WHITE, True)
text(d, (90, 420), '只讲真实操作里最容易错的地方', 28, (190, 205, 235))
d.rounded_rectangle((90, 492, 330, 546), 8, fill=BLUE)
text(d, (210, 519), '五步：贴 → 选 → 查 → 看 → 复制', 17, WHITE, True, anchor='mm')
# 右侧五步清单，让封面不空
d.rounded_rectangle((1180, 120, 1840, 900), 18, fill=(14, 27, 54), outline=(43, 62, 106), width=1)
text(d, (1216, 150), '30 秒只记五步', 26, (160, 190, 255), True)
cover_steps = [('1', '贴整张', '一行一条，别拆行'), ('2', '选品类', '10-牛仔等'), ('3', '点查找', 'Ctrl+Enter'), ('4', '看绿色', '标准色才复制'), ('5', '复制', '复制已选 N')]
for i, (n, t, s) in enumerate(cover_steps):
    yy = 205 + i * 132
    d.ellipse((1216, yy, 1268, yy + 52), fill=BLUE)
    text(d, (1242, yy + 26), n, 18, WHITE, True, anchor='mm')
    text(d, (1290, yy + 2), t, 25, WHITE, True)
    text(d, (1290, yy + 38), s, 16, (160, 178, 210))
text(d, (1872, 1024), 'WF沃芙 · 使用说明 V3.8.25', 13, (120, 138, 170), anchor='ra')
im.save(os.path.join(OUT, 'slides', '01_cover.png'))

# ---------- 02 打开先检查两处 ----------
im = Image.new('RGB', (W, H), BG)
d = ImageDraw.Draw(im)
header(d, '一、打开软件', 2)
text(d, (48, 108), '打开先看这两处', 44, NAVY, True)
text(d, (50, 166), '默认已经勾好，不需要每次手动补', 22, MUTED)
paste_crop(im, 'v3824_installed.png', (8, 570, 430, 930), (76, 244), (650, 660))
pill(d, (76, 206), '真实启动界面', 16)
# right cards
d.rounded_rectangle((790, 236, 1844, 400), 14, fill=WHITE, outline=(220, 226, 238), width=1)
d.ellipse((816, 264, 880, 328), fill=BLUE)
text(d, (848, 296), '1', 22, WHITE, True, anchor='mm')
text(d, (908, 256), '只查测试表：默认已勾选', 30, NAVY, True)
text(d, (908, 306), '没勾会跨表；正常启动不用手点', 20, MUTED)
d.rounded_rectangle((790, 428, 1844, 592), 14, fill=WHITE, outline=(220, 226, 238), width=1)
d.ellipse((816, 456, 880, 520), fill=BLUE)
text(d, (848, 488), '2', 22, WHITE, True, anchor='mm')
text(d, (908, 448), '保存目录：指向当前项目', 30, NAVY, True)
text(d, (908, 498), '复制落盘前，先确认目录不是空/旧目录', 20, MUTED)
d.rounded_rectangle((790, 620, 1844, 742), 14, fill=LIGHT_BLUE)
text(d, (814, 644), '顺便看：底部「图片下载正常」为绿色', 21, NAVY, True)
text(d, (814, 684), '正常后再查，避免把下载失败当成查不到', 18, MUTED)
text(d, (790, 800), '这三处不看，后面复制和判断都会跟着错。', 20, MUTED)
footer(d)
im.save(os.path.join(OUT, 'slides', '02_startup.png'))

# ---------- 03 批量查一个品类 ----------
im = Image.new('RGB', (W, H), BG)
d = ImageDraw.Draw(im)
header(d, '二、按品类批量查', 3)
text(d, (48, 108), '批量查一个品类：选品类是第一步', 42, NAVY, True)
text(d, (50, 164), '不是一条条查，也不是只看测试表', 22, MUTED)
paste_crop(im, 'v3825_category_hint.png', (8, 470, 430, 930), (70, 230), (600, 657))
pill(d, (70, 192), '选「10-牛仔」后的真实界面', 16)
rows = [
    ('1', '选品类', '查询范围 → 10-牛仔', BLUE),
    ('2', '自动取消', '只查测试表被灰掉', (207, 106, 24)),
    ('3', '贴整张', '一次贴完整色单', NAVY),
    ('4', '点查找', 'Ctrl+Enter / 查找标准色', BLUE),
]
y = 220
for n, t, sub, color in rows:
    d.rounded_rectangle((735, y, 1848, y + 128), 13, fill=WHITE, outline=(220, 226, 238), width=1)
    d.ellipse((760, y + 38, 814, y + 92), fill=color)
    text(d, (787, y + 65), n, 19, WHITE, True, anchor='mm')
    text(d, (838, y + 24), t, 28, NAVY, True)
    text(d, (838, y + 68), sub, 19, MUTED)
    y += 150
d.rounded_rectangle((735, 830, 1848, 930), 13, fill=(235, 246, 240))
text(d, (758, 850), '只认绿色「标准色」；蓝色只是当前品类里的最近色，不是标准卡。', 17, (20, 92, 60), True)
footer(d)
im.save(os.path.join(OUT, 'slides', '03_category.png'))

# ---------- 04 复制只看按钮 ----------
im = Image.new('RGB', (W, H), BG)
d = ImageDraw.Draw(im)
header(d, '三、结果与复制', 4)
text(d, (48, 108), '复制前只看按钮：数字不是勾选行数', 42, NAVY, True)
text(d, (50, 164), '有绿色标准色才复制；没有就留空回查', 22, MUTED)
# result crop（绿色标准色行）
paste_crop(im, 'v3825_category_hint.png', (380, 345, 1370, 470), (70, 220), (1200, 171))
text(d, (70, 402), '结果行：绿色「标准色」才是标准卡', 17, MUTED)
# 中间核心数字卡，避免大片空白
d.rounded_rectangle((70, 430, 1848, 585), 14, fill=(238, 243, 255), outline=(204, 216, 244), width=1)
text(d, (102, 452), '按钮上的 N', 22, BLUE, True)
text(d, (102, 488), 'N = 当前可复制图片数', 34, NAVY, True)
text(d, (102, 540), '不是勾选行数，也不是色单行数', 18, MUTED)
# copy crop
paste_crop(im, 'v3825_category_hint.png', (1300, 860, 1843, 940), (70, 635), (1200, 155))
text(d, (70, 806), '按钮上的 N = 可复制图片数，不是勾选条数', 17, MUTED)
# right cards
d.rounded_rectangle((70, 840, 1848, 962), 14, fill=LIGHT_BLUE)
text(d, (96, 860), '勾选有绿色标准色的行 → 点「复制已选 N」', 24, NAVY, True)
text(d, (96, 902), '文件名沿用色单原文；无图行自动跳过，不会硬造图。', 18, MUTED)
footer(d)
im.save(os.path.join(OUT, 'slides', '04_copy.png'))

# ---------- 旁白 ----------
narr = {
    '01': '三十秒五步：贴整张、选品类、点查找、看绿色、复制。',
    '02': '打开先看两处：只查测试表默认已勾；保存目录指向当前项目。',
    '03': '批量查品类：选十号牛仔，只查测试表自动灰掉；整张色单贴左侧，点查找；只认绿色标准色。',
    '04': '复制前看按钮：勾绿色行，点复制已选；数字是可复制图片数。',
}
for k, v in narr.items():
    with open(os.path.join(OUT, 'voice', f'{k}.txt'), 'w', encoding='utf-8') as fh:
        fh.write(v)
print(OUT)
