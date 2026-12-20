# -*- coding: utf-8 -*-
"""生成 V3.8.25 图文使用说明（8 页，真实界面截图 + 品类批量 + Remoting）。"""
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'
OUT = os.path.join(ROOT, '使用说明_V3.8.25.pdf')
BLUE = (49, 93, 231)
ORANGE = (245, 158, 11)
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'


# 截图已由 label_shots.py 加上中文标签，这里不再叠加只有序号的框。
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, PageBreak,
                                Image as RLImage, Table, TableStyle, Preformatted)
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.lib.units import mm

pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
PAGE = landscape(A4)
W, H = PAGE
M = 16 * mm
IW = W - M * 2

S = {
    'title': ParagraphStyle('title', fontName='STSong-Light', fontSize=26, leading=35,
                            textColor=HexColor('#001459'), spaceAfter=10),
    'sub': ParagraphStyle('sub', fontName='STSong-Light', fontSize=12, leading=18,
                           textColor=HexColor('#52525B')),
    'h1': ParagraphStyle('h1', fontName='STSong-Light', fontSize=17, leading=23,
                         textColor=HexColor('#001459'), spaceAfter=7),
    'h2': ParagraphStyle('h2', fontName='STSong-Light', fontSize=12, leading=18,
                         textColor=HexColor('#315DE7'), spaceBefore=3, spaceAfter=3),
    'body': ParagraphStyle('body', fontName='STSong-Light', fontSize=10.2, leading=16,
                           textColor=HexColor('#27272A')),
    'small': ParagraphStyle('small', fontName='STSong-Light', fontSize=8.6, leading=13,
                            textColor=HexColor('#71717A')),
    'step': ParagraphStyle('step', fontName='STSong-Light', fontSize=9.6, leading=15,
                           textColor=HexColor('#27272A'), leftIndent=0),
}


def P(text, style='body'):
    return Paragraph(text, S[style])


def line(txt, style='body'):
    return Paragraph('• ' + txt, S[style])


def footer(c, doc):
    c.saveState()
    c.setFillColor(HexColor('#A1A1AA'))
    c.setFont('STSong-Light', 8)
    c.drawString(M, 8 * mm, 'WF沃芙 标准色查询助手 · 使用说明 V3.8.25')
    c.drawRightString(W - M, 8 * mm, str(doc.page))
    c.restoreState()


def img(path, width):
    im = Image.open(path)
    return RLImage(path, width=width, height=width * im.height / im.width)


def side_image(path, width, right_flowables):
    table = Table([[img(path, width), right_flowables]],
                  colWidths=[width + 10, IW - width - 10])
    table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    return table


story = []

# ---------------- Cover ----------------
story += [Spacer(1, 20 * mm)]
story.append(P('WF沃芙 标准色查询助手', 'title'))
story.append(P('从拿到软件到独立完成一次对色 · 使用说明 V3.8.25', 'sub'))
story.append(Spacer(1, 8 * mm))
story.append(P('适用对象：美工、对色员、后期主管', 'body'))
story.append(P('核心原则：先选对品类，再批量查；只认测试表标准色；没有图的行不要硬复制。', 'body'))
story.append(Spacer(1, 12 * mm))
story.append(P('目录', 'h2'))
for t in [
    '一、拿到软件后先做 4 件事',
    '二、一张色单的标准流程：贴 → 查 → 核 → 复制',
    '三、按品类批量查：最常用的“批量找一个品类”',
    '四、结果怎么读，什么时候不能复制',
    '五、真实使用最容易卡住的 7 个点',
    '六、Remote：远程协助与批量部署',
    '七、给主管的验收清单',
]:
    story.append(P(t, 'body'))
story.append(PageBreak())

