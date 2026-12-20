# -*- coding: utf-8 -*-
"""生成 WF 标准色助手 V3.8.25 讲解视频的 7 张幻灯片和旁白文案。"""
import os
import textwrap
from PIL import Image, ImageDraw, ImageFont

ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'
SHOT = os.path.join(ROOT, '测试')
OUT = os.path.join(ROOT, '视频讲解_V3.8.25')
os.makedirs(OUT, exist_ok=True)
os.makedirs(os.path.join(OUT, 'slides'), exist_ok=True)
os.makedirs(os.path.join(OUT, 'voice'), exist_ok=True)

W, H = 1920, 1080
NAVY = (0, 20, 89)
BLUE = (49, 93, 231)
MUTED = (100, 106, 120)
BG = (247, 248, 250)
WHITE = (255, 255, 255)
FONT = r'C:\Windows\Fonts\msyh.ttc'
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
MONO = r'C:\Windows\Fonts\consola.ttf'


def f(size, bold=False):
    return ImageFont.truetype(FONT_BD if bold else FONT, size)


def text(draw, xy, s, size=24, color=NAVY, bold=False, anchor=None):
    draw.text(xy, s, font=f(size, bold), fill=color, anchor=anchor)


def header(d, section, page, dark=False):
    # brand mark
    d.rounded_rectangle((48, 30, 92, 74), 9, fill=BLUE)
    text(d, (70, 52), 'W', 28, WHITE, True, anchor='mm')
    brand = WHITE if dark else NAVY
    sub = (160, 178, 210) if dark else MUTED
    text(d, (108, 34), '沃芙 · 标准色查询助手', 18, brand, True)
    text(d, (108, 58), 'V3.8.25 使用讲解', 13, sub)
    text(d, (1872, 34), section, 14, sub, anchor='ra')
    d.line((48, 88, 1872, 88), fill=(45, 60, 95) if dark else (226, 230, 238), width=1)
    text(d, (1872, 1024), f'{page:02d} / 07', 13, sub, anchor='ra')


def footer(d, note='WF沃芙 · 标准色查询助手 · 使用说明 V3.8.25'):
    d.line((48, 1018, 1872, 1018), fill=(226, 230, 238), width=1)
    text(d, (48, 1025), note, 13, MUTED)


def new_slide(bg=BG):
    im = Image.new('RGB', (W, H), bg)
    return im, ImageDraw.Draw(im)


def screenshot_slide(name, section, title, subtitle, page, note=''):
    im, d = new_slide()
    header(d, section, page)
    text(d, (48, 96), title, 36, NAVY, True)
    if subtitle:
        text(d, (50, 141), subtitle, 18, MUTED)
    pic = Image.open(os.path.join(SHOT, name)).convert('RGB')
    # 保持全图与中文标签可读，缩放到 1080p 内
    ratio = min(1800 / pic.width, 800 / pic.height)
    nw, nh = int(pic.width * ratio), int(pic.height * ratio)
    pic = pic.resize((nw, nh), Image.LANCZOS)
    x = (W - nw) // 2
    im.paste(pic, (x, 180))
    d.rectangle((x - 1, 179, x + nw, 180 + nh), outline=(222, 226, 235), width=1)
    footer(d)
    return im


# 1 封面
im, d = new_slide((8, 16, 34))
# 简洁的色块
d.rectangle((0, 0, 18, H), fill=BLUE)
d.rectangle((18, 0, 26, H), fill=(27, 43, 86))
d.ellipse((1500, -300, 2300, 500), fill=(20, 35, 72))
d.ellipse((1600, 680, 2250, 1330), fill=(11, 25, 54))
text(d, (90, 120), 'WF沃芙', 22, (160, 190, 255), True)
text(d, (90, 210), '标准色查询助手', 78, WHITE, True)
text(d, (92, 320), '从拿到软件，到独立完成一次对色', 30, (213, 222, 245))
d.rounded_rectangle((92, 390, 380, 444), 8, fill=BLUE)
text(d, (236, 417), 'V3.8.25 使用讲解', 19, WHITE, True, anchor='mm')
text(d, (92, 500), '批量查一个品类 · 结果判读 · 复制 · Remoting', 24, (160, 190, 255))
text(d, (92, 930), '真实界面 · 中文标签 · 按操作顺序讲解', 16, (135, 150, 180))
footer_note = ''
d.line((48, 1018, 1872, 1018), fill=(45, 60, 95), width=1)
text(d, (48, 1025), 'WF沃芙 · 标准色查询助手 · 使用说明 V3.8.25', 13, (120, 138, 170))
im.save(os.path.join(OUT, 'slides', '01_cover.png'))

