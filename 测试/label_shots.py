# -*- coding: utf-8 -*-
"""给真实界面截图加中文操作标签（不只是序号），并生成讲解视频素材。"""
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'
SHOT = os.path.join(ROOT, '测试')
FONT = r'C:\Windows\Fonts\msyh.ttc'
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
BLUE = (49, 93, 231, 255)
NAVY = (0, 20, 89, 255)


def text_size(draw, text, font):
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def label(draw, xy, text, width=None, arrow=None, color=BLUE):
    x, y = xy
    font = ImageFont.truetype(FONT_BD, 20)
    tw, th = text_size(draw, text, font)
    w = max(width or 0, tw + 26)
    h = 36
    draw.rounded_rectangle((x, y, x + w, y + h), radius=8,
                           fill=(255, 255, 255, 238), outline=color, width=2)
    draw.text((x + 13, y + 7), text, font=font, fill=NAVY)
    if arrow:
        ax, ay = arrow
        sx, sy = x + w // 2, y + h
        draw.line((sx, sy, ax, ay), fill=color, width=3)
        draw.polygon([(ax, ay), (ax - 8, ay - 13), (ax + 8, ay - 13)], fill=color)
    return x + w


def add_labels(src, dst, boxes):
    im = Image.open(src).convert('RGBA')
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for item in boxes:
        label(d, item[0], item[1], width=item[2] if len(item) > 2 else None,
              arrow=item[3] if len(item) > 3 else None)
    Image.alpha_composite(im, ov).convert('RGB').save(dst, quality=95)


# 主流程：标准截图
add_labels(
    os.path.join(SHOT, 'v3824_one.png'),
    os.path.join(SHOT, 'guide_main_labelled.png'),
    [
        ((8, 65), '① 粘贴整张色单'),
        ((8, 500), '② 查询范围：先选品类', 230, (65, 590)),
        ((8, 650), '③ 点「查找标准色」', 190, (70, 700)),
        ((1450, 65), '④ 核对绿色「标准色」', 215),
        ((1450, 835), '⑤ 复制已选', 150, (1740, 915)),
    ],
)

# 品类批量：同一界面，标签更明确
add_labels(
    os.path.join(SHOT, 'guide_category_batch.png'),
    os.path.join(SHOT, 'guide_category_labelled.png'),
    [
        ((8, 65), '① 粘贴整张色单'),
        ((8, 500), '② 选品类：10-牛仔', 210, (65, 590)),
        ((8, 650), '③ 点「查找标准色」', 190, (70, 700)),
        ((1450, 65), '④ 只看该品类结果', 195),
        ((1450, 835), '⑤ 复制已选', 150, (1740, 915)),
    ],
)

# 启动检查：只标三个容易漏看的位置
add_labels(
    os.path.join(SHOT, 'v3824_installed.png'),
    os.path.join(SHOT, 'startup_labelled.png'),
    [
        ((390, 590), '「只查测试表」已勾选', 200, (195, 620)),
        ((1450, 835), '图片下载正常', 150),
        ((8, 835), '保存目录：当前项目', 200),
    ],
)
print('labelled screenshots ready')