# ---------------- 1 ----------------
story.append(P('一、拿到软件后，先做这 4 件事', 'h1'))
story += [
    line('从共享盘 <b>\\\\172.21.11.221\\后期部\\标准色\\_软件更新</b> 安装 V3.8.25；不要直接运行旧版 exe。'),
    line('打开桌面快捷方式「WF沃芙 标准色查询助手」。首次启动如果提示钉钉登录，点右上角「同步钉钉」完成登录。'),
    line('确认左下角「只查测试表」是勾选状态。这是默认严格模式，宁可不返回，也不拿正式表或共享盘顶替。'),
    line('确认底部「图片下载正常」是绿色；如果变成黄色/红色，先点它按提示重新同步钉钉。'),
]
story.append(Spacer(1, 4 * mm))
story.append(P('启动后的界面：左边贴色单，中间看图核对，右边看详情，底部复制。', 'small'))
story.append(Spacer(1, 2 * mm))
story.append(img(os.path.join(ROOT, '测试', 'startup_labelled.png'), 610))
story.append(P('首次启动如果还没查询，右侧会显示「待查标准色」；点左侧蓝色「查找标准色」即可。', 'small'))
story.append(PageBreak())

# ---------------- 2 standard flow ----------------
story.append(P('二、一张色单的标准流程：贴 → 查 → 核 → 复制', 'h1'))
story.append(P('适合：一次查几十条颜色。行号与结果表序号一一对应，复制出来的文件名就是色单原文。', 'small'))
story.append(Spacer(1, 3 * mm))
story.append(P('① 粘贴色单　② 查询范围　③ 查找　④ 核对结果　⑤ 复制已选', 'h2'))
right = [
    line('左侧粘贴 ERP 色单，一行一条；不要手工加款号，没有款号系统不会凭空造。'),
    line('「查询范围」默认「全品 · 先查测试表」。不确定品类时保持全品。'),
    line('Ctrl+Enter 或点「查找标准色」。绿色「标准色」才是当前面料的标准卡。'),
    line('点行看右侧大图、标准色号、面料品名、厂家和候选记录；不要只看缩略图。'),
    line('勾选需要的行，点底部「复制已选」。按钮显示的是可复制图片数，不是勾选行数。'),
]
story.append(side_image(os.path.join(ROOT, '测试', 'guide_main_labelled.png'), 500, right))
story.append(Spacer(1, 3 * mm))
story.append(P('注意：如果按钮显示「复制可复制 N · 已选 M」，说明有 M-N 行没有标准色图；复制前会提示自动跳过，不会生成空文件。', 'small'))
story.append(PageBreak())

# ---------------- 3 category ----------------
story.append(P('三、按品类批量查：最常用的“批量找一个品类”', 'h1'))
story.append(P('适合：整张色单都是牛仔/卫衣/印花，或者只想在一个品类里找，避免跨品类误配。', 'small'))
story.append(Spacer(1, 3 * mm))
story.append(P('① 先贴整张色单　② 选「10-牛仔」等品类　③ 查找　④ 只看该品类结果　⑤ 复制', 'h2'))
right = [
    line('先在「查询范围」下拉里选具体品类，例如「10-牛仔」「1-世博绒&卫衣料」「6-日本棉&棉氨&锦棉」「0-印花库」。'),
    line('选具体品类后，软件会自动取消并灰掉「只查测试表」；蓝条显示“当前只查该品类”，这时才是真的按品类分表查。'),
    line('再把这一品类下的所有颜色一次性粘贴到左侧，不需要一条一条查；系统会按品类对应的钉钉分表检索。'),
    line('「全品」会先查测试表，测试表没有再查正式分表，容易跨品类；批量查一个品类时建议明确选品类。'),
    line('印花类先勾「有印花」或选「印花大类 · 全部分表」，否则花号 WF 会被当普通色号。'),
    line('仍要逐行看「标准色」标签；某个品类没有这张卡时，结果会明确写未找到，不要拿别的品类顶替。'),
]
story.append(side_image(os.path.join(ROOT, '测试', 'guide_category_v3825_labelled.png'), 500, right))
story.append(Spacer(1, 3 * mm))
story.append(P('品类名称来自钉钉分表原名。下拉里看不到某个品类，说明当前同步的分表没有它；先点「同步钉钉」，不要在本地凭空新增品类。', 'small'))
story.append(PageBreak())

