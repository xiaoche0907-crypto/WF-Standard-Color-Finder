# -*- coding: utf-8 -*-
"""V3.8.27 两页图文说明：只查测试表、贴色单、只认绿色、复制。"""
import os
from PIL import Image, ImageDraw, ImageFont
import fitz

ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'
FRAMES = os.path.join(ROOT, '视频讲解_V3.8.27_过程版', 'frames')
OUT = os.path.join(ROOT, '使用说明_V3.8.27.pdf')
W, H = 1240, 1754
FONT = r'C:\Windows\Fonts\msyh.ttc'
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
NAVY = (0, 20, 89)
BLUE = (49, 93, 231)
GREEN = (17, 133, 88)
MUTED = (100, 106, 120)

def f(s, bold=False): return ImageFont.truetype(FONT_BD if bold else FONT, s)

def blank():
    im = Image.new('RGB', (W, H), 'white')
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 12), fill=BLUE)
    d.text((70, 50), 'WF沃芙 · 标准色查询助手', font=f(24, True), fill=NAVY)
    d.text((1170, 52), 'V3.8.27', font=f(22, True), fill=BLUE, anchor='ra')
    d.line((70, 104, 1170, 104), fill=(225, 230, 240), width=2)
    return im, d

def title(d, s, sub):
    d.text((70, 130), s, font=f(52, True), fill=NAVY)
    d.text((72, 204), sub, font=f(22), fill=MUTED)

def bullets(d, y, items):
    for n, t, s in items:
        d.ellipse((74, y, 124, y + 50), fill=BLUE)
        d.text((99, y + 25), str(n), font=f(22, True), fill='white', anchor='mm')
        d.text((146, y), t, font=f(29, True), fill=NAVY)
        d.text((146, y + 38), s, font=f(21), fill=MUTED)
        y += 92
    return y

def put_image(im, path, y, width=1100, crop=None):
    pic = Image.open(path).convert('RGB')
    if crop:
        pic = pic.crop(crop)
    ratio = width / pic.width
    pic = pic.resize((width, int(pic.height * ratio)), Image.LANCZOS)
    x = (W - width) // 2
    im.paste(pic, (x, y))
    ImageDraw.Draw(im).rectangle((x - 1, y - 1, x + width, y + pic.height), outline=(210, 216, 228), width=1)
    return y + pic.height

# page 1
im, d = blank()
title(d, '先查测试表：整张色单一次贴完', '默认勾选「只查测试表」；正常不跨表，不拿其他分表顶替。')
y = 285
bullets(d, y, [
    (1, '打开先看勾选', '「只查测试表」默认已勾；没勾就不是日常状态。'),
    (2, '整张色单贴左侧', '一行一条，厂家 + 面料品名 + 色号原样保留。'),
    (3, '点「查找标准色」', 'Ctrl+Enter；勾了「先确认色号」，核对后点确认。'),
])
end = put_image(im, os.path.join(FRAMES, '03_all_lines.png'), 590, 1100)
d.rounded_rectangle((70, end + 24, 1170, end + 104), 10, fill=(235, 241, 255))
d.text((94, end + 42), '不要只贴一个色号；也不要先选品类再被“兜底范围”带跑。', font=f(20, True), fill=NAVY)
d.text((70, 1710), 'WF沃芙 · 使用说明 V3.8.27 · 1/2', font=f(15), fill=MUTED)
im.save(os.path.join(ROOT, '测试', 'guide_v3826_1.png'))

# page 2
im, d = blank()
title(d, '结果只认绿色；查不到才放开兜底', '绿色「标准色」才是标准卡；蓝色只是最近色，不能替代。')
y = 270
bullets(d, y, [
    (1, '看类型列', '绿色「标准色」才可用；蓝色 / 同色号异款不要拿。'),
    (2, '勾绿色行', '勾选有绿色标准色的行，底部按钮会显示 N。'),
    (3, '复制已选 N', 'N 是可复制图片数，不是勾选行数，也不是色单行数。'),
])
end = put_image(im, os.path.join(FRAMES, '07_results.png'), 520, 1100)
d.rounded_rectangle((70, end + 24, 1170, end + 136), 10, fill=(235, 246, 240))
d.text((94, end + 40), '测试表确实没有这张卡，才取消「只查测试表」；', font=f(21, True), fill=(20, 92, 60))
d.text((94, end + 74), '放开后仍然先查测试表，测不到才回查其他分表。', font=f(21, True), fill=(20, 92, 60))
d.text((94, end + 104), '平时不要一上来就查其他表，也不要把“最近色”当标准色。', font=f(18), fill=MUTED)
d.text((70, 1710), 'WF沃芙 · 使用说明 V3.8.27 · 2/2', font=f(15), fill=MUTED)
im.save(os.path.join(ROOT, '测试', 'guide_v3826_2.png'))

pages = [os.path.join(ROOT, '测试', 'guide_v3826_1.png'), os.path.join(ROOT, '测试', 'guide_v3826_2.png')]
imgs = [Image.open(p).convert('RGB') for p in pages]
imgs[0].save(OUT, save_all=True, append_images=imgs[1:], resolution=150)
print(OUT)

