# -*- coding: utf-8 -*-
"""钉钉「产品标准色库」同步（B 方案：用户自己扫码登录，登录态只存本机）

- 内嵌 QWebEngine 登录窗口，登录态保存在 %LOCALAPPDATA%\\标准色查询助手\\webview
- 登录后读取本机 cookie，直接调文档自身的接口（A-DENTRY-UUID 鉴权）
- 只读取记录与附件图片，不写文档
"""
import base64
import hashlib
import io
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from collections import Counter

from core import (is_color_text, extract_color, parse_stem, prepare_fabric_aliases,
                  extract_fabric_name)
from fabric_names import TEST_FABRIC_OPTION_MAP, canonical_test_fabric

DOC_NODE = 'EpGBa2Lm8aRje3RyCEeRbNO6WgN7R35y'
DOC_ID = '6270109539'
DOC_URL = 'https://alidocs.dingtalk.com/i/nodes/' + DOC_NODE
ORIGIN = 'https://alidocs.dingtalk.com'

# 用于对色的 11 张面料分表；面料索引 / 分布表 / 全品表不参与标准色查询；
# 印花库单独走 PRINT_SHEET（0-印花库 / 94YJI4m），供「印花查找」使用。
SHEETS = [
    ('1-世博绒&卫衣料', 'hERWDMS'),
    ('2-锦高弹', 'qVzXAj8'),
    ('3-彩棉拉架', 'psl5Zl6'),
    ('4-坑条', 'KdwKufL'),
    ('5-羊毛拉架', 'symFrkI'),
    ('6-日本棉&棉氨&锦棉', 'f0jQCRH'),
    ('7-云感绒&包芯纱', 'jUqfXrH'),
    ('8-涤罗马&锦棉罗马', 'bvVoLYx'),
    ('9-莫代尔', '97q0sOD'),
    ('10-牛仔', 'CVLNoSB'),
    ('11-皮革&针织印花&雪纺', 'gwJHnqE'),
]
# 钉钉原「测试表」改名，仍按表 ID 读取，保留 TEST_SHEET 供现有调用方使用。
TEST_SHEET = ('标准色集合', 'Hkt23W8')
LEGACY_SHEET_NAMES = ('测试表', '测试表 · 全品类')
SHEETS = [TEST_SHEET] + SHEETS
# 印花库单独一张表：不参与标准色混排，只在「印花查找」/印花分类里使用。
PRINT_SHEET = ('0-印花库', '94YJI4m')
ALL_SHEETS = SHEETS + [PRINT_SHEET]
# 钉钉视图显示名已经扩成“主类 & 子类”，但底层 sheet 数据仍是旧短名；
# 这里只改界面显示名，category 过滤仍用底层 sheet 名，避免过滤成 0 条。
SHEET_LABELS = {
    '3-彩棉拉架': '3-彩棉拉架&彩棉小卫衣',
    '6-日本棉&棉氨&锦棉': '6-日本棉&棉氨&锦棉&棉拉架',
    '7-云感绒&包芯纱': '7-云感绒&包芯纱&膨体腈棉&仿牛绒&仿貂毛&羊羔绒',
    '8-涤罗马&锦棉罗马': '8-涤罗马&锦棉罗马',
    '11-皮革&针织印花&雪纺': '11-皮革&针织印花&雪纺&缎面',
}
CATEGORY_HELP = (
    '3 = 彩棉拉架、彩棉小卫衣；\n'
    '6 = 日本棉、棉氨、锦棉、棉拉架；\n'
    '7 = 云感绒、包芯纱、膨体腈棉、仿牛绒、仿貂毛、羊羔绒；\n'
    '8 = 涤罗马、锦棉罗马；\n'
    '11 = 皮革、针织印花、雪纺、缎面。'
)


def sheet_label(name):
    return SHEET_LABELS.get(name, name)


def sheet_contents(name):
    """把显示名里的“主类 & 子类”拆成中文顿号列表，用于下拉提示。"""
    label = sheet_label(name)
    if '-' not in label:
        return ''
    return label.split('-', 1)[1].replace('&', '、')


def sheet_tip(name, sid=''):
    parts = []
    if sid:
        parts.append('分表 ID：' + sid)
    contents = sheet_contents(name)
    if contents:
        parts.append('包含：' + contents)
    return '\n'.join(parts)

APP_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), '标准色查询助手')
DD_INDEX = os.path.join(APP_DIR, 'dd_index.json')
DD_IMG_DIR = os.path.join(APP_DIR, 'dd_images')
DD_WEB_DIR = os.path.join(APP_DIR, 'webview')
CK_FILE = os.path.join(APP_DIR, 'cookies.txt')


# ---------------- protobuf 解析 ----------------
def _varint(b, i):
    r = 0
    s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7f) << s
        s += 7
        if not (x & 0x80):
            return r, i


def _fields(b):
    i = 0
    out = []
    while i < len(b):
        try:
            key, i = _varint(b, i)
        except Exception:
            return out
        f = key >> 3
        wt = key & 7
        if wt == 0:
            v, i = _varint(b, i)
            out.append((f, 0, v))
        elif wt == 2:
            l, i = _varint(b, i)
            out.append((f, 2, b[i:i + l]))
            i += l
        elif wt == 1:
            out.append((f, 1, b[i:i + 8]))
            i += 8
        elif wt == 5:
            out.append((f, 5, b[i:i + 4]))
            i += 4
        else:
            return out
    return out


def _cell_payload(buf):
    """cell 值消息 -> (类型, 载荷字节)"""
    typ = 0
    payload = b''
    for f, wt, v in _fields(buf):
        if f == 1 and wt == 0:
            typ = v
        elif f == 2 and wt == 2:
            payload = v
    return typ, payload


def _cell_text_images(payload):
    if not payload:
        return '', []
    try:
        s = payload.decode('utf-8')
    except Exception:
        return '', []
    s = s.strip()
    if not s.startswith('{'):
        return s, []
    try:
        obj = json.loads(s)
    except Exception:
        return s[:80], []
    text = ''
    images = []
    data = obj.get('data')
    parsed = data
    if isinstance(data, str):
        try:
            parsed = json.loads(data)
        except Exception:
            parsed = data
    if isinstance(parsed, list):
        for it in parsed:
            if isinstance(it, dict):
                if it.get('type') == 'image' and it.get('url'):
                    images.append({'url': it.get('url'), 'name': it.get('name') or 'image.png'})
                elif it.get('name'):
                    text = text or str(it.get('name'))
            elif isinstance(it, str):
                text = text or it
    elif isinstance(parsed, str):
        text = parsed
    # 标准色集合的图片列是钉钉的 OBJECT 引用，真实地址藏在
    # obj["refData"]["value"][i]["data"] 里；这里补一层解析，
    # 否则同步后每行只有 "image.png" 文字、没有可下载的图片。
    if not images:
        rd = obj.get('refData')
        if isinstance(rd, dict):
            for it in (rd.get('value') or []):
                inner = it.get('data') if isinstance(it, dict) else None
                if isinstance(inner, str):
                    try:
                        inner = json.loads(inner)
                    except Exception:
                        continue
                if isinstance(inner, dict):
                    if inner.get('type') == 'image' and inner.get('url'):
                        images.append({'url': inner.get('url'),
                                       'name': inner.get('name') or 'image.png'})
                elif isinstance(inner, list):
                    for x in inner:
                        if isinstance(x, dict) and x.get('type') == 'image' and x.get('url'):
                            images.append({'url': x.get('url'),
                                           'name': x.get('name') or 'image.png'})
    if not text:
        seq = obj.get('sequence')
        if isinstance(seq, str):
            text = seq
    return text.strip(), images