# 2 启动检查
screenshot_slide(
    'startup_labelled.png', '一、打开软件', '启动默认就勾好：只查测试表 · 图片下载 · 保存目录',
    '启动默认勾选；手动选具体品类时才自动解除，不会忘勾导致跨表', 2,
    '只查测试表没勾，就会跨表；目录不对，复制会找不到落点。',
).save(os.path.join(OUT, 'slides', '02_startup.png'))

# 3 品类批量
screenshot_slide(
    'guide_category_v3825_labelled.png', '二、按品类批量查', '批量查一个品类：先选品类，再贴整张',
    '选「10-牛仔」后，只查测试表自动取消；整张色单一次查完，不跨品类乱配', 3,
    '不是一条条查：先选品类，再粘贴整张色单。',
).save(os.path.join(OUT, 'slides', '03_category.png'))

# 4 结果判读
screenshot_slide(
    'guide_main_labelled.png', '三、结果判读', '结果只认绿色「标准色」，不要看缩略图猜',
    '绿色才是标准卡；测试表无，不是系统漏色', 4,
    '没有绿色标准色，就不要硬复制。',
).save(os.path.join(OUT, 'slides', '04_result.png'))

# 5 复制
screenshot_slide(
    'guide_main_labelled.png', '四、复制落盘', '复制前先看按钮：数字是可复制图片数',
    '勾选有绿色标准色的行；文件名直接用色单原文', 5,
    '按钮显示 N，不是勾选行数；无图行会自动跳过。',
).save(os.path.join(OUT, 'slides', '05_copy.png'))

# 6 Remoting
im, d = new_slide((9, 17, 36))
header(d, '五、Remote / Remoting', 6, dark=True)
text(d, (48, 112), '远程协助与批量部署', 42, WHITE, True)
text(d, (50, 162), '普通用户看屏幕；管理员批量装/更新', 19, (160, 178, 210))
# left card
d.rounded_rectangle((48, 215, 900, 940), 16, fill=(18, 31, 58), outline=(45, 65, 110), width=1)
text(d, (78, 240), 'A. 普通用户', 22, (120, 160, 255), True)
text(d, (78, 282), 'Windows 快速助手', 32, WHITE, True)
text(d, (78, 330), '系统自带，不用装第三方远控', 18, (160, 178, 210))
for i, s in enumerate(['Win 键搜索「快速助手 / Quick Assist」', '选择「协助他人」，发 6 位连接代码', '对方输入代码，就能看到你的屏幕']):
    text(d, (78, 390 + i * 46), '•  ' + s, 18, (220, 228, 242))
d.rounded_rectangle((78, 560, 860, 900), 12, fill=(14, 25, 48))
text(d, (102, 580), '远程前先准备', 18, (120, 160, 255), True)
for i, s in enumerate(['当前色单原文（至少 3 行）', '出错截图 / 结果表截图', '目标目录完整路径', '是否勾选「只查测试表」']):
    text(d, (102, 622 + i * 45), '· ' + s, 18, (220, 228, 242))

# right card
d.rounded_rectangle((932, 215, 1872, 940), 16, fill=(18, 31, 58), outline=(45, 65, 110), width=1)
text(d, (962, 240), 'B. 管理员', 22, (120, 160, 255), True)
text(d, (962, 282), 'PowerShell Remoting', 32, WHITE, True)
text(d, (962, 330), '先在 1 台电脑试通，再批量执行', 18, (160, 178, 210))
code = [
    'Enable-PSRemoting -Force',
    '$share = "\\\\SERVER\\share\\_update"',
    '$setup = "$share\\WF-standardcolor-v3.8.25-setup.exe"',
    'Invoke-Command -ComputerName PC01,PC02 -ScriptBlock {',
    '  param($src)',
    '  Copy-Item $src "$env:TEMP\\wf_setup.exe" -Force',
    '  Start-Process "$env:TEMP\\wf_setup.exe" -ArgumentList @(',
    '    "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART"',
    '  ) -Wait',
    '} -ArgumentList $setup',
]
d.rounded_rectangle((962, 380, 1842, 820), 12, fill=(14, 25, 48))
mono = ImageFont.truetype(MONO, 19)
for i, s in enumerate(code):
    d.text((984, 400 + i * 34), s, font=mono, fill=(210, 240, 220))
