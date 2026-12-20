# -*- coding: utf-8 -*-
"""V3.8.25 品类页截图标签：强调选品类后只查该品类、只查测试表自动取消。"""
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'
SHOT = os.path.join(ROOT, '测试')
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
BLUE = (49, 93, 231, 255)
NAVY = (0, 20, 89, 255)


def text_size(draw, text, font):
    b = draw.textbbox((0, 0), text, font=font)
    return b[2] - b[0], b[3] - b[1]


def label(draw, xy, text, width=None, arrow=None):
    x, y = xy
    font = ImageFont.truetype(FONT_BD, 20)
    tw, th = text_size(draw, text, font)
    w = max(width or 0, tw + 26)
    h = 36
    draw.rounded_rectangle((x, y, x + w, y + h), radius=8,
                           fill=(255, 255, 255, 238), outline=BLUE, width=2)
    draw.text((x + 13, y + 7), text, font=font, fill=NAVY)
    if arrow:
        ax, ay = arrow
        sx, sy = x + w // 2, y + h
        draw.line((sx, sy, ax, ay), fill=BLUE, width=3)
        draw.polygon([(ax, ay), (ax - 8, ay - 13), (ax + 8, ay - 13)], fill=BLUE)


src = os.path.join(SHOT, 'v3825_category_hint.png')
dst = os.path.join(SHOT, 'guide_category_v3825_labelled.png')
im = Image.open(src).convert('RGBA')
ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
d = ImageDraw.Draw(ov)
label(d, (8, 65), '① 粘贴整张色单')
label(d, (390, 500), '② 选品类：10-牛仔（自动取消只查测试表）', 330, (205, 545))
label(d, (390, 615), '③ 点「查找标准色」', 190, (195, 760))
label(d, (1210, 380), '④ 只看该品类结果', 200, (1095, 415))
label(d, (1210, 815), '⑤ 复制已选', 150, (1450, 900))
Image.alpha_composite(im, ov).convert('RGB').save(dst, quality=95)
print(dst)