def parse_records(b64):
    """返回 [{rid, cells:{colid:(text, images)}}]"""
    s = re.sub(r'\s+', '', b64 or '')
    # 钉钉返回的 records 偶尔少补 padding，直接 b64decode 会报 Incorrect padding
    if len(s) % 4:
        s += '=' * (4 - len(s) % 4)
    raw = base64.b64decode(s)
    rows = []
    for f, wt, v in _fields(raw):
        if f != 1 or wt != 2:
            continue
        rid = ''
        cells = {}
        for f2, wt2, v2 in _fields(v):
            if f2 == 1 and wt2 == 2:
                rid = v2.decode('utf-8', 'ignore')
            elif f2 == 2 and wt2 == 2:
                colid = ''
                cbuf = b''
                for f3, wt3, v3 in _fields(v2):
                    if f3 == 5 and wt3 == 2:
                        colid = v3.decode('utf-8', 'ignore')
                    elif f3 == 3 and wt3 == 2:
                        cbuf = v3
                if colid and cbuf:
                    typ, payload = _cell_payload(cbuf)
                    cells[colid] = _cell_text_images(payload)
        if cells:
            rows.append({'rid': rid, 'cells': cells})
    return rows


# ---------------- 识别列 ----------------
SKU_RE = re.compile(r'^[A-Za-z]{1,4}\d{2,}[A-Za-z0-9_\-]*$')
CN_RE = re.compile(r'^[\u4e00-\u9fff·（）()]+$')
EN_RE = re.compile(r'^[A-Za-z][A-Za-z &\-]+$')
NUM_RE = re.compile(r'^\d{1,6}$')

EN_COLOR_WORDS = {
    'black', 'white', 'pink', 'brown', 'blue', 'green', 'red', 'yellow', 'grey', 'gray',
    'khaki', 'coffee', 'beige', 'navy', 'cream', 'orange', 'purple', 'wine', 'burgundy',
    'olive', 'camel', 'tan', 'ivory', 'charcoal', 'silver', 'gold', 'mint', 'teal',
    'stripe', 'striped', 'dot', 'dotted', 'plaid', 'check', 'checked', 'leopard',
    'floral', 'print', 'printed', 'colorblock', 'melon', 'berry', 'apricot', 'lake',
}


def _en_is_color(v):
    s = (v or '').strip().lower()
    if not s or len(s) > 32:
        return False
    words = re.findall(r'[a-z]+', s)
    return any(w in EN_COLOR_WORDS for w in words)


def guess_roles(rows):
    n = len(rows)
    if not n:
        return {}
    cols = {}
    for r in rows:
        for cid, (text, imgs) in r['cells'].items():
            rec = cols.setdefault(cid, {'n': 0, 'imgs': 0, 'vals': []})
            rec['n'] += 1
            if imgs:
                rec['imgs'] += 1
            if text:
                rec['vals'].append(text)
    roles = {}
    best = {}
    for cid, c in cols.items():
        cov = c['n'] / n
        if c['imgs'] >= max(1, int(n * 0.25)):
            roles[cid] = 'image'
            continue
        vals = c['vals']
        if not vals:
            continue
        uniq = len(set(vals))
        sku = sum(1 for v in vals if SKU_RE.match(v))
        cn = sum(1 for v in vals if CN_RE.match(v) and 2 <= len(v) <= 8)
        en = sum(1 for v in vals if EN_RE.match(v) and 2 <= len(v) <= 24)
        num = sum(1 for v in vals if NUM_RE.match(v))
        color_ratio = sum(1 for v in vals if is_color_text(v)) / len(vals)
        en_color = sum(1 for v in vals if _en_is_color(v))
        # 颜色列优先：必须是颜色/花型词，不能是胡冰/邓雨这类设计师姓名
        if color_ratio >= 0.30 and cov >= 0.30:
            score = int(color_ratio * 10000) + uniq
            if score > best.get(cid, (0, ''))[0]:
                best[cid] = (score, 'cn')
        elif cn >= len(vals) * 0.60 and cov >= 0.35:
            score = cn * 100 + uniq
            if score > best.get(cid, (0, ''))[0]:
                best[cid] = (score, 'cn')
        # 英文颜色列优先于“Tops, Tees & Blouses”这种品类列
        if en_color >= len(vals) * 0.30 and cov >= 0.30:
            score = en_color * 10000 + uniq
            if score > best.get(cid, (0, ''))[0]:
                best[cid] = (score, 'en')
        elif en >= len(vals) * 0.60 and cov >= 0.35:
            score = en * 100 + uniq
            if score > best.get(cid, (0, ''))[0]:
                best[cid] = (score, 'en')
        if sku >= len(vals) * 0.50 and uniq > 5:
            best[cid] = max(best.get(cid, (0, '')), (sku, 'sku'), key=lambda x: x[0])
        if num >= len(vals) * 0.40 and uniq >= 5 and cov >= 0.40:
            score = uniq * 100 + num
            if score > best.get(cid, (0, ''))[0]:
                best[cid] = (score, 'code')
    assigned = {}
    for cid, (score, role) in best.items():
        if role in assigned:
            if score > assigned[role][0]:
                assigned[role] = (score, cid)
        else:
            assigned[role] = (score, cid)
    for role, (_, cid) in assigned.items():
        roles[cid] = role
    return roles


def _test_row_note(r):
    """标准色集合面料备注：优先取最长的 jpg/png 文件名，跳过 image.png 占位。"""
    notes = []
    for _cid, (text, imgs) in (r.get('cells') or {}).items():
        t = str(text or '').strip()
        if re.search(r'\.(?:jpg|jpeg|png|webp|bmp)$', t, flags=re.I) and t.lower() not in ('image.png', 'image.jpg'):
            notes.append(t)
    return max(notes, key=len) if notes else ''


def _test_note_maker(note):
    note = note or ''
    m = re.search(r'_([A-Za-z0-9]+(?:纺织|布行|织造|实业|针织|染厂|集团)[A-Za-z0-9]*)_', note)
    if m:
        return m.group(1)
    # “5.大身：德永佳纺织-S4122611…”：厂家在中文段里，不能只认下划线格式
    m = re.search(r'(?:^|[：:_\-])([\u4e00-\u9fff]{2,12}(?:纺织|布行|织造|实业|针织|染厂|毛纱|公司|植绒))', note)
    if m:
        return re.sub(r'^(?:大身|上衣|领|裤|裙|袖)', '', m.group(1))
    for name in ('盛氏布行', '盛氏', '德永佳纺织', '德永佳', '瑞利纺织', '瑞利',
                 '龙盛布业', '龙盛', '华楹满江红纺织', '华楹满江红', '华楹',
                 '宏华智科', '宏华', '正鹏臻纺', '正鹏', '佳润泰纺织', '佳润泰',
                 '韩艺植绒', '韩艺', '世博绒', '德凯毛纱'):
        if name in note:
            return name
    m = re.search(r'\bEZ(?:trd|au|zy)?\d{3,6}\b', note, re.I)
    return m.group(0) if m else ''