# ---------------- 4 results ----------------
story.append(P('四、结果怎么读，什么时候不能复制', 'h1'))
data = [
    [P('界面状态', 'h2'), P('含义', 'h2'), P('你该怎么做', 'h2')],
    [P('绿色「标准色」', 'body'), P('测试表里勾了标准色的当前面料卡', 'body'), P('可勾选、可复制', 'body')],
    [P('「测试表无（未查共享盘）」', 'body'), P('严格模式没有这张卡；不是系统坏了', 'body'), P('不要硬复制；取消只查测试表重查，或换条件', 'body')],
    [P('「未找到 / 无标准色」', 'body'), P('有记录但没有标准色标记', 'body'), P('核对厂家/品名；不要当标准色用', 'body')],
    [P('「同码异色」', 'body'), P('色号相同但颜色不同', 'body'), P('必须人工确认，不能直接复制', 'body')],
    [P('「表内未标」', 'body'), P('表里有同色图但未勾标准色', 'body'), P('点详情「定位」核对后再决定', 'body')],
]
t = Table(data, colWidths=[IW * .24, IW * .42, IW * .34])
t.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), HexColor('#EEF3FF')),
    ('GRID', (0, 0), (-1, -1), .5, HexColor('#E4E4E7')),
    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ('LEFTPADDING', (0, 0), (-1, -1), 7),
    ('RIGHTPADDING', (0, 0), (-1, -1), 7),
    ('TOPPADDING', (0, 0), (-1, -1), 5),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
]))
story.append(t)
story.append(Spacer(1, 5 * mm))
story.append(P('复制按钮和文件名', 'h2'))
story += [
    line('按钮显示「复制已选 N」：N 是当前勾选且有标准色图的行数。'),
    line('显示「复制可复制 N · 已选 M」时，说明有 M-N 行没有图；复制前会提示自动跳过，不会生成空文件。'),
    line('文件名直接使用你色单里的原文，例如「宏兴纺织-HX6002-49#.jpg」；大身等部位前缀会把冒号换成下划线，例如「大身_潮艺纺织-...jpg」。'),
    line('目标目录有同名文件会自动加 (2)(3)，不会覆盖原来的图。'),
]
story.append(PageBreak())

# ---------------- 5 troubleshooting ----------------
story.append(P('五、真实使用中最容易卡住的 7 个点', 'h1'))
story += [
    line('<b>点「复制已选」没反应/闪退</b>：V3.8.25 已修复复制元组解包崩溃。确认桌面快捷方式指向 v3.8.25，不是旧版。'),
    line('<b>保存目录不存在</b>：系统会自动找回只差一个下划线的目录；仍找不到会弹窗让你重新选，不会静默停住。'),
    line('<b>目标目录是共享盘</b>：软件禁止直接写入共享盘，复制到本地后再由管理员归档。'),
    line('<b>图片下载变成黄色/红色</b>：钉钉登录过期或短时请求过多；先点提示同步钉钉，等 1 分钟再复制。'),
    line('<b>测试表没有这个色</b>：严格模式不会拿正式表/共享盘顶替；确实需要旧图时，取消「只查测试表」后重查。'),
    line('<b>文件名和色单对不上</b>：确认色单原文没有被手工改过；导出名现在直接取输入原文。'),
    line('<b>品类下拉找不到</b>：该品类来自钉钉分表；先同步钉钉，不要在本地凭空新增品类。'),
]
story.append(Spacer(1, 7 * mm))
story.append(P('每次复制前的 3 秒检查', 'h2'))
story += [
    line('目标目录是不是当前项目的「标准色」文件夹？'),
    line('按钮上的可复制数，和结果表绿色标准色数量是否一致？'),
    line('清单 CSV 是否勾选？勾选后会和图片一起落盘，方便追溯。'),
]
story.append(PageBreak())