text(d, (962, 850), '把 $share 换成实际共享路径；路径有中文时用双引号。', 16, (160, 178, 210))
d.line((48, 1018, 1872, 1018), fill=(45, 60, 95), width=1)
text(d, (48, 1025), 'WF沃芙 · 标准色查询助手 · 使用说明 V3.8.25', 13, (120, 138, 170))
text(d, (1872, 1024), '06 / 07', 13, (120, 138, 170), anchor='ra')
im.save(os.path.join(OUT, 'slides', '06_remote.png'))

# 7 总结
im, d = new_slide((247, 248, 250))
header(d, '六、记住这五步', 7)
text(d, (48, 120), '一张色单，五步走完', 46, NAVY, True)
text(d, (50, 172), '贴 → 选品类 → 查 → 核 → 复制', 24, MUTED)
steps = [('1', '贴整张', '一行一条'), ('2', '选品类', '10-牛仔等'), ('3', '点查找', 'Ctrl+Enter'), ('4', '看绿色', '标准色'), ('5', '复制', '可复制 N')]
for i, (n, t, sub) in enumerate(steps):
    x = 50 + i * 362
    d.rounded_rectangle((x, 260, x + 330, 540), 14, fill=WHITE, outline=(222, 226, 235), width=1)
    d.ellipse((x + 24, 286, x + 82, 344), fill=BLUE)
    text(d, (x + 53, 315), n, 28, WHITE, True, anchor='mm')
    text(d, (x + 105, 318), t, 30, NAVY, True, anchor='lm')
    text(d, (x + 26, 390), sub, 20, MUTED)
d.rounded_rectangle((50, 620, 1840, 790), 14, fill=(238, 243, 255))
text(d, (78, 650), '最容易错的两件事', 22, BLUE, True)
text(d, (78, 695), '没勾「只查测试表」→ 跨表；没选品类 → 全品乱撞。', 24, NAVY)
text(d, (78, 740), '遇到不确定的色：宁可留空，回查色单或找主管确认。', 22, MUTED)
text(d, (50, 900), '图文说明 + 安装包放在共享盘 _软件更新 目录。', 20, MUTED)
footer(d)
im.save(os.path.join(OUT, 'slides', '07_end.png'))

# 旁白
narr = {
    '01': '这是 WF沃芙标准色查询助手 V3.8.25 的使用讲解。下面按真实操作顺序，从打开软件、批量查一个品类，到结果判读、复制和远程协助。',
    '02': '打开软件先检查三处。第一，启动时左下角的只查测试表默认勾选；只有你手动选具体品类时，它才会自动取消。第二，底部图片下载正常要显示绿色。第三，最下面的保存目录要指向当前项目。',
    '03': '批量查一个品类，先在查询范围里选具体品类，比如十号牛仔。软件会自动取消并锁定只查测试表，左侧蓝条显示当前只查十号牛仔。再把整张色单粘贴到左侧，点查找标准色，这样只在这个品类对应的钉钉分表里找，不会跨品类乱配。',
    '04': '结果里只有绿色标准色才是当前面料的标准卡。如果显示测试表无，不是系统漏色，是严格模式没有这张卡；不要硬复制，先核对色单或改条件。',
    '05': '勾选有绿色标准色的行，点复制已选。按钮上的数字是可复制图片数，不是勾选行数。文件名直接用你色单原文，不会乱改。',
    '06': '远程协助分两种。普通用户用 Windows 快速助手，发六位代码就能让对方看屏幕。管理员用 PowerShell Remoting 批量安装更新，先在一台电脑试通，再批量执行。',
    '07': '记住五步：贴整张、选品类、点查找、看绿色、再复制。图文说明和安装包都放在共享盘 _软件更新 目录。'
}
for k, v in narr.items():
    with open(os.path.join(OUT, 'voice', f'{k}.txt'), 'w', encoding='utf-8') as fh:
        fh.write(v)
print(OUT)