def _test_note_product(note):
    """从标准色集合图片备注里取面料品名；只允许标准色集合真实存在的品名。

    旧版先抓大写编码，会把「瑞利针织-彩棉拉架 C-41428-B.png」学成
    C-41428，显示在品名列误导用户。这里先让 core.extract_fabric_name
    取中文品类，再用白名单收敛；认不出时返回空，绝不拿编码冒充品名。
    """
    head = (note or '')[:64]
    p = canonical_test_fabric(extract_fabric_name(head))
    if p:
        return p
    # 克重+组织的写法：40d涤氨网布 / 100d牛奶丝
    m = re.search(r'\d{2,4}[dD][\u4e00-\u9fff]{1,8}(?:网布|布|绒|棉|丝|呢|麻)', head)
    if m:
        p = canonical_test_fabric(m.group(0).replace('涤安', '涤氨').replace('植绒', ''))
        if p:
            return p
    # 编码候选也必须能在白名单里找到，找不到宁可空着
    m = re.search(r'([A-Za-z]{1,5}[-]?\d{2,7}[A-Za-z0-9]*)', head)
    if m:
        p = canonical_test_fabric(m.group(1))
        if p:
            return p
    m = re.search(r'[\u4e00-\u9fff]{2,8}(?:绒|棉|布|绸|丝|呢|麻|皮)', head)
    return canonical_test_fabric(m.group(0)) if m else ''


def _test_option_maps(rows):
    """标准色集合里“厂家/面料品名”是单选字段，接口只给选项 ID，不给显示文字。

    面料品名以标准色集合筛选值读出的 93 个选项映射为准；只有映射为空时，
    才用同表文件名学习，且必须收敛到 108 个真实品名之一。
    这样 C-41428、D-12 这类编码永远不会被当成品名。
    """
    maker_counts = {}
    fabric_counts = {}
    for r in rows:
        note = _test_row_note(r)
        if not note:
            continue
        cells = r.get('cells') or {}
        maker_id = (cells.get('v8KYsRO') or ('', []))[0]
        fabric_id = (cells.get('tVX4fBD') or ('', []))[0]
        maker = _test_note_maker(note)
        product = _test_note_product(note)
        if maker_id and maker:
            maker_counts.setdefault(maker_id, Counter())[maker] += 1
        if fabric_id and product:
            fabric_counts.setdefault(fabric_id, Counter())[product] += 1
    maker_map = {k: c.most_common(1)[0][0] for k, c in maker_counts.items()}
    fabric_map = {k: v for k, v in TEST_FABRIC_OPTION_MAP.items() if v}
    for k, c in fabric_counts.items():
        if k in fabric_map:
            continue
        learned = canonical_test_fabric(c.most_common(1)[0][0])
        if learned:
            fabric_map[k] = learned
    return maker_map, fabric_map


def sheet_items(sheet_name, sheet_id, rows):
    roles = guess_roles(rows)
    test_maker_map, test_fabric_map = ({}, {})
    if sheet_id == TEST_SHEET[1]:
        test_maker_map, test_fabric_map = _test_option_maps(rows)
    inv = {v: k for k, v in roles.items()}
    sku_col = inv.get('sku')
    cn_col = inv.get('cn')
    en_col = inv.get('en')
    code_col = inv.get('code')
    # 只从“颜色列”收集色名，避免把文件名里的 4号花/款号当成颜色
    col_vals = {}
    for r in rows:
        for cid, (text, imgs) in r['cells'].items():
            if imgs or not text:
                continue
            col_vals.setdefault(cid, []).append(extract_color(text))
    color_cols = set()
    for cid, vals in col_vals.items():
        if not vals:
            continue
        ratio = sum(1 for v in vals if v and is_color_text(v)) / len(vals)
        if ratio >= 0.30:
            color_cols.add(cid)
    items = []
    for r in rows:
        text_parts = []
        images = []
        for cid, (text, imgs) in r['cells'].items():
            if imgs:
                images.extend(imgs)
            if text and len(text) <= 300 and text not in text_parts:
                text_parts.append(text)
        if not images:
            continue
        url = images[0]['url']

        def val(cid):
            if not cid:
                return ''
            return (r['cells'].get(cid) or ('', []))[0]

        sku = val(sku_col)
        cn = val(cn_col)
        # 颜色格可能写成“3333加厚-2号条纹”，先切出末尾真实色名；切不出来就不收录
        cn = extract_color(cn) if cn else ''
        # binary 接口里的颜色中文列是记录真实字段，优先于按字符串猜出来的颜色。
        if r.get('color_cn'):
            cn = str(r['color_cn']).strip()
        en = val(en_col)
        code = val(code_col)
        color_vals = [cn] if cn else []
        code_vals = []
        for cid, (text, imgs) in r['cells'].items():
            if imgs or not text:
                continue
            if re.fullmatch(r'\d{1,6}', text) and not re.fullmatch(r'20\d\d', text):
                if text not in code_vals:
                    code_vals.append(text)
            elif re.fullmatch(r'[A-Za-z]{1,5}[-]?\d{2,7}[A-Za-z0-9]*', text) and text not in code_vals:
                code_vals.append(text)
        if not cn and color_vals:
            cn = color_vals[0]
        colors = [cn] if cn else []
        if sheet_id == TEST_SHEET[1]:
            # 标准色集合的“色号”列就是 yJ1lLT1；F26111456-A / S4122611 这类
            # 字母+数字色号以前会被通用正则丢掉，这里必须原样保留。
            raw_code = val('yJ1lLT1')
            if raw_code:
                code = raw_code
                if code not in code_vals:
                    code_vals.insert(0, code)
        if not re.fullmatch(r'\d{1,6}|[A-Za-z]{1,5}[-]?\d{2,7}[A-Za-z0-9]*', code or ''):
            code = code_vals[0] if code_vals else ''
        if code and code not in code_vals:
            code_vals.insert(0, code)
        # 标准色字段：色号优先取纯数字（220 / 0173），厂家取字母数字编号（EZtrd180）。
        # 旧索引没有这两个字段时，UI 会回退到 code/codes；重新同步后会自动补齐。
        std_code = str(r.get('std_code') or '').strip()
        if not (re.fullmatch(r'\d{2,6}', std_code)
                and not re.fullmatch(r'20\d\d', std_code)):
            std_code = ''
        if not std_code:
            for v in ([code] + code_vals):
                v = str(v or '').strip()
                if re.fullmatch(r'\d{2,4}', v) and not re.fullmatch(r'20\d\d', v):
                    std_code = v
                    break
        if sheet_id == TEST_SHEET[1] and code:
            # 标准色集合的「色号」字段就是这条记录的标准号；F26111456-A 这种
            # 字母数字色号也要完整保留，不能只认纯数字。
            std_code = str(code)
        manufacturer = ''
        fabric_name = ''
        if sheet_id == TEST_SHEET[1]:
            # 标准色集合的单选字段：v8KYsRO=厂家，tVX4fBD=面料品名。
            # 接口只给选项 ID，必须用同表文件名学习出的映射回填显示文字。
            manufacturer = test_maker_map.get(val('v8KYsRO'), '')
            fabric_name = canonical_test_fabric(
                TEST_FABRIC_OPTION_MAP.get(val('tVX4fBD'), '')
                or test_fabric_map.get(val('tVX4fBD'), ''))
        for v in text_parts:
            m = re.search(r'\bEZtrd\d{3,6}\b', str(v or ''), re.I)
            if m:
                if not manufacturer:
                    manufacturer = m.group(0)
                break
        std_name = ''
        for t in text_parts:
            t = str(t or '').strip()
            if re.fullmatch(r'[\u4e00-\u9fff]{2,8}\d{3,4}', t):
                std_name = t
                break
        # 印花库字段和面料标准色不同：卡头是 RL-23 / YH0105 这类印花编号，
        # 主字段是 15号花 / 1号花；不能沿用“0/1/2”这种行号当色号。
        all_text = ' '.join(text_parts)
        print_code = ''
        flower = ''
        if sheet_name == PRINT_SHEET[0]:
            pm = re.search(r'\b((?:RL|YH|YJ|YF|6B)[-_ ]?\d{1,4}(?:[-_ ]\d{1,4})*)\b',
                           all_text, re.I)
            if pm:
                print_code = re.sub(r'[_ ]', '-', pm.group(1)).upper()
            fm = re.search(r'([0-9]{1,3}\s*号花)', all_text)
            if fm:
                flower = re.sub(r'\s+', '', fm.group(1))
            if print_code:
                code = print_code
                if code not in code_vals:
                    code_vals.insert(0, code)
            if flower:
                cn = flower
                colors = [flower]
            elif print_code and not cn:
                cn = print_code
                colors = [print_code]
        label = cn or en or code or sku
        title = ' · '.join([x for x in (print_code or sku or code, label) if x]) or (r['rid'][:8])
        fname = re.sub(r'[\\/:*?"<>|]', '_', f'{title}_{r["rid"][-4:]}.png')
        fabric_note = ''
        # 面料备注列经常同时带图片和一段长文件名（可能超过 90 字），
        # 旧逻辑只保留 40 字以内的文本，导致大部分记录丢了 RL1293 等面料编号。
        # 这里优先选最长的一条，避免选中 "image.png" 这类空占位。
        _notes = [t for t in text_parts
                  if re.search(r'\.(?:jpg|jpeg|png|webp|bmp)$', t, flags=re.I)]
        if _notes:
            fabric_note = max(_notes, key=len)
        # 原始面料备注（如“HX6002_39_黑底粉色花_...jpg”）才是这张图的实际颜色；
        # 颜色列可能只写“黑色”，不能拿它盖掉图上的花型
        pic_color = ''
        if fabric_note:
            if not re.search(r'[\[\]；;]', fabric_note):
                stem = re.sub(r'\.(?:jpg|jpeg|png|webp|bmp)$', '', fabric_note, flags=re.I)
                stem = re.sub(r'_\d+$', '', stem)
                _, cand = parse_stem(stem)
                if cand and is_color_text(cand):
                    pic_color = cand
            else:
                # 组合款备注如 “...-85(WF035)_(浅灰色)__”：括号里的才是真实色名，
                # 从后往前取第一个颜色词，避免把 WF035 这种花型编号当颜色。
                for part in reversed(re.findall(r'[（(]([^（）()]{1,24})[）)]', fabric_note)):
                    cand = extract_color(part)
                    if cand and is_color_text(cand):
                        pic_color = cand
                        break
        if not pic_color:
            # 没有括号的标准色集合备注：取主面料段最后一个「-」后的中文色名。
            # 例：瑞利-彩棉拉架-D-8-杏色；罗纹：... -> 杏色
            #     瑞利彩棉拉架D33#西瓜红 -> 西瓜红
            #     瑞利纺织-100g彩棉拉架-(48)海军蓝.jpg -> 海军蓝
            main = re.split(r'[；;]', re.sub(
                r'\.(?:jpg|jpeg|png|webp|bmp)$', '', fabric_note, flags=re.I))[0]
            main = re.sub(r'[（(][^（）()]{0,24}[）)]', '', main)
            tail = re.split(r'[-_/\s]+', main)[-1]
            tail = tail.split('#')[-1].split('＃')[-1]
            cand = extract_color(tail)
            if cand and is_color_text(cand):
                pic_color = cand
        if not cn and pic_color:
            cn = pic_color
            colors = [pic_color]
        items.append({
            'src': 'dd',
            'sheet': sheet_name,
            'sheet_id': sheet_id,
            'rid': r['rid'],
            'sku': sku,
            'color': cn or en,
            'colors': colors,
            'en': en,
            'code': code,
            'codes': code_vals[:8],
            'std_code': std_code,
            'std_name': std_name,
            'is_std': bool(r.get('is_std')),
            'manufacturer': manufacturer,
            'fabric_name': fabric_name,
            'print_code': print_code,
            'flower': flower,
            'text': ' '.join(text_parts)[:300],
            'fabric': fabric_note[:300],
            'pic_color': pic_color,
            'url': url,
            'fname': fname,
            'folder': '钉钉 · ' + sheet_name,
            'path': '',
            'thumb': '',
            'size': 0,
        })
    return items