# ---------------- 6 remote ----------------
story.append(P('六、Remote：远程协助与批量部署', 'h1'))
story.append(P('这一节给两类人：普通用户遇到问题需要远程看屏幕；管理员需要给多台电脑安装/更新。', 'small'))
story.append(P('A. 普通用户：Windows 快速助手（系统自带）', 'h2'))
story += [
    line('按 Win 键搜索「快速助手 / Quick Assist」并打开；选择「协助他人」或把 6 位连接代码发给管理员。'),
    line('管理员输入代码后即可看到你的屏幕；不需要安装第三方远控软件。'),
    line('远程前先把当前色单和出错截图留在屏幕上，方便对方直接判断。'),
]
story.append(P('B. 管理员：用 PowerShell Remoting 批量安装/更新', 'h2'))
story.append(P('前提：对方电脑已开启 PowerShell Remoting，且你在局域网内有管理员权限。先在 1 台电脑试通，再批量执行。', 'small'))
code = r'''Enable-PSRemoting -Force

$share = "\\SERVER\share\_update"
$setup = "$share\WF-standardcolor-v3.8.25-setup.exe"

Invoke-Command -ComputerName PC01,PC02 -ScriptBlock {
  param($src)
  Copy-Item $src "$env:TEMP\wf_setup.exe" -Force
  Start-Process "$env:TEMP\wf_setup.exe" -ArgumentList @(
    "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART"
  ) -Wait
} -ArgumentList $setup'''
story.append(Preformatted(code, ParagraphStyle('code', fontName='Courier', fontSize=8.2,
                                             leading=11, textColor=HexColor('#27272A'),
                                             backColor=HexColor('#F4F4F5'),
                                             borderPadding=5, leftIndent=3)))
story.append(Spacer(1, 2 * mm))
story += [
    line('把 $share 换成实际共享路径（共享盘里的目录名是 _软件更新）；路径里有中文时，PowerShell 要用双引号包住。'),
    line('安装完成后让用户从桌面快捷方式启动；不要从旧安装目录直接运行旧 exe。'),
    line('共享盘 update.json 由管理员统一更新；普通用户不要手工改版本号。'),
]
story.append(Spacer(1, 3 * mm))
story.append(P('C. 远程协助时让对方提供这 4 个信息', 'h2'))
story += [
    line('当前版本号（帮助/审查面板右上角，或安装目录 exe 名）。'),
    line('截图：左侧输入、结果表、底部保存目录、右下角图片下载状态。'),
    line('具体色单原文（至少 3 行）和期望的标准色号。'),
    line('复制目标目录完整路径，以及是否勾选「只查测试表」。'),
]
story.append(PageBreak())

# ---------------- 7 checklist ----------------
story.append(P('七、给主管的验收清单', 'h1'))
story += [
    line('新电脑安装 V3.8.25 后，桌面快捷方式指向 v3.8.25.exe。'),
    line('默认「只查测试表」勾选；审查面板能按色号+品名+厂家聚合。'),
    line('粘贴 5 行同品类色单，选对应品类，能一次返回结果；无图行有明确提示。'),
    line('勾选有图行复制，目标目录出现图片和「标准色清单.csv」，文件名与色单原文一致。'),
    line('共享盘保持只读；更新只通过 _软件更新 目录和 update.json。'),
    line('远程协助：快速助手可连；管理员可以在 1 台电脑上完成 PowerShell Remoting 安装验证。'),
]
story.append(Spacer(1, 10 * mm))
story.append(P('把这份说明放在共享盘 _软件更新 目录，和新版安装包一起发给使用人。', 'h2'))
story.append(P('遇到无法判断的色，不要靠猜；宁可留空，回查色单或找主管确认。', 'body'))

doc = SimpleDocTemplate(OUT, pagesize=PAGE,
                        leftMargin=M, rightMargin=M,
                        topMargin=12 * mm, bottomMargin=14 * mm,
                        title='WF沃芙 标准色查询助手 使用说明 V3.8.25',
                        author='WF沃芙')
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print(OUT)