# ---------------- 网络（复用整机 cookie） ----------------
def _request(path, cookies, timeout=25):
    url = path if path.startswith('http') else ORIGIN + path
    req = urllib.request.Request(url)
    req.add_header('A-DENTRY-UUID', DOC_NODE)
    req.add_header('Referer', DOC_URL)
    req.add_header('Accept', 'application/json, text/plain, */*')
    req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                 'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36')
    if cookies:
        req.add_header('Cookie', cookies)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get('Content-Type', '')


def clear_cookie_cache():
    _COOKIE_CACHE['value'] = ''
    try:
        os.remove(CK_FILE)
    except OSError:
        pass


def fetch_version(cookies):
    raw, _ = _request('/nt/api/docs/preset?version=0', cookies)
    data = json.loads(raw.decode('utf-8'))
    sp = (data.get('data') or {}).get('sheetPreset') or {}
    return int(sp.get('latestVersion') or 0)


# 钉钉每个面料分表的「标准色」是记录里的 select 字段，不是按参考样衣猜的。
# 字段 ID 是表内列 ID，不同分表可能不同；目前已验证：
#   面料表 1-9、11 用 LVOdbkR，10-牛仔 用 PAxeCW3，0-印花库 没有该字段。
# 枚举值统一为 ixK5HUfn60（文本“标准色”）。新增品类时以 actual 字段元数据为准。
STD_ENUM = 'ixK5HUfn60'
STD_FIELD_BY_SHEET = {
    'CVLNoSB': 'PAxeCW3',      # 10-牛仔
}
STD_FIELD_DEFAULT = 'LVOdbkR'


def is_std_cell(sheet_id, cells):
    if not cells:
        return False
    field = STD_FIELD_BY_SHEET.get(sheet_id, STD_FIELD_DEFAULT)
    return str(cells.get(field) or '').strip() == STD_ENUM


def parse_binary_records(raw):
    """解析 records/binary/parallelV2 的 protobuf。

    顶层 field1 是记录，记录内 field1=rid、field2=单元格；
    单元格内 field5=列 ID、field3=值缓冲区。只取文本，图片仍在原接口。
    """
    out = []
    for f, wt, val in _fields(raw):
        if f != 1 or wt != 2:
            continue
        rid = ''
        cells = {}
        for f2, wt2, v2 in _fields(val):
            if f2 == 1 and wt2 == 2:
                rid = v2.decode('utf-8', 'ignore')
            elif f2 == 2 and wt2 == 2:
                colid = ''
                cbuf = b''
                for f3, wt3, v3 in _fields(v2):
                    if f3 == 5 and wt3 == 2:
                        colid = v3.decode('utf-8', 'ignore')
                    elif f3 == 3 and wt3 == 2:
                        cbuf = v3
                if colid and cbuf:
                    try:
                        _, payload = _cell_payload(cbuf)
                        text, _imgs = _cell_text_images(payload)
                        cells[colid] = text
                    except Exception:
                        pass
        if rid:
            out.append({'rid': rid, 'cells': cells})
    return out


def fetch_std_info(cookies, sheet_id, version):
    """返回该分表每条记录的标准色字段与真实颜色/色号。"""
    q = (f'/nt/api/sheets/{sheet_id}/records/binary/parallelV2'
         f'?version={version}&sheetType=&limit=2001')
    try:
        raw, _ = _request(q, cookies, timeout=45)
        rows = parse_binary_records(raw)
    except Exception:
        return {}
    info = {}
    for r in rows:
        c = r.get('cells') or {}
        info[r['rid']] = {
            'is_std': is_std_cell(sheet_id, c),
            'color_cn': str(c.get('EPLuQLq') or '').strip(),
            'std_code': str(c.get('ycpxvjX') or '').strip(),
            'sku': str(c.get('YibFsFX') or '').strip(),
            'fname': str(c.get('YGPot8T') or '').strip(),
        }
    return info


def fetch_sheet_rows(cookies, sheet_id, version, max_pages=8):
    rows = []
    cursor = ''
    for _ in range(max_pages):
        q = f'/nt/api/sheets/{sheet_id}/records?version={version}&limit=2001'
        if cursor:
            q += '&lastCursor=' + cursor
        raw, _ = _request(q, cookies)
        data = json.loads(raw.decode('utf-8'))
        d = data.get('data') or {}
        # 每一页的 records 是独立 base64 串，不能拼起来再解码；
        # 全品表超过 2001 行时会分页，拼接会报 Incorrect padding。
        chunk = d.get('records') or ''
        if chunk:
            rows.extend(parse_records(chunk))
        cursor = d.get('lastCursor') or ''
        if not cursor:
            break
    # 标准色是 select 字段，只能在 binary 接口里读到；同步时一起取回，
    # 这样换品类后程序知道本表哪些记录才是真正的标准色。
    if sheet_id == TEST_SHEET[1]:
        if not any(str(r['cells'].get('yJ1lLT1', ('', []))[0] or '').strip()
                   and any(imgs for _, imgs in r['cells'].values()) for r in rows):
            raise RuntimeError('标准色集合未读到同时带色号和图片的记录，请核对表 ID、色号列及访问权限。已保留本地色库。')
    std = fetch_std_info(cookies, sheet_id, version)
    for r in rows:
        info = std.get(r.get('rid'))
        if not info:
            continue
        r['is_std'] = info['is_std']
        r['color_cn'] = info['color_cn']
        r['std_code'] = info['std_code']
        r['std_sku'] = info['sku']
    # 集合表直接使用色号列，分表的标准色勾选规则不适用。
    if sheet_id == TEST_SHEET[1]:
        for r in rows:
            r['is_std'] = True
            r['std_code'] = str(r['cells'].get('yJ1lLT1', ('', []))[0] or '').strip()
            r['std_sku'] = TEST_SHEET[0]
    return rows


def thumb_url(url, w=200):
    return url + ('&' if '?' in url else '?') + f'x-oss-process=image/resize,w_{w}'


# 钉钉在无权限/限流时会返回 HTTP 200，但内容是“暂无权限访问”占位图。
# 已知三种：旧版 9938B、新版 42210B（496×372）、2026-12 版 17918B（400×307）。
# 只看 MD5 会漏掉重新压缩/换尺寸后的占位图，所以再加感知哈希与留白特征。
PLACEHOLDER_MD5 = {
    '5e5834db3d2d9a352b42824280d80a47',
    '51bda179d834f5a8a0b93e733ecaf3c2',
    # 552×424 透明底蓝色“图片”图标：钉钉无图/接口返回默认图时出现
    'ecf4983b81cfc7f12f71dd5afd438934',
    # 400×307，“暂无权限访问”手绘电脑图；2026-12-12 实际复制时命中
    '7fb1ebaf32a1c296f4eec06ddf591eb8',
}

# 64 位 dHash：同一张占位图即使被重新压缩、等比缩放，汉明距离仍然很小。
PLACEHOLDER_DHASH = {0x20607070707060}
_PH_MD5_LOADED = False
_PH_LOCK = threading.Lock()
_SEEN_IMAGES = {}


def _ph_cache_file():
    return os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
                        '标准色查询助手', 'placeholder_hashes.json')


def _load_dynamic_placeholders():
    global _PH_MD5_LOADED
    if _PH_MD5_LOADED:
        return
    _PH_MD5_LOADED = True
    try:
        with open(_ph_cache_file(), 'r', encoding='utf-8') as f:
            for h in json.load(f).get('md5') or []:
                if re.fullmatch(r'[0-9a-f]{32}', str(h)):
                    PLACEHOLDER_MD5.add(str(h))
    except Exception:
        pass


def _save_dynamic_placeholders():
    try:
        os.makedirs(os.path.dirname(_ph_cache_file()), exist_ok=True)
        tmp = _ph_cache_file() + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'md5': sorted(PLACEHOLDER_MD5)}, f, ensure_ascii=False)
        os.replace(tmp, _ph_cache_file())
    except Exception:
        pass


def register_placeholder(data):
    """把已经证实是占位图的 MD5 记到本机，下一次启动也能识别。"""
    h = hashlib.md5(data).hexdigest()
    with _PH_LOCK:
        if h not in PLACEHOLDER_MD5:
            PLACEHOLDER_MD5.add(h)
            _save_dynamic_placeholders()
    return h


def _image_traits(data):
    """(dHash, 宽, 高, 平均亮度, 暗像素占比)；不是图片返回 None。"""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size
        gray = im.convert('L')
        small = gray.resize((9, 8))
        b = list(small.tobytes())
        bits = ''.join('1' if b[y * 9 + x] > b[y * 9 + x + 1] else '0'
                       for y in range(8) for x in range(8))
        stat = list(gray.resize((64, 64)).tobytes())
        mean = sum(stat) / len(stat)
        dark = sum(1 for v in stat if v < 128) / len(stat)
    return int(bits, 2), w, h, mean, dark


def _hamming(a, b):
    return bin(a ^ b).count('1')


def is_placeholder(data):
    if not data:
        return False
    _load_dynamic_placeholders()
    if hashlib.md5(data).hexdigest() in PLACEHOLDER_MD5:
        return True
    try:
        h, w, ht, mean, dark = _image_traits(data)
    except Exception:
        return False
    # 2026-12 版尺寸：纯白底 + 少量黑字/线稿
    if (w, ht) == (400, 307) and mean >= 235 and dark <= 0.08:
        return True
    # 视觉上与已知“暂无权限访问”图一致：大留白、极少深色像素。
    # 只对小于 60KB 的图启用，避免把真实的大图/浅色服装原图误判。
    if len(data) < 60000 and mean >= 238 and dark <= 0.06 and any(
            _hamming(h, known) <= 3 for known in PLACEHOLDER_DHASH):
        return True
    return False


def _seen_duplicate_placeholder(data, url):
    """同一张小体积、白底、极少墨迹的图被不同 URL 返回，判定为系统占位图。"""
    if len(data) >= 60000:
        return False
    try:
        _, _, _, mean, dark = _image_traits(data)
    except Exception:
        return False
    if mean < 235 or dark > 0.08:
        return False
    h = hashlib.md5(data).hexdigest()
    now = time.time()
    with _PH_LOCK:
        old = _SEEN_IMAGES.get(h)
        _SEEN_IMAGES[h] = (url, now)
        if old and old[0] != url and now - old[1] < 300:
            register_placeholder(data)
            return True
    return False


def is_placeholder_file(path):
    try:
        with open(path, 'rb') as f:
            return is_placeholder(f.read())
    except OSError:
        return True


def audit_placeholder_items(items):
    """复制前统一审计：

    - 已缓存/刚下载的文件是占位图；
    - 不同 URL 却返回完全相同的白底占位图（MD5 相同）。
    返回 [(记录, 原因)]，并删掉坏缓存，绝不把占位图复制到目标目录。
    """
    by_hash = {}
    bad = []
    bad_ids = set()

    def mark(rec, reason):
        if id(rec) in bad_ids:
            return
        bad_ids.add(id(rec))
        bad.append((rec, reason))
        try:
            if rec.get('path'):
                os.remove(rec['path'])
        except OSError:
            pass
        rec['path'] = ''

    for rec in items:
        path = rec.get('path') or ''
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, 'rb') as f:
                data = f.read()
            if is_placeholder(data):
                mark(rec, '钉钉返回“暂无权限访问”占位图')
                continue
            h = hashlib.md5(data).hexdigest()
            url = rec.get('url') or ''
            prev = by_hash.get(h)
            if prev and len(data) < 60000 and url and prev[0] and prev[0] != url:
                register_placeholder(data)
                for p in prev[1]:
                    mark(p, '多张不同图片返回同一张占位图')
                mark(rec, '多张不同图片返回同一张占位图')
                continue
            if prev:
                prev[1].append(rec)
            else:
                by_hash[h] = (url, [rec])
        except Exception:
            continue
    return bad




class PlaceholderError(RuntimeError):
    """钉钉把图片请求挡回成“暂无权限访问”占位图。"""


def _download_image(item, url, cookies, timeout=60):
    data, ctype = _request(url, cookies, timeout=timeout)
    if is_placeholder(data):
        raise PlaceholderError('钉钉返回占位图（暂无权限访问）')
    if _seen_duplicate_placeholder(data, url):
        raise PlaceholderError('多张不同图片返回同一张占位图')
    if not data or len(data) < 2048:
        raise RuntimeError('图片为空或过小')
    head = data[:4]
    if head[:3] not in (b'\xff\xd8\xff', b'GIF') and head != b'\x89PNG':
        raise RuntimeError('返回内容不是图片')
    return data, ctype


# 原图接口被钉钉限流/挡权限时，同一资源的缩略图通道往往仍然可用。
# 复制时按从大到小逐个通道尝试，拿到任意一张真图就停，绝不把占位图写进目标目录。
_DOWNLOAD_CHANNELS = (
    ('原图', None),
    ('1600px', 1600),
    ('1200px', 1200),
    ('960px', 960),
    ('800px', 800),
    ('600px', 600),
    ('400px', 400),
    ('200px', 200),
)


def _download_best(item, cookies):
    """返回 (data, ctype, 通道名)。全部通道都被挡才抛异常。"""
    url = item['url']
    errors = []
    deadline = time.time() + 45
    placeholder_hit = False
    for label, width in _DOWNLOAD_CHANNELS:
        if time.time() > deadline:
            errors.append('已超过 45 秒总时限')
            break
        target = url if width is None else thumb_url(url, width)
        try:
            data, ctype = _download_image(item, target, cookies, timeout=20)
            return data, ctype, label
        except PlaceholderError as e:
            errors.append(f'{label}: {e}')
            # 占位图是钉钉在短时间内拦请求，不是“原图真的不存在”。
            # 此时继续打 8 个尺寸通道只会加重限流，改为退避后只重试原图。
            placeholder_hit = True
            break
        except Exception as e:
            errors.append(f'{label}: {e}')
            # 普通网络失败才轮到下一个尺寸通道
            time.sleep(0.25)
    if placeholder_hit:
        # 5 秒和 10 秒两次退避，避开钉钉的瞬时并发限制
        for label, delay in (('原图退避重试', 5.0), ('原图二次重试', 10.0)):
            if time.time() > deadline:
                break
            time.sleep(delay)
            try:
                data, ctype = _download_image(item, url, cookies, timeout=20)
                # 限流刚解除时给下一张留一点间隔，避免整批再次触发
                time.sleep(1.2)
                return data, ctype, label
            except PlaceholderError as e:
                errors.append(f'{label}: {e}')
            except Exception as e:
                errors.append(f'{label}: {e}')
        raise RuntimeError(
            '钉钉正在限流，原图被挡成“暂无权限访问”占位图。'
            '本次没有复制占位图；请等 1 分钟再点一次复制，或先重新同步钉钉。\n'
            + '\n'.join(errors[-4:]))
    # 普通网络失败：隔 1.2 秒再给原图和 1600 一次机会
    if time.time() < deadline:
        time.sleep(1.2)
        for label, width in (('原图重试', None), ('1600px重试', 1600)):
            if time.time() > deadline:
                break
            target = url if width is None else thumb_url(url, width)
            try:
                data, ctype = _download_image(item, target, cookies, timeout=20)
                return data, ctype, label
            except Exception as e:
                errors.append(f'{label}: {e}')
                time.sleep(0.4)
    raise RuntimeError('原图及 1600/1200/960/800/600/400/200 通道都被钉钉挡回；'
                       '请先关闭旧窗口，重新同步钉钉后再复制。\n' +
                       '\n'.join(errors[-3:]))


def download_thumbs(items, cookies, progress=None, stop=None, width=200, workers=24):
    """同步时只拉缩略图（几十 KB），原图等复制时再按需下载"""
    os.makedirs(DD_IMG_DIR, exist_ok=True)
    todo = [it for it in items
            if it.get('url') and not (it.get('thumb') and os.path.exists(it['thumb']))]
    total = len(items)
    done_n = 0
    lock = threading.Lock()

    def one(it):
        nonlocal done_n
        if stop and stop():
            return False
        try:
            data, ctype = _request(thumb_url(it['url'], width), cookies, timeout=30)
        except Exception as e:
            with lock:
                done_n += 1
                n = done_n
            if progress:
                progress(n, total, f'{it.get("sheet")} 缩略图失败：{e}')
            return False
        if is_placeholder(data):
            with lock:
                done_n += 1
            return False
        ext = '.jpg' if 'jpeg' in ctype.lower() else '.png'
        path = os.path.join(DD_IMG_DIR, f't_{it["sheet_id"]}_{it["rid"]}{ext}')
        try:
            with open(path, 'wb') as f:
                f.write(data)
            it['thumb'] = path
        except Exception:
            return False
        with lock:
            done_n += 1
            n = done_n
        if progress:
            progress(n, total, '')
        return True

    done_n = total - len(todo)
    if progress and done_n:
        progress(done_n, total, '')
    failed = []
    if todo:
        ex = ThreadPoolExecutor(max_workers=max(1, workers))
        try:
            for it, ok in zip(todo, ex.map(one, todo)):
                if not ok:
                    failed.append(it)
        finally:
            ex.shutdown(wait=True)
    # 少量网络抖动会漏图：失败项再补一次，补不上的下次同步继续补
    if failed and not (stop and stop()):
        ex = ThreadPoolExecutor(max_workers=4)
        try:
            for it, ok in zip(failed, ex.map(one, failed)):
                pass
        finally:
            ex.shutdown(wait=True)
    return items


def ensure_original(item, cookies):
    """复制前按需拉原图；返回本地路径或抛异常。
    原图被挡时自动退回 1600/1200/960…大图；全部通道都被挡时，
    最后使用同步时已缓存的 200px 真缩略图，避免占位图落盘或整批中断。
    """
    path = item.get('path') or ''
    if path and os.path.exists(path) and os.path.getsize(path) > 2048:
        try:
            with open(path, 'rb') as f:
                if not is_placeholder(f.read()):
                    return path
            os.remove(path)
        except OSError:
            pass
        item['path'] = ''

    data = None
    ctype = ''
    quality = ''
    last_err = None
    try:
        data, ctype, quality = _download_best(item, cookies)
    except Exception as e:
        last_err = e

    if data is None:
        # 网络全被挡时，优先用本机已有的真缩略图，不能让用户整批复制失败
        thumb = item.get('thumb') or ''
        if thumb and os.path.exists(thumb) and os.path.getsize(thumb) > 1024:
            try:
                with open(thumb, 'rb') as f:
                    cached = f.read()
                if cached and not is_placeholder(cached):
                    data = cached
                    ctype = 'image/png' if thumb.lower().endswith('.png') else 'image/jpeg'
                    quality = '200px缓存'
            except OSError:
                pass
    if data is None:
        raise RuntimeError(str(last_err or '钉钉原图下载失败'))

    ext = '.jpg' if 'jpeg' in (ctype or '').lower() else '.png'
    path = os.path.join(DD_IMG_DIR, f'o_{item["sheet_id"]}_{item["rid"]}{ext}')
    with open(path, 'wb') as f:
        f.write(data)
    item['path'] = path
    item['size'] = len(data)
    item['quality'] = quality
    base = os.path.splitext(item.get('fname') or '标准色')[0]
    item['fname'] = base + ext
    return path


# ---------------- 索引文件 ----------------
def save_index(items):
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = DD_INDEX + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'built_at': int(time.time()), 'doc': DOC_NODE, 'records': items},
                  f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, DD_INDEX)


def load_index():
    try:
        with open(DD_INDEX, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if data.get('doc') != DOC_NODE:
            return None
        # 只在内存迁移旧索引，保留原同步时间和图片缓存。
        for rec in data.get('records') or []:
            if rec.get('sheet') in LEGACY_SHEET_NAMES:
                rec['sheet'] = TEST_SHEET[0]
                rec['folder'] = '钉钉 · ' + TEST_SHEET[0]
                if rec.get('std_sku') == '测试表':
                    rec['std_sku'] = TEST_SHEET[0]
        # 把标准色集合同品名组里的真实品类（彩棉拉架 / 高弹包芯纱）记到每条记录上，
        # 供严格查询时认品名；不改单元格，只在内存里补字段。
        prepare_fabric_aliases(data.get('records') or [])
        return data
    except Exception:
        return None


# ---------------- 登录窗口 ----------------
_COOKIE_CACHE = {'value': ''}
_PROFILE = None
_KEEP_VIEW = None
_KEEP_PAGE = None


def get_profile():
    global _PROFILE
    if _PROFILE is not None:
        return _PROFILE
    from PySide6.QtWebEngineCore import QWebEngineProfile
    os.makedirs(DD_WEB_DIR, exist_ok=True)
    p = QWebEngineProfile('标准色助手')
    p.setPersistentStoragePath(DD_WEB_DIR)
    p.setCachePath(os.path.join(DD_WEB_DIR, 'cache'))
    p.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
    _PROFILE = p
    return p


def keep_page():
    """常驻一个隐藏页面，让 cookie 库与网络会话真正初始化（否则刚启动时读到 0 条）"""
    global _KEEP_VIEW, _KEEP_PAGE
    if _KEEP_PAGE is not None:
        return _KEEP_PAGE
    from PySide6 import QtCore
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEnginePage
    _KEEP_VIEW = QWebEngineView()
    _KEEP_PAGE = QWebEnginePage(get_profile(), _KEEP_VIEW)
    _KEEP_VIEW.setPage(_KEEP_PAGE)
    _KEEP_PAGE.load(QtCore.QUrl(DOC_URL))
    return _KEEP_PAGE


def check_login(cookies):
    """确认 cookie 真的能读文档；匿名 cookie 会 401"""
    if not cookies:
        return False
    try:
        fetch_version(cookies)
        return True
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False
        raise
    except Exception:
        return False


def probe_download(cookies, timeout=15):
    """用一张 80px 缩略图实测图片通道，给界面“图片可下载”状态用。

    返回 (ok, reason)：
      ok=True  -> ok
      no_cookie / no_index / login / throttle / network
    """
    if not cookies:
        return False, 'no_cookie'
    index = load_index() or {}
    recs = index.get('records') if isinstance(index, dict) else index
    rec = next((r for r in (recs or []) if r.get('url')), None)
    if not rec:
        return False, 'no_index'
    try:
        _download_image(rec, thumb_url(rec['url'], 80), cookies, timeout=timeout)
        return True, 'ok'
    except PlaceholderError:
        return False, 'throttle'
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, 'login'
        if e.code == 429:
            return False, 'throttle'
        return False, 'network'
    except Exception:
        return False, 'network'


def _cookie_header(items):
    """只发 alidocs 真正会用到的 cookie：按域名/路径过滤，同名取最具体的那条"""
    host = 'alidocs.dingtalk.com'
    best = {}
    for name, dom, path, val in items:
        d = (dom or '').lower()
        if not d:
            continue
        if not (host == d or host.endswith('.' + d.lstrip('.'))):
            continue
        if path and path != '/' and not ('/' + path.lstrip('/')).startswith('/'):
            continue
        score = (len(d), len(path or ''))
        if name not in best or score > best[name][0]:
            best[name] = (score, val)
    return '; '.join(f'{k}={v[1]}' for k, v in best.items())


def read_cookie_db():
    """直接从 webview 的 Cookies 库读完整 cookie（含 HttpOnly）"""
    import shutil
    import sqlite3
    import tempfile
    db = os.path.join(DD_WEB_DIR, 'Cookies')
    if not os.path.exists(db):
        return ''
    tmp = os.path.join(tempfile.gettempdir(), 'dd_ck_%d.sqlite' % int(time.time() * 1000))
    rows = []
    try:
        for _ in range(4):
            try:
                shutil.copyfile(db, tmp)
                break
            except OSError:
                time.sleep(0.25)
        con = sqlite3.connect(tmp)
        try:
            rows = list(con.execute('select host_key, name, value, path from cookies'))
        finally:
            con.close()
    except Exception:
        return ''
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return _cookie_header([(name, host, path, val) for host, name, val, path in rows])


def read_cookies(wait_ms=0):
    """静默读取本机会话：优先上次登录保存的 cookie 头，其次直接从 Cookies 库读。"""
    if _COOKIE_CACHE['value']:
        return _COOKIE_CACHE['value']
    try:
        with open(CK_FILE, 'r', encoding='utf-8') as f:
            saved = f.read().strip()
        if saved and 'doc_atoken=' in saved:
            _COOKIE_CACHE['value'] = saved
            return saved
    except OSError:
        pass
    cookies = read_cookie_db()
    if cookies:
        _COOKIE_CACHE['value'] = cookies
        try:
            os.makedirs(APP_DIR, exist_ok=True)
            with open(CK_FILE, 'w', encoding='utf-8') as f:
                f.write(cookies)
        except OSError:
            pass
    return cookies

class PageSession:
    """在已登录的网页上下文里发请求：浏览器怎么带 cookie / token，它就怎么带，
    不再手动拼 Cookie，彻底避开 401。图片本身是公开直链，不需要会话。"""

    CHUNK = 400000

    def __init__(self):
        from PySide6 import QtCore
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import QWebEnginePage
        self._loaded = False
        self._view = QWebEngineView()
        self._page = QWebEnginePage(get_profile(), self._view)
        self._view.setPage(self._page)
        self._page.loadFinished.connect(self._on_load)
        self._page.load(QtCore.QUrl(DOC_URL))
        self._wait(lambda: self._loaded, 25)

    def _on_load(self, ok):
        self._loaded = True

    def close(self):
        try:
            self._view.deleteLater()
        except Exception:
            pass

    def _wait(self, cond, timeout):
        from PySide6 import QtCore
        loop = QtCore.QEventLoop()
        timer = QtCore.QTimer()
        timer.setInterval(120)

        def tick():
            try:
                if cond():
                    loop.quit()
            except Exception:
                loop.quit()
        timer.timeout.connect(tick)
        timer.start()
        QtCore.QTimer.singleShot(int(timeout * 1000), loop.quit)
        loop.exec()
        timer.stop()

    def _js(self, code, timeout=15):
        from PySide6 import QtCore
        loop = QtCore.QEventLoop()
        box = {}

        def cb(v):
            box['v'] = v
            loop.quit()
        self._page.runJavaScript(code, cb)
        QtCore.QTimer.singleShot(int(timeout * 1000), loop.quit)
        loop.exec()
        return box.get('v')

    def fetch_text(self, path, timeout=90):
        """返回 (status, text)；401/跨域失败都返回非 200"""
        import uuid
        key = 'r' + uuid.uuid4().hex
        url = path if path.startswith('http') else ORIGIN + path
        js = ("(function(){var k=%s;window.__ddRes=window.__ddRes||{};"
              "fetch(%s,{headers:{'A-DENTRY-UUID':%s},credentials:'include'})"
              ".then(function(r){return r.text().then(function(t){"
              "window.__ddRes[k]={s:r.status,t:t};});})"
              ".catch(function(e){window.__ddRes[k]={s:-1,t:String(e)};});return 1;})()"
              % (json.dumps(key), json.dumps(url), json.dumps(DOC_NODE)))
        self._js(js, 5)
        state = {'s': 0}

        def cond():
            st = self._js("(window.__ddRes&&window.__ddRes[%s])?window.__ddRes[%s].s:0"
                          % (json.dumps(key), json.dumps(key)), 8)
            try:
                state['s'] = int(st or 0)
            except Exception:
                state['s'] = -1
            return state['s'] != 0
        self._wait(cond, timeout)
        if state['s'] != 200:
            err = self._js("(window.__ddRes&&window.__ddRes[%s])?String(window.__ddRes[%s].t):''"
                           % (json.dumps(key), json.dumps(key)), 8) or ''
            return state['s'], str(err)[:300]
        ln = self._js("window.__ddRes[%s].t.length" % json.dumps(key), 8) or 0
        try:
            ln = int(ln)
        except Exception:
            ln = 0
        parts = []
        off = 0
        while off < ln:
            chunk = self._js("window.__ddRes[%s].t.substr(%d,%d)"
                             % (json.dumps(key), off, self.CHUNK), 15)
            parts.append(chunk or '')
            off += self.CHUNK
        self._js("delete window.__ddRes[%s]" % json.dumps(key), 5)
        return 200, ''.join(parts)

    def fetch_json(self, path, timeout=60):
        st, txt = self.fetch_text(path, timeout)
        if st != 200:
            return st, None
        try:
            return 200, json.loads(txt)
        except Exception:
            return -2, None


def open_login(parent=None, on_got_cookies=None, auto_close_ms=0, shot_path=None):
    """返回 (dialog, ok)。用户扫码登录后 dialog.cookies 为非空字符串。"""
    from PySide6 import QtCore, QtWidgets
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
    except Exception:
        return None, '当前运行环境缺少 QtWebEngine 组件，无法登录钉钉。'

    class LoginDialog(QtWidgets.QDialog):
        def __init__(self):
            super().__init__(parent)
            self.setWindowTitle('登录钉钉 · 产品标准色库')
            from workspace_ui import fit_window
            fit_window(self, 1180, 820)
            self.cookies = ''
            self._ready = False
            self._collect = []
            self._polls = 0
            self.profile = get_profile()
            self.view = QWebEngineView(self)
            self.page = QWebEnginePage(self.profile, self.view)
            self.view.setPage(self.page)
            lay = QtWidgets.QVBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(0)
            self.tip = QtWidgets.QLabel('请用手机钉钉扫码，并在手机上确认登录；登录态只保存在本机。'
                                        '（此页为钉钉官方登录页，深色属正常）')
            self.tip.setWordWrap(True)
            self.tip.setMinimumHeight(36)
            self.tip.setStyleSheet('padding:6px 10px;color:#334155;background:#F1F5F9;')
            lay.addWidget(self.tip)
            lay.addWidget(self.view)
            self.profile.cookieStore().cookieAdded.connect(self._on_cookie)
            self.profile.cookieStore().loadAllCookies()
            self.page.load(QtCore.QUrl(DOC_URL))
            self.timer = QtCore.QTimer(self)
            self.timer.timeout.connect(self._poll)
            self.timer.start(1200)
            if auto_close_ms:
                QtCore.QTimer.singleShot(auto_close_ms, self._auto_close)

        def _auto_close(self):
            if shot_path:
                try:
                    self.grab().save(shot_path)
                except Exception:
                    pass
            self._finish()

        def _on_cookie(self, c):
            try:
                name = bytes(c.name()).decode()
                val = bytes(c.value()).decode()
                self._collect.append((name, c.domain(), c.path(), val))
            except Exception:
                pass

        def _poll(self):
            if self._ready:
                return
            self._polls += 1
            if self._polls == 8:
                self.tip.setText('还没检测到登录：请在页面里扫码，扫完后务必在手机上点“确认登录”。')
            # 用文档自己的接口验明是否真的登录：匿名访问会返回 401
            js = """
            (() => {
              if (window.__ddAuthOK) return 200;
              fetch('%s/nt/api/docs/preset?version=0',
                    {headers: {'A-DENTRY-UUID': '%s'}, credentials: 'include'})
                .then(r => { if (r.status === 200) window.__ddAuthOK = 1;
                             else window.__ddAuthLast = r.status; })
                .catch(e => { window.__ddAuthLast = -1; });
              return 0;
            })()
            """ % (ORIGIN, DOC_NODE)
            self.page.runJavaScript(js, self._on_probe)

        def _on_probe(self, r):
            try:
                ok = int(r or 0) == 200
            except Exception:
                ok = False
            if ok and not self._ready:
                self._ready = True
                self.timer.stop()
                self.tip.setText('已登录，正在读取钉钉色库…')
                QtCore.QTimer.singleShot(500, self._finish)

        def _finish(self):
            # 登录窗口还开着时 cookie 库被浏览器进程独占，读不到；
            # 交给主程序重启一次后从库里读（见 MainWindow.relaunch_after_login）
            _COOKIE_CACHE['value'] = ''
            self.cookies = ''
            self.accept()

    dlg = LoginDialog()
    dlg.exec()
    if dlg.cookies:
        _COOKIE_CACHE['value'] = dlg.cookies
    return dlg, dlg.cookies
