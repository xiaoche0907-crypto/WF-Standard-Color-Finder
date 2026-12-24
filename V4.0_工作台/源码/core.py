# -*- coding: utf-8 -*-
"""
标准色查询助手
- 输入色单（支持 ERP 导出的 "颜色-[\"品类:部位:面料编码/(色名)\", ...]" 格式，也支持简单文本）
- 自动到共享盘 \172.21.11.221\后期部\标准色 匹配标准色图片
- 先预览核对，再选择本地目录复制
- 共享盘全程只读：不写入、不改名、不移动、不删除任何文件
"""
import os
import re
import sys
import json
import time
import hashlib
import shutil
import threading
import traceback
import datetime

try:
    from denim_data import DENIM_DB, DENIM_VENDORS, DENIM_CODES
except Exception:
    DENIM_DB, DENIM_VENDORS, DENIM_CODES = [], [], []

from fabric_names import canonical_test_fabric, TEST_FABRIC_NAMES

# 牛仔色单不一定带“牛仔”二字（如 广州市众合优品纺织有限公司-ZH707C），
# 但这类品牌的面料色名（特深蓝/黑面白底）不是标准色号，颜色中文在行首。
DENIM_HINTS = tuple(DENIM_VENDORS) if DENIM_VENDORS else (
    '牛仔', '众合优品', '布谷', '万福牛仔', '存德牛仔', '立宏纺织')

try:
    # 由 E:\标准色库.xlsx 生成的真实色单/品名/标准色映射，按原始 ERP 行精确兜底
    from color_map_data import AUTHORITATIVE as _AUTH_MAP
except Exception:
    _AUTH_MAP = {}

def _auth_key(s):
    return re.sub(r'\s+', '', s or '').strip()


def _auth_head_color(line):
    """色单行首的「颜色中文」；牛仔表的颜色在行首，不在面料串里。"""
    m = re.match(r'\s*([^\[\-]+?)\s*-\s*\[', line or '')
    return norm_color(m.group(1)) if m else ''


_AUTH_EMPTY_INDEX = None
_AUTH_ALL_INDEX = None


def _auth_all_index():
    global _AUTH_ALL_INDEX
    if _AUTH_ALL_INDEX is not None:
        return _AUTH_ALL_INDEX
    idx = {}
    for raw, info in _AUTH_MAP.items():
        if not info:
            continue
        color = _auth_head_color(raw)
        code = norm_code(info.get('code') or '')
        if not color or not code:
            continue
        short = norm_code(re.sub(r'^[\u4e00-\u9fff]+', '', code))
        idx.setdefault((color, short or code), info)
    _AUTH_ALL_INDEX = idx
    return idx


def _auth_empty_index():
    """按「行首颜色 + 品名」建空色号索引。

    标准色库里有同一块牛仔布被不同 SKU 引用，原始行会多一个袋布/内衬；
    只按整行精确匹配会漏掉，于是退化为按颜色+品名匹配。
    只收录表里色号明确为空的记录，避免把别的品类有效色号清空。
    """
    global _AUTH_EMPTY_INDEX
    if _AUTH_EMPTY_INDEX is not None:
        return _AUTH_EMPTY_INDEX
    idx = {}
    for raw, info in _AUTH_MAP.items():
        if not info or info.get('std') not in ('', None):
            continue
        color = _auth_head_color(raw)
        code = norm_code(info.get('code') or '')
        if not color or not code:
            continue
        # 「美谷G8030」这种品名前带中文系列的，索引时去掉中文前缀，
        # 让 ERP 里的 G8030-1 也能对上。
        short = norm_code(re.sub(r'^[\u4e00-\u9fff]+', '', code))
        idx.setdefault((color, short or code), info)
    _AUTH_EMPTY_INDEX = idx
    return idx


def _auth_match_by_color_code(line, code):
    if not line or not code:
        return None
    color = _auth_head_color(line)
    if not color:
        return None
    idx = _auth_empty_index()
    cand = norm_code(code)
    # 去掉中文前缀后的 ERP 编码，如 美谷G8030-1 -> G8030-1。
    cand_short = norm_code(re.sub(r'^[\u4e00-\u9fff]+', '', code))
    for c in {cand, cand_short}:
        for (col, key), info in idx.items():
            if col != color or len(key) < 3:
                continue
            # M7002-1 / M7002、G8030-1 / G8030、155A-7 / 155A-7
            if c == key or c.startswith(key) or c.endswith(key):
                return info
    return None


def _auth_match_all_by_color_code(line, code):
    """同色同品名的完整色库兜底（用于 美谷G8030-1 / 色号 1 这类非空记录）。"""
    if not line or not code:
        return None
    color = _auth_head_color(line)
    if not color:
        return None
    idx = _auth_all_index()
    cand = norm_code(code)
    cand_short = norm_code(re.sub(r'^[\u4e00-\u9fff]+', '', code))
    for c in {cand, cand_short}:
        for (col, key), info in idx.items():
            if col != color or len(key) < 4:
                continue
            if c == key or c.startswith(key) or c.endswith(key):
                return info
    return None


def _auth_match_by_code_only(code, std):
    """颜色不在色库样本里，但品名是色库明确“色号为空”的牛仔编码。

    例：用户提供的「深蓝色 / 蓝色 / 浅蓝色 + ZH707C」在标准色库里
    没有同色行，但 ZH707C 本身在库里所有牛仔行都是空色号；
    此时不能因为颜色没完全对上就退回把「特深蓝」当色号。
    """
    if not code or not std:
        return None
    # 只处理两类典型误判：色号是中文颜色词，或色号和品名完全相同。
    if not (is_color_text(std) or norm_code(std) == norm_code(code)):
        return None
    idx = _auth_empty_index()
    cand = norm_code(code)
    cand_short = norm_code(re.sub(r'^[\u4e00-\u9fff]+', '', code))
    for c in {cand, cand_short}:
        for (col, key), info in idx.items():
            if len(key) < 4:
                continue
            if c == key or c.startswith(key) or c.endswith(key):
                return info
    return None


def _auth_std_compatible(line, std):
    """权威表里的标准色只在和 ERP 行里的显式色号一致时采用。

    真实色库表存在「行写 HX6002-13、色号列却记 12」这种错位；
    F28170-A / SD301-1 也会被表拆成 A / 1。直接拿表覆盖会把整码拆坏，
    所以显式 (WFxxx) 前的码与表不一致时，保留 ERP 解析，不用错表值。
    """
    explicit = extract_wf_color_code(line)
    if not explicit:
        return True
    return norm_code(explicit) == norm_code(std)

def _apply_authoritative(line, reqs):
    """真实色库表命中时，用表里的品名/色号覆盖解析结果。
    表里品名为空则不覆盖款号（保留解析出的可用信息），色号为空则明确展示为空。"""
    info = _AUTH_MAP.get(_auth_key(line))
    # 只认大身面料是不是牛仔；领/袖/袋布上出现牛仔厂家不能把整行当牛仔
    is_denim_line = bool(reqs) and bool(getattr(reqs[0], 'is_denim', False))
    if not info and reqs and is_denim_line:
        # 色库整行精确匹配失败时，用「行首颜色 + 品名」兜底：
        # 广州市众合…-ZH707C-特深蓝 这类牛仔行没有“牛仔”二字，
        # 通用解析会把末尾“特深蓝”误当色号；表里 ZH707C 的色号其实是空。
        info = _auth_match_by_color_code(line, reqs[0].code)
        if not info:
            info = _auth_match_all_by_color_code(line, reqs[0].code)
        if not info:
            info = _auth_match_by_code_only(reqs[0].code, reqs[0].std_code or reqs[0].seq)
    if not info or not reqs:
        return reqs
    code = str(info.get('code') or '').strip()
    raw_std = info.get('std')
    std = str(raw_std if raw_std is not None else '').strip()
    for r in reqs:
        if code:
            r.code = code
        if std and (is_denim_line or _auth_std_compatible(line, std)):
            r.auth_std = std
            r.std_code = std
        elif raw_std == '':
            # 表里明确记录「色号为空」：牛仔的 155A-7 / ZH707C / M7002 就是这种。
            # 展示层用 auth_std='' 明确显示空；但 seq 继续用布料编码找图，
            # 不能把行首颜色或面料色名当标准色，也不能丢掉编码锚点。
            explicit = extract_wf_color_code(line)
            if explicit and re.fullmatch(r'[A-Za-z][A-Za-z0-9]{2,}\d[-_][A-Za-z]', explicit):
                # 表里色号列空，但 ERP 已写清 XXX456-A，A 不是独立标准色：
                # 保留整码，不能清空后让界面只剩一个 A 或空白。
                r.auth_std = explicit
                r.std_code = explicit
                r.seq = explicit
                continue
            r.auth_std = ''
            r.std_code = ''
            r.seq = r.code or ''
        else:
            # 表值缺失/与行内显式色号冲突：保留 ERP 解析结果，不用错值覆盖。
            r.auth_std = None
    return reqs


def _apply_denim_fields(r):
    """牛仔最后一道归一：品名/色号只能来自「梭织牛仔」表，颜色只留在行首。
    这一步覆盖前面所有启发式，保证同一面料串永远得到同一组字段。
    """
    if not getattr(r, 'is_denim', False):
        return
    code, std = _denim_lookup(r.fabric)
    if not code:
        return
    # XXX456-A / DC899M-B：表里的牛仔色号常为空，但 (WFxxx) 前的整码
    # 已经明确写了标准色后缀，不能把它清成空。
    explicit = extract_wf_color_code(r.fabric)
    if (explicit and re.fullmatch(r'[A-Za-z][A-Za-z0-9]{2,}\d[-_][A-Za-z]', explicit)
            and norm_code(explicit).startswith(norm_code(code))):
        r.code = code
        r.auth_std = explicit
        r.std_code = explicit
        r.seq = explicit
        return
    r.code = code
    r.auth_std = std          # 表里空就明确显示空
    r.std_code = std
    r.seq = std or code       # 无色号时用面料品名找图


SHARE_ROOT = r'\\172.21.11.221\后期部\标准色'
# 任何写入/覆盖都不允许落在该目录树的任何位置
SHARE_GUARD = r'\\172.21.11.221\后期部'
APP_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), '标准色查询助手')
CACHE_FILE = os.path.join(APP_DIR, 'index_cache.json')
IMG_EXT = ('.jpg', '.jpeg', '.png', '.jfif', '.webp')

# ---------------- 颜色归一化 ----------------
# 颜色同义词表：只用于比对，不改色单原文、不改色库内容、不回写任何数据。
# 首批确认的口径：「深蓝」= 「深兰」（车间/染色单长期把蓝写作兰）。
# 新增同义写法请登记到这里，不要在业务代码里写死 replace。
COLOR_WORD_SYNONYMS = {
    '深兰': '深蓝',
}
# 单字同义：蓝族的「兰」，但「兰花紫」这类花名不算，所以排除「兰花」组合。
COLOR_CHAR_SYNONYMS = {
    '兰': '蓝',
}
COLOR_CHAR_SYNONYM_SKIP = ('兰花',)

COLOR_RULES = [
    (('粉', '玫'), '粉'),
    (('紫', '香芋'), '紫'),
    (('蓝', '藏青', '青', '湖'), '蓝'),
    (('绿',), '绿'),
    (('黄', '金'), '黄'),
    (('橙', '橘'), '橙'),
    (('红', '朱', '枣'), '红'),
    (('棕', '咖', '巧克力', '卡其', '驼', '褐', '焦糖', '大地'), '咖'),
    (('灰',), '灰'),
    (('黑',), '黑'),
    (('白', '米', '杏', '奶'), '白'),
]


def apply_color_synonyms(c):
    """按同义词表做比对专用替换；受保护的组合（兰花）原样保留。"""
    s = str(c or '')
    if not s:
        return s
    for word, canon in COLOR_WORD_SYNONYMS.items():
        s = s.replace(word, canon)
    for ch, canon in COLOR_CHAR_SYNONYMS.items():
        if not ch:
            continue
        pattern = re.compile(re.escape(ch) + r'(?!花)')
        s = pattern.sub(canon, s)
    return s


def color_family(c):
    if not c:
        return ''
    s = norm_color(c)
    for kws, fam in COLOR_RULES:
        if any(k in s for k in kws):
            return fam
    return ''


# 颜色字 / 花型词：用来判断一段文字到底是颜色，还是设计师名、品类名
COLOR_CHARS = set('粉紫蓝绿黄橙红棕咖灰黑白米杏青金银褐驼彩兰橘')
COLOR_WORDS = ('卡其', '酒红', '藏蓝', '湖蓝', '杏色', '咖色', '驼色', '焦糖', '咖啡',
               '巧克力', '米白', '黑灰', '深灰', '浅灰', '杏咖', '粉棕', '蓝棕', '棕白', '黑白',
               '藏青', '军绿', '墨绿', '豆绿', '果绿', '天蓝', '宝蓝', '浅蓝', '深蓝',
               '灰蓝', '雾霾蓝', '香芋紫', '藕粉', '玫红', '橘红', '橙红', '砖红',
               '枣红', '深咖', '浅咖', '燕麦', '奶白', '奶油', '本白', '漂白', '银白',
               '柠檬黄', '姜黄', '嫩黄', '土黄', '银灰', '麻灰', '花灰', '烟灰', '中灰',
               '深驼', '浅驼', '红驼', '撞白黑', '撞色', '克色')
PATTERN_WORDS = ('条纹', '波点', '格子', '彩条', '迷彩', '印花', '撞色', '提花', '碎花',
                 '斑点', '圆点', '网点', '豹纹')
GARMENT_WORDS = ('卫衣', 'T恤', '短袖', '长袖', '裤', '裙', '拉架', '定制', '面料',
                 '布行', '纺织', '绒', '棉', '罗纹', '螺纹', '大身', '领子', '领口',
                 '裤腰', '上衣', '裤子', '袖子')
# 面料大类里的“子类名”，不是颜色。彩棉小卫衣尤其常被误当成色名。
# 3-彩棉拉架里既有彩棉拉架，也有彩棉小卫衣；6-日本棉里也有日本棉、棉氨。
FABRIC_TYPE_WORDS = ('彩棉小卫衣', '小卫衣', '日本棉', '棉氨', '锦棉', '卫衣料',
                     '世博绒', '云感绒', '包芯纱', '高弹包芯纱', '羊毛拉架',
                     '彩棉拉架', '仿棉拉架', '棉拉架', '膨体腈棉', '膨体晴棉',
                     '仿貂毛', '仿貂', '貂毛', '羊羔绒', '羊羔毛',
                     '坑条', '罗纹', '螺纹', '涤罗马', '锦棉罗马',
                     '莫代尔', '牛仔', '雪纺', '皮革', '针织印花', '仿羊绒',
                     '仿牛绒', '缎面', '毛纱', '拉架')

# 面料子类 → 钉钉分表（底层 sheet 名）。只用于排序加分，不硬过滤：
# 选中分类时仍按分类精确过滤；选“全部”时同分表候选优先，避免跨表抢色。
FABRIC_SHEET_HINTS = (
    ('彩棉小卫衣', '3-彩棉拉架'),
    ('彩棉拉架', '3-彩棉拉架'),
    ('日本棉', '6-日本棉&棉氨&锦棉'),
    ('棉氨', '6-日本棉&棉氨&锦棉'),
    ('仿棉拉架', '6-日本棉&棉氨&锦棉'),
    ('棉拉架', '6-日本棉&棉氨&锦棉'),
    ('锦棉罗马', '8-涤罗马&锦棉罗马'),
    ('锦棉', '6-日本棉&棉氨&锦棉'),
    ('云感绒', '7-云感绒&包芯纱'),
    ('包芯纱', '7-云感绒&包芯纱'),
    ('膨体腈棉', '7-云感绒&包芯纱'),
    ('膨体晴棉', '7-云感绒&包芯纱'),
    ('仿牛绒', '7-云感绒&包芯纱'),
    ('仿貂毛', '7-云感绒&包芯纱'),
    ('仿貂', '7-云感绒&包芯纱'),
    ('貂毛', '7-云感绒&包芯纱'),
    ('羊羔绒', '7-云感绒&包芯纱'),
    ('羊羔毛', '7-云感绒&包芯纱'),
    ('涤罗马', '8-涤罗马&锦棉罗马'),
    ('皮革', '11-皮革&针织印花&雪纺'),
    ('针织印花', '11-皮革&针织印花&雪纺'),
    ('雪纺', '11-皮革&针织印花&雪纺'),
    ('缎面', '11-皮革&针织印花&雪纺'),
    ('牛仔', '10-牛仔'),
)


def _denim_parts(fabric):
    """牛仔色单：`布谷牛仔-155A-7-特深蓝` → 厂家`布谷牛仔` + 面料品名`155A-7`。
    钉钉牛仔表的列是「色号 / 面料品名 / 厂家」，不是普通面料的“款号-色号”，
    所以不能把整段 `布谷牛仔-155A-7-特深蓝` 当款号去搜。
    """
    s = (fabric or '').strip()
    s = re.sub(r'^[\s\-—:：]*(?:大身|上衣|裤子|领子|领口|袖子|前片|后片)[:：]?', '', s)
    # 先找“字母/数字组成的面料品名”，如 155A-7、155B-8、G8030-1、LH2077-10
    m = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{0,4}\d{2,6}[A-Za-z]?(?:-\d{1,3})?)'
                  r'(?=[\s\-—:：\u4e00-\u9fff（(]|$)', s)
    if not m:
        return '', ''
    code = m.group(1)
    brand = s[:m.start()].strip(' -—:：')
    brand = re.sub(r'^(?:大身|上衣|裤子|领子|领口|袖子|前片|后片)[:：]?', '', brand).strip(' -—:：')
    # 牛仔常用「布谷牛仔-美谷G8030-1」：厂家只取第一个连字符前的品牌，
    # 后面的“美谷”是产品系列，不是厂家。
    brand = brand.split('-', 1)[0].strip(' -—:：')
    return brand, code


def _denim_core_code(code):
    """G8030-1 / 美谷G8030 / 美谷G8030-1 归一成 G8030。"""
    s = norm_code(code or '')
    s = re.sub(r'^[\u4e00-\u9fff]+', '', s)
    return s


def _denim_lookup(fabric):
    """用色库「梭织牛仔」行做确定性回填，返回 (品名, 色号)。
    色号只取表里的 9 列；表里空就是空，绝不把行首颜色塞进色号。
    """
    brand, parsed = _denim_parts(fabric)
    if not parsed:
        return '', ''
    cand = _denim_core_code(parsed)
    if not cand:
        return parsed, ''
    hits = []
    for rec in DENIM_DB:
        db_code = (rec.get('code') or '').strip()
        db_core = _denim_core_code(db_code)
        if not db_core:
            continue
        vendor = (rec.get('vendor') or '').strip()
        same_vendor = bool(vendor) and (vendor in (brand or '') or (brand or '') in vendor)
        exact = (cand == db_core)
        pref = cand.startswith(db_core + '-') or db_core.startswith(cand + '-')
        if not (exact or pref):
            continue
        # 同编码多颜色时，优先与行首颜色一致的记录
        color_ok = norm_code(rec.get('color') or '') == norm_code(_fabric_color_word(fabric))
        hits.append((0 if exact else 1, 0 if same_vendor else 1, 0 if color_ok else 1, rec))
    if hits:
        rec = sorted(hits, key=lambda x: x[:3])[0][3]
        return (rec.get('code') or parsed).strip(), (rec.get('std') or '').strip()
    # 钉钉 10-牛仔 有、色库没有的面料（如 DC899M）：品名保留，色号为空
    return parsed, ''


def _fabric_color_word(fabric):
    m = re.search(r'[-－]([\u4e00-\u9fff]{1,8})\s*[（(]WF\d', fabric or '', re.I)
    return m.group(1) if m else ''


def _looks_like_denim(fabric):
    """牛仔判定：品牌白名单 + 色库里出现过的牛仔面料编码。
    品牌白名单覆盖不到的（安徽棉田/千汇/美谷等），靠编码兜底。
    """
    f = fabric or ''
    if any(h in f for h in DENIM_HINTS):
        return True
    for c in DENIM_CODES:
        core_c = _denim_core_code(c)
        if len(core_c) < 4:
            continue
        # 编码后不能紧跟字母数字，避免 M7002 命中 M70021 之类
        if re.search(r'(?<![A-Za-z0-9])' + re.escape(core_c) +
                     r'(?![A-Za-z0-9])', f, re.I):
            return True
    return False


# 面料分表里的“标准色卡参考 SKU”：
# 每个品类都有一组用同一件样衣拍的标准色卡（例如 1-世博绒的 EZtrd180，
# 同一件灰色卫衣从 89/90/91/92……一路拍下来）。这些记录才是色库里的
# “标准色”，不能拿同色号但不同款/不同拍摄批次的商品图顶替。
_STD_REF_SKUS = {}


def learn_standard_refs(records):
    """从每个面料分表里找出“覆盖色号最多”的参考 SKU。

    标准色卡 view 是用同一件样衣逐色拍的；该 SKU 往往覆盖该品类
    最多的不同色号。比如 1-世博绒的 EZtrd180 覆盖 55 个色号。
    只取第一名，避免把普通大货款的同色图也抬成标准色。
    """
    global _STD_REF_SKUS
    buckets = {}
    for rec in records or []:
        sid = (rec.get('sheet_id') or rec.get('sheet') or '').strip()
        sku = (rec.get('sku') or '').strip()
        code = (rec.get('std_code') or rec.get('code') or '').strip()
        if not (sid and sku and code):
            continue
        buckets.setdefault(sid, {}).setdefault(sku, set()).add(code)
    refs = {}
    for sid, skus in buckets.items():
        ranked = sorted(skus.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        if not ranked:
            continue
        sku, codes = ranked[0]
        # 参考样衣至少要覆盖 8 个色号，避免小表/单款被误判
        if len(codes) >= 8:
            refs[sid] = {sku}
    _STD_REF_SKUS = refs
    return refs


def is_standard_record(rec):
    """记录本身是否带钉钉「标准色」字段（不是参考样衣猜测）。"""
    return bool((rec or {}).get('is_std'))


def is_test_table_standard(rec, req=None):
    """标准色集合里已勾「标准色」、且色号精确对上的记录。
    标准色集合是产品侧的权威标准色，同一色号即使颜色中文写得不同，
    也应先按标准色集合这张标准卡，不要降级成“同码异色”。
    """
    rec = rec or {}
    if not str(rec.get('sheet') or '').startswith('标准色集合'):
        return False
    if not is_standard_record(rec):
        return False
    if req is None:
        return True
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip().strip('#')
    if not std or not test_table_code_exact(rec, std):
        return False
    # 厂家 + 面料品名 + 色号三项同时命中时，标准色集合这条记录就是产品侧标准卡。
    # 颜色列写“浅色配白色深色配黑色”这种备注，也不能再降级成同码异色。
    brand = str(getattr(req, 'brand', '') or '')
    if brand and is_color_text(brand):
        # 华楹满江红 / 红蜻蜓 这类厂家名里带颜色字，不能当颜色；
        # 用完整厂家（含“纺织/布行”）判，避免被 is_color_text 误杀。
        brand = str(getattr(req, 'vendor', '') or brand)
    maker = record_maker(rec)
    if brand and maker and not is_color_text(brand):
        b_norm = product_code_key(brand) or brand
        m_norm = product_code_key(maker) or maker
        if b_norm not in m_norm and m_norm not in b_norm:
            if not _same_fabric_code(req, rec) and not _test_record_brand_match(req, rec):
                return False
    code = str(getattr(req, 'code', '') or '').strip()
    fabric_name = record_fabric_name(rec)
    note_blob = product_code_key(
        ' '.join(str(rec.get(k) or '') for k in ('fabric', 'text', 'fname')))
    if code and (
        (fabric_name and fabric_field_matches(fabric_name, getattr(req, 'fabric', '')))
        or (fabric_name and product_code_key(code) in product_code_key(fabric_name))
        or (fabric_name and product_name_similar(code, fabric_name))
        or (fabric_name and _fabric_name_is_generic(fabric_name, req))
        or (note_blob and product_code_key(code) in note_blob)
    ):
        return True
    # 标准色集合标准卡也必须和这次色单的厂家/面料品名对得上：

    # 不能因为表里也有一张 code=3 的白卡，就把 HX6002-3 的测试卡抢过来。
    blob = ' '.join(str(v or '') for v in (
        rec.get('fabric'), rec.get('fname'), rec.get('text'),
        record_fabric_name(rec), record_maker(rec)))
    brand = str(getattr(req, 'brand', '') or '')
    if brand and is_color_text(brand):
        # 华楹满江红 / 红蜻蜓 这类厂家名里带颜色字，不能当颜色；
        # 用完整厂家（含“纺织/布行”）判，避免被 is_color_text 误杀。
        brand = str(getattr(req, 'vendor', '') or brand)
    maker = record_maker(rec)
    code = str(getattr(req, 'code', '') or '').strip()
    brand_hit = bool(
        brand and len(brand) >= 2 and not is_color_text(brand)
        and (brand in blob or (maker and (maker in brand or brand in maker))))
    code_key = product_code_key(code)
    blob_key = product_code_key(blob)
    alias_hit = record_fabric_alias_match(rec, req, code)
    name_hit = bool(code and fabric_name and product_name_similar(code, fabric_name))
    code_hit = bool(
        alias_hit or (code_key and len(code_key) >= 2
        and (code_key in blob_key or name_hit)))
    if code:
        # 有产品款号时，必须款号真的写在这张图记录里。
        # 这条规则挡住了 SD3118-25 拿 SD2503 的黄色测试卡顶白色标准卡。
        if not code_hit:
            return False
    elif not brand_hit:
        return False
    # 纯色色单不能拿组合条纹测试卡：HL3256 的「咖蓝条」同时含两个色号，
    # 虽然色号对得上，但它不是浅咖啡纯色标准卡。
    if record_is_combo(rec) and not request_is_pattern(req):
        return False
    # 标准色集合色名写得粗可以，但不能把「藏蓝」当「浅蓝」、把「黄色」当「白色」。
    # 275 是产品侧已确认的特殊口径：标准色集合写灰杏，色单写烟紫，图确实是同一张标准卡。
    target = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '').strip()
    rec_colors = [str(rec.get('color') or '').strip()] + [
        str(c or '').strip() for c in (rec.get('colors') or [])]
    rec_colors = [c for c in rec_colors if c]
    if target and rec_colors:
        cs = max(color_similarity(target, c) for c in rec_colors)
        if cs < 75:
            exception = (
                std == '275' and '烟紫' in target
                and any('灰杏' in c for c in rec_colors)
            )
            # 标准色集合同义色名：燕麦灰/白花灰、肉蔻色/烟紫/灰杏 是同一张产品标准卡；
            # 只在该标准色号确实命中时放行，避免把 4 号藏蓝当 4 号浅蓝。
            alias_ok = test_color_equivalent(target, rec_colors)
            pattern_ok = request_is_pattern(req) and record_is_combo(rec)
            if not exception and not alias_ok and not pattern_ok:
                return False
    return True


def _color_family(text):
    """把中文颜色名归到可比对的大类（只用于标准色集合无颜色字段时按图选卡）。"""
    c = norm_color(str(text or '').strip())
    if not c:
        return ''
    if re.search(r'黑|墨|炭黑', c):
        return 'black'
    if re.search(r'白|本白|漂白', c) and '花' not in c:
        return 'white'
    if re.search(r'灰|花灰|燕麦|烟灰|银灰', c):
        return 'gray'
    if re.search(r'藏|海军|蓝|青', c):
        return 'blue'
    if re.search(r'绿|橄榄|鼠尾草|豆绿', c):
        return 'green'
    if re.search(r'红|酒红|枣红|赤|莓', c):
        return 'red'
    if re.search(r'粉|玫|樱|桃', c):
        return 'pink'
    if re.search(r'黄|鹅黄|柠檬', c):
        return 'yellow'
    if re.search(r'棕|咖|褐|驼|卡其|杏|肉蔻|巧克力|茶', c):
        return 'brown'
    if re.search(r'紫|葡萄|烟紫', c):
        return 'purple'
    if re.search(r'橘|橙', c):
        return 'orange'
    return ''


def image_color_family(path):
    """取缩略图中央服装块的主色，给没有颜色列的标准色集合卡做同码消歧。"""
    if not path:
        return ''
    try:
        from PIL import Image
        im = Image.open(path).convert('RGB')
        w, h = im.size
        crop = im.crop((int(w * 0.28), int(h * 0.24),
                        int(w * 0.72), int(h * 0.78)))
        crop = crop.resize((24, 24))
        px = list(crop.getdata())
        # 去掉接近纯白的背景像素，再取剩余像素均值。
        body = [p for p in px if not (p[0] > 238 and p[1] > 238 and p[2] > 238)]
        if not body:
            return 'white'
        r = sum(p[0] for p in body) / len(body)
        g = sum(p[1] for p in body) / len(body)
        b = sum(p[2] for p in body) / len(body)
        mx, mn = max(r, g, b), min(r, g, b)
        v = mx / 255.0
        s = 0 if mx == 0 else (mx - mn) / mx
        if v < 0.24:
            return 'black'
        if s < 0.10:
            return 'white' if v > 0.86 else 'gray'
        # 粗分色相：红/棕/黄/绿/蓝/紫/粉。
        if b >= r and b >= g:
            return 'blue' if (b - r) > 12 else ('purple' if r > g else 'gray')
        if g >= r and g >= b:
            return 'green'
        if r > g >= b:
            return 'brown' if v < 0.62 else ('orange' if g > b + 18 else 'red')
        return 'red'
    except Exception:
        return ''


def record_text_color_score(rec, req):
    """把标准色集合记录里所有颜色/面料文字与色单目标比一遍，按文字命中排序。"""
    target = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '').strip()
    if not target:
        return 0
    vals = [str(rec.get('color') or ''), str(rec.get('pic_color') or '')]
    vals += [str(c or '') for c in (rec.get('colors') or [])]
    vals += [str(rec.get('fabric') or ''), str(rec.get('text') or ''),
             str(rec.get('fname') or '')]
    vals = [v for v in vals if v]
    if test_color_equivalent(target, vals):
        return 115
    return max((color_similarity(target, v) for v in vals), default=0)


def image_color_score(rec, req):
    """标准色集合同色号多张图时，用图片主色把与色单颜色相符的卡排前面。"""
    target = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '').strip()
    tf = _color_family(target)
    if not tf:
        return 0
    path = rec.get('thumb') or rec.get('path') or ''
    fam = image_color_family(path)
    if not fam:
        return 0
    if fam == tf:
        return 100
    # 白/灰是相邻色，浅色卡不至于完全排到最后。
    if {fam, tf} <= {'white', 'gray'}:
        return 80
    return 0


def test_table_candidate(rec, req=None):
    """严格查标准色集合时的候选底线：标准色号对上，且产品款号/面料品名对得上。

    不拿正式表或共享盘兜底，也不因为标准色集合颜色中文写得粗就整条丢掉。
    是否绿色「标准色」仍由 is_test_table_standard 再判一次。
    """
    rec = rec or {}
    if not str(rec.get('sheet') or '').startswith('标准色集合'):
        return False
    if not is_standard_record(rec):
        # 标准色集合有些记录没有勾「标准色」，但「厂家/面料品名/色号」
        # 字段是真实存在的；严格模式应显示“表内未标”，不能直接当无此色。
        if req is None:
            return False
    if req is None:
        return True
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip().strip('#')
    if not std or not test_table_code_exact(rec, std):
        return False
    # 标准色集合同一张图可能被复制到多条记录（E2T= DSC139282-A，ECbv=W400），
    # 色号是字母+数字时必须看这行自己的色号，不能拿同图的 W400 记录顶 DSC。
    rec_code = norm_code(rec.get('code'))
    std_norm = norm_code(std)
    if re.search(r'[A-Za-z]', std) and rec_code and re.search(r'[A-Za-z]', rec_code):
        if std_norm not in rec_code and rec_code not in std_norm:
            return False
    code = str(getattr(req, 'code', '') or '').strip()
    fabric_name = record_fabric_name(rec)
    brand = str(getattr(req, 'brand', '') or '')
    if brand and is_color_text(brand):
        # 华楹满江红 / 红蜻蜓 这类厂家名里带颜色字，不能当颜色；
        # 用完整厂家（含“纺织/布行”）判，避免被 is_color_text 误杀。
        brand = str(getattr(req, 'vendor', '') or brand)
    maker = record_maker(rec)
    # 厂家字段必须对得上；标准色集合里同款号同色号的不同厂家不能互相顶替。
    if brand and maker and not is_color_text(brand):
        b_norm = product_code_key(brand) or brand
        m_norm = product_code_key(maker) or maker
        if b_norm not in m_norm and m_norm not in b_norm:
            # 杰盛毛纱 vs 杰盛纺织 是同一家，不能用全串包含把整组 601 卡判死。
            # HX6002 这类厂内共用色卡会在标准色集合里标不同供样厂（宏兴/瑞利/潮艺），
            # 只要面料编码完全一致，厂家字段不能把真实标准卡挡成“无此色”。
            if not _same_fabric_code(req, rec) and not _test_record_brand_match(req, rec):
                return False
    # 厂家 + 面料品名 + 色号三项同时命中时，标准色集合这条记录就是权威：
    # 不能再被颜色中文（如“浅色配白色深色配黑色”）或组合卡判断挡掉。
    if code:
        note_blob = product_code_key(
            ' '.join(str(rec.get(k) or '') for k in ('fabric', 'text', 'fname')))
        if fabric_name and fabric_field_matches(fabric_name, getattr(req, 'fabric', '')):
            return True
        if fabric_name and product_code_key(code) in product_code_key(fabric_name):
            return True
        if fabric_name and product_name_similar(code, fabric_name):
            return True
        if fabric_name and _fabric_name_is_generic(fabric_name, req):
            return True
        if record_fabric_alias_match(rec, req, code):
            return True
        if note_blob and product_code_key(code) in note_blob:
            return True
        # 标准色集合有品名字段时，同厂家同色号但面料品名不同的记录一律不算。
        return False
    # 10027（牛奶丝双面磨毛）这类色单没有单独款号，只剩「厂家 + 面料品名 + 色号」：
    # 不能只靠厂家同就放行同厂家的其他面料卡，必须有品名/别名证据。
    if (not code and re.match(r'^\d{4,5}（', getattr(req, 'fabric_name', ''))
            and not record_fabric_alias_match(rec, req)):
        return False
    # 纯色色单不能拿组合条纹测试卡。
    if record_is_combo(rec) and not request_is_pattern(req):
        return False
    target = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '').strip()
    rec_colors = [str(rec.get('color') or '').strip()] + [
        str(c or '').strip() for c in (rec.get('colors') or [])]
    rec_colors = [c for c in rec_colors if c]
    color_ok = True
    if target and rec_colors:
        cs = max(color_similarity(target, c) for c in rec_colors)
        color_ok = (cs >= 75) or test_color_equivalent(target, rec_colors)
        if not color_ok:
            return False
    blob = ' '.join(str(v or '') for v in (
        rec.get('fabric'), rec.get('fname'), rec.get('text'),
        fabric_name, maker))
    code_match = bool(code and product_code_key(code) in product_code_key(blob))
    brand_hit = bool(
        brand and not is_color_text(brand)
        and (brand in blob or (maker and (maker in brand or brand in maker))))
    # 短色号（1/2/4/25）和花型条纹重码极多：必须再有厂家/面料品名证据，
    # 不能只凭色号 1 就把盛扬的测试卡当成盛纺 SD2503 的卡。
    if len(std) <= 2 or request_is_pattern(req):
        if code and not code_match and not brand_hit:
            return False
    elif code and not code_match:
        # 长色号（147/430）已经有明确的「面料品名」字段时，
        # 字段为空又没有款号证据的卡不再靠颜色碰运气。
        if not fabric_name and len(std) > 2:
            return False
        # 标准色集合本身没有写明这个产品款号时，用颜色/花型证据兜底，
        # 不能因为标准色集合字段少就把真实测试卡整条清空。
        if not (color_ok or request_is_pattern(req)):
            return False
    return True


def is_standard_ref(rec):
    """当前记录是否是本面料品类的标准色卡参考样衣。"""
    sid = str((rec or {}).get('sheet_id') or (rec or {}).get('sheet') or '').strip()
    sku = str((rec or {}).get('sku') or '').strip()
    return bool(sku and sku in _STD_REF_SKUS.get(sid, ()))


def learn_denim_from_records(records):
    """从钉钉「10-牛仔」分表动态学习厂家和面料编码。
    以后新增牛仔厂家/编码，不用重新打包，下一次同步后自动识别。
    """
    global DENIM_HINTS, DENIM_CODES
    vendors = set(DENIM_HINTS)
    codes = set(DENIM_CODES)
    for rec in records or []:
        if (rec.get('sheet') or '') != '10-牛仔':
            continue
        fabric = str(rec.get('fabric') or rec.get('text') or '')
        # 去掉行首颜色后，大身厂家在「大身_/大身:」到第一个连字符之间
        m = re.search(r'大身[_：: ]+([^\-\]]{2,30}?)(?=\s*[-－])', fabric)
        brand = (m.group(1).strip(' _[]') if m else '')
        if brand and re.search(r'纺织|牛仔|布行|织造|公司|植绒', brand):
            brand = re.sub(r'^[\u4e00-\u9fff]{1,4}市', '', brand)
            vendors.add(brand)
        _b, code = _denim_parts(re.sub(r'^.*?大身[_：: ]*', '', fabric))
        if code:
            codes.add(code)
            core_c = _denim_core_code(code)
            if core_c and len(core_c) >= 4:
                codes.add(core_c)
    DENIM_HINTS = tuple(vendors)
    DENIM_CODES = tuple(codes)


# 单独写出的面料款号和色卡编号，例如 Z30097-TC22905-A。
# 必须有两个独立编号，避免将单独的牛仔款号 155A-7 当成色号。
_FABRIC_AND_CARD = re.compile(
    r'(?<![A-Za-z0-9])(?P<fabric>[A-Za-z]{1,5}\d{3,10}[A-Za-z]{0,2})'
    r'\s*[-－—]\s*(?P<card>[A-Za-z]{1,6}\d{5,12})'
    r'\s*[-_－—]\s*(?P<suffix>[A-Za-z])(?![A-Za-z0-9])', re.I)


def _explicit_fabric_card(fabric):
    match = _FABRIC_AND_CARD.search(fabric or '')
    if not match:
        return '', ''
    return match['fabric'], f"{match['card']}-{match['suffix'].upper()}"


def _std_code_for_request(fabric, seq=''):
    """(WFxxx) 前面的编码才是标准色；没有 WF 时，末尾色号/花号就是标准色。
    牛仔例外：先用 _denim_parts 取完整面料品名，避免 G8030-1 被只取成 1。
    """
    explicit = extract_wf_color_code(fabric)
    # 牛仔里的 XXX456-A / DC899M-B：A/B 是标准色整码后缀，不能只留底码。
    if (explicit and re.fullmatch(r'[A-Za-z][A-Za-z0-9]{2,}\d[-_][A-Za-z]', explicit)):
        if '牛仔' in (fabric or '') or any(h in (fabric or '') for h in DENIM_HINTS):
            _brand, dcode = _denim_parts(fabric)
            if dcode and norm_code(explicit).startswith(norm_code(dcode)):
                return explicit
    if '牛仔' in (fabric or '') or any(h in (fabric or '') for h in DENIM_HINTS):
        _brand, code = _denim_parts(fabric)
        if code and re.search(r'[A-Za-z]', code):
            return code
    if explicit:
        return explicit
    # 没有 (WFxxx) 的普通色单：`杰盛高弹包芯纱-805` -> 805；
    # `主色：619黑色` -> 619；`主色 军绿E657` -> E657。
    seq = (seq or '').strip()
    # 无方括号的手写色单常把颜色跟在色号后面：HX6002-3 白色 / E657 军绿。
    # 标准号只取前面的编码，别把“3 白色”整段写进 std_code，
    # 否则标准库粗筛会拿“3 白色”去匹配，真正的白色记录反而被漏掉。
    seq = re.sub(r'\s+[\u4e00-\u9fff].*$', '', seq).strip()
    if seq and re.search(r'[0-9]', seq) and not _is_fabric_type_word(seq):
        return seq
    return ''


_WF_STYLE_RE = re.compile(
    r'^(?:[A-Za-z]{1,8}\d{2,8}[A-Za-z]{0,2}|\d{4,8}[A-Za-z]{0,2}|\d{2,3}[A-Za-z]|\d{1,2}[A-Za-z]\d{2,6})$', re.I)


def _clean_style_token(t):
    """去掉品牌/面料中文与 # 标记，只留款号主体：RL757#磨毛 -> RL757。"""
    t = (t or '').strip(' -_#＃')
    t = re.sub(r'^[\u4e00-\u9fff]+', '', t)
    t = re.sub(r'[\u4e00-\u9fff]+$', '', t)
    return t.strip(' -_#＃')


# 克重/纱支/丹尼数这类规格段不能并进色号：
# SD2548-10支精棉卫衣-120-A -> 120-A，10027-190g牛奶丝-5 -> 5
_SPEC_TOKEN_RE = re.compile(
    r'^(?:\d+(?:\.\d+)?(?:支|g|G|D|d|S|s|cm|CM|克|旦))', re.I)


def _is_spec_token(t):
    return bool(_SPEC_TOKEN_RE.match((t or '').strip()))


def _family_token(t):
    """提取纱支/绒类面料名：南翔2/32支棉纱 -> 2/32支棉纱；2/28S 高弹包芯纱 保留。"""
    t = (t or '').strip(' -_#＃')
    t = re.sub(r'^[\u4e00-\u9fff]+', '', t).strip()
    return re.sub(r'\s+', '', t)


_COLOR_NAME_RE = re.compile(
    r'^(?:本白|漂白|特白|米白|军绿|军绿[色]?|卡其[色]?|咖啡[色]?|'
    r'[\u4e00-\u9fff]{1,6}(?:色|蓝|黑|白|红|绿|灰|粉|黄|橙|紫|棕|咖|米|杏|金|银|青|茶)|'
    r'[咖橘橙粉紫黑白灰蓝绿红黄棕米杏青])$')


def _looks_color_name(s):
    """纯中文色名（黑色/固色黑/卡其色）是真实标准色，但不能把
    “配大身色/染大身色/对里布染色”这类工艺说明当色名。"""
    s = (s or '').strip(' -_#＃')
    if not s or len(s) > 8:
        return False
    if re.search(r'配|染|主布|里布|大身|对里|色织|本布|拼色', s):
        return False
    return bool(_COLOR_NAME_RE.fullmatch(s))


# 带后缀的面料编码后紧跟品名说明，括号里的克重不能参与色号拆分。
# 手工行的尾部色号可能已经由 parse_fabric_color 拆出，此时只回填面料编码。
_ANNOTATED_STYLE = re.compile(
    r'(?<![A-Za-z0-9])(?P<style>[A-Za-z]{1,8}\d{3,12}-[A-Za-z])\s*'
    r'\((?P<spec>[^()]*[\u4e00-\u9fff][^()]*)\)\s*'
    r'(?:[-—]\s*(?P<card>[A-Za-z]{1,8}\d{2,12}(?:-[A-Za-z])?)'
    r'\s*(?P<color>[\u4e00-\u9fff]{0,8}))?$', re.I)


def _annotated_style(text):
    match = _ANNOTATED_STYLE.search(text or '')
    return match if match and _is_fabric_type_word(match['spec']) else None


def fabric_weight_conflict(req, rec):
    """只比较双方同款面料说明中明确标出的克重。"""
    weights = []
    for text in (req.fabric, rec.get('fabric')):
        line = (text or '').translate(_ERP_TRANS).strip()
        style = _annotated_style(re.sub(r'\.(?:jpe?g|png)$', '', line, flags=re.I))
        if not style or norm_code(style['style']) != norm_code(req.code):
            return None
        grams = re.findall(r'(?<!\d)(\d{2,4})\s*(?:gsm|g|克)(?![A-Za-z])', style['spec'], re.I)
        if len(grams) != 1:
            return None
        weights.append(int(grams[0]))
    return tuple(weights) if weights[0] != weights[1] else None


def _style_color_no_wf(s):
    """没有 (WFxxx) 的色单：仍按“最后一段是色号、前面是款号”拆。
    例：瑞利180g彩棉拉架-20 -> 瑞利180g彩棉拉架 / 20；
        BS-1255-HR28361-A -> HR28361 / A；
        RL-60-50 -> RL-60 / 50。
    纯中文色名结尾（如 加厚S278-黑色）不当色号，避免把色名冒充标准色。
    """
    s = (s or '').replace('（', '(').replace('）', ')')
    if '牛仔' in s or any(h in s for h in DENIM_HINTS):
        return '', ''
    annotated = _annotated_style(s)
    if annotated:
        return annotated['style'], annotated['card'] or ''
    # 括号里单独写的数字/号色，才是这一条的标准色：
    # HX6002-（52）TH250832349-A -> 品名 HX6002，色号 52
    # Q25102262-A（61号色）      -> 品名 Q25102262-A，色号 61
    bm = re.search(r'[（(]\s*(\d{1,4})\s*(?:号|色)?\s*[)）]', s)
    if bm:
        left = s[:bm.start()].strip(' -_')
        return left, bm.group(1)
    # RL-60/50 的 / 后面是短色号；但 杰盛2/28支高弹包芯纱 的 / 是纱支规格，
    # 不能把整段切成“杰盛毛纱 / 杰盛2”，否则标准色永远拿不到 539/AC049。
    pre = s.strip(' -_')
    sm = re.search(r'\s*/\s*([A-Za-z0-9#]{1,6})\s*$', pre)
    if sm:
        pre = pre[:sm.start()].strip(' -_')
    pre = re.sub(r'[（(](?:[\u4e00-\u9fff]+|[wW]\d{1,4})[）)]', '', pre).strip(' -_()（）')
    m = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{1,6}-\d{1,4})-([A-Za-z0-9][A-Za-z0-9\-]*)$', pre)
    if m:
        return m.group(1), m.group(2)
    toks = [t.strip() for t in re.split(r'[-－—]', pre) if t.strip()]
    if len(toks) < 2:
        return '', ''
    last_raw = toks[-1].strip(' -_#＃')
    if not last_raw:
        return '', ''
    # 纯中文色名：加厚S278-黑色 / 锦仿棉4级牢度-固色黑 / PLRO017-卡其色
    if _looks_color_name(last_raw):
        for j in range(len(toks) - 2, -1, -1):
            t = toks[j].strip(' -_#＃')
            if t and not _is_spec_token(t):
                return t[:40], last_raw
        return '', ''
    last = _clean_style_token(last_raw)
    # 裸 WFxxx（没有括号、没有花号）只是底布编号，不是标准色：
    # 宏华智科-耐磨拉架200G-WF033 -> 品名 耐磨拉架200G，色号空，避免把 WF033 冒充标准色。
    if re.fullmatch(r'WF\d{2,4}', last.upper()):
        for j in range(len(toks) - 2, -1, -1):
            t = toks[j].strip(' -_#＃')
            if t and not _is_spec_token(t):
                return t[:40], ''
        return '', ''
    if not last or _is_spec_token(last):
        return '', ''
    if not re.search(r'\d', last) and not re.fullmatch(r'[A-Za-z]', last):
        return '', ''
    # 单字母色号（HR28361-A / T-044936-B / 27825112034-B）要求前一段本身是款号
    if re.fullmatch(r'[A-Za-z]', last):
        prev_clean = _clean_style_token(toks[-2])
        if not (re.search(r'\d', prev_clean)
                and (re.fullmatch(r'[A-Za-z]{0,8}\d{2,12}', prev_clean)
                     or _WF_STYLE_RE.fullmatch(prev_clean))):
            return '', ''
    for j in range(len(toks) - 2, -1, -1):
        t = toks[j].strip(' -_#＃')
        if _is_spec_token(t) or not t:
            continue
        if re.search(r'\d', t) or _WF_STYLE_RE.fullmatch(_clean_style_token(t)):
            # YK04064-51045 / SD301-1：最后一段是色号，前一段是款号
            return t[:40], last_raw
    # 前面没有数字款号时：瑞利彩棉拉架-A73号定制白 / 日本棉-D-18
    # 只有纯数字，或带中文的定制色名，才把最后一段当色号；
    # CA224 这种纯英文数字结尾更像款号，不硬当色号。
    if re.fullmatch(r'[0-9]+[#＃]?', last_raw) or re.search(r'[\u4e00-\u9fff]', last_raw):
        for j in range(len(toks) - 2, -1, -1):
            t = toks[j].strip(' -_#＃')
            if t and not _is_spec_token(t):
                return t[:40], last_raw
    return '', ''


_WF_ALPHA_SUFFIX_RE = re.compile(
    r'([A-Za-z]{1,10}\d{2,10})[-_]([A-LN-Za-l-n-z])$', re.I)


def _trim_wf_tail(tail):
    """色号尾巴里混进工艺短段时，只保留真正的 `底码-字母后缀`。

    KS060698CM-D-C1-Y09408L-A -> Y09408L-A
    不能把 D/C1 这些面料工艺段拼进标准色，也不能把 T-044989-A 的 T 丢掉。
    """
    parts = [p for p in re.split(r'[-_]', tail or '') if p]
    if len(parts) < 3 or not re.fullmatch(r'[A-Za-z]', parts[-1]):
        return tail
    for i in range(len(parts) - 2, -1, -1):
        p = parts[i]
        # 字母+数字底码：Y09408L-A / DSH141766-A
        if re.fullmatch(r'[A-Za-z]{1,10}\d{2,10}', p):
            if i >= 1 and all(len(x) <= 3 for x in parts[:i]):
                return '-'.join(parts[i:])
            return tail
        # 纯数字底码：120-A；只有前面夹了两个以上工艺短段时才裁
        if re.fullmatch(r'\d{2,10}', p):
            if i >= 2 and all(len(x) <= 3 for x in parts[:i]):
                return '-'.join(parts[i:])
            return tail
    return tail


def _split_multi_color_head(head):
    """把「2黑色,2白色」「米色,白色,2黑色」拆成单色。

    只拆“数量+中文色名”这种一格里多色的写法，避免把普通带逗号的
    面料描述误拆。数量只用于表格展示，不进颜色名。
    """
    segs = [s.strip() for s in re.split(r'[,，]', str(head or '')) if s.strip()]
    if len(segs) < 2:
        return []
    out = []
    for s in segs:
        m = re.fullmatch(r'\d{0,2}\s*([\u4e00-\u9fff]{1,10})', s)
        if not m:
            return []
        out.append(m.group(1))
    return out


def _clean_seq_text(v):
    """表格里偶发的「花灰色/（DSC140979-B)」会把斜杠和括号带进色号。

    只清理“以斜杠开头”的脏色号，正常括号色号（如 (61) 号色）不动。
    """
    s = str(v or '').strip()
    if not s:
        return ''
    if s[:1] in ('/', '／'):
        s = re.sub(r'^[/／]+\s*[（(]?\s*', '', s)
        s = s.rstrip('）)')
        s = s.strip(' -_/／')
    return s


# A9#-A、1420#-B 的 # 属于完整色号，须在按连字符拆段、清除尾部 # 之前识别。
_HASH_CARD = re.compile(
    r'(?<![A-Za-z0-9])(?P<base>[A-Za-z]{0,8}\d{1,12})[#＃][-－—](?P<suffix>[A-Za-z])'
    r'(?=\s*(?:\(\s*WF\d{1,6}\s*\)|$))', re.I)


def _hash_card(fabric):
    match = _HASH_CARD.search(fabric)
    if not match:
        return '', ''
    prefix = fabric[:match.start()].rstrip(' -－—')
    style = _clean_style_token(re.split(r'[-－—]', prefix)[-1])
    return (style if _WF_STYLE_RE.fullmatch(style) else '',
            f"{match['base']}#-{match['suffix'].upper()}")


def wf_style_color(fabric):
    """从 (WFxxx) 前面拆出「款号 / 色号」。

    色单里的真实写法是「厂家-面料-品名-色号(WFxxx)」：
      盛氏布行-SD2503-167(WF018)      -> SD2503 / 167
      杰盛纺织-V5766-QH266645(WF006)  -> V5766 / QH266645
      杰盛纺织-V5766-266303-A(WF002)  -> V5766 / 266303-A
      盛氏布行-棉氨条纹-62090-1#(WF001) -> 62090 / 1#
      瑞利纺织-RL757#磨毛-T-044936-B(WF071) -> RL757 / T-044936-B

    关键：款号取第一个像款号的片段，色号取它后面的**全部**片段；
    不能把 SD2503-167 整段当标准色，也不能把 QH266645 抢成款号。
    牛仔由 _denim_parts 专门处理，这里直接跳过，避免 155A-7-特深蓝 被拆坏。
    """
    s = (fabric or '').replace('（', '(').replace('）', ')')
    if '牛仔' in s or any(h in s for h in DENIM_HINTS):
        return '', ''
    style, card = _hash_card(s)
    if style and card:
        return style, card
    wm = re.search(r'\(\s*WF\d{1,6}\s*\)', s, re.I)
    if not wm:
        return _style_color_no_wf(s)
    pre = s[:wm.start()].strip(' -_－—')
    # XXX456-A(WF001)：WF 前只有一个“底码-A”，A 不是独立标准色，
    # 必须把底码一起当成标准色整码，否则会把 A 当款号/色号去查。
    # 仅当 A 前面没有别的款号段时成立；RL062-BNR223181-A 仍按 RL062 / BNR223181-A 拆。
    am = _WF_ALPHA_SUFFIX_RE.search(pre)
    if am:
        left = pre[:am.start()].strip(' -_')
        left_toks = [t for t in re.split(r'[-－—]', left) if t.strip()]
        has_style = any(_WF_STYLE_RE.fullmatch(_clean_style_token(t))
                        for t in left_toks)
        if not has_style:
            base = am.group(1)
            return base, f'{base}-{am.group(2).upper()}'
    # RL-60-50 / RL-20-277：款号本身带连字符，最后一截才是色号
    m = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{1,6}-\d{1,4})-([A-Za-z0-9][A-Za-z0-9\-]*)$', pre)
    if m:
        return m.group(1), m.group(2)
    # 只去掉“高牢度/磨毛/w400”这类中文或后处理括号；
    # HX6002-（52）TH... 里的（52）是色号的一部分，必须保留。
    pre = re.sub(r'[（(](?:[\u4e00-\u9fff]+|[wW]\d{1,4})[）)]', '', pre).strip(' -_()（）')
    toks = re.split(r'[-－—]', pre)
    for i, t in enumerate(toks):
        # 纱支/绒类面料名做款号：南翔2/32支棉纱-C356、2/28S高弹包芯纱-E958
        fam = _family_token(t)
        if (re.search(r'\d', fam) and re.search(r'[支纱绒布棉丝]', fam)
                and not _WF_STYLE_RE.fullmatch(fam) and i + 1 < len(toks)):
            tail_parts = [_clean_style_token(x) for x in toks[i + 1:]
                          if not _is_spec_token(x)]
            tail = '-'.join(x for x in tail_parts if x).strip(' -_')
            if tail and re.search(r'\d', tail):
                return fam[:40], tail
        clean = _clean_style_token(t)
        if not clean or not re.search(r'\d', clean):
            continue
        if not _WF_STYLE_RE.fullmatch(clean):
            # 中文面料名后面直接粘款号：...植绒HY246 / ...拉架SD301，色号在下一段
            em2 = re.search(r'([A-Za-z]{1,8}\d{2,8})$', clean)
            if em2 and re.search(r'[\u4e00-\u9fff]', clean[:em2.start()]):
                tail_parts = [_clean_style_token(x) for x in toks[i + 1:]
                              if not _is_spec_token(x)]
                tail = '-'.join(x for x in tail_parts if x).strip(' -_')
                if tail and re.search(r'\d', tail):
                    return em2.group(1), tail
            # 款号和色号粘在同一段：...植绒HY246-33 / ...拉架SD301-1
            em = re.search(r'([A-Za-z]{1,8}\d{2,8})[-_]((?:[A-Za-z0-9]{1,6})(?:-[A-Za-z0-9]{1,3})*)$',
                           clean)
            if em and re.search(r'\d', em.group(2)):
                return em.group(1), em.group(2)
            continue
        tail_parts = []
        for x in toks[i + 1:]:
            if _is_spec_token(x):
                continue
            x = _clean_style_token(x)
            if x:
                tail_parts.append(x)
        tail = '-'.join(tail_parts).strip(' -_')
        # 后面必须有带数字的色号才算“款号+色号”；
        # F28170-A / TR037043-D 这种色卡代码仍按整段走原逻辑。
        if tail and re.search(r'\d', tail):
            return clean, _trim_wf_tail(tail)
        break
    # WF 前没有明确款号：把最后一段当色号，前面一段当款号。
    # 例：瑞利彩棉拉架-A73号定制白(WF001) -> 瑞利彩棉拉架 / A73号定制白；
    #     宏兴布行-锦仿棉4级牢度-固色黑(WF044) -> 锦仿棉4级牢度 / 固色黑。
    toks2 = [t.strip(' -_#＃') for t in re.split(r'[-－—]', pre) if t.strip()]
    if len(toks2) >= 2:
        last2 = toks2[-1]
        if last2 and not _is_spec_token(last2):
            for j in range(len(toks2) - 2, -1, -1):
                t = toks2[j]
                # 2/28S 高弹包芯纱、230g 彩棉拉架 这类“纱支/克重 + 品类”
                # 是面料品名，不是要跳过的规格。以前直接跳过它们，品名就只剩
                # E601 / WF006，色号反而被顶成品名。
                if t and (not _is_spec_token(t) or _is_fabric_type_word(t)):
                    return t[:40], last2
    return '', ''


def _apply_wf_fields(req, fabric):
    """把款号/色号按真实表结构回填；只改有把握的“款号+色号”组合。"""
    style, color = wf_style_color(fabric)
    long_codes = re.findall(r'[A-Za-z]{1,2}\d{5,8}', fabric or '')
    if len(long_codes) >= 2 and not _annotated_style(fabric):
        style = long_codes[0]
        # 保留色号末尾的 -A/-C，F26111456-A 不能只显示 F26111456
        color = long_codes[1]
        for cm in re.finditer(r'([A-Za-z]{1,2}\d{5,8})-([A-Za-z])(?![0-9])', fabric or ''):
            if cm.group(1) == color:
                color += '-' + cm.group(2)
                break
    explicit = extract_wf_color_code(fabric)
    # F28170-A / F32327-C：F 色卡系列的 A/C 是标准色卡后缀，
    # 不能拆成“款号 F28170 + 标准色 A”，否则图库里 F28170-A 整码永远对不上。
    if (style and color and re.fullmatch(r'[Ff]\d{4,6}', style)
            and re.fullmatch(r'[A-Za-z]', color)):
        color = f'{style}-{color.upper()}'
    if color:
        # HX6002-（52）TH250832349-A：括号里的 52 才是标准色，
        # TH 是布料批次码；只拿带括号整串去查会永远命中不了。
        m = re.match(r'^[（(]\s*(\d{1,4})\s*[）)]\s*[A-Za-z0-9][A-Za-z0-9\-_]*$', color)
        if m:
            color = m.group(1)
        else:
            # HX6002-Q25102262-A（61号色） / ...（61
            m = re.search(r'[（(]\s*(\d{1,4})\s*(?:号色)?\s*[）)]?\s*$', color)
            if m:
                color = m.group(1)
    # 复合面料 RL707-150+RL708-6：标准色只取主料第一段，不能把 + 后的副料并进来。
    if style and color and explicit and '+' in color:
        ec = norm_code(explicit)
        cc = norm_code(color)
        if ec and cc and cc.startswith(ec):
            color = explicit
    # WF 前的完整标准色比启发式拆段更可信：ABC456-A 不能被拆成 A；
    # KS060698CM-D-C1-Y09408L-A 也不能把前面的 D/C1 并进标准色。
    if style and color and explicit and re.search(r'[A-Za-z]', explicit) \
            and re.search(r'\d', explicit) and explicit[:1].isalpha():
        ec = norm_code(explicit)
        cc = norm_code(color)
        if ec and cc and cc != ec and (
                re.fullmatch(r'[A-Za-z]', cc)
                or (cc.endswith('-' + ec) and len(cc) > len(ec))
                or ('+' in cc and cc.startswith(ec))):
            color = explicit
    if style:
        req.code = style
    if style and color:
        req.seq = color
        req.std_code = color
    # 品名前面重复厂家时去掉前缀：瑞利纺织-瑞利世博绒 -> 瑞利世博绒
    vendor = (getattr(req, 'vendor', '') or '').strip()
    code = (req.code or '').strip()
    if vendor and code.startswith(vendor):
        rest = code[len(vendor):]
        if rest[:1] in ('-', '－', '_', ' '):
            rest = rest.lstrip('-－_ ').strip()
            if rest:
                req.code = rest[:40]
    # 「潮艺HX6002印花-WF090」这类“厂家前缀+面料品名+印花”不要拆成
    # “潮艺6002”；真正的面料品名是 HX6002，否则标准色集合按字段查不到。
    code = (req.code or '').strip()
    if code and re.search(r'[\u4e00-\u9fff]', code):
        for m in re.finditer(r'(?<![A-Za-z0-9])([A-Za-z]{2,}\d{2,}[A-Za-z0-9]*)', fabric or ''):
            cand = m.group(1)
            # (WFxxx) 是内部色组编号，不是面料品名。以前这里把 WF111/WF006
            # 抽成 code，确认表“品名”就显示成 WF111，标准色集合按品名永远对不上。
            if re.fullmatch(r'(?:WF|wf)\d{1,6}', cand):
                continue
            if norm_code(cand) != norm_code(req.std_code):
                req.code = cand
                break
    # 10027（牛奶丝双面磨毛）这类是完整的「面料品名」，
    # 10027 不是款号；确认表不能凭空多出一列款号。
    if re.match(r'^\d{4,5}（.+）$', (req.fabric_name or '').strip()):
        req.code = ''
    # 「230g彩棉拉架」是克重+品名，不是款号；没有字母数字款号时留空。
    code = (req.code or '').strip()
    if (code and re.match(r'^\d{1,4}(?:\.\d+)?g[\u4e00-\u9fff]', code, re.I)
            and not re.search(r'[A-Za-z]{1,8}\d{2,8}', code)):
        req.code = ''


def _strip_std_from_code(req):
    """CA097(WF004) 这类整段面料被当款号时，把标准色号后面一截删掉。"""
    code = (req.code or '').strip()
    std = (req.std_code or '').strip()
    if not code or not std or not re.search(r'[\u4e00-\u9fff]', code):
        return
    if std.upper() not in code.upper():
        return
    left = re.sub(r'[-_]\s*' + re.escape(std) + r'.*$', '', code, flags=re.I).strip(' -_')
    if left and left != code:
        req.code = left[:40]


def fabric_sheet_hint(fabric):
    """返回面料子类最可能所属的钉钉分表；只做加分，不做硬过滤。"""
    text = (fabric or '')
    for word, sheet in sorted(FABRIC_SHEET_HINTS, key=lambda x: len(x[0]), reverse=True):
        if word and word in text:
            return sheet
    return ''
PART_LABELS = ('上衣', '卫衣', '裤子', '大身', '领子', '领口', '裤腰', '袖子', '袖口',
               '前片', '后片', '帽', '门襟', '抹胸', '背心', '外套', '短裤',
               '休闲裤', '半身裙', '下装', '裙')

# 品类/部位/结构词：色单面料段常写成「短袖恤-杰盛毛纱-E936」，
# 第一段是衣服品类而不是厂家，必须跳过，否则审查里会出现“厂家=短袖恤”。
ITEM_WORDS = ('短袖恤', '长袖恤', '短袖T恤', '长袖T恤', '短袖', '长袖', 'T恤', '恤',
              '背心', '连衣裙', '半身裙', '连体裤', '短裤', '长裤', '休闲裤', '裤子',
              '裤', '裙子', '半裙', '上衣', '外套', '卫衣', '开衫', '马甲', '睡衣',
              '家居服', '套装', '袋布', '里布', '内衬', '领', '袖', '袖口', '下摆',
              '门襟', '帽', '前片', '后片', '抹胸', '大身', '罗纹', '螺纹')


def _is_item_word(v):
    """整段文字是否只由品类/部位/花型词构成（不是厂家名）。"""
    s = (v or '').strip()
    if not s:
        return False
    if s in PART_LABELS or s in PATTERN_WORDS:
        return True
    for w in sorted(ITEM_WORDS, key=len, reverse=True):
        s = s.replace(w, '')
    return not s


def _is_fabric_type_word(v):
    s = (v or '').strip()
    return bool(s) and any(w in s for w in FABRIC_TYPE_WORDS)


def is_color_text(v):
    """一段短文字是不是颜色/花型描述（而不是人名、品类、年份）"""
    s = (v or '').strip()
    if not s or len(s) > 16 or s.isdigit():
        return False
    if _is_fabric_type_word(s):
        return False
    if re.search(r'[\u4e00-\u9fff]', s):
        if any(w in s for w in COLOR_WORDS):
            return True
        if any(p in s for p in PATTERN_WORDS) and len(s) >= 3:
            return True
        if any(ch in COLOR_CHARS for ch in s) and not any(g in s for g in ('布行', '纺织', '面料', '拉架')):
            return True
        return False
    return False


def product_code_key(v):
    """把产品名/款号归一化，只用于判断色单产品是否真的写在这条图片记录里。"""
    s = str(v or '').upper()
    s = re.sub(r'[\s\-_/\\（）()#，,。.]+', '', s)
    s = s.replace('支', '')
    # 与 norm_code 对齐去掉数字前导零：CDSM0277C 与确认弹窗回读后的
    # CDSM277C 必须算同一个款号，否则标准色集合会误判无此卡。
    return re.sub(r'(?<![0-9])0+(\d)', r'\1', s)


def _product_spec(v):
    """取品名里的纱支/规格前缀：2/28S、2_28S 视为同一个 2/28S。"""
    s = str(v or '').upper().replace('＿', '_')
    m = re.search(r'(\d{1,3}(?:[./\-]\d{1,3})?(?:[S]|支|D)?)', s)
    if not m:
        return ''
    return m.group(1).replace('_', '/').replace('-', '/')


def _lcs_len(a, b):
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for ca in a:
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def _product_number_core(v):
    """取品名里最长的 3 位以上数字作为“产品主编号”。

    SD2548（高牢度）与 2548（10支精棉高品质卫衣）只差 SD 前缀和描述词，
    主编号都是 2548；SD2503 与 61083 的主编号不同，不能互认。
    """
    nums = re.findall(r'\d{3,}', str(v or ''))
    if not nums:
        return ''
    return max(enumerate(nums), key=lambda x: (len(x[1]), -x[0]))[1]


def product_name_similar(a, b):
    """品名允许 2/28S 与 2_28S 这类写法差异，也允许 4-5 个字相同的近似。

    只在两边都是中文品名时启用模糊；纯款号仍走精确/包含。
    两边都带纱支时，2/28S 与 2/32S 不能因为“高弹包芯纱”相同就互认。
    同一主编号 + 不同前缀/描述词（SD2548 vs 2548（10支精棉…））视为同一品名。
    """
    ka, kb = product_code_key(a), product_code_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    if min(len(ka), len(kb)) >= 4 and (ka in kb or kb in ka):
        return True
    sa, sb = _product_spec(a), _product_spec(b)
    if sa and sb and sa != sb:
        return False
    na, nb = _product_number_core(a), _product_number_core(b)
    if na and nb and na == nb and len(na) >= 3:
        return True
    if not (re.search(r'[\u4e00-\u9fff]', ka) and
            re.search(r'[\u4e00-\u9fff]', kb)):
        return False
    common = _lcs_len(ka, kb)
    return common >= 4 and common / min(len(ka), len(kb)) >= 0.5


_GENERIC_FABRIC_SUFFIX = ('布', '布行', '纺织', '面料', '针织', '服饰', '公司')


def _fabric_name_is_generic(name, req):
    """标准色集合把「面料品名」写成厂家简称（盛氏布）时，不能当真实品名。

    只在该名称没有数字、长度很短、且以本次色单厂家根名开头时成立；
    ST2503、日本棉、彩棉拉架 这类有信息量的名称不在此列。
    """
    n = product_code_key(name)
    if not n or len(n) > 8 or re.search(r'\d', n):
        return False
    brand = str(getattr(req, 'brand', '') or getattr(req, 'vendor', '') or '')
    rb = _brand_root(brand)
    if not rb or not n.startswith(rb):
        return False
    return any(n.endswith(sfx) for sfx in _GENERIC_FABRIC_SUFFIX)


# 标准色集合颜色口径：标准色集合没有独立“颜色”列，颜色多是从图片文件名推出来的。
# 产品侧同一张标准卡在色单/标准色集合里常用不同中文色名（如燕麦灰=白花灰、
# 肉蔻色/烟紫=灰杏），这类是同一张测试卡，不能因为中文色差就判“无此色”。
TEST_COLOR_EQUIV = {
    '燕麦灰': ('白花灰', '花灰', '浅花灰'),
    '白花灰': ('燕麦灰', '花灰', '浅花灰'),
    '花灰': ('白花灰', '燕麦灰', '浅花灰'),
    '浅花灰': ('白花灰', '燕麦灰', '花灰'),
    '肉蔻色': ('灰杏', '灰杏色', '烟紫', '烟紫色'),
    '肉蔻': ('灰杏', '灰杏色', '烟紫', '烟紫色'),
    '烟紫': ('灰杏', '灰杏色', '肉蔻色'),
    '烟紫色': ('灰杏', '灰杏色', '肉蔻色'),
    '灰杏': ('肉蔻色', '烟紫', '烟紫色'),
}


def test_color_equivalent(target, rec_colors):
    """标准色集合专用颜色同义判断；只覆盖已确认的色名口径，不做无边界泛化。"""
    t = str(target or '').strip()
    if not t:
        return False
    for c in rec_colors or []:
        c = str(c or '').strip()
        if not c:
            continue
        for key, aliases in TEST_COLOR_EQUIV.items():
            if key in t and any(a in c for a in aliases):
                return True
            if key in c and any(a in t for a in aliases):
                return True
    return False


def record_fabric_name(rec):
    """从图片记录里取“面料品名/款号”（如 SD322、SD2503、HX6002）。
    标准色集合截图的列头就是「面料品名」，不能拿色单里的产品名照搬。

    标准色集合的值必须收敛到 108 个真实品名之一；C-41428、D-12 这类编码
    或旧索引里的错误别名一律不显示，认不出时宁可返回空。
    """
    rec = rec or {}
    is_test = str(rec.get('sheet') or '').startswith('标准色集合')
    for key in ('fabric_name', '面料品名', 'product_code'):
        v = str(rec.get(key) or '').strip()
        if v:
            if is_test:
                return canonical_test_fabric(v)[:24]
            return v[:24]
    if is_test:
        text = str(rec.get('fabric') or rec.get('text') or '').strip()
        if not text or text.lower() in ('image.png', 'image.jpg', 'image.jpeg'):
            return ''
        return canonical_test_fabric(extract_fabric_name(text[:56]))[:24]
    text = str(rec.get('fabric') or '').strip()
    if not text or text.lower() in ('image.png', 'image.jpg', 'image.jpeg'):
        text = str(rec.get('text') or '').strip()
    if not text or text.lower() in ('image.png', 'image.jpg', 'image.jpeg'):
        # 共享盘记录只有文件名，没有 fabric 字段；品名必须从文件名头段取，
        # 否则 HX6002 会显示成「品名 未标」。
        text = str(rec.get('fname') or '').strip()
    # 只取文件名前十来厘米的“面料品名”，不能把括号里的 WF247 当品名。
    head = text[:56]
    m = re.search(r'(?:^|[\u4e00-\u9fff_\-])([A-Za-z]{1,5}\d{2,}[A-Za-z0-9]*)', head)
    if m:
        return m.group(1).strip('_-')[:24]
    return ''


def fabric_field_matches(fabric_name, fabric_text):
    """标准色集合的「面料品名」常常比色单短：
    色单「40d涤安网布植绒HY246-82」，标准色集合只写「40d涤氨网布」。
    只做“面料品名是色单面料的子串”这一种有把握的匹配；
    HY246 是款式码，不是标准色集合的面料品名。
    """
    name = norm_code(fabric_name).replace('涤安', '涤氨').replace('植绒', '')
    text = norm_code(fabric_text).replace('涤安', '涤氨').replace('植绒', '')
    name = re.sub(r'[^0-9A-Z\u4e00-\u9fff]+', '', name)
    text = re.sub(r'[^0-9A-Z\u4e00-\u9fff]+', '', text)
    return bool(len(name) >= 4 and name in text)



def record_fabric_alias_match(rec, req, code=None):
    """标准色集合同一色组的面料别名也要认。

    标准色集合的「面料品名」常写内部编号（C-41428），但同组记录里会附带
    真实品类（彩棉拉架）。色号、厂家已经对上时，用这组别名补齐品名证据，
    避免明明是正确的标准卡却被判成低置信。
    """
    req = req or {}
    names = [record_fabric_name(rec)]
    names += [str(a or '').strip() for a in (rec.get('fabric_aliases') or [])]
    names = [n for n in names if n and n.lower() not in ('image.png', 'image.jpg')]
    if not names:
        return False
    probe = (str(getattr(req, 'fabric_name', '') or '').strip()
             or str(code or getattr(req, 'code', '') or '').strip())
    fabric_text = str(getattr(req, 'fabric', '') or '')
    for name in names:
        if fabric_text and fabric_field_matches(name, fabric_text):
            return True
        if probe and product_name_similar(probe, name):
            return True
        # 「牛奶丝」这种三字品类词只在色单没有款号时作为品名证据；
        # 有色号时必须靠色号/完整品名，避免「日本棉」这类三字品类把
        # 同厂家但不同款的标准卡也放进来。
        if (not (code or getattr(req, 'code', '')) and probe and len(name) >= 3
                and any(w in name for w in PRODUCT_NAME_WORDS)
                and name in probe):
            return True
        probe_key = product_code_key(probe)
        if probe and len(probe_key) >= 4 and (
                probe_key in product_code_key(name)
                or product_code_key(name) in probe_key):
            return True
    return False


MAKER_DISPLAY_ALIASES = {
    '瑞利': '瑞利纺织',
}


def _maker_display(value):
    value = str(value or '').strip()
    return MAKER_DISPLAY_ALIASES.get(value, value)[:24]


def record_maker(rec):
    """从图片记录里取厂家；标准色集合很多记录 manufacturer 为空，但文件名里有盛氏。"""
    rec = rec or {}
    for key in ('manufacturer', 'factory', '厂家'):
        v = str(rec.get(key) or '').strip()
        if v and not is_color_text(v):
            return _maker_display(v)
    text = ' '.join(str(rec.get(k) or '') for k in ('fabric', 'text', 'fname'))
    m = re.search(r'([\u4e00-\u9fff]{2,12}(?:纺织|布行|织造|毛纱|公司|植绒))', text)
    if m:
        return _maker_display(re.sub(r'^[\u4e00-\u9fff]{1,4}市', '', m.group(1)))
    # 盛氏/瑞利这类短厂家名常写成 盛氏SD2503，没有“布行”后缀。
    for name in ('宏华智科', '华楹满江红纺织', '盛氏布行',
                 '盛氏', '瑞利', '佳润泰', '志新', '潮艺', '宏兴', '天壹',
                 '永纺', '林胜', '盛纺', '世博', '锦高弹', '宏华', '华楹',
                 '盛扬', '汇利'):
        if name in text:
            return _maker_display(name)
    return ''


def heal_test_fields(records):
    """旧版索引里的标准色集合记录可能没有厂家/面料品名字段。
    不改原始单元格，只从图片记录的文件名补回字段，避免用户升级后仍按旧索引
    出现“标准色集合明明有、但厂家/品名对不上”的情况。
    """
    changed = 0
    for rec in records or []:
        if not str((rec or {}).get('sheet') or '').startswith('标准色集合'):
            continue
        cur = str(rec.get('manufacturer') or '').strip()
        maker = record_maker(rec)
        if maker and maker != cur:
            rec['manufacturer'] = maker
            changed += 1
        fabric_raw = str(rec.get('fabric_name') or '').strip()
        fabric_cur = canonical_test_fabric(fabric_raw)
        if fabric_cur and fabric_cur != fabric_raw:
            # 旧索引把单选字段学成 C-41428 / WF002 / Z30097 这类编码；
            # 统一收敛到标准色集合真实品名，避免结果行误导用户。
            rec['fabric_name'] = fabric_cur
            changed += 1
        elif fabric_raw and not fabric_cur:
            # 认不出的旧值直接清空，绝不让编码继续显示在品名列。
            rec['fabric_name'] = ''
            changed += 1
        if not rec.get('fabric_name'):
            fabric = record_fabric_name(rec)
            if fabric and canonical_test_fabric(fabric):
                rec['fabric_name'] = canonical_test_fabric(fabric)
                changed += 1
    return changed


_FABRIC_ALIAS_CACHE = {'id': None, 'aliases': {}}


def _fabric_terms(text):
    """从一条记录里抽“面料品类词”，用来把标准色集合的品名/款号与色单品名连起来。

    只收 3 个字以上的真实品类（彩棉拉架 / 高弹包芯纱 / 日本棉 / 世博绒），
    不让「拉架」「棉」这类两个字泛词互相冒充。
    """
    text = str(text or '')
    terms = set()
    for w in sorted(FABRIC_TYPE_WORDS, key=len, reverse=True):
        if len(w) >= 3 and w in text:
            terms.add(w)
    for h in PRODUCT_HINTS:
        if len(h) >= 3 and h in text:
            terms.add(h)
    return terms


def _prune_fabric_terms(terms):
    """只留最长的品类词：彩棉拉架 保留，棉拉架/拉架 丢掉。
    否则「棉拉架」会把彩棉拉架色单放到普通棉拉架卡上，精确率会掉。
    """
    out = set(terms)
    for t in list(out):
        nt = norm_code(t)
        for o in out:
            if o == t:
                continue
            no = norm_code(o)
            if len(no) > len(nt) and nt and nt in no:
                out.discard(t)
                break
    return out


def alias_test_table_fallback(req, records):
    """严格查询完全没候选时，用标准色集合「同品名组」的唯一一张卡兜底。

    只在字段匹配失败（例如 A73 只写 image.png）时启用；要求：
    色号精确、厂家同根、品名组别名、标准卡、颜色不冲突，且全表唯一。
    有第二张同码同品类的卡就不猜，避免为提升召回把精确率拉低。
    """
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip().strip('#')
    if not std:
        return None
    hits = []
    for rec in records or []:
        if not str((rec or {}).get('sheet') or '').startswith('标准色集合'):
            continue
        if not is_standard_record(rec) or not test_table_code_exact(rec, std):
            continue
        if not _test_record_brand_match(req, rec):
            continue
        if not fabric_alias_matches(rec, getattr(req, 'fabric', '') or '',
                                    getattr(req, 'code', '') or ''):
            continue
        if record_is_combo(rec) and not request_is_pattern(req):
            continue
        target = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '').strip()
        rec_colors = [str(rec.get('color') or '').strip()] + [
            str(c or '').strip() for c in (rec.get('colors') or [])]
        rec_colors = [c for c in rec_colors if c]
        if target and rec_colors:
            if max(color_similarity(target, c) for c in rec_colors) < 75 \
                    and not test_color_equivalent(target, rec_colors):
                continue
        hits.append(rec)
    return hits[0] if len(hits) == 1 else None


def prepare_fabric_aliases(records):
    """把标准色集合同一「面料品名」组里的真实品类写成别名，供匹配时记牢。

    例：C-41428 组里有「瑞利彩棉拉架 / 瑞利180g彩棉拉架」，
    即使 A73 这条本身只写 image.png，也能认出它是彩棉拉架；
    LS063 组里有「天壹毛纱-2/28S高弹包芯纱」，就能认出高弹包芯纱。
    这不是放宽颜色匹配，只是把标准色集合已有的品名/厂家字段补成可用的产品证据。
    """
    records = records or []
    heal_test_fields(records)
    by_name = {}
    by_maker_name = {}
    for rec in records:
        if not str((rec or {}).get('sheet') or '').startswith('标准色集合'):
            continue
        fn = record_fabric_name(rec)
        if not fn:
            continue
        maker = record_maker(rec)
        text = ' '.join(str(rec.get(k) or '') for k in
                        ('fabric', 'text', 'fname', 'fabric_name', 'code', 'std_code'))
        terms = _fabric_terms(text)
        if fn.upper() not in {t.upper() for t in terms}:
            terms.add(fn)
        by_name.setdefault(fn.upper(), set()).update(terms)
        if maker:
            by_maker_name.setdefault((maker.upper(), fn.upper()), set()).update(terms)
    for rec in records:
        if not str((rec or {}).get('sheet') or '').startswith('标准色集合'):
            continue
        fn = record_fabric_name(rec)
        if not fn:
            continue
        maker = record_maker(rec)
        aliases = set(by_name.get(fn.upper(), set()))
        if maker:
            aliases.update(by_maker_name.get((maker.upper(), fn.upper()), set()))
        aliases.update(_fabric_terms(' '.join(str(rec.get(k) or '') for k in
                                              ('fabric', 'text', 'fname'))))
        aliases = _prune_fabric_terms(aliases)
        rec['fabric_aliases'] = sorted(a for a in aliases if len(str(a)) >= 3)
    _FABRIC_ALIAS_CACHE['id'] = id(records)
    _FABRIC_ALIAS_CACHE['aliases'] = {
        id(rec): list(rec.get('fabric_aliases') or []) for rec in records
    }
    return records


def record_fabric_aliases(rec):
    rec = rec or {}
    aliases = rec.get('fabric_aliases')
    if aliases:
        return list(aliases)
    # 没经过 prepare_fabric_aliases 的单条记录，至少用自己的文件名/品名兜底。
    text = ' '.join(str(rec.get(k) or '') for k in
                    ('fabric', 'text', 'fname', 'fabric_name'))
    out = _fabric_terms(text)
    fn = record_fabric_name(rec)
    if fn:
        out.add(fn)
    out = _prune_fabric_terms(out)
    return sorted(a for a in out if len(str(a)) >= 3)


def fabric_alias_matches(rec, fabric_text, req_code=''):
    """标准色集合这条记录的品名/同组品类，是否真的出现在色单面料里。

    不能拿「棉拉架」这种短词去匹配「彩棉拉架」：彩棉拉架和普通棉拉架
    是两种面料，短词会把盛氏 SD301 的色单错误放行到瑞利日本棉卡上。
    只认色单里最长的品类词，或带数字/字母的真实款号。
    """
    text = norm_code(fabric_text)
    if not text:
        return False
    # 只给「面料品名是编码」的测试卡补品类别名（C-41428 / LS063 / SD301）。
    # 世博绒/日本棉/涤氨网布 这类中文品名本身可以是很多款共用，
    # 拿它当别名会把同品类不同款全部放行，精确率会从 99% 掉到 92%。
    fname = record_fabric_name(rec)
    if not fname or not re.fullmatch(r'[A-Za-z0-9#/._\-]+', fname):
        return False
    # 色单面料里真正出现的最长品类词（彩棉拉架 / 高弹包芯纱 / 日本棉）
    req_terms = [w for w in FABRIC_TYPE_WORDS
                 if len(w) >= 3 and norm_code(w) and norm_code(w) in text]
    max_terms = {norm_code(w) for w in req_terms
                 if not any(norm_code(w) != norm_code(o) and norm_code(w) in norm_code(o)
                            for o in req_terms)}
    for alias in record_fabric_aliases(rec):
        a = norm_code(alias)
        if len(a) < 3:
            continue
        if a in max_terms:
            return True
        # 款号/品名编码（SD301 / C-41428）必须和色单款号完全一致，
        # 不能让 B005 去匹配 6B005，否则同品类不同款会整批放行。
        if re.search(r'\d', a):
            rc = norm_code(req_code)
            if rc and a == rc:
                return True
    return False


def record_is_combo(rec):
    """记录是不是组合/条纹/印花图，避免拿一张多色组合卡顶纯色查询。"""
    rec = rec or {}
    fabric = str(rec.get('fabric') or '')
    head = fabric.split('-[', 1)[0] if '-[' in fabric else ''
    color_text = ' '.join(str(v or '') for v in (
        [rec.get('color'), head] + list(rec.get('colors') or [])))
    for p in PATTERN_WORDS:
        if p in color_text:
            return True
    if '条' in color_text and '坑条' not in color_text:
        return True
    codes = {norm_code(c) for c in (rec.get('codes') or []) if c}
    return bool(head and len(codes) >= 2)


def request_is_pattern(req):
    target = str(getattr(req, 'target', '') or getattr(req, 'color', '') or '')
    return any(p in target for p in PATTERN_WORDS) or ('条' in target and '坑条' not in target)


PRODUCT_HINTS = tuple(FABRIC_TYPE_WORDS) + (
    '牛奶丝', '云感绒', '抗起球', '仿棉', '棉拉架', '包芯纱', '羊毛拉架',
    '莫代尔', '随心裁', '磨毛', '卫衣', '罗马', '锦棉', '涤棉', '腈棉',
    '罗纹', '螺纹', '坑条', '华夫格', '提花', '印花', '牛仔', '雪纺',
)


def product_label(rec):
    """从图片记录自己写的面料/文件名提取产品品名，绝不回退成色单文字。"""
    rec = rec or {}
    for key in ('product_name', 'product', '品名'):
        v = str(rec.get(key) or '').strip()
        if v and not is_color_text(v):
            return v[:24]
    # 标准色集合真正的“品名”优先取图片文件名里的产品名（273 是
    # 200G仿棉拉架定制版）；没有写产品名时才回退到「面料品名」字段。
    if str(rec.get('sheet') or '').startswith('标准色集合'):
        # 标准色集合「面料品名」是唯一权威字段：10027（牛奶丝双面磨毛）
        # 不能被文件名里的 190g 截断，也不能回退成 WF002。
        fname_code = record_fabric_name(rec)
        if fname_code and not is_color_text(fname_code):
            return fname_code[:24]
        # 认不出白名单品名时返回空，UI 显示「未标」，不再拿文件名/编码兜底。
        return ''
    text = str(rec.get('fabric') or '').strip()
    if not text or text.lower() in ('image.png', 'image.jpg', 'image.jpeg'):
        # 文件名常只有「款号 · 颜色_随机码.png」，不能把它当产品品名。
        fname = str(rec.get('fname') or '').strip()
        if fname and any(h in fname for h in PRODUCT_HINTS):
            text = fname
        else:
            return ''
    if not text:
        return ''
    # 去掉「颜色-[...」里的颜色前缀，只看括号里的产品信息
    if '[' in text:
        text = text.split('[', 1)[1]
    text = text.replace('__', '_')
    parts = re.split(r'[-_/;；,，\[\]()（）]+', text)
    cand = []
    for p in parts:
        p = p.strip(' _.#')
        if not p or len(p) < 2 or p in PART_LABELS:
            continue
        if is_color_text(p) or re.fullmatch(r'[0-9A-Fa-f#.\-]+', p):
            continue
        if _is_fabric_type_word(p) or any(h in p for h in PRODUCT_HINTS):
            cand.append(p)
    if cand:
        # 优先带面料特征的较长词；过滤「汇利纺织」这类只有厂家没有品类的词
        cand.sort(key=lambda x: (len(x), x), reverse=True)
        return cand[0][:24]
    m = re.search(
        r'([A-Za-z]{2,}\d{2,}[A-Za-z0-9#]*(?:优化版|定制版|升级版)?)', text, re.I)
    if m:
        return m.group(1).upper()[:24]
    return ''


def color_signature(c):
    """拆成颜色字集合 + 花型集合，用来做复合色名的相似度"""
    s = norm_color(c)
    sig = set()
    for w in COLOR_WORDS:
        if w in s:
            sig.add(w)
    for ch in COLOR_CHARS:
        if ch in s:
            sig.add(ch)
    pats = set(p for p in PATTERN_WORDS if p in s)
    # “蓝白条 / 藏蓝白条”在色卡里就是条纹，补一个同义判断
    if '条' in s and '条纹' not in s:
        pats.add('条纹')
    # “黑底红色花/黑底花”是花型；但“花灰/花白”是颜色，不是花型
    if '花' in s and not re.search(r'花(?:灰|白)', s):
        pats.add('花')
    # “黑底樱桃/黑底红”这类“底色+图案”的叫法，纯色请求不能匹配
    if '底' in s:
        pats.add('底')
    return sig, pats


_EN_COLOR = {
    'black': '黑', 'white': '白', 'wht': '白', 'offwhite': '米白', 'ivory': '米白',
    'pink': '粉', 'rose': '玫红', 'berry': '玫红', 'red': '红', 'wine': '酒红',
    'brown': '棕', 'br': '棕', 'coffee': '咖', 'khaki': '卡其', 'tan': '驼',
    'camel': '驼', 'beige': '米', 'cream': '米白', 'apricot': '杏',
    'blue': '蓝', 'blu': '蓝', 'navy': '藏蓝', 'lake': '湖', 'denim': '牛仔蓝',
    'green': '绿', 'grey': '灰', 'gray': '灰', 'yellow': '黄', 'mustard': '芥末黄',
    'purple': '紫', 'orange': '橙', 'silver': '银', 'gold': '金',
    'champagne': '香槟', 'mint': '薄荷', 'teal': '青', 'gem': '宝石',
    'stripe': '条纹', 'striped': '条纹', 'stripes': '条纹',
    'dot': '波点', 'dots': '波点', 'polka': '波点', 'polkadot': '波点',
    'floral': '花', 'flower': '花', 'plaid': '格子', 'check': '格子', 'checked': '格子',
    'print': '印花', 'printed': '印花', 'combo': '拼色', 'multi': '多色', 'tricolor': '三色',
}


def en_color_to_cn(s):
    """把 SELakeBlueBrown / BrownWhiteStripes 这类英文色名拆成中文色名。"""
    raw = (s or '').strip()
    if not raw or re.search(r'[\u4e00-\u9fff]', raw):
        return raw
    tokens = re.findall(r'[A-Z]+(?=[A-Z]|$)|[A-Z]?[a-z]+', raw)
    out = []
    for tok in tokens:
        key = tok.lower()
        if key in ('se', 'tcs', 'aw', 'fw', 'ss'):
            continue
        cn = _EN_COLOR.get(key)
        if cn and cn not in out:
            out.append(cn)
    return ''.join(out)


def color_similarity(target, candidate):
    """0~115：允许「杏咖格子」对上「杏色格子」、「粉底棕波点」对上「粉色底波点」"""
    t = norm_color(target)
    c = norm_color(candidate)
    if c and not re.search(r'[\u4e00-\u9fff]', c):
        # 英文色名只用于“比色”时补中文同义字，显示层仍用干净译名。
        low = c.lower()
        extra = ''
        if 'orange' in low:
            extra += '橘'
        if 'brown' in low:
            extra += '褐'
        if 'cream' in low:
            extra += '奶油'
        c = en_color_to_cn(c) + extra or c
    if not t or not c:
        return 0
    if t == c:
        return 115
    if len(t) >= 2 and len(c) >= 2 and (t in c or c in t):
        return 100
    ts, tp = color_signature(t)
    cs, cp = color_signature(c)
    if not ts or not cs:
        return 0
    # 纯色不能匹配带花型/条纹的图；带花型的请求也不能落到纯色图上
    if tp and not cp:
        return 0
    if cp and not tp:
        return 0
    if tp and cp and not (tp & cp):
        return 0
    overlap = len(ts & cs) / max(1, len(ts))
    base = 0
    if overlap >= 1:
        base = 95
    elif overlap >= 0.5:
        base = 70
    elif overlap >= 0.3:
        base = 60
    else:
        return 0
    if tp and cp and (tp & cp):
        base += 15
    elif cp and not tp:
        base += 5
    return min(base, 115)


def norm_color(c):
    c = (c or '').strip().replace(' ', '').replace('　', '')
    # 颜色同义词只做比对用转换（深兰 = 深蓝），不修改原始色单与色库内容
    c = apply_color_synonyms(c)
    # 业务口语：咖=棕、双条纹=条纹，避免同色不同叫法被当成两种颜色
    c = c.replace('巧克力', '深棕').replace('咖啡', '棕').replace('咖', '棕')
    c = c.replace('花灰', '灰')
    c = c.replace('天蓝', '浅蓝')
    # 藏青/深藏蓝/海军蓝是同一类深蓝色；统一后再比色，避免标准色对、颜色列被咖色抢走。
    c = c.replace('深藏蓝', '深蓝').replace('藏青', '深蓝')
    # 海波色卡把黑色写作“克色”，同一个色号的图不能被当成另一种颜色
    c = c.replace('克色', '黑色')
    c = c.replace('双条纹', '条纹').replace('宽条纹', '条纹').replace('窄条纹', '条纹')
    c = c.replace('横条', '条纹').replace('竖条', '条纹').replace('条子', '条纹')
    c = re.sub(r'(颜色|色)$', '', c)
    return c


# 只转换全角 ASCII 和粘贴产生的不可见字符，保留原文用于审查。
_ERP_TRANS = {i: i - 0xFEE0 for i in range(0xFF01, 0xFF5F) if chr(i) != "；"}
_ERP_TRANS.update({0x200B:None, 0xFEFF:None, 0x3000:32, 0xA0:32})

def norm_code(c):
    c = c or ''
    if not c.isascii():
        c = c.translate(_ERP_TRANS)
    c = c.upper().replace('—', '-').replace('_', '-').replace(' ', '')
    c = re.sub(r'^-+|-+$', '', c)
    # 去掉数字前导零：04 -> 4
    c = re.sub(r'(?<![0-9])0+(\d)', r'\1', c)
    return c


# ---------------- 色单解析 ----------------
CODE_RE = re.compile(r'([A-Za-z]{1,4})[-]?(\d{2,5})(?:[-]([A-Za-z0-9]{1,6}))?')


def extract_color(fabric):
    """从「品牌+面料+款号+色号+颜色」的长串里，只取末尾那个真实颜色词。
    例：潮艺HX6002印花-WF090-粉棕条纹 -> 粉棕条纹
        瑞利纺织RL-60-49棕底波点      -> 棕底波点
        盛氏布行定制加厚3331-3号酒红彩条 -> 酒红彩条
    """
    s = (fabric or '').strip()
    if not s:
        return ''
    s = re.sub(r'\.(?:jpg|jpeg|png|webp|bmp)\s*$', '', s, flags=re.I)
    # 去掉末尾的 /WF001、/1 这类编码后缀（不影响色号）
    s = re.sub(r'/\s*[A-Za-z0-9#\-]{1,12}\s*$', '', s)
    # 括号里的款号不参与颜色判断
    s = re.sub(r'[（(][^）)]*[）)]', '', s)
    # “4号花 / 277号花”是花号/色号，不是颜色名；交给款号+色号去精确匹配
    m = re.search(r'(\d{1,4}号花)\s*$', s)
    if m:
        return ''
    segs = [x.strip() for x in re.split(r'[-－—:：]', s) if x.strip()]
    seg = ''
    for x in reversed(segs):
        if re.search(r'[\u4e00-\u9fff]', x):
            seg = x
            break
    if not seg:
        return ''
    # 去掉色号前缀：49 / 3号 / 2# / 6B002 / 430
    seg = re.sub(r'^\s*[A-Za-z0-9]{1,12}[#号]?\s*', '', seg).strip()
    seg = seg.strip(' _')
    if not seg or len(seg) > 16:
        return ''
    if _is_fabric_type_word(seg):
        return ''
    if not re.search(r'[\u4e00-\u9fff]', seg):
        return ''
    # 纯品类/面料词不是颜色（如“小卫衣印花”）
    if any(g in seg for g in GARMENT_WORDS) and not any(ch in COLOR_CHARS for ch in seg):
        return ''
    if not any(ch in COLOR_CHARS for ch in seg) and not any(p in seg for p in PATTERN_WORDS) \
            and not any(w in seg for w in COLOR_WORDS):
        return ''
    # 只写“条纹/印花”这种泛花型，信息量太低，不当作颜色
    if seg in PATTERN_WORDS:
        return ''
    return seg


def _code_tokens(fabric):
    """返回 (code, seq)。
    - 款号只从“面料子类名”之前取，如 佳润泰-Z30097彩棉小卫衣-62 -> Z30097 / 62；
    - “彩棉小卫衣/日本棉/棉氨”是面料子类，不是颜色，不能把 62 后面的颜色切丢；
    - TR037043-D / ZTH260335911-A 这类色卡代码放在 seq，不能抢走 LL015 款号。
    """
    s = (fabric or '').replace('（', '(').replace('）', ')')
    s = re.sub(r'/\s*[A-Za-z0-9#\-]{1,12}\s*$', '', s)
    # 找到最早出现的面料子类词；它之前的才是款号区，之后的才是色号/颜色区
    type_word = ''
    type_pos = -1
    for w in sorted(FABRIC_TYPE_WORDS, key=len, reverse=True):
        p = s.find(w)
        if p >= 0 and (type_pos < 0 or p < type_pos):
            type_pos = p
            type_word = w
    if type_word:
        head = s[:type_pos]
        tail = s[type_pos:]
    else:
        head = s
        tail = ''
    toks = [t.strip() for t in re.split(r'[-－—]', head) if t.strip()]
    if not toks:
        # 没有品牌/款号，只剩“彩棉小卫衣-62”这种极端写法
        if tail:
            m = re.search(r'([A-Za-z]{2,6}\d{2,12}(?:-[A-Za-z0-9]{1,4})?)', tail)
            if m:
                return '', m.group(1)
            m = re.search(r'(\d{1,4})\s*[#号]?', tail)
            if m:
                return '', m.group(1)
        return '', ''
    code = ''
    code_i = -1
    code_end_i = -1
    candidates = []
    for i, t in enumerate(toks):
        clean = re.sub(r'^[\u4e00-\u9fff]+', '', t).strip()
        # 字母+数字（含 6B001 / WF090 / KXQ6101103 / RL-60 的 RL 段）
        for m in re.finditer(r'(\d{1,2}[A-Za-z]\d{3,8}|[A-Za-z]{1,5}[-]?\d{2,7}[A-Za-z0-9]*|\d{2,4}[A-Za-z])', clean):
            raw = m.group(1)
            # 200G/28N/32S 是克重、纱支，不是款号；否则所有同规格面料都会互相命中
            if re.fullmatch(r'\d{2,4}[A-Za-z]', raw, re.I) and raw[-1].upper() in 'NGSMDT':
                continue
            if re.fullmatch(r'\d{2,4}G', raw, re.I):
                continue
            candidates.append((i, i + 1, raw))
        # 括号里的 262/274、或「定制版-262蓝棕条纹」这种纯数字款号
        pm = re.search(r'\((\d{2,5})\)', t)
        if pm:
            candidates.append((i, i + 1, pm.group(1)))
        nm = re.match(r'^\(?(\d{3,4})(?=[\u4e00-\u9fff]|$)', clean)
        if nm and not re.search(r'[A-Za-z]', clean):
            candidates.append((i, i + 1, nm.group(1)))
        # 字母段 + 下一段纯数字：RL / 60、HX / 6002
        if re.fullmatch(r'[A-Za-z]{1,5}', clean):
            j = i + 1
            if j < len(toks) and re.fullmatch(r'\d{2,6}', toks[j].strip()):
                candidates.append((i, j + 1, f'{clean}-{toks[j].strip()}'))
    if candidates:
        # 字母款号优先（RL-20 / 6B001 / WF090）；没有字母款号时才用纯数字款号（262/3331/61083）
        alpha = [c for c in candidates if re.search(r'[A-Za-z]', c[2])]
        numeric = [c for c in candidates if not re.search(r'[A-Za-z]', c[2])]
        pick = alpha[-1] if alpha else (numeric[-1] if numeric else None)
        if pick:
            code_i, code_end_i, code = pick
    if not code:
        # 纯数字款号：优先取第一个连字符之前、长度>=4、且不带字母后缀的数字
        for i, t in enumerate(toks):
            clean = re.sub(r'^[\u4e00-\u9fff]+', '', t).strip()
            if re.search(r'[A-Za-z]', clean):
                continue
            nums = re.findall(r'^\d{4,6}', clean)
            if nums:
                code = nums[0]
                code_i = i
                code_end_i = i + 1
                break
    if not code:
        return '', ''
    # 有面料子类词时，色号只在子类词后面的 tail 里取
    if type_word:
        m = re.search(r'([A-Za-z]{2,6}\d{2,12}(?:-[A-Za-z0-9]{1,4})?)', tail)
        if m:
            return code, m.group(1)
        m = re.search(r'(\d{1,4})\s*[#号]?', tail)
        if m:
            return code, m.group(1)
        return code, ''
    seq = ''
    # 色号区里可能混着“10支精棉 / 200G / 2/28S”这类规格，不能把 10 当色号。
    # 取最后一个不带字母、也不是支数/克重的纯数字编号。
    cands = []
    for t in toks[code_end_i:]:
        if re.search(r'[A-Za-z]|支|克重|纱支|旦|WF\d', t, re.I):
            continue
        for m in re.finditer(r'(\d{1,4}号花|\d{1,4}[#号]?)', t):
            cands.append(m.group(1))
    if cands:
        seq = cands[0]
    return code, seq


def _main_body_only(line):
    """一行里同时写「大身…，里布…」时，只保留大身这一段。
    里布/口袋/袋布是辅料说明，不能让它的款号和色号盖掉大身。
    """
    if not re.search(r'(?:大身|上衣|前片|后片)\s*[:：]', line):
        return line
    m = re.search(r'[；;，,]\s*(?:里布|里料|内衬|口袋|袋布|袖里|帽里)\s*[:：]?', line)
    if m:
        return line[:m.start()].strip()
    return line


def _segments(line):
    """拆「大身：…；领子：…」「上衣：…；裤子：…」这种组合行。
    一行里同时写「主色/间色」时，只保留主色，间色一律不建请求，
    避免一条条纹被拆成两条、结果列表变乱。
    """
    chunks = [p.strip() for p in re.split(r'[；;]', line) if p.strip()]
    has_main = bool(re.search(r'(?<![A-Za-z0-9])主色\s*[：:]?', line))
    # 一行里已经写了大身/上衣时，后面的里布、口袋、袋布只是辅料说明，
    # 不能再各建一条请求，否则 10 行会被拆成 13 条。
    main_part = bool(re.search(r'(?:大身|上衣|前片|后片|裤|裙)\s*[:：]', line))
    out = []
    for chunk in chunks:
        if main_part and re.match(r'^(里布|里料|内衬|口袋|袋布|袖里|帽里)(?:\s|[:：]|$)', chunk):
            continue
        labels = list(re.finditer(r'(主色|间色|配色|辅色|底色)\s*[：:]?\s*', chunk))
        if has_main:
            # 有主色时，连"只有间色"的分号片段也跳过
            if not labels or not any(m.group(1) == '主色' for m in labels):
                continue
        if not labels:
            # 保留“大身：… / 领子：…”这类部位标签，不能整行当一块
            m = re.match(r'^([^：:]{1,8})[：:]\s*(.+)$', chunk)
            if m:
                out.append((m.group(1).strip(), m.group(2).strip()))
            else:
                out.append(('', chunk))
            continue
        base = chunk[:labels[0].start()].strip(' -—')
        for i, m in enumerate(labels):
            # 主色优先：同一行写了主色，就只收主色，间色/配色/辅色/底色都不收
            if has_main and m.group(1) != '主色':
                continue
            end = labels[i + 1].start() if i + 1 < len(labels) else len(chunk)
            body = chunk[m.end():end].strip(' -—')
            if not body:
                continue
            # 只有颜色片段（619黑色 / 618白色 / 军绿E657）时，把共享的底布补回去；
            # 已经写了品牌/面料的片段（杰盛…E805）不重复叠加。
            if base and not re.search(r'包芯纱|毛纱|高弹|拉架|纺织|布行|面料|杰盛|海波|针织|棉|绒', body):
                body = f'{base} {body}'
            out.append((m.group(1), body))
    return out or [('', line)]


def _looks_like_color(c):
    c = (c or '').strip()
    return bool(c) and (any(ch in COLOR_CHARS for ch in c)
                        or any(w in c for w in COLOR_WORDS)
                        or c.endswith('色'))


def _color_inner(body):
    """括号里优先取真正的色名；只-RL757（磨毛）-23（咖啡灰）这种
    第一个括号是工艺、最后一个括号才是颜色，不能把“磨毛”当 target。
    """
    groups = re.findall(r'[（(]([^（）()]{1,24})[）)]', body or '')
    for g in reversed(groups):
        g = g.strip()
        if g and not re.search(r'[A-Za-z0-9]', g) and _looks_like_color(g):
            return g
    return groups[0].strip() if groups else ''


def parse_fabric_color(body):
    """把“底布 + 色号 + 色名”拆开，返回 (fabric, color, seq, code)。

    这是为了处理 ERP/手工色单里没有连字符的写法：
        海波 2/28NM高弹包芯纱 618白色 -> 海波…包芯纱 + 618 + 白色
        杰盛高弹包芯纱-796-杏粉色      -> 杰盛…包芯纱 + 796 + 杏粉色
        杰盛高弹包芯纱浅粉杏E805       -> 杰盛…包芯纱 + 浅粉杏 + E805
    """
    s = (body or '').strip()
    s = re.sub(r'^(?:主色|间色|配色|辅色|底色)\s*[：:]?\s*', '', s)
    # 大身后面常跟“+植绒同色”，它是工艺说明，不是色名，不能并进颜色。
    s = re.sub(r'\+\s*[^\s，,；;]*同色\s*$', '', s)
    # ERP 里色号经常写成 62＃ / 72#，末尾的 # 只是“色号”标记，不是颜色
    s = s.strip(' -—#＃')

    # 1p) 印花色单：潮艺纺织-潮艺HX6002印花-WF124-宏兴6002-白底。
    #     WF124 是印花花号，不是数字色号；后面的“宏兴6002-白底”是底布说明，
    #     不能把 6002 抢成色号、把“白底”当成印花颜色。
    m = re.match(r'^(.+?印花)[-—](WF\d{2,6})(?:[-—].*)?$', s, re.I)
    if m:
        return m.group(1).strip(' -—'), '', '', m.group(2).upper()

    # 1a) 厂家-面料编码-色号[#]色名：宏兴纺织-HX6002-27棕色 / -14#深大红。
    #     这里 HX6002 是面料品名，不是色单的款号；不能把它抢成 seq，
    #     否则 27/26/28 会被当成“色号 HX6002”，整组颜色全部查空。
    _company = (r'[\u4e00-\u9fff]{1,12}(?:纺织|布行|织造|纱业|毛织|植绒|'
                r'绣品|公司|印染|实业)')
    m = re.match(rf'^({_company})[-—]([A-Za-z]{{2,10}}\d{{2,12}}[A-Za-z0-9]*)'
                 r'[-—]([0-9]{1,4})(?:[#＃])?([\u4e00-\u9fff]{1,8})?$', s)
    if m and (not m.group(4) or (_looks_like_color(m.group(4))
                                and not _is_fabric_type_word(m.group(4)))):
        fabric = f'{m.group(1)}-{m.group(2)}'
        return fabric, (m.group(4) or '').strip(), m.group(3), m.group(2)

    # 1a2) 厂家-面料编码-中文色名（色单没写数字色号，如 HX6002-固色黑）。
    #      色号随后按共享盘色卡文件名反查，不能把“固色黑”吞进面料名。
    m = re.match(rf'^({_company})[-—]([A-Za-z]{{2,10}}\d{{2,12}}[A-Za-z0-9]*)'
                 r'[-—]([\u4e00-\u9fff]{1,8})$', s)
    if m and _looks_like_color(m.group(3)) and not _is_fabric_type_word(m.group(3)):
        return f'{m.group(1)}-{m.group(2)}', m.group(3).strip(), '', m.group(2)

    # 1) 面料款号 + 色号 + 中文色名：HY246-82灰蓝色、HY246-(127)天蓝。
    #    款号本身带字母数字（HY246），不能被拆成“HY”这种半截前缀。
    m = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{2,10}\d{2,12})'
                  r'\s*[-—]\s*(?:\()?([0-9]{1,4})(?:\))?\s*'
                  r'([\u4e00-\u9fff]{1,8})[#＃]?$', s)
    if m and _looks_like_color(m.group(3)) and not _is_fabric_type_word(m.group(3)):
        fabric = s[:m.start()].strip(' -—')
        return fabric, m.group(3).strip(), m.group(2), m.group(1)

    # 0) 末尾是“面料色卡代码 + 中文色名”：TR037043-D深杏色、TR037039-B)蔚蓝
    #    这种 TR/ZTH 代码是色卡色号，不是面料款号；不能把它抢成款号。
    m = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{2,6}\d{2,12}(?:-[A-Za-z0-9]{1,4})?)'
                  r'\s*[)）]?\s*[-—]?\s*([\u4e00-\u9fff]{1,8})$', s)
    if m and _looks_like_color(m.group(2)) and not _is_fabric_type_word(m.group(2)):
        fabric = s[:m.start()].strip(' -—(')
        return fabric, m.group(2).strip(), m.group(1), ''

    # 1b) 末尾是“数字/字母数字 + 中文色名”：618白色、744深杏、796-杏粉色
    #    Z3009-1#活性黑 里的 1 是色号，前面 Z3009 是款号。
    m = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{0,2}\d{1,4}[A-Za-z]?)'
                  r'(?:\s*[-—]\s*|\s*[#＃]?\s*)'
                  r'([\u4e00-\u9fff]{1,8})[#＃]?$', s)
    if m and _looks_like_color(m.group(2)) and not _is_fabric_type_word(m.group(2)):
        fabric = s[:m.start()].strip(' -—')
        color = m.group(2).strip()
        return fabric, color, m.group(1), ''

    # 2) 末尾是“中文色名 + 字母色号”：浅粉杏E805、军绿E657、E643（无中文色名）
    m = re.search(r'([A-Za-z]{1,3}\d{2,4})$', s)
    if m:
        before = s[:m.start()].strip(' -—')
        code = m.group(1)
        # 取最后一个中文片段，再从里面剥掉底布后缀
        runs = re.findall(r'[\u4e00-\u9fff]+', before)
        color = ''
        if runs:
            run = runs[-1]
            for tok in ('包芯纱', '毛纱', '高弹', '拉架', '面料', '布行', '纺织',
                        '纱', '布', '棉', '绒'):
                if tok in run:
                    run = run.rsplit(tok, 1)[-1]
                    break
            run = re.sub(r'^(?:主色|间色|配色|辅色|底色)', '', run)
            run = run.replace('条纹', '').strip()
            if _looks_like_color(run) and not any(g in run for g in GARMENT_WORDS):
                color = run
        if color and before.endswith(color):
            fabric = before[:-len(color)].strip(' -—')
        else:
            fabric = before
        return fabric, color, code, code

    # 3) 末尾只有数字/字母数字色号：杰盛高弹包芯纱-805、海波…619
    m = re.search(r'[-—\s]([A-Za-z]{0,2}\d{2,4})\s*$', s)
    if m:
        fabric = s[:m.start()].strip(' -—')
        return fabric, '', m.group(1), ''

    # 3b) 标准色号 + 面料编号：...世博绒优化版-220(WF112)... / -220(WF017)
    #     这里 220 是标准色号，WF112 才是面料编号，不能把 WF112 当色号。
    m = re.search(r'(?<![0-9A-Za-z])(\d{1,5})\s*\(\s*'
                  r'(?:[A-Za-z]{1,6}[-_]?\d{1,6}|WF\d{1,6})\s*\)', s)
    if m:
        seq = m.group(1)
        if not re.fullmatch(r'20\d{2}', seq):
            return s, extract_color(s), seq, ''

    return s, extract_color(s), '', ''


PRODUCT_NAME_WORDS = tuple(FABRIC_TYPE_WORDS) + (
    '涤氨网布', '涤安网布', '网布', '牛奶丝', '植绒', '棉纱', '腈棉', '晴棉',
    '罗马布', '华夫格', '摇粒绒', '抓绒', '法兰绒', '灯芯绒', '斜纹', '平纹',
    '珠地', '卫衣', '汗布', '双面布', '单面布', '提花', '印花',
)


def _fallback_fabric_name(segments):
    """没有中文品类词时，把产品编码本身认成品名。

    色单里很多面料只写编码，不带“布/绒/棉”这类词：
      宏兴布行-HX6002-3          -> HX6002
      盛氏布行-SD2503-DSC139282   -> SD2503
      杰盛纺织-V3118不抓毛-27     -> V3118
      泰森纺织-0996#滑滑棉-93     -> 0996#滑滑棉
      宏兴布行-锦仿棉4级牢度       -> 锦仿棉4级
    """
    company = re.compile(r'(?:纺织|布行|织造|纱业|毛织|植绒|绣品|公司|印染)$')
    post = re.compile(r'(?:优化版|加厚|定制|不抓毛|抓毛|磨毛|复合|高牢度|订)$')
    lead = re.compile(r'^(?:加厚|定制|特厚|高牢度)')
    for idx, seg in enumerate(segments):
        seg = re.sub(r'^.*:', '', seg.strip())
        seg = re.sub(r'\(\s*WF\d{1,6}\s*\)', '', seg, flags=re.I)
        seg = re.sub(r'（[^（）]{0,12}）|\([^()]{0,12}\)', '', seg)
        seg = seg.strip(' -_#＃')
        seg = lead.sub('', seg).strip(' -_#＃')
        bad_color = (is_color_text(seg)
                     and not re.search(r'[A-Za-z]|\d{4,5}', seg)
                     and not re.search(r'面料|格|布|绒|棉|纱|呢|麻|丝', seg)
                     and len(seg) <= 6)
        if not seg or seg in PART_LABELS or company.search(seg) or bad_color:
            continue
        # 连字符品名被 split 拆开：RL-20 / QY-1280A / RL-60。
        if re.fullmatch(r'[A-Za-z]{1,5}', seg) and idx + 1 < len(segments):
            nxt = re.sub(r'\(\s*WF\d{1,6}\s*\)', '', segments[idx + 1],
                         flags=re.I).strip(' -_#＃')
            if re.match(r'\d{2,}[A-Za-z0-9]*$', nxt):
                joined = f'{seg}-{nxt}'
                if len(joined.replace('-', '')) >= 4:
                    return lead.sub('', post.sub('', joined)).strip(' -_#')[:32]
        # 纯数字品名：30099 / 21176 / 10007# / 619。
        if re.fullmatch(r'\d{3,6}[#＃]?', seg) and idx + 1 < len(segments):
            return seg.strip('#＃')[:32]
        # 1293撞白牢度：数字品名后面跟工艺词时只取数字。
        m = re.match(r'^(\d{4,5})[\u4e00-\u9fff]', seg)
        if m:
            return m.group(1)
        # HX6002 / SD2503 / V3118 / RL-60 / KS060698CM
        m = re.match(r'^([A-Za-z]{1,6}[-]?\d{2,}[A-Za-z0-9\-]*)', seg)
        if m and len(m.group(1)) >= 4:
            return lead.sub('', post.sub('', m.group(1))).strip(' -_#')[:32]
        # 6B002 / WM2A671 / Z31013：字母数字混排的品名编码。
        m = re.match(r'^([A-Za-z0-9][A-Za-z0-9._\-]{2,})', seg)
        if (m and len(m.group(1).replace('-', '')) >= 4
                and re.search(r'[A-Za-z]', m.group(1))
                and re.search(r'\d', m.group(1))):
            return lead.sub('', post.sub('', m.group(1))).strip(' -_#')[:32]
        # 0996#滑滑棉
        m = re.match(r'^(\d{4,5}[#＃][\u4e00-\u9fff]{2,})', seg)
        if m:
            return post.sub('', m.group(1))[:32]
        # 锦仿棉4级牢度 / 群兴加密弹力缎 / 格子面料
        if (re.search(r'[\u4e00-\u9fff]', seg)
                and not re.fullmatch(r'[\u4e00-\u9fff]{0,6}(?:色|蓝|绿|红|棕|灰|黑|白|黄|紫)', seg)):
            name = lead.sub('', post.sub('', seg)).strip(' -_#')
            if len(name) >= 2:
                return name[:32]
    return ''


def extract_fabric_name(fabric):
    """面料品名必须单独留住，不能被 (WFxxx) 或款号顶掉。

    品名是一个完整字段，不能把纱支/克重和品类拆开：
      盛氏布行-盛氏彩棉拉架SD301-1(WF002) -> 彩棉拉架
      瑞利纺织-瑞利230g彩棉拉架-A73号定制白 -> 彩棉拉架
      杰盛毛纱-2/28S 高弹包芯纱-E601        -> 2/28S高弹包芯纱
      天壹毛纱-2/28S高弹包芯纱-9213          -> 2/28S高弹包芯纱
      40d涤安网布植绒HY246-82               -> 40D涤安网布植绒

    “2/28S”是品名的一部分，不拆成款号；230g/克重则不算品名。
    """
    s = str(fabric or '')
    s = re.sub(r'\(\s*WF\d{1,6}\s*\)', '', s, flags=re.I)
    segments = re.split(r'[-–—|]+', s)
    # 色单里本来没有“款号”，10027 是面料品名的一部分：
    #   华楹满江红纺织-10027-190g牛奶丝双面磨毛-1
    # 标准色集合的面料品名就是「10027（牛奶丝双面磨毛）」。
    # 不能把 10027 拆成款号，也不能把品名截成「190g牛奶丝」。
    for i in range(len(segments) - 2):
        raw_num = segments[i].strip()
        # 标准色集合图片备注常带 `_大身_厂家-10027-190g...` 前缀，
        # 10027 会和厂家粘在同一段末尾，不能因此漏掉。
        num_match = re.search(r'(?<![0-9])(\d{4,5})$', raw_num)
        num = num_match.group(1) if num_match else raw_num
        mid = segments[i + 1].strip()
        if (re.fullmatch(r'\d{4,5}', num)
                and any(w in mid for w in PRODUCT_NAME_WORDS)):
            tail = [x.strip() for x in segments[i + 2:] if x.strip()]
            if any(re.match(r'^\d{1,4}', x) or _looks_color_name(x)
                   for x in tail):
                mid = re.sub(
                    r'^\d{1,3}(?:\.\d+)?\s*(?:g|G|克|gsm|GSM)\s*', '', mid)
                return f'{num}（{mid}）'
    candidates = []
    for order, seg in enumerate(segments):
        seg = seg.strip()
        if not seg:
            continue
        hits = [(seg.find(w), w) for w in PRODUCT_NAME_WORDS if w and w in seg]
        if not hits:
            continue
        start = min(h[0] for h in hits)
        end = max(h[0] + len(h[1]) for h in hits)
        prefix = seg[:start]
        core_name = seg[start:end]
        # 品类词前面紧跟的纱支/规格：2/28S、40D、32支、1*1。
        m = re.search(
            r'((?<![0-9A-Za-z])\d{1,5}(?:\.\d+)?(?:[./\-_]\d{1,5})?'
            r'(?:[sS]|支|D|d|G|g)?)\s*$',
            prefix)
        spec = m.group(1).replace('_', '/') if m else ''
        weight = bool(re.match(r'^\d{1,3}(?:\.\d+)?\s*(?:g|G|克|gsm|GSM)$',
                               spec))
        if spec and not weight:
            name = spec + core_name
        elif re.match(r'^\d', seg) and not weight:
            # 1*1索罗娜螺纹 / 40D涤安网布植绒：从数字规格开始整段保留。
            name = seg[:end]
        else:
            name = core_name
        # 去掉紧跟品名后面的款号 HY246 / SD301 / C-41428。
        name = re.sub(r'([A-Za-z]{1,5}\d{2,}[A-Za-z0-9]*)$', '', name)
        name = name.replace(' ', '').strip('_-')
        if name:
            # “杰盛毛纱”里的毛纱只是厂家后缀，不能盖掉后面的
            # “2/28S高弹包芯纱”；同名长度时优先更靠后的完整品名。
            candidates.append((len(name), order, name))
    if not candidates:
        return _fallback_fabric_name(segments)
    return max(candidates)[2]


class Request:
    __slots__ = ('color', 'fabric', 'fabric_name', 'brand', 'vendor', 'code', 'seq', 'std_code', 'auth_std', 'wf_code',
                 'inner', 'raw', 'part', 'is_print', 'is_stripe', 'stripe_codes', 'is_denim',
                 'strict_blank')

    def __init__(self, color, fabric, inner, raw, part=''):
        # 【上衣】 大身 这类复合部位标签，只保留最后一个真实部位，避免卡片标题过长
        if part and part not in PART_LABELS:
            hits = [p for p in PART_LABELS if p in part]
            if hits:
                part = max(hits, key=lambda p: part.rfind(p))
            else:
                part = ''
        # 只写“彩棉小卫衣-62”没有色名时，用面料子类做卡片标题；
        # 但 target 会把它判为空，不会拿“彩棉小卫衣”去跟色库颜色比。
        if not color and _is_fabric_type_word(fabric):
            for w in sorted(FABRIC_TYPE_WORDS, key=len, reverse=True):
                if w in (fabric or ''):
                    color = w
                    break
        self.color = color
        self.fabric = fabric
        self.fabric_name = extract_fabric_name(fabric)
        self.inner = inner
        self.raw = raw
        self.part = part
        self.strict_blank = False
        self.brand = ''
        self.vendor = ''
        self.code = ''
        self.seq = ''
        self.std_code = ''
        self.auth_std = None
        self.wf_code = ''
        self.is_print = False
        self.is_stripe = False
        self.stripe_codes = []
        self.is_denim = _looks_like_denim(fabric)
        self._split_fabric(fabric)
        # 印花行里的 WF 是花号，不能被 _split_fabric 当成 HX6002 的色号。
        pm = re.search(r'印花\s*[-—]\s*(WF\d{2,6})', raw or '', re.I)
        if pm:
            self.code = pm.group(1).upper()
            self.seq = ''
            self.std_code = ''
            self.wf_code = self.code
            self.is_print = True
        # RL-60-48：RL-60 是印花面料编码，48 是花号；
        # 旧解析会拆成 code=RL、seq=60，导致 48/49/50 全部落空。
        rm = re.search(r'(?<![A-Za-z0-9])(RL-\d{1,4})[—\-](\d{1,4})(?![0-9])',
                       raw or '', re.I)
        if rm:
            self.code = rm.group(1).upper()
            self.seq = rm.group(2)
            self.std_code = ''

    @property
    def display(self):
        c = (self.color or self.code or self.seq or '').strip().strip('#＃ ')
        if self.part and c:
            return f'{self.part}·{c}'
        return c or self.part

    @property
    def std_display(self):
        """结果卡展示用：牛仔同款编码不冒充标准色；E 码保留完整 E958。"""
        if self.auth_std is not None:
            return self.auth_std.strip().strip('#＃ ')
        std = (self.std_code or self.seq or '').strip().strip('#＃ ')
        if not std:
            return ''
        if '牛仔' in (self.fabric or '') and norm_code(std) == norm_code(self.code):
            return ''
        if getattr(self, 'is_denim', False) and norm_code(std) == norm_code(self.code):
            return ''
        # 多色条纹/格子：卡片展示表里真实的组合色号，如 条纹901A&041A；
        # 搜索仍用第一段色号，避免整串组合去索引里查不到。
        if re.search(r'条纹|条|格|波点|菱', f'{self.color}{self.inner}'):
            codes = re.findall(r'[-－]([A-Za-z0-9#]{2,12})\s*\(WF\d+\)', self.raw or '', re.I)
            uniq = []
            for c in codes:
                c = c.strip().strip('#')
                if c and c.upper() not in {u.upper() for u in uniq}:
                    uniq.append(c)
            if len(uniq) >= 2:
                return '条纹' + '&'.join(uniq)
        if re.search(r'[\u4e00-\u9fff]', self.code or '') and re.fullmatch(r'\d{1,4}', std):
            m = re.search(r'(?<![A-Za-z0-9])(E\d{2,4})(?![0-9])', self.raw or '', re.I)
            if m and m.group(1)[1:].lstrip('0') == std.lstrip('0'):
                return m.group(1).upper()
        return std

    @property
    def target(self):
        """真正用于找图的颜色：括号里的面料色名优先于表头商品色名。
        例：巧克力色 …/(深咖色) 应找深咖色；灰杏色 …/(浅花灰) 应找浅花灰。
        括号里如果是款号（KXQ6101103）则忽略。
        “彩棉小卫衣/日本棉/棉氨”是面料子类，不是颜色，不能拿去比色。
        """
        inner = (self.inner or '').strip().strip('#＃ ')
        # 牛仔表的“颜色中文”就是色单行首的蓝色/深蓝色/雾霾蓝/浅蓝色；
        # 面料里的特深蓝是面料色，不能拿它盖掉真正的颜色中文。
        if getattr(self, 'is_denim', False) and self.color:
            return self.color.strip().strip('#＃ ')
        if '牛仔' in (self.fabric or '') and self.color:
            return self.color.strip().strip('#＃ ')
        if _is_fabric_type_word(inner):
            inner = ''
        if inner and not re.search(r'[A-Za-z0-9]', inner) \
                and (any(ch in COLOR_CHARS for ch in inner)
                     or any(p in PATTERN_WORDS for p in inner)
                     or any(w in inner for w in COLOR_WORDS)):
            return inner
        color = (self.color or '').strip().strip('#＃ ')
        if _is_fabric_type_word(color):
            return ''
        return color

    def _split_fabric(self, fabric):
        f = re.sub(r'[（(][^）)]*[）)]', '', fabric or '').strip()
        tokens = [t.strip() for t in re.split(r'[-－—:：]', f) if t.strip()]
        head = ''.join(re.findall(r'[\u4e00-\u9fff]+', tokens[0])) if tokens else ''
        # “条纹-海波…”里的条纹是花型，“上衣-佳润泰…”里的上衣是部位，
        # “短袖T恤:大身:南翔纺织…”这种是「品类:部位:厂家」，要一路跳到真厂家
        if (not head or _is_item_word(head)) and len(tokens) > 1:
            picked = ''
            for t in tokens[1:5]:
                cand = ''.join(re.findall(r'[\u4e00-\u9fff]+', t))
                if cand and not _is_item_word(cand):
                    picked = cand
                    break
            head = picked or ''.join(re.findall(r'[\u4e00-\u9fff]+', tokens[1]))
        # 完整厂家给弹窗字段用（盛氏布行 / 杰盛纺织），brand 仍保留短名给匹配逻辑。
        self.vendor = head[:12]
        # 品牌只保留第一个中文词，去掉“大身/领口”这类部位词和业务后缀
        for p in sorted(PART_LABELS, key=len, reverse=True):
            head = head.replace(p, '')
        for w in ('印花', '纺织', '布行', '面料', '定制', '加厚', '仿棉拉架', '版'):
            head = head.replace(w, '')
        self.brand = head[:6]
        # head 只剩品类词（短袖恤/袋布领）时不能当厂家，宁可留空交给后续证据判断
        if self.brand and _is_item_word(self.brand):
            self.brand = ''
        # 牛仔：厂家 + 面料品名分开（布谷牛仔 / 155A-7），不能整段当款号。
        if '牛仔' in f:
            denim_brand, denim_code = _denim_parts(f)
            if denim_code:
                self.brand = denim_brand or self.brand
                self.vendor = denim_brand or self.vendor
                self.code = denim_code
                self.seq = ''
                # 牛仔的 (WF001)/(WF004) 是同一块布的关键编号，不能丢。
                wm = re.search(r'WF\s*\d{3,6}', str(fabric or ''), re.I)
                if wm:
                    self.wf_code = re.sub(r'\s+', '', wm.group(0)).upper()
                return
        self.code, self.seq = _code_tokens(f)
        # S4122611-F26111456-A：S4122611 是面料品名/款号，后面的 F 长编码是色号。
        # 通用款号正则把后者当款号，会让按 S4122611 的字段查询完全落空。
        _long_codes = re.findall(r'[A-Za-z]{1,2}\d{5,8}', f)
        if len(_long_codes) >= 2:
            self.code = _long_codes[0]
            self.seq = _long_codes[1]
        # HX6002-TH250832349-A / HX6002-S25091805-B：
        # 前面 HX6002 才是面料款号，后面长编码是色号，不能把长编码当款号。
        if self.code and not self.seq:
            prod = None
            for t in re.split(r'[-－—]', f):
                if re.fullmatch(r'[A-Za-z]{2,4}\d{3,6}', t.strip()):
                    prod = t.strip()
                    break
            if prod and norm_code(prod) != norm_code(self.code):
                self.seq = self.code
                self.code = prod
        # S4122611-F26111456-A：前面 S 开头短款号是面料品名，后面 F 开头
        # 长色号是色号；不能把 F26111456 当款号，导致按 S4122611 查不到。
        if self.code and not self.seq:
            for t in re.split(r'[-－—]', f):
                t = t.strip()
                if re.fullmatch(r'[A-Za-z]{1,2}\d{5,8}', t) \
                        and norm_code(t) != norm_code(self.code):
                    self.seq = self.code
                    self.code = t
                    break
        # “6B002卡其蓝/1”“61083-粉棕条纹/1”末尾的 /1 是色号，不是颜色
        if not self.seq:
            m = re.search(r'/\s*([A-Za-z0-9#]{1,6})\s*$', fabric or '')
            if m:
                self.seq = m.group(1)
        if not self.code:
            self.code = f[:40]

    def __repr__(self):
        return f'<{self.color} {self.brand} {self.code} seq={self.seq} part={self.part}>'


def _merge_line_reqs(items):
    """同一行里「上衣：…；裤子：…」内容相同时只保留一条。
    一行代表一个标准色；主色/间色颜色不同时仍会保留两条。
    """
    out = []
    seen = {}
    seen_without_seq = {}
    for r in items:
        ignore_brand = (r.part in PART_LABELS)
        brand_key = '' if ignore_brand else norm_code(r.brand)
        key = (norm_code(r.target), norm_code(r.code), norm_code(r.seq).replace('#', ''),
               brand_key)
        loose_key = (norm_code(r.target), norm_code(r.code), '', brand_key)
        if key in seen:
            base = seen[key]
            if base.part in PART_LABELS and r.part in PART_LABELS:
                base.part = ''
            # 同一行上衣写 1#、裤子写 1 时，保留更精确的 1#，否则共享盘会把
            # z30043-1-12# 这种别的款号也当成“1 号色”。
            if r.seq and ('#' in r.seq or '号' in r.seq) and base.seq and \
                    '#' not in base.seq and '号' not in base.seq:
                base.seq = r.seq
            continue
        # 同一行的下装常只写“裤子：同款色名”，没有重复写色号；
        # 此时不能因为 seq 为空就多出一张卡片。色名/款号/品牌一致时按同一条处理。
        if not r.seq and loose_key in seen_without_seq:
            continue
        if r.seq and loose_key in seen_without_seq:
            base = seen_without_seq[loose_key]
            base.seq = r.seq
            if base.part in PART_LABELS and r.part in PART_LABELS:
                base.part = ''
            seen[key] = base
            continue
        seen[key] = r
        seen_without_seq.setdefault(loose_key, r)
        out.append(r)
    return out


def _pick_bracket_item(items):
    """ERP 一行里常把同一标准色的「上衣 / 半身裙」并列写两遍。
    这种重复项只取上衣（没有上衣再取第一项），否则会把同一张图搜两遍、
    还会因为半身裙的斜杠/部位前缀把面料切片切错。
    """
    clean = [x.strip() for x in (items or []) if x and x.strip()]
    for item in clean:
        if re.match(r'^上衣\s*[:：]', item):
            return item
    for item in clean:
        if re.match(r'^大身\s*[:：]', item):
            return item
    return clean[0] if clean else ''


def _split_item_fabric_inner(item):
    """把「上衣:大身:杰盛毛纱-2/28S 高弹包芯纱-E601(WF006)/(黑色)」
    切成面料和括号里的真实颜色。
    注意不能按第一个 / 切：2/28S 是纱支，真正的分隔是最后一个 /(颜色)。
    """
    s = (item or '').strip()
    # 去掉「上衣:」「大身:」这类部位前缀，只留面料主体
    while True:
        m = re.match(r'^(?:上衣|卫衣|半身裙|裤子|下装|裙|大身(?:A|B)?|领子|领口|袖子|袖口|'
                     r'口袋|罗纹|下摆|门襟|帽|里布|抹胸|背心|外套|短裤|休闲裤)'
                     r'\s*[:：]\s*', s)
        if not m:
            break
        s = s[m.end():].strip()
    # 只把“最后一个 / 后面紧跟括号颜色”的斜杠当分隔符；
    # 2/28S、2/28支 这类纱支斜杠保留在面料里。
    m = re.search(r'/(\s*[（(]([^（）()]{1,24})[）)]\s*)$', s)
    if m:
        return s[:m.start()].strip(), m.group(2).strip()
    return s, ''


def _line_stripe_codes(line):
    """从一行里取出主色/间色的标准编码。
    条纹单常写成 `主色：619黑色 间色：杰盛...E805`，只取主色做标准色，
    间色只用于配对找图，不另建请求。
    """
    line = line or ''
    if '主色' not in line:
        return [], False
    codes = []
    after = line.split('主色', 1)[1]
    after = re.split(r'[；;]|\s*(?:间色|配色|辅色|底色)\s*[：:]?', after, 1)[0]
    def last_code(s):
        hits = re.findall(r'(?<![0-9A-Za-z/])((?:HB|E|YF)?\d{2,4})(?![0-9A-Za-z])', s or '', re.I)
        return (hits[-1].upper() if hits else '')
    prim = last_code(after)
    if prim:
        codes.append(prim)
    m = re.search(r'(?:间色|配色|辅色|底色)\s*[：:]?\s*(.*)$', line)
    if m:
        sec = last_code(m.group(1))
        if sec and sec != prim:
            codes.append(sec)
    return codes, ('条纹' in line or (len(codes) >= 2 and '间色' in line))


def _split_color_blocks(line):
    """一行里连续写了多个「颜色-["..."]」时，按颜色块拆开。

    全信息表的一格常是：
      驼色-["卫衣:大身:..."]黑色-["卫衣:大身:..."]浅灰色-["..."]
    当前 parse_requests 原来只取第一个方括号，会把后面的颜色全丢掉。
    """
    blocks = []
    for m in re.finditer(r'([^\[]+?)\s*-\s*\[([^\]]*)\]', line or ''):
        color = re.sub(r'[-—:：\s]+$', '', m.group(1).strip()).strip()
        body = (m.group(2) or '').strip()
        if color and body:
            blocks.append((color, body))
    return blocks


# 独立品名行：厂家-中文品名-完整色号 可选简称(颜色-WF编号)。
# 限定为中文品名和可选克重，避免把含款号的 ERP 行拆错。
_NAMED_WF_LINE = re.compile(
    r'^"?\s*(?P<fabric>[\u4e00-\u9fffA-Za-z0-9 ]+\s*-\s*'
    r'[\u4e00-\u9fff ]*(?:\d{2,4}\s*(?:g|克)\s*)?[\u4e00-\u9fff]{2,})'
    r'\s*-\s*(?P<std>(?:[A-Z]+-?)?\d+[A-Z0-9]*(?:-[A-Z0-9]+)*)(?:\s+[\u4e00-\u9fff]+)?'
    r'\s*\(\s*(?P<color>[\u4e00-\u9fff]+\d*)\s*-\s*(?P<wf>WF\d{2,6})\s*\)\s*"?$', re.I)


# ERP 文本行：序号-颜色：部位：厂家-面料编码及名称-标准色号
_NUMBERED_ORDER_LINE = re.compile(
    r'^\d{1,4}\s*[-—、.]\s*(?P<color>[^:：\[\]]+)\s*[:：]\s*'
    r'(?P<part>大身|上衣|前片|后片|下装|裤子|裙子)\s*[:：]\s*'
    r'(?P<fabric>[^:：;；]+?[-—]\s*(?P<code>[A-Za-z]{1,6}\d{3,10})'
    r'(?:[\u4e00-\u9fff][^:：;；]*?)?)\s*[-—]\s*'
    r'(?P<std>\d{1,5}|[A-Za-z]{1,8}\d{2,12}(?:[-_][A-Za-z0-9]{1,4})?)'
    r'\s*[#＃]?\s*$', re.I)


# Excel 多行单元格可能给整个色单加外层引号，并把数组条目的引号写成两个。
# 按行还原也支持单独粘贴中间几行，以及编辑器逐行高亮。
_CLIPBOARD_COLOR_LINE = re.compile(
    r'^"?(?P<head>[^"\[\]{}]+[-—:：]\s*)'
    r'(?P<body>\[.*\]|\{.*\})\s*"?\s*(?:\x5c)?\s*$')


def normalize_order_line(raw):
    line = raw.translate(_ERP_TRANS).strip()
    wrapped = _CLIPBOARD_COLOR_LINE.fullmatch(line)
    if not wrapped:
        return line
    body = wrapped['body']
    # 只对数组条目开头和结尾均使用双引号转义的格式解包。
    if re.match(r'^[\[{]\s*""[^"]', body) and re.search(r'[^"]""\s*[\]}]$', body):
        body = body.replace('""', '"')
    return wrapped['head'] + body


# 只识别紧跟数字标准色的打色备注，独立的 AD 色号仍可正常查询。
_DYE_NOTE = re.compile(r'(-\s*(\d+)\s*[#＃])\s*[（(]\s*(AD\d{4}-[A-Z])\s*[）)]', re.I)


def dye_tips(text):
    return list(dict.fromkeys(f'-{m[2]}# 是标准色号，{m[3].upper()} 是打色色号'
                              for m in _DYE_NOTE.finditer(text or '')))


def parse_requests(text):
    reqs = []
    for raw in text.splitlines():
        line = normalize_order_line(raw)
        if not line:
            continue
        named = _NAMED_WF_LINE.fullmatch(line)
        if named:
            req = Request(named['color'], named['fabric'], named['color'], line)
            if req.fabric_name and not req.is_denim and not req.is_print:
                req.code = req.fabric_name
                req.std_code = req.seq = named['std'].upper()
                req.wf_code = named['wf'].upper()
                reqs.append(req)
                continue
        numbered = _NUMBERED_ORDER_LINE.fullmatch(line)
        if numbered:
            req = Request(numbered['color'].strip(), numbered['fabric'], '', line, numbered['part'])
            if not req.is_denim and not req.is_print:
                req.code = numbered['code']
                req.std_code = req.seq = numbered['std']
                reqs.append(req)
                continue
        # 有些 ERP/表格复制出来是「颜色-{大身...}」，把花括号当成方括号解析，
        # 否则整行会被当成面料名，行首颜色丢失，后续只能按错误字段找图。
        if '{' in line and '}' in line:
            line = line.replace('{', '[').replace('}', ']')
        # 「2黑色,2白色-[...]」是一格多色，不要让整串去查同码同色。
        if '[' in line and ',' in line.split('[', 1)[0]:
            head = line.split('[', 1)[0]
            multi = _split_multi_color_head(re.sub(r'[-—:：\s]+$', '', head).strip())
            if multi:
                body = line.split('[', 1)[1].rstrip(']').strip()
                for c in multi:
                    reqs.extend(parse_requests(f'{c}-[{body}]'))
                continue
        if '[' not in line and '"' not in line:
            line = _main_body_only(line)
        # 一格多色：先拆成一条一条，再复用单块解析，不能只取第一个方括号。
        blocks = _split_color_blocks(line)
        if len(blocks) > 1:
            for color, body in blocks:
                reqs.extend(parse_requests(f'{color}-[{body}]'))
            continue
        original = line
        line = _DYE_NOTE.sub(r'\1', line)
        if '[' in line and '"' in line:
            head = line.split('[', 1)[0]
            color = re.sub(r'[-—:：\s]+$', '', head).strip()
            items = re.findall(r'"([^"]*)"', line)
            fabric = ''
            inner = ''
            if items:
                seg = _pick_bracket_item(items)
                fabric, inner = _split_item_fabric_inner(seg)
                if not fabric:
                    fabric = seg
            if not color:
                continue
            pm_part = re.match(r'^(上衣|卫衣|半身裙|裤子|下装|大身(?:A|B)?(?:\s*[,，]\s*(?:大身|口袋|前片|后片))?|领子|领口|袖子|袖口|'
                               r'口袋|罗纹|下摆|门襟|帽|抹胸|背心|外套|短裤|休闲裤)\s*[:：]', seg if items else '')
            part = pm_part.group(1) if pm_part else ''
            req = Request(color, fabric, inner, original, part)
            req.stripe_codes, req.is_stripe = _line_stripe_codes(line)
            # ERP 常见：面料款 + 标准色号 + (WF底布号)，例如
            # SF3550-HTC-11431(WF010) / 金托卡088-29(WF003)。
            # 括号里的 WF 是底布编号，必须取它前面的数字作为标准色号。
            std_code = _std_code_for_request(fabric, req.seq)
            if std_code:
                req.std_code = std_code
                req.seq = std_code
                _strip_std_from_code(req)
                if (req.code and norm_code(req.code) == norm_code(std_code)
                        and not re.search(r'[A-Za-z]', std_code)) or \
                        re.fullmatch(r'WF\d{1,6}', req.code or '', re.I) or \
                        re.fullmatch(r'\d{1,6}(?:-\d{1,4})?', req.code or ''):
                    req.code = ''
            # 按真实色库表结构回填：品名=款号，色号=标准色。
            _apply_wf_fields(req, fabric)
            # E601 / E805 这种「E+色号」是标准色号，E601 对应色号 601；
            # 不能让它后面的 (WF006) 抢走款号，也不能把 2/28S 的斜杠当颜色分隔。
            em = re.search(r'(?<![A-Za-z0-9])(E\d{2,4})(?![0-9])', fabric, re.I)
            if em:
                # 2/28S高弹包芯纱-E958：款号用面料名，标准色保留完整 E958；
                # 搜索仍用 958，避免索引按裸数字存的标准色搜不到。
                if req.code and re.search(r'[\u4e00-\u9fff]', req.code):
                    req.seq = re.sub(r'^E', '', em.group(1), flags=re.I)
                    req.std_code = em.group(1).upper()
                else:
                    req.code = em.group(1).upper()
                    req.seq = re.sub(r'^E', '', req.code, flags=re.I)
                    req.std_code = req.code
            req.color = color
            req.inner = inner
            reqs.append(req)
            continue
        if '[' in line:
            # ERP 常见写法：黑色-[_大身_盛氏布行-SD322#世博绒优化版-220(WF112)(活性黑).jpg]
            # 没有双引号也按“行首色名 + 方括号内容”解析，避免整行被当面料。
            head = line.split('[', 1)[0]
            color = re.sub(r'[-—:：\s]+$', '', head).strip()
            body = line.split('[', 1)[1].rstrip(']').strip()
            fabric, pcolor, seq, code = parse_fabric_color(body)
            inner = _color_inner(body)
            if not color:
                color = pcolor
            req = Request(color, fabric or body, inner, original)
            req.stripe_codes, req.is_stripe = _line_stripe_codes(line)
            std_code = _std_code_for_request(fabric or body, req.seq or seq)
            if std_code:
                req.std_code = std_code
                req.seq = std_code
                _strip_std_from_code(req)
                if (req.code and norm_code(req.code) == norm_code(std_code)
                        and not re.search(r'[A-Za-z]', std_code)) or \
                        re.fullmatch(r'WF\d{1,6}', req.code or '', re.I) or \
                        re.fullmatch(r'\d{1,6}(?:-\d{1,4})?', req.code or ''):
                    req.code = ''
            if seq and not req.std_code:
                req.seq = seq
            if code:
                req.code = code
            _apply_wf_fields(req, fabric or body)
            reqs.append(req)
            continue
        line_reqs = []
        for part, body in _segments(line):
            fabric, color, seq, code = parse_fabric_color(body)
            paren = re.search(r'[（(]([^）)]+)[）)]', body)
            inner = _color_inner(body)
            # 颜色没切出来也保留请求：靠款号/色号精确匹配，不再把整行当颜色
            req = Request(color, fabric or body, inner, original, part)
            req.stripe_codes, req.is_stripe = _line_stripe_codes(line)
            std_code = _std_code_for_request(fabric or body, req.seq or seq)
            if std_code:
                req.std_code = std_code
                req.seq = std_code
                _strip_std_from_code(req)
                if (req.code and norm_code(req.code) == norm_code(std_code)
                        and not re.search(r'[A-Za-z]', std_code)) or \
                        re.fullmatch(r'WF\d{1,6}', req.code or '', re.I) or \
                        re.fullmatch(r'\d{1,6}(?:-\d{1,4})?', req.code or ''):
                    req.code = ''
            if seq and not req.std_code:
                req.seq = seq
                # 只有色号、没有字母款号时，清掉 _split_fabric 里把“28N/200G”
                # 当款号的兜底值，避免卡片把规格显示成面料；Z30097 这类真款号保留。
                if not code:
                    # 28N / 200G / 32S 是纱支克重，清掉；
                    # RL-60 / HX6002 / 6B002 是真款号，必须保留。
                    if re.fullmatch(r'\d{1,3}[A-Za-z]', req.code or ''):
                        req.code = ''
            if code:
                req.code = code
            _apply_wf_fields(req, fabric or body)
            line_reqs.append(req)
        reqs.extend(_merge_line_reqs(line_reqs))
    for r in reqs:
        # 印花行：只认花号 WFxxx，面料里的 HX6002 不是色号。
        if getattr(r, 'is_print', False):
            pm = re.search(r'印花\s*[-—]\s*(WF\d{2,6})', getattr(r, 'raw', '') or '', re.I)
            if pm:
                r.code = pm.group(1).upper()
            r.seq = ''
            r.std_code = ''
            continue
        # RL-60-48/49/50：RL-60 是编码，后面的数字才是花号。
        rm = re.search(r'(?<![A-Za-z0-9])(RL-\d{1,4})[—\-](\d{1,4})(?![0-9])',
                       getattr(r, 'raw', '') or '', re.I)
        if rm:
            r.code = rm.group(1).upper()
            r.seq = rm.group(2)
            r.std_code = ''
            continue
        # 先清掉“/（DSC140979-B)”这类带斜杠的脏色号，再做权威字段与牛仔回填；
        # 否则脏色号会让同码同色直接判 miss。
        r.seq = re.sub(r'\s+[\u4e00-\u9fff].*$', '', _clean_seq_text(r.seq)).strip()
        r.std_code = re.sub(r'\s+[\u4e00-\u9fff].*$', '', _clean_seq_text(r.std_code)).strip()
        r.code = _clean_seq_text(r.code)
        _apply_authoritative(_DYE_NOTE.sub(r'\1', r.raw), [r])
        _apply_denim_fields(r)
        fabric_code, card = _explicit_fabric_card(r.fabric)
        if (card and not r.is_denim and not r.is_stripe
                and norm_code(r.std_code) == norm_code(card.rsplit('-', 1)[0])):
            # 优先使用明确写出的完整卡号，防止索引里的截断值覆盖后缀。
            r.code = fabric_code
            r.std_code = r.seq = card
            r.auth_std = None
        # 10027（牛奶丝双面磨毛）是完整面料品名，最后再清一次款号，
        # 防止 _apply_authoritative 从原始行里把 10027 又提回款号。
        if re.match(r'^\d{4,5}（.+）$', (r.fabric_name or '').strip()):
            r.code = ''
        # 兜底：解析阶段把「潮艺HX6002印花」拆成「潮艺6002」时，
        # 以面料里真正带数字的英文品名 HX6002 为准，否则标准色集合按字段查不到。
        if r.code and re.search(r'[\u4e00-\u9fff]', r.code):
            for m in re.finditer(r'(?<![A-Za-z0-9])([A-Za-z]{2,}\d{2,}[A-Za-z0-9]*)',
                                 r.fabric or ''):
                cand = m.group(1)
                # 同上：(WFxxx) 是内部色组编号，不是面料品名。
                if re.fullmatch(r'(?:WF|wf)\d{1,6}', cand):
                    continue
                if norm_code(cand) != norm_code(r.std_code):
                    r.code = cand
                    break
    return reqs


# ---------------- 索引 ----------------
def scan_share(progress=None):
    recs = []
    if not os.path.isdir(SHARE_ROOT):
        raise RuntimeError('共享盘不可访问：' + SHARE_ROOT)
    n = 0
    for dirpath, dirnames, filenames in os.walk(SHARE_ROOT):
        for fn in filenames:
            if not fn.lower().endswith(IMG_EXT):
                continue
            full = os.path.join(dirpath, fn)
            try:
                st = os.stat(full)
            except OSError:
                continue
            rel = os.path.relpath(dirpath, SHARE_ROOT)
            parts = [] if rel == '.' else rel.split(os.sep)
            recs.append({
                'cat': parts[0] if parts else '(根目录)',
                'folder': ' / '.join(parts) if parts else '(根目录)',
                'parent': parts[-1] if parts else '(根目录)',
                'fname': fn,
                'path': full,
                'size': st.st_size,
                'mtime': int(st.st_mtime),
            })
            n += 1
            if progress and n % 400 == 0:
                progress(n)
    return recs


def save_cache(recs):
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = CACHE_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'root': SHARE_ROOT, 'built_at': int(time.time()), 'records': recs}, f,
                  ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, CACHE_FILE)


def load_cache():
    try:
        with open(CACHE_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if data.get('root') != SHARE_ROOT:
            return None
        return data
    except Exception:
        return None


# ---------------- 匹配 ----------------
def _brand_in(brand, text):
    """品牌/底布名在文件名或文件夹里匹配；允许“海波高弹(兔绒)包芯纱”
    这种夹了工艺词的写法：首 2 字 + 尾 2 字都在即可。
    """
    b = norm_code(brand or '')
    if not b:
        return True
    t = norm_code(text or '')
    if b in t:
        return True
    b2 = re.sub(r'[^\u4e00-\u9fff]', '', brand or '')
    t2 = re.sub(r'[^\u4e00-\u9fff]', '', text or '')
    if not b2:
        return True
    if b2 in t2:
        return True
    # 色单里常把底布写成“杰盛毛纱 / 杰盛2/28支高弹包芯纱”，
    # 同一家的首 2 字（杰盛/海波）才是可靠品牌锚点。
    return bool(b2[:2]) and b2[:2] in t2


def score_one(req, rec):
    fname = rec['fname']
    stem = os.path.splitext(fname)[0]
    folder = rec['folder']
    seq_file, color_file = parse_stem(stem)
    nf = norm_code(folder)
    nc = norm_code(req.code)
    brand_ok = bool(req.brand) and req.brand in folder
    fabric_score = 0
    if not req.code:
        # 只有色号（618/619/641…）没有字母款号时，必须限定在同一底布/品牌里，
        # 否则“白色/黑色”会把全盘所有白/黑图都排到前面。
        blob = norm_code(folder + ' ' + stem + ' ' + str(rec.get('fabric') or ''))
        if req.brand and not _brand_in(req.brand, blob):
            return None
        fabric_score = 45
    elif nc and _code_in_text(nc, stem):
        fabric_score = 65
    elif nc and _code_in_text(nc, folder):
        # 多品牌共用目录（如“瑞利针织LL015，佳润泰Z30097，彩棉小卫衣…”）：
        # 款号只在目录里、不在图片文件名里。必须同时有文件名色号精确命中，
        # 才允许这种目录兜底，避免整个目录的图都混进来。
        forms = [norm_code(x) for x in _seq_forms(req.seq)]
        if req.seq and seq_file and any(f and norm_code(seq_file) == f for f in forms):
            fabric_score = 45
        else:
            return None
    else:
        return None
    if brand_ok:
        fabric_score += 15
    # 印花/花型代码（WFxxx）但色单没写颜色时，只认文件名里带花型的图，
    # 不能拿同编号的纯色面料顶替
    if not req.color and re.match(r'^WF\d', req.code or '') \
            and not any(p in stem for p in PATTERN_WORDS + ('花',)):
        return None

    seq_score = 0
    if req.seq:
        ns, nf2 = norm_code(req.seq), norm_code(seq_file)
        variants = [norm_code(req.seq), norm_code(re.split(r'-', req.seq)[0])]
        if nf2 and nf2 in variants:
            seq_score = 60
        elif nf2 and any(v and (nf2.startswith(v) or v.startswith(nf2)) for v in variants):
            seq_score = 50
        elif nf2.isdigit() and any(v.isdigit() and v == nf2 for v in variants):
            seq_score = 45
        # 没有字母款号时，色号是主键：不能让“颜色碰巧像”的图排在精确色号前面
        if not req.code and seq_score >= 45:
            seq_score += 50
    # 4号花/277号花必须命中对应花号，不能只靠 RL-23 同系列硬凑
    if req.seq and '号花' in req.seq and seq_score < 50:
        return None

    target = req.target
    color_score = 0
    if target and color_file:
        color_score = color_similarity(target, color_file)
    elif target and target in norm_color(stem):
        color_score = 60
    # 文件名里完整出现色单色名（如 LL015 …-2#撞白黑），比“只有黑色”更可信
    if target and target in norm_color(stem):
        color_score = max(color_score, 115)
    # 色名对不上、但款号+色号已经精确对上：保留为“待核”候选。
    # 例如 BS-1255_04 的文件名写“红色”，实际图是深粉色；不能因为工厂色名写法不同就整条丢掉。
    if target and not color_score:
        if fabric_score and seq_score >= 60:
            color_score = 55
        else:
            return None
    score = fabric_score + seq_score + color_score
    if target and color_score < 95:
        score = min(score, 140)
    return score


COLOR_RE_CACHE = re.compile(
    '|'.join(re.escape(c) for c in sorted([
        '孔雀蓝', '海军蓝', '宝石蓝', '天空蓝', '雾霾蓝', '灰蓝', '蓝绿', '藏青', '墨绿', '军绿', '豆绿', '草绿',
        '果绿', '苹果绿', '橄榄绿', '天蓝', '湖蓝', '宝蓝', '深蓝', '浅蓝', '水蓝', '牛仔蓝', '紫罗兰', '香芋紫',
        '藕粉', '浅粉', '深粉', '嫩粉', '玫红', '紫红', '西瓜红', '枣红', '砖红', '铁锈红', '酒红', '深红', '浅红',
        '橘红', '橙红', '焦糖', '深咖', '浅咖', '咖啡', '卡其', '米白', '米杏', '米黄', '奶白', '奶油', '燕麦',
        '驼色', '红驼', '浅驼', '深驼', '深灰', '浅灰', '黑灰', '烟灰', '花灰', '麻灰', '中灰', '银灰', '浅杏',
        '杏色', '杏黄', '粉黄', '红咖', '大红', '正红', '品红', '柠檬黄', '姜黄', '嫩黄', '土黄', '银白',
        '本白', '漂白', '红', '橙', '黄', '绿', '青', '蓝', '紫', '黑', '白', '灰', '棕', '咖', '粉', '米', '杏',
        '金', '银', '褐', '驼', '巧克力'], key=len, reverse=True)))


def parse_stem(stem):
    """从共享盘文件名里取 (色号, 完整颜色短语)
    例：RL-60_49_棕底白色波点 -> (49, 棕底白色波点)
        AW26WR02_TRD2278_黑色 -> ('', 黑色)
    """
    stem = re.sub(r'\.(?:jpg|jpeg|png|webp|bmp)\s*$', '', stem or '', flags=re.I)
    parts = [p.strip() for p in re.split(r'[_]+', stem) if p.strip()]
    color = ''
    idx = -1
    for i, p in enumerate(parts):
        c = extract_color(p)
        if c and (is_color_text(c) or any(ch in COLOR_CHARS for ch in c) or any(w in c for w in PATTERN_WORDS)):
            color = c
            idx = i
    if not color:
        m = re.search(r'(\d{1,4}号花)', stem)
        if m:
            return m.group(1), ''
        color = extract_color(stem)
    seq = ''
    if idx > 0:
        for p in reversed(parts[:idx]):
            m = re.fullmatch(r'(\d{1,4})[#号]?', p)
            if m:
                seq = m.group(1)
                break
            # HB618 / E641 这类“字母+数字”色号，数字才是色号；
            # 不能让 618 只留在文件名里不进结构化字段。
            m = re.fullmatch(r'([A-Za-z]{1,3})(\d{1,4})', p)
            if m:
                seq = m.group(2)
                break
    if not seq and color and idx >= 0:
        prefix = parts[idx].split(color)[0]
        m = re.search(r'(\d{1,4})[#号]?\s*$', prefix)
        if m:
            seq = m.group(1)
    if not seq and color:
        m = re.search(r'(\d{1,4})[#号]?[^0-9]*' + re.escape(color), stem)
        if m:
            seq = m.group(1)
    return seq, color


def rec_key(r):
    return (r.get('src') or 'share', r.get('rid') or '', r.get('path') or '',
            r.get('folder') or '', r.get('fname') or '')


def extract_wf_color_code(fabric):
    """取 (WFxxx) 前面那个真正的标准色号。

    例：
      盛丰纺织-SF3550-HTC-11431(WF010) -> 11431
      腾发毛绒-金托卡088-29(WF003)     -> 088-29
      腾发毛绒-水晶绒-39(WF003)        -> 39
      潮艺纺织-双面绸粘600棉-1156(WF004) -> 1156
    括号里的 WF010/WF003 是底布编号，不是色号，绝不能当款号。
    """
    s = (fabric or '').replace('（', '(').replace('）', ')')
    # ABC456-A－（WF123）：中文连字符/长横线紧贴 WF 括号时先去掉，
    # 否则 WF 前面的 A 会被拆成独立标准色。
    s = re.sub(r'[-－—]\s*(?=\(\s*WF)', '', s, flags=re.I)
    # 复合面料：RL707+RL708复合-RL707-150+RL708-6(WF004)。
    # 全信息表里的标准色是主料第一段的色号 150，不是第二个 RL708-6 的 6。
    # 必须放在普通数字匹配前面，否则末尾的 6 会先被当成标准色。
    wm = re.search(r'\(\s*WF\d{1,6}\s*\)', s, re.I)
    if wm:
        pre_wf = s[:wm.start()].strip(' -_')
        if '+' in pre_wf:
            first_part = pre_wf.rsplit('+', 1)[0].strip(' -_')
            for tok in reversed(re.findall(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*', first_part)):
                parts = tok.split('-')
                if (len(parts) >= 2 and re.fullmatch(r'[A-Za-z]', parts[-1])
                        and re.search(r'\d', parts[-2])):
                    return f'{parts[-2]}-{parts[-1].upper()}'
                for p in reversed(parts):
                    if re.search(r'\d', p) and not re.fullmatch(r'\d{1,2}[A-Za-z]', p):
                        return p.upper()
    _, card = _hash_card(s)
    if card:
        return card
    # 字母+数字的完整标准色（保留 -A/-C 后缀）：
    # DSH141810-A(WF024) / DSC141908-A(WF025) / F28170-A(WF003)。
    m = re.search(r'(?<![0-9A-Za-z])([A-Za-z]{1,10}\d{2,10}[A-Za-z]{0,4}'
                  r'(?:[-_][A-Za-z0-9]{1,4})?)\s*[#＃]?\s*\(\s*WF\d{1,6}\s*\)', s, re.I)
    if m:
        return m.group(1)
    # 色号可能带 -A/-B 后缀：盛氏布行-SD2548-...-89-A(WF003)
    # 但 DSH141649-A(WF002) 这种前面粘着字母的底布编号不能当色号。
    m = re.search(r'(?<![0-9A-Za-z])(\d{1,5}(?:-\d{1,4})?|6B\d{3}(?:-\d{1,4})?)'
                  r'(?:\s*-\s*[A-Za-z])?\s*[#＃]?\s*\(\s*WF\d{1,6}\s*\)', s, re.I)
    if m:
        return m.group(1)
    # 宇邦这类色号是“1 个字母 + 5 位数字 + 1 个字母”：
    # KS060698CM-D-C1-K09210D(WF003) -> K09210D
    # Y09408L-A(WF008) -> Y09408L，S31426M-C(WF009) -> S31426M
    # 只认紧贴 (WFxxx) 的这一段，不能把前面的 KS060698CM / C1 当色号。
    m = re.search(r'(?<![0-9A-Za-z])([A-Za-z]\d{5}[A-Za-z])'
                  r'(?:[-_][A-Za-z0-9]{1,3})?\s*[#＃]?\s*\(\s*WF\d{1,6}\s*\)', s, re.I)
    if m:
        return m.group(1)
    # 南翔这类是“2 个字母 + 3 位数字”：CA097(WF004) / CA224(WF003)。
    # 只取紧贴 (WFxxx) 的这一段，前面的 SA8472 面料款号不能当标准色。
    m = re.search(r'(?<![0-9A-Za-z])([A-Za-z]{2,6}\d{2,6})'
                  r'(?:\s*-\s*[A-Za-z])?\s*[#＃]?\s*\(\s*WF\d{1,6}\s*\)', s, re.I)
    if m:
        return m.group(1)
    # 牛仔常见：DC899M-白色(WF001) / LH2078-9-黑面黑底(WF001)。
    # WF 前面先粘了一段颜色，先把末尾颜色剥掉，再取紧挨 WF 的面料/色号。
    wm = re.search(r'\(\s*WF\d{1,6}\s*\)', s, re.I)
    if not wm:
        return ''
    pre = s[:wm.start()].strip(' -_')
    for _ in range(2):
        cm = re.search(r'[-_]\s*([\u4e00-\u9fff][^\-_（）()]*)\s*$', pre)
        if not cm:
            break
        seg = cm.group(1).strip()
        if is_color_text(seg) or any(ch in COLOR_CHARS for ch in seg) or '色' in seg:
            pre = pre[:cm.start()].strip(' -_')
        else:
            break
    m = re.search(r'(?<![0-9A-Za-z])([A-Za-z]{0,4}\d{2,6}[A-Za-z]?(?:-[A-Za-z0-9]{1,3})?)\s*$', pre)
    return m.group(1) if m else ''


def _is_color_card_seq(seq):
    """TR037043-D / ZTH260335911-A 这类独立色卡代码。
    它们本身就是色卡编号，可能跨款号复用在同名标准色卡上；
    普通数字色号（62/72）不适用这个跨款号兜底。
    """
    return bool(re.fullmatch(r'[A-Za-z]{2,6}\d{2,12}(?:-[A-Za-z0-9]{1,4})?',
                             (seq or '').strip()))


def _seq_forms(seq):
    s = norm_code(seq).strip()
    if not s:
        return []
    # norm_code 会把 TR037038-B 里的 037038 去掉前导零，变成 TR37038-B；
    # 色库文件名保留原样，所以原始写法也必须作为命中形式保留。
    raw = re.sub(r'[－—_]', '-', (seq or '').strip().upper()).replace(' ', '')
    raw = re.sub(r'^-+|-+$', '', raw)
    digits = re.sub(r'[^0-9]', '', s)
    if '号花' in s:
        # 花号只认完整“277号花”，不能退化成裸数字 277 去撞其他编号
        forms = {s, raw}
        if digits:
            forms.add(digits + '号花')
        return [f for f in forms if f and len(f) >= 2]
    forms = {s, raw}
    if digits:
        if s.endswith('号') or s.endswith('#'):
            # “1号/2#”必须连单位匹配，避免数字 1 命中任意 SKU
            forms.add(digits + ('号' if s.endswith('号') else '#'))
            forms.add(digits + '号花')
        elif len(digits) >= 2:
            forms.add(digits)
    return [f for f in forms if f and len(f) >= 2]


def _norm_tokens(text):
    """把文本拆成独立编号，262 只能命中独立的 262，不能命中 2627/2262 的中间。"""
    return [norm_code(t) for t in re.findall(r'[A-Za-z0-9]+(?:[-_/][A-Za-z0-9]+)*', text or '')]


def _code_in_text(code_norm, text):
    if not code_norm:
        return False
    variants = [code_norm]
    # 色单写 E648，图库文件常只写 648；E 只是色号前缀，不是两个款号
    if re.fullmatch(r'[A-Z]\d{2,4}', code_norm):
        variants.append(code_norm[1:])
    for nt in _norm_tokens(text):
        for variant in variants:
            if nt == variant:
                return True
            # 允许 RL-60-49 / 200G-262 这种“款号带后缀”的独立编号
            if nt.startswith(variant + '-') or nt.endswith('-' + variant):
                return True
            # 款号夹在组合编码中间：BS-1255-HT30441-A
            if ('-' + variant + '-') in nt:
                return True
    return False


def std_struct_hit(rec, code):
    """标准色号是否写在结构化字段（std_code/code/codes），而不是只在面料备注里。"""
    c = norm_code(code).strip().strip('#')
    if not c:
        return False
    if norm_code(rec.get('std_code')) == c or norm_code(rec.get('code')) == c:
        return True
    return any(norm_code(x) == c for x in (rec.get('codes') or []))


def test_table_code_exact(rec, code):
    """标准色集合严格查色只用结构字段：std_code / code / codes。

    不能把面料备注里的 `HX6002-52` 当成色号 52 命中；
    WF122 的备注里提到 52，但它自己的标准色号是 WF122，不是 52。
    """
    c = norm_code(code).strip().strip('#')
    if not c:
        return False
    # 标准色集合把天壹 9213 写成 E9213；E 只是标准色集合的色卡前缀，
    # 不能因为多一个 E 就把 9213 判成“标准色集合没有”，用户会看到整组缺卡。
    variants = {c}
    if re.fullmatch(r'E\d{2,5}', c, re.I):
        variants.add(c[1:])
    elif c.isdigit() and 3 <= len(c) <= 5:
        variants.add('E' + c)
    rec = rec or {}
    for key in ('std_code', 'code'):
        if norm_code(rec.get(key)) in variants:
            return True
    # 标准色集合的印花记录常把 50 写成「50号花」；数字色号仍按同一个标准色处理。
    if c.isdigit():
        for key in ('std_code', 'code'):
            for suffix in ('号花', '号条纹'):
                if norm_code(rec.get(key)) == c + suffix:
                    return True
    return any(norm_code(x) == c for x in (rec.get('codes') or []))


def std_code_in_rec(rec, code, include_text=True):
    """请求的标准色号/色卡代码是否真的写在这条钉钉记录里。
    用于候选标签和排序：不能只看颜色，必须让“标准色 TR037043-D”这种证据露出来。
    include_text=False 时不看备注 text：备注里常有批次/货号，会把 796 这类
    标准色号误判成命中，导致完全不同的印花图排到标准卡前面。
    """
    c = norm_code(code).strip().strip('#')
    if not c:
        return False
    vals = [rec.get('std_code'), rec.get('code'), rec.get('sku'),
            rec.get('fabric'), rec.get('fname')]
    if include_text:
        vals.append(rec.get('text'))
    vals += list(rec.get('codes') or [])
    text = ' '.join(str(v or '') for v in vals)
    # 1-2 位裸数字色号（世博绒-2、RL1293-2）是有效标准色，但 _seq_forms
    # 为了防止“2”撞到任意 SKU 默认不收裸数字。这里只认结构字段精确等于 2，
    # 或面料备注里明确写着 `-2(WFxxx)`，不做全文子串匹配。
    if c.isdigit() and len(c) <= 2:
        if norm_code(rec.get('std_code')) == c:
            return True
        # 短色号（1-9）常被索引写成 code=9、std_code 为空；
        # 只要结构化 code/codes 就是它，按标准色算，不能因为没写 WF 就判空。
        if norm_code(rec.get('code')) == c:
            return True
        if any(norm_code(x) == c for x in (rec.get('codes') or [])):
            return True
        # 面料备注写成 61030-3 / LL015-9：标准色号虽没进结构列，
        # 但“款号-短色号”已经明确写在同一段里，按标准色命中。
        fab = str(rec.get('fabric') or '')
        if re.search(r'[A-Za-z0-9]{3,}\s*[-_#]\s*0*' + re.escape(c) + r'(?![0-9])',
                     fab, re.I):
            return True
    for form in _seq_forms(code):
        if _code_in_text(norm_code(form), text):
            return True
        # 兜底：完整写法直接出现在面料备注/文件名里（如 LL015...-TR037043-D.png）
        if form and re.search(r'(?<![0-9A-Za-z])' + re.escape(form) + r'(?![0-9A-Za-z])',
                              text, re.I):
            return True
    return False


def _test_record_evidence(req, rec):
    """标准色集合记录是否留下了与色单同厂家/同款号的证据。

    标准色集合没有中文颜色列，色号 15/38/11 会跨面料重复；只有 image.png 的记录
    不能仅凭色号就当标准卡。图片文件名里的“盛丰纺织-SF3550-11号”这类信息，
    才是把同色号记录收窄到正确面料的证据。
    结构化字段里的厂家（manufacturer）是同一证据，不能因为图片名是
    image.png 就忽略已经解析出来的 manufacturer。
    """
    brand = (req.brand or '').strip()
    maker = record_maker(rec)
    if brand and maker:
        rb, mb = _brand_root(brand), _brand_root(maker)
        if rb and mb and (rb == mb or rb in mb or mb in rb):
            return True
    # 面料品名编码完全一致（HX6002）时，本身就是比“供样厂家”更强的证据：
    # 同一张卡在标准色集合里可能标宏兴/瑞利/潮艺，厂家字段不一致不能判无。
    if _same_fabric_code(req, rec):
        return True
    raw = norm_code(' '.join(str(rec.get(k) or '') for k in
                             ('text', 'fname', 'fabric', 'pic_color',
                              'fabric_name')))
    if not raw:
        return False
    if brand:
        full = norm_code(brand)
        root = norm_code(re.sub(r'(纺织|毛纱|布行|针织|服饰|实业|贸易)$', '', brand))
        if full and full in raw:
            return True
        if root and len(root) >= 2 and root in raw:
            return True
    code = norm_code(req.code)
    if code and len(code) >= 3 and code in raw:
        return True
    return False


def _brand_root(name):
    s = norm_code(name)
    s = re.sub(r'^[\u4e00-\u9fff]{2,4}市', '', s)
    s = re.sub(r'(纺织|布行|织造|实业|针织|染厂|集团|公司|面料|布业|毛纱|科技)$', '', s)
    return s[:2]


def _same_fabric_code(req, rec):
    """色单面料编码与标准色集合品名严格同一编码（HX6002 == HX6002）。

    标准色集合里同一张 HX6002 卡会被不同厂家重复标注（宏兴/瑞利/潮艺），
    厂家字段对不上时不能直接判无此色；但必须品名编码完全一致，
    不能用同色号的其他面料卡顶替。
    """
    rf = product_code_key(record_fabric_name(rec))
    rq = product_code_key(getattr(req, 'code', '') or '')
    return bool(rf and rq and rf == rq and len(rf) >= 4)


def _request_fabric_code(req):
    """色单里的 code 同时写在面料字段里时，它是面料编码，不是色号。

    例：宏兴纺织-HX6002-27棕色 → code=HX6002 且 fabric 含 HX6002。
    这种情况必须要求候选记录真的写着这个面料编码；
    不能拿 2-锦高弹里 code=27 的 EZtrd130 卡顶 HX6002。
    """
    code = norm_code(getattr(req, 'code', '') or '')
    fabric = norm_code(getattr(req, 'fabric', '') or '')
    return bool(code and len(code) >= 4 and re.search(r'[A-Za-z]', code)
                and code in fabric)



def _test_record_brand_match(req, rec):
    """标准色集合同色号会跨厂家重复；厂家对不上时不能拿别家的标准图。"""
    brand = getattr(req, 'brand', '') or ''
    maker = record_maker(rec)
    rb, mb = _brand_root(brand), _brand_root(maker)
    if not rb or not mb:
        return True
    # “短袖/口袋/大身/里布”是部位词，不是厂家；这类交给面料款号证据判断。
    if re.match(r'^(短袖|口袋|大身|里布|内衬|配料|上衣|裤子|T恤)', rb):
        return True
    return rb == mb or rb in mb or mb in rb


def same_std_fallback_ok(req, rec, std_req):
    """同号兜底：正常召回全空时，同厂家+同面料+同标准色号的测试卡进候选待确认。

    标准色号优先（P0）但不能变成“只要同号就勾选”：这里只在一次查询完全
    没有候选时启用，且要求厂家、面料证据、记录自带色名三项同时成立；
    进候选后分数偏低，界面会呈现为待人工确认，不会被自动勾选。
    """
    if not std_req:
        return False
    if not str(rec.get('sheet') or '').startswith('标准色集合'):
        return False
    if not test_table_code_exact(rec, std_req):
        return False
    if not str(rec.get('color') or '').strip() and not (rec.get('colors') or []):
        return False
    if not _test_record_brand_match(req, rec):
        return False
    return bool(_test_record_product_evidence(req, rec))


def _test_record_product_evidence(req, rec):
    """标准色集合候选必须和色单指向同一块面料，不能只靠“同厂家”放行。

    标准色集合的 image.png 记录只保留厂家名，同厂家不同款号（W109 vs Z30097）
    会互相冒充；这里要求款号/品名真的对上，或备注里出现色单款号。
    面料品名是 WF002/C-41428 这类内部色组编号时，允许用备注里的款号 99308 兜底。
    """
    product = product_code_key(record_fabric_name(rec))
    req_code = product_code_key(getattr(req, 'code', '') or '')
    raw = product_code_key(' '.join(str(rec.get(k) or '') for k in
                                    ('text', 'fname', 'fabric', 'pic_color',
                                     'fabric_note')))
    if product:
        if fabric_field_matches(record_fabric_name(rec), getattr(req, 'fabric', '') or ''):
            return True
        if req_code and (req_code in product or product in req_code):
            return True
        if product_name_similar(getattr(req, 'code', ''), record_fabric_name(rec)):
            return True
        if _fabric_name_is_generic(record_fabric_name(rec), req):
            return True
        if record_fabric_alias_match(rec, req, req_code):
            return True
        if req_code and req_code in raw and re.fullmatch(r'(?:WF|C-?)\d+', product, re.I):
            return True
        return False
    # 标准色集合品名选项没映射出来时，不能凭“同厂家+同色号”就当成本款卡：
    # 17 号既有 HX6002，也有 HX9006/N86776，必须先在记录文字里见到款号。
    if req_code:
        raw_all = product_code_key(' '.join(str(rec.get(k) or '') for k in
                                            ('text', 'fname', 'fabric', 'fabric_note')))
        if req_code not in raw_all:
            return False
    return _test_record_brand_match(req, rec)


def _request_color_targets(req):
    """同时拿“表头色名”和“括号里的面料色名”去找图。

    例：表头写“肉蔻色”、面料括号写“(中驼)”，色库卡片叫“肉蔻色”；
    只看括号会把正确标准色判成同码异色，必须两边都比一次取最高分。
    """
    targets = []
    for v in (getattr(req, 'target', ''), getattr(req, 'color', '')):
        s = str(v or '').strip().strip('#＃ ')
        if not s or _is_fabric_type_word(s):
            continue
        if s not in targets:
            targets.append(s)
    return targets


def _note_color_hints(rec):
    """颜色列为空时，从面料备注/文件名里的“(肉蔻色)”等括号色名补回颜色。
    只用于标准色集合标准卡：色库里大量 CA/AC 卡的颜色列是空的，但
    fabric_note 明确写了 “肉蔻色-[...] (肉蔻色)”，丢掉就会误判成无此色。
    """
    txt = ' '.join(str(rec.get(k) or '') for k in ('fabric_note', 'fname', 'fabric'))
    hints = []
    for m in re.findall(r'[（(]\s*([^()（）]{1,8})\s*[）)]', txt):
        v = m.strip()
        if v and any(ch in v for ch in '色白黑红蓝绿灰粉棕杏米咖紫黄橙驼卡其'):
            if v not in hints:
                hints.append(v)
    m = re.match(r'\s*([\u4e00-\u9fa5]{1,8}[色白黑红蓝绿灰粉棕杏米咖紫黄橙驼卡其][0-9A-Za-z#]*)\s*[-_]', txt)
    if m and m.group(1) not in hints:
        hints.insert(0, m.group(1))
    return hints[:6]


def score_dd(req, rec, allowed_sheets=None, sheet_hint='', group_code=False, group_hits=0):
    """钉钉色库打分：只认颜色列/色号/款号，不在整段 text 里随便找子串
    allowed_sheets：本题面料代码在色库里出现过的分表；用于面料备注丢失时，
    仍能在同一分表内按色号+颜色兜底。
    sheet_hint：从面料子类推断出的分表；同表候选加少量分。
    group_code/group_hits：同一 SKU 产品组里是否出现过款号、出现几次。标准卡
    经常只写 image.png，款号只留在同组其他颜色行里（如 AW26XT06_TRD1774
    组里的 HX6002），不能因为本行缺款号就把它判成同码异色。
    """
    colors = []
    # 标准色集合标准卡只认“结构色号精确命中”：同厂家同颜色的另一张卡
    # 不能因为 is_std 标记就被抬到 TOP1；否则标准色集合里的同色号跨面料记录
    # 会把真正缺失的标准色变成一张“看起来对”的错卡。
    if str(rec.get('sheet') or '').startswith('标准色集合') and rec.get('is_std'):
        std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip()
        if std and not test_table_code_exact(rec, std):
            return None
        # 标准色集合同一个色号会在多个面料上重复（code=3 既可能是 HX6002，
        # 也可能是 N86776）。色号对上还不够，必须留下同厂家/同款号/同品名的证据；
        # 否则同色号的其他面料卡会抢走本款的标准图。
        # 标准色集合标准卡的颜色名和色单目标必须对得上；白花灰≠燕麦灰、中咖≠卡其色
        # 这类“同色号不同颜色”不能当成同一张标准色。
        targets = _request_color_targets(req)
        rec_colors = [c for c in (rec.get('colors') or []) if c]
        if rec.get('color'):
            rec_colors.append(rec['color'])
        if rec.get('pic_color'):
            rec_colors.append(rec['pic_color'])
        if not rec_colors:
            rec_colors.extend(_note_color_hints(rec))
        if targets and rec_colors:
            if max(color_similarity(t, c) for t in targets for c in rec_colors) < 90:
                return None
        req_code = norm_code(getattr(req, 'code', '') or '')
        if req_code and not _test_record_brand_match(req, rec):
            # 同一面料编码（HX6002）只是供样厂家不同时，标准色集合卡仍然有效；
            # 不是同一编码的卡继续按厂家守卫拒绝。
            if not _same_fabric_code(req, rec):
                return None
        if req_code and not _test_record_product_evidence(req, rec):
            if not _same_fabric_code(req, rec):
                return None
    # 原始面料备注里的颜色是这张图的真实颜色；有它时不再拿颜色列的“黑色”等泛称
    pic_color = rec.get('pic_color') or ''
    for c in (rec.get('colors') or []):
        if c and c not in colors:
            colors.append(c)
    if rec.get('color') and rec['color'] not in colors:
        colors.append(rec['color'])
    if not colors:
        for c in _note_color_hints(rec):
            if c and c not in colors:
                colors.append(c)
    target = req.target
    color_score = 0
    base_score = 0

    def _target_score(t):
        nonlocal base_score
        one_base = 0
        if not t:
            return 0
        for c in colors:
            one_base = max(one_base, color_similarity(t, c))
        if pic_color:
            pic_score = color_similarity(t, pic_color)
            if color_signature(pic_color)[1] and not color_signature(t)[1]:
                one_score = pic_score
            else:
                one_score = max(one_base, pic_score)
        else:
            one_score = one_base
        base_score = max(base_score, one_base)
        return one_score

    # 括号里的面料色名优先；只有它完全对不上时，才拿表头商品色名兜底。
    # 否则「肉蔻色/(中驼)」会用表头抢掉真正精确的“中驼”标准色。
    primary_score = _target_score(target)
    if primary_score >= 95:
        color_score = primary_score
    else:
        for t in _request_color_targets(req):
            color_score = max(color_score, _target_score(t))

    field_values = [rec.get('sku'), rec.get('code'), rec.get('fabric'),
                    record_fabric_name(rec)]
    field_values += list(rec.get('codes') or [])
    field_values += [rec.get('text'), rec.get('folder')]
    raw = ' '.join(str(v or '') for v in field_values)
    # 结构化款号字段（不含备注/文件名）：没有色名、只有印花代码时，只认这些字段，
    # 避免“WF117”只是备注里提了一嘴的布料被当成印花图。
    # 标准色集合的厂家/面料品名来自单选字段映射，必须算结构化证据；
    # 否则 image.png 记录只写 42，HX6002 永远命中不了款号。
    structured_raw = ' '.join(str(v or '') for v in (
        [rec.get('sku'), rec.get('code')] + list(rec.get('codes') or [])
        + [record_fabric_name(rec)]))
    flat = norm_code(raw)
    flat_compact = flat.replace('-', '')

    code_norm = norm_code(req.code)
    # 色单写的是“面料编码-色号”（HX6002-27）时，候选必须真的写着 HX6002。
    # 2-锦高弹里 image.png + code=27 + 咖啡色 的 EZtrd130 不是 HX6002，
    # 色号/颜色再像也不能顶替，否则会把别的布种当成用户的面料。
    if _request_fabric_code(req) and code_norm not in flat:
        return None
    # 没有款号、只有色号时，也不能让“白色/黑色”跨品牌命中
    if not code_norm and req.brand and not _brand_in(req.brand, raw):
        return None
    code_hit = _code_in_text(code_norm, raw)
    # 标准卡的本行经常只写 image.png，款号只留在同组其他颜色行里；
    # 同组里出现过 HX6002，就说明这张标准卡属于这个面料组，不能判成异色。
    group_code_hit = False
    if code_norm and not code_hit and group_code:
        code_hit = True
        group_code_hit = True
    structured_hit = _code_in_text(code_norm, structured_raw)
    seq_forms = _seq_forms(req.seq)
    # 高弹包芯纱色库里同一色号常写成 E9140/E9213，色单只写 9140/9213；
    # E 只是色号前缀，不应因为多一个 E 就判成无此色。
    if req.seq and re.fullmatch(r'\d{3,4}', norm_code(req.seq)):
        ef = 'E' + norm_code(req.seq)
        if ef not in seq_forms:
            seq_forms.append(ef)
    alpha_seq = _is_color_card_seq(req.seq)
    code_score = 0
    seq_hit = False
    # 花号/色号优先看当前记录的结构化色号字段（code/codes），再看面料备注/文件名；
    # 不能跨到 text 里别的行，否则 RL-23-1 会被同一行的 RL-20-4号花 带偏。
    seq_scope = ' '.join(str(v or '') for v in (
        [rec.get('code'), rec.get('fabric'), rec.get('fname')] + list(rec.get('codes') or [])))
    # 独立色卡代码（TR/ZTH）常只写在 remarks/text 里；只在 alpha 色卡代码时
    # 把 text 纳入色号匹配，避免普通数字色号跨行乱撞。
    if alpha_seq:
        seq_scope += ' ' + str(rec.get('text') or '')
    if seq_forms:
        for sf in seq_forms:
            if sf and re.search(r'(?<![0-9A-Za-z])' + re.escape(sf) + r'(?![0-9A-Za-z])',
                                seq_scope):
                seq_hit = True
                break
    # 结构化 code=62 必须能和色单的 62# 对上（# 只是色号标记）
    req_seq_norm = norm_code(req.seq).replace('#', '')
    seq_struct_hit = False
    for v in [rec.get('code')] + list(rec.get('codes') or []):
        vv = norm_code(v).replace('#', '')
        if req_seq_norm and vv and vv == req_seq_norm:
            seq_hit = True
            seq_struct_hit = True
            break
        # 印花库把结构化值写成 RL-60-40，色单只写 40号花：
        # 款号+花号在同一个 code 里也必须算结构化命中。
        if code_norm and req_seq_norm:
            dg = re.sub(r'[^0-9]', '', req_seq_norm)
            vv_compact = vv.replace('-', '').replace('_', '')
            if dg and vv_compact == (code_norm.replace('-', '') + dg):
                seq_hit = True
                seq_struct_hit = True
                break
    # 记录名常写成 RL-20-277、6B001-002，而色单写 277号花、2；
    # 只要款号+色号在同一段里相邻，就认为花号/色号命中。
    if not seq_hit and req.seq and code_norm:
        digits = re.sub(r'[^0-9]', '', norm_code(req.seq))
        if digits:
            pat = re.escape(code_norm) + r'(?:[-_#号]*)(?:0*)' + digits + r'(?![0-9])'
            if re.search(pat, flat):
                seq_hit = True
    # 色单里的标准色号（WF 括号前）本身就是强字段：记录结构化 code/codes
    # 精确写了 E809 / 7 这类色号时，即使色单 seq 被拆成 809 / 7，
    # 也要算色号命中。否则 E809 会因为前面多了字母 E 被 seq 正则判空。
    if not seq_hit and req.std_code and std_struct_hit(rec, req.std_code):
        seq_hit = True
        seq_struct_hit = True
    # 色单写了色号，就必须先命中色号；否则同款不同色的记录会被带进来。
    if req.seq and not seq_hit:
        return None
    # 条纹主色+间色的记录：颜色列可能写成“条纹619&618”，不能按纯色名判死；
    # 只要两个编码都在这条记录里，就允许作为这条条纹的标准图。
    pair_hit = bool(getattr(req, 'stripe_codes', None)) and all(
        std_code_in_rec(rec, c, include_text=False) for c in req.stripe_codes)
    # 记录里同时出现两个编码，不等于它是条纹图：大货印花图也会把
    # “绿色E714，海波619黑色，海波618白色”全写进备注。
    # 只有记录本身带“条纹/撞色/间色”信号，才算真正的条纹标准图。
    if pair_hit:
        pair_sig = ' '.join(str(rec.get(k) or '') for k in ('color', 'fname', 'fabric'))
        pair_hit = any(w in pair_sig for w in ('条纹', '撞色', '间色', '配色'))
    # 同品牌同面料（杰盛/海波 高弹包芯纱）时，标准色号对上即可认定，
    # 不能因为工厂把“杏粉色”写成“浅杏色”就把 796 标准卡判死。
    same_fabric = False
    if req.fabric and rec.get('fabric'):
        same_fabric = any(b in req.fabric and b in rec['fabric'] for b in ('杰盛', '海波'))
        if '高弹包芯纱' in req.fabric and '高弹包芯纱' in rec['fabric']:
            same_fabric = True
    # 面料备注整列丢失（只剩 image.png）时，同分表 + 标准色号精确命中也能锁色。
    same_sheet = bool(sheet_hint and rec.get('sheet') == sheet_hint)
    # fallback 只在“色单没有字母款号、只有色号”时成立；
    # 有 Z30097/LL015 这类款号时必须先命中款号，避免拿同分表别的面料顶替。
    fallback = bool(not code_norm and req.seq and seq_hit
                    and allowed_sheets and rec.get('sheet') in allowed_sheets)
    # 没有真实色名时，标准色记录必须把色号写在结构化 code/codes 里；
    # 不能拿“同一行备注里提过 LL015#-72#”的组合图当 72 号标准色。
    # TR037043-D / ZTH260335911-A 这类独立色卡代码是例外：它本身就是色卡编号，
    # 只要色卡代码精确命中，就允许它在同分表内跨款号复用。
    if not target and code_norm and not seq_struct_hit and not pair_hit:
        if not (alpha_seq and seq_hit):
            # 印花库 RL-60-40 写成 code=RL-60-40 / 花号 40号花，没有色名也允许；
            # HX6002-S25091805-B 这类长色号同样靠款号+色号在同一段锁定。
            if not ('号花' in req.seq and seq_hit and code_hit):
                if not (re.fullmatch(r'[A-Za-z]\d{5,}', (req.seq or '').strip())
                        and seq_hit and code_hit):
                    return None
    # 有款号就必须命中款号，否则只是“颜色碰巧一样”的其他面料，不能当候选；
    # 但独立色卡代码（TR/ZTH）跨款号复用时，允许按“色卡代码 + 色名”兜底。
    if code_norm and not code_hit and not fallback:
        if not (alpha_seq and seq_hit and (not target or color_score >= 95)):
            # 标准色号是从 (WFxxx) 前面明确提取出来的，色名也对得上时，
            # 允许款号字段写法不同（例如 SF3550 记录里只写 HTC-11431）。
            if not (req.std_code and seq_hit and (pair_hit or same_fabric
                                                  or same_sheet
                                                  or (is_standard_ref(rec)
                                                      and (not allowed_sheets
                                                           or rec.get('sheet') in allowed_sheets))
                                                  # 本表「标准色」字段已打标的记录就是标准卡：
                                                  # 但只有带真实色名，或色号本身是纯数字时，才允许它绕过款号；
                                                  # HX6002-3 这类“字母款号 + 数字色号”必须同时命中 HX6002，
                                                  # 否则 2-锦高弹里任意一个 code=3 的红色大货图都会抢走标准卡。
                                                  or (is_standard_record(rec)
                                                      and (target
                                                           or not re.search(r'[A-Za-z]', code_norm)))
                                                  or (not target
                                                      and not re.search(r'[A-Za-z]', code_norm))
                                                  or color_score >= 80)):
                return None
    # 没有色名、只有印花代码：代码必须出现在结构化款号字段里；
    # 但 WFxxx 或带花号的印花代码常常只写在面料备注里（这就是这张图的来源），允许备注命中。
    # TR/ZTH 独立色卡代码精确命中时，即使款号不同也保留标准色卡。
    if not target and code_norm and not structured_hit:
        if not (alpha_seq and seq_hit) and not (
                req.std_code and seq_hit) and not pair_hit and not (
                code_hit and (code_norm.startswith('WF') or req.seq or (alpha_seq and seq_hit))):
            return None
    if getattr(req, 'strict_blank', False) and target and not (colors or pic_color):
        if not str(record_fabric_name(rec) or '').upper().startswith('HX'):
            return None
    if target and not color_score and not seq_hit:
        return None
    # “4号花/277号花”是花号，必须精确命中花号，不能靠同系列款号硬凑
    if req.seq and '号花' in req.seq and not seq_hit:
        return None
    if fallback:
        # 面料备注丢了的记录（如只有 image.png）：同分表+色号已能锁定
        code_score = 55
    elif not target and code_hit and seq_struct_hit:
        # 没有真实色名，但款号+结构化色号完全对上：这就是该款的标准色卡
        code_score = 150
    elif code_hit and seq_hit:
        # 款号和色号必须在同一段里相邻命中，才算真正锁定
        joined = (code_norm + norm_code(req.seq)).replace('-', '').replace('#', '')
        joined2 = (code_norm.replace('-', '') + re.sub(r'[^0-9]', '', norm_code(req.seq))).replace('#', '')
        if joined in flat_compact or joined2 in flat_compact:
            code_score = 100
        else:
            code_score = 80
    elif code_hit:
        code_score = 60
    elif seq_hit:
        code_score = 45
    # TR/ZTH 独立色卡代码是强标识：精确命中时加重，允许它排在普通共享盘候选前；
    # 没有色名时也至少要到“中置信”，避免标准色卡被默认过滤。
    if alpha_seq and seq_hit:
        code_score += 60 if target else 70
    # 标准色号真的写在记录里（尤其是 TR037043-D 这类色卡代码）时再抬一档：
    # 用户要的是“高亮的标准号优先”，不是颜色碰巧相似就排第一。
    std_req = (req.std_code or req.seq or '').strip()
    # 标准色号已经精确命中时，颜色列真的对上才给强加权：
    # 同一个 8 号在别的分表可能是一张绿色标准卡，色单写“深灰色”时
    # 不能因为标准号相同就把绿色卡抬到深灰色卡前面。
    # 记录本来就没有颜色文本时，仍允许按标准号认定。
    std_color_ok = (not target) or color_score >= 85 or not (colors or pic_color)
    if std_req and std_struct_hit(rec, std_req):
        # 标准色号是本工具的第一字段：结构化字段里真有这个标准号时给足权重，
        # 避免“颜色名刚好一样”或只在备注里提过号的其它面料把标准色卡压下去。
        if std_color_ok:
            code_score += 160
    elif std_req and std_code_in_rec(rec, std_req, include_text=False):
        # 只在面料备注里出现（61030-3 / LL015-9）时只给轻加分，排序仍在结构化命中之后。
        if std_color_ok:
            code_score += 40
    # 明确从 (WFxxx) 前面提取出的标准色号，是最强字段：色名同时对上时，
    # 即使款号写法不同也要把标准色卡抬到前面，避免被同色号的共享盘组合图压住。
    if req.std_code and seq_hit and (not target or color_score >= 95):
        code_score = max(code_score, 75)
        if code_hit:
            code_score += 10
    # 颜色完全一致时给一个小加分，解决 15 号同时有“米色/杏色”时
    # 杏色被排到米色后面的问题（不改变低置信阈值，只做同分排序）。
    if target and any(norm_color(target) == norm_color(c) for c in colors if c):
        code_score += 12
    # 颜色字段原文完全一致（奶油色 vs 奶油杏）时再抬一档，避免近似色抢第一。
    if target and any((c or '').strip() == target.strip() for c in colors if c):
        code_score += 20
    # 色单表头颜色和面料括号内颜色都完全对上时，优先用颜色列写法一致的记录，
    # 避免“绿色/豆绿色”这种标准色卡被同色号的“深绿色”实拍图抢到第一。
    if target and req.color and (rec.get('color') or '').strip() == req.color.strip() \
            and any(norm_color(target) == norm_color(c)
                    for c in list(colors) + [pic_color] if c):
        code_score += 15
    # 颜色列原文和请求颜色完全一致时，单独再抬一档：同一色号可能同时挂着
    # 「浅卡其」测试图和「咖啡灰」大身图，不能让测试图的 pic_color 把正确答案压下去。
    if target and (rec.get('color') or '').strip() == target.strip():
        code_score += 18
    # 标准色号已经在记录里精确命中时，颜色列真的对上再抬一档；
    # 防止同一标准色下“咖色/海军蓝”的组合图压过正确颜色。
    if target and req.std_code and std_code_in_rec(rec, req.std_code, include_text=False):
        rc = (rec.get('color') or '').strip()
        if rc and color_similarity(target, rc) >= 95:
            code_score += 30
    # 同组里反复出现这个款号的记录，才是这个面料真正的标准卡组。
    # 标准卡常把款号省成 image.png，单看本行无法区分 AW26XT06_TRD1774
    # 和同色的 AW25F10_TRD979；按组内 HX6002 出现次数做同分排序，
    # 让“锦高弹0264”这类主卡排前，同时不越过颜色校验。
    if group_code_hit and rec.get('is_std') and code_norm and std_color_ok:
        code_score += min(40, group_hits * 3)
    # 记录自带钉钉「标准色」字段（本分表权威标记）时，这是最终答案：
    # 色号命中或颜色一致就把它抬到最前，避免同色号的普通大货款抢走。
    ref_sheet_ok = (not allowed_sheets or rec.get('sheet') in allowed_sheets)
    if ref_sheet_ok and rec.get('is_std'):
        req_std = (req.std_code or req.seq or '').strip().strip('#')
        if req_std and std_code_in_rec(rec, req_std) and std_color_ok:
            code_score += 260
        elif target and any(
                color_similarity(target, c) >= 95
                for c in list(colors) + [rec.get('color')] if c):
            code_score += 240
    # 标准色卡参考 SKU：同一品类用同一件样衣逐色拍的标准卡。
    # 色单色号+颜色都对上时，优先这张标准卡，而不是同色号的其他大货款。
    ref_skus = _STD_REF_SKUS.get(str(rec.get('sheet_id') or rec.get('sheet') or '').strip())
    # 参考样衣只能在本请求出现的面料分表内生效，不能拿别的品类同色号标准卡来顶。
    ref_sheet_ok = (not allowed_sheets or rec.get('sheet') in allowed_sheets)
    if ref_sheet_ok and ref_skus and str(rec.get('sku') or '').strip() in ref_skus:
        req_std = (req.std_code or req.seq or '').strip().strip('#')
        if req_std and std_code_in_rec(rec, req_std):
            # 色号是色单里的硬编号；哪怕实拍颜色写成“浅花灰”而不是“灰色”，
            # 只要参考样衣记录含这个色号，仍优先标准卡。
            code_score += 200
        elif target and any((c or '').strip() == target.strip() for c in colors if c):
            code_score += 60
        elif target and any(norm_color(target) == norm_color(c) for c in colors if c):
            code_score += 30
        elif not target:
            code_score += 20
    # 印花/花号请求优先用 0-印花库 的花型卡，别被锦高弹里的实拍图抢到前面。
    if ('印花' in (req.fabric or '') or '号花' in (req.seq or '')) and '印花' in str(rec.get('sheet') or ''):
        code_score += 30
    # E601 既是“E 系列色号”，又对应数字 601；同一分表里只写 601 的记录
    # 也可能是对的，但色单明确写了 E601 时，完整 E 码应排在纯数字前面。
    if code_norm and re.search(r'(?<![A-Za-z0-9])' + re.escape(code_norm) + r'(?![0-9])',
                                flat, re.I):
        code_score += 10
    # 牛仔表的「色号」是 NZ0001 / NZ0002 这类；同色同布常有 TOP1/4# 的老图，
    # 优先让真正的 NZ 标准色卡排前面，避免卡片显示“标准色 4”。
    if '牛仔' in (req.fabric or ''):
        rec_code = str(rec.get('code') or '').strip().upper()
        if re.fullmatch(r'NZ\d{4}', rec_code):
            code_score += 15
            # 表格里 155A-7/155B-8 的现行标准色是 NZ0001–NZ0006 这一组，
            # 同色时再把这组抬一档，优先于 NZ06xx 的历史重复图。
            if re.fullmatch(r'NZ000[1-9]', rec_code):
                code_score += 15
        # 牛仔的 (WF001)/(WF004) 是同一块布的关键编号：同布同 WF 的图优先；
        # 但这层加分必须建立在“颜色真的对得上”上，否则 WF001 的天蓝图
        # 会被海军蓝/浅蓝色抢走。
        wf = (req.wf_code or '').strip().upper()
        if wf:
            target_raw = str(target or '').strip()
            color_ok = any(str(c or '').strip() == target_raw for c in colors)
            if not color_ok and target_raw == '海军蓝':
                color_ok = any(str(c or '').strip() in ('深蓝色', '深蓝') for c in colors)
            if color_ok:
                if re.search(r'(?<![A-Za-z0-9])' + re.escape(wf) + r'(?![A-Za-z0-9])', raw, re.I):
                    code_score += 40
                if rec_code == wf:
                    code_score += 40
    # 品牌只做轻微加分
    if req.brand and req.brand in (rec.get('text') or ''):
        code_score += 8
    # 同品牌/同面料品名优先：标准色号相同但不同工厂的记录（如佳润泰的 2
    # 和瑞利世博绒的 2）不能因为颜色一样抢到前面，否则会拿错布种的图。
    if req.brand and req.brand in (rec.get('fabric') or ''):
        code_score += 12
    if req.fabric:
        for kw in ('世博绒', '日本棉', '晴棉', '包芯纱', '云感绒', '彩棉', '坑条', '羊毛拉架'):
            if kw in req.fabric and kw in (rec.get('fabric') or ''):
                code_score += 20
                break

    if not code_hit and color_score == 0 and not pair_hit and not fallback:
        # 标准色集合/标准表有些记录只有色号和图片，没有中文颜色列；
        # 只要它是本表标准记录、色号已命中，就不能因为没有颜色文本被丢掉。
        if not (alpha_seq and seq_hit) and not (is_standard_record(rec) and seq_hit):
            return None
    # 标准色集合没有中文颜色列，同色号跨面料重复时只靠色号会拿错图。
    # 色单里写了厂家/款号时，标准色集合记录必须在图片文件名或备注里留下同厂家/同款号证据；
    # 只有 image.png、没有任何面料信息的标准色集合记录不能默认当标准卡。
    if (rec.get('sheet') == '标准色集合'
            and (req.brand or req.code)
            and not _test_record_evidence(req, rec)):
        return None
    # 有色名但只沾到一两个字（例如“粉棕”对“棕蓝”）时：
    # 款号已经命中的，保留为“待核候选”（封顶 140），不默认勾选；
    # 款号没命中的，宁可不给，避免把别的面料颜色硬凑进来。
    if target and color_score < 95 and not (seq_hit or code_hit):
        return None
    if not target and code_score < 45:
        return None
    if not color_score and not code_score:
        return None
    # 条纹主色+间色：记录里同时存在两个编码时，才是这条条纹的标准图。
    # 只命中主色的纯色记录保留为候选，但不能压过真正的条纹组合图。
    if getattr(req, 'stripe_codes', None):
        if pair_hit:
            # 主色+间色都命中，说明就是这条条纹的标准图，必须压过只对上主色的纯色记录。
            code_score += 350
            if req.is_stripe and ('条纹' in raw or '条纹' in str(rec.get('fname') or '')):
                code_score += 20
        else:
            code_score -= 25
    score = color_score + code_score
    # 同品牌/同面料优先：海波、杰盛的高弹包芯纱不能拿别的厂同色号图顶替。
    req_fab = (req.fabric or '')
    rec_fab = (rec.get('fabric') or '')
    if req_fab and rec_fab:
        for brand in ('杰盛', '海波'):
            if brand in req_fab and brand in rec_fab:
                score += 30
                break
        if '高弹包芯纱' in req_fab and '高弹包芯纱' in rec_fab:
            score += 12
    # 面料子类已经明确（如仿牛绒/羊羔绒/缎面）时，同分表候选优先；
    # 只加分不硬过滤，避免该子类在其它分表也有记录时被误删。
    if sheet_hint and (rec.get('sheet') or '') == sheet_hint:
        score += 12
    if (target and color_score < 95 and not pair_hit
            and not (req.std_code and std_code_in_rec(rec, req.std_code, include_text=False))):
        score = min(score, 140)
    # 用户一条记录只写“大身”时，优先那张只拍大身的图，而不是同一色号下
    # 还带口袋/领口/下摆的整件组合图。只做小幅降权，避免误伤整件单。
    req_fabric = (req.fabric or '')
    rec_fabric = (rec.get('fabric') or '')
    if (req_fabric and rec_fabric and ',' not in req_fabric
            and '，' not in req_fabric and (',' in rec_fabric or '，' in rec_fabric)):
        score -= 12
    return score


def score_share_fallback(req, rec):
    """标准色分表完全没有候选时的共享盘兜底。
    口径：
    - 有色名：同一厂家/底布 + 色名高度吻合 + 款号/色号；
    - 只有面料子类（彩棉小卫衣/日本棉/棉氨）没有色名：必须同时命中款号+色号，
      不能拿“文件名里也写了彩棉小卫衣”的别的颜色图凑数。
    """
    fname = rec.get('fname') or ''
    stem = os.path.splitext(fname)[0]
    folder = rec.get('folder') or ''
    blob = norm_code(' '.join([fname, folder, str(rec.get('fabric') or '')]))
    if req.brand and not _brand_in(req.brand, blob):
        return None
    # 共享盘同一品牌下常混放抓毛、仿貂、罗马等不同底布；
    # 标准色没命中时，兜底必须限定在同一类底布，否则会拿别的面料顶替。
    # 先做常见同义写法归一：腈棉/晴棉、仿貂毛/仿貂、羊羔绒/羊羔毛。
    req_fabric_cmp = (req.fabric or '')
    blob_fabric_cmp = blob
    for _a, _b in (('晴棉', '腈棉'), ('仿貂毛', '仿貂'), ('貂毛', '仿貂'),
                   ('羊羔毛', '羊羔绒')):
        req_fabric_cmp = req_fabric_cmp.replace(_a, _b)
        blob_fabric_cmp = blob_fabric_cmp.replace(_a, _b)
    for w in ('包芯纱', '仿棉拉架', '棉拉架', '膨体腈棉', '仿牛绒', '仿貂',
              '羊羔绒', '锦高弹', '世博绒', '羊毛拉架', '莫代尔',
              '牛仔', '彩棉', '卫衣', '涤罗马', '锦棉', '云感绒',
              '皮革', '针织印花', '雪纺', '缎面'):
        if w in req_fabric_cmp and w not in blob_fabric_cmp:
            return None

    def code_in_blob(code):
        cn = norm_code(code)
        if not cn:
            return True
        variants = [cn]
        if re.fullmatch(r'[A-Z]\d{2,4}', cn):
            variants.append(cn[1:])
        for v in variants:
            if re.search(r'(?<![0-9A-Za-z])' + re.escape(v) + r'(?![0-9A-Za-z])', blob):
                return True
        return False

    def seq_in_blob(seq):
        ns = norm_code(seq)
        if not ns:
            return True
        for f in _seq_forms(seq):
            f = norm_code(f)
            if f and re.search(r'(?<![0-9A-Za-z])' + re.escape(f) + r'(?![0-9A-Za-z])', blob):
                return True
        # 1# 这种色号必须连 # 命中；只有色单本身不带 # 时，才允许退化成裸数字
        digits = re.sub(r'[^0-9]', '', ns)
        if digits and not ns.endswith('#') and req.code and re.search(
                r'(?<![0-9A-Za-z])' + re.escape(digits) + r'(?![0-9A-Za-z])', blob):
            return True
        return False

    code_hit = code_in_blob(req.code)
    seq_hit = seq_in_blob(req.seq)
    # 有款号但共享盘没写这个款号：只允许“同品牌 + 色名高度吻合 + 色号精确”
    # 的待核兜底（共享盘常把佳润泰写成 W151-1#，不写 Z3009）。
    code_missing = bool(req.code and not code_hit)
    if req.seq and not seq_hit:
        return None

    target = req.target
    # 没有真实色名（只有“彩棉小卫衣”这类面料子类）时，按款号+色号精确找，
    # 不能用色名相似度，也不允许只命中一个款号就把整组颜色都带出来。
    if not target:
        if not (req.code and req.seq and code_hit and seq_hit):
            return None
        score = 100
        score += 60 + 50
        if req.brand and _brand_in(req.brand, folder):
            score += 15
        return min(score, 220)

    seq_file, color_file = parse_stem(stem)
    cs = color_similarity(target, color_file)
    if not cs and target in norm_color(stem):
        cs = 115
    # 色名写法不同（枯绿/军绿、蔚蓝/海蓝）时，只要款号+色号精确命中，
    # 仍保留共享盘待核候选；色名对不上又没有精确色号的，直接拒绝。
    if cs < 95 and not (code_hit and seq_hit):
        return None
    score = 100 + cs
    if code_hit:
        score += 60
    if seq_hit:
        score += 50
    # 共享盘没有这个款号、但品牌+色名+色号都吻合：只能当中/低置信待核候选
    if code_missing:
        if not (req.brand and seq_hit and cs >= 95):
            return None
        score = min(score, 140)
    # 色名不一致但靠精确色号命中的，只作为“待核”，不默认勾选
    if cs < 95:
        score = min(score, 140)
    # 厂家字号优先：目录里带品牌 +15；只有文件名带品牌、目录是混放目录时 -20。
    if req.brand:
        if _brand_in(req.brand, folder):
            score += 15
        elif _brand_in(req.brand, stem):
            score -= 20
    # 同目录混放的其它底布词（仿貂/抓毛等）降权。
    for w in ('仿貂', '貂毛', '抓毛', '兔绒', '罗马', '莫代尔', '牛仔'):
        if w in blob and w not in (req.fabric or ''):
            score -= 40
    return min(score, 220)


def confidence(score):
    """匹配分转成界面徽标：高/中/低，默认只勾高置信。"""
    if score >= 150:
        return '高', '款号/色号/颜色高度吻合'
    if score >= 110:
        return '中', '建议核对图片再选'
    return '低', '证据不足，建议改条件再搜'


def fill_missing_std_from_share(reqs, recs):
    """色单只写“面料编码-中文色名”、没写数字色号时，从共享盘色卡文件名反查色号。

    例：宏兴纺织-HX6002-固色黑 → 共享盘 宏兴布行-HX6002_39 (01)_固色黑.jpg → 39。
    只在色单没有 seq/std_code 时补，且要求面料编码完全一致 + 色名高度吻合；
    不参与选图，只补“色号”这个字段。
    """
    if not reqs or not recs:
        return 0
    changed = 0
    for req in reqs:
        if getattr(req, 'seq', '') or getattr(req, 'std_code', ''):
            continue
        if getattr(req, 'is_stripe', False) or getattr(req, 'is_print', False):
            continue
        code = norm_code(getattr(req, 'code', '') or '')
        targets = _request_color_targets(req)
        if not code or not targets:
            continue
        best = (0, '')
        for rec in recs:
            fname = str(rec.get('fname') or '')
            folder = str(rec.get('folder') or '')
            blob = fname + ' ' + folder
            if not re.search(r'(?<![0-9A-Za-z])' + re.escape(code) + r'(?![0-9A-Za-z])',
                             blob, re.I):
                continue
            m = re.search(re.escape(code) + r'[\s_-]*([0-9]{1,4})'
                          r'(?:\s*\([^)]*\))?[\s_-]+(.+)', fname, re.I)
            if not m:
                continue
            seq, rest = m.group(1), m.group(2)
            color_file = extract_color(rest)
            if not color_file:
                continue
            score = max(color_similarity(t, color_file) for t in targets)
            if test_color_equivalent(targets[0], [color_file]):
                score = max(score, 115)
            if score >= 95 and score > best[0]:
                best = (score, seq)
        if best[1]:
            req.seq = best[1]
            req.std_code = best[1]
            changed += 1
    return changed


def match_requests(reqs, recs, dd_recs=None, topn=6, dd_topn=5):
    # 印花行（潮艺HX6002印花-WF124）走专门的花号匹配；普通行仍走标准匹配。
    # 两类行混合时保持用户色单原始顺序，避免 UI 行号错位。
    printing = [r for r in reqs if getattr(r, 'is_print', False)]
    if printing:
        normal_reqs = [r for r in reqs if not getattr(r, 'is_print', False)]
        normal = match_requests(normal_reqs, recs, dd_recs, topn=topn, dd_topn=dd_topn) if normal_reqs else []
        printed = match_print_requests(printing, dd_recs, topn=max(topn, dd_topn))
        by_id = {id(x['req']): x for x in (normal + printed)}
        return [by_id[id(r)] for r in reqs if id(r) in by_id]
    out = []
    # 标准色卡参考 SKU 只在首次匹配时从索引里学习一次，后续直接复用。
    if dd_recs and not _STD_REF_SKUS:
        learn_standard_refs(dd_recs)
    # 先给每条记录算一次“款号 token”，避免 37 条请求 × 9000 条记录反复拼字符串/正则。
    # 这里只做候选粗筛，最终仍由 score_one / score_dd 精确打分。
    def hit_code(cn, tokens):
        if not cn:
            return True
        for nt in tokens:
            if nt == cn or nt.startswith(cn + '-') or nt.endswith('-' + cn):
                return True
            if ('-' + cn + '-') in nt:
                return True
        return False

    share_pool = []
    for rec in recs or []:
        # 款号可能只写在目录名里（多品牌共用目录），粗筛也要看目录，
        # 否则精确图会在进入 score_one 前就被过滤掉。
        toks = (rec.get('fname') or '') + ' ' + (rec.get('folder') or '')
        share_pool.append((rec, set(_norm_tokens(toks))))
    dd_pool = []
    # 按 SKU 汇总整组文本：标准卡本身常写 image.png，款号证据在组内其他颜色行。
    # 只做一次，避免每条请求重复拼接 1 万多条记录。
    group_blobs = {}
    group_products = {}
    for rec in dd_recs or []:
        sku = str(rec.get('sku') or '').strip()
        if not sku:
            continue
        blob = ' '.join(str(v or '') for v in (
            [rec.get('sku'), rec.get('code'), rec.get('fabric'), rec.get('fname')]
            + list(rec.get('codes') or []) + [rec.get('text'), rec.get('folder')]))
        group_blobs[sku] = (group_blobs.get(sku, '') + ' ' + blob).strip()
        p = product_label(rec)
        if p:
            group_products.setdefault(sku, [])
            if p not in group_products[sku]:
                group_products[sku].append(p)

    def ensure_product(rec, req, code_norm=''):
        """给候选补上“图片记录自己的品名”；记录没写时才用同 SKU 组里同款号的品名。"""
        if rec.get('_product'):
            return rec['_product']
        p = product_label(rec)
        sku = str(rec.get('sku') or '').strip()
        if not p and sku and code_norm:
            gblob = group_blobs.get(sku, '')
            if product_code_key(code_norm) in product_code_key(gblob):
                for gp in group_products.get(sku, []):
                    if gp:
                        p = gp
                        break
        rec['_product'] = p or ''
        return rec['_product']

    for rec in dd_recs or []:
        raw = ' '.join(str(v or '') for v in (
            [rec.get('sku'), rec.get('code'), rec.get('fabric')]
            + list(rec.get('codes') or []) + [rec.get('text'), rec.get('folder')]))
        # 标准色号的“结构化字段”范围：先按标准号粗筛，避免每条请求
        # 都拿 9000+ 条记录跑完整打分（29 行会从 50 秒降到几秒）。
        scope = ' '.join(str(v or '') for v in (
            [rec.get('std_code'), rec.get('code'), rec.get('sku'),
             rec.get('fabric'), rec.get('fname')] + list(rec.get('codes') or [])))
        dd_pool.append((rec, set(_norm_tokens(raw)), rec.get('sheet'), scope))

    for req in reqs:
        cn = norm_code(req.code)
        has_code = bool(cn)
        # 每个 SKU 组只做一次款号命中/次数统计，避免每条候选都对整组大字符串跑正则。
        group_meta = {}
        if cn and re.search(r'[A-Za-z]', cn):
            for gsku, blob in group_blobs.items():
                hits = blob.upper().count(cn.upper())
                if hits:
                    group_meta[gsku] = (True, hits)
        scored = []
        for rec, tokens in share_pool:
            if has_code and not hit_code(cn, tokens):
                continue
            s = score_one(req, rec)
            if s and s >= 45:
                ensure_product(rec, req, cn)
                scored.append((s, rec))
        scored.sort(key=lambda x: (-x[0], len(x[1]['fname'])))
        cands = scored[:topn]
        ds = []
        std_req = (req.std_code or req.seq or '').strip()
        if dd_pool:
            # 面料子类对应的分表：如 7-云感绒&包芯纱&膨体腈棉&仿牛绒&仿貂毛&羊羔绒。
            sheet_hint = fabric_sheet_hint(req.fabric)
            # 面料备注可能整列丢失（只剩 image.png）。当请求带色号时，用款号在色库里
            # 出现过的分表做“同分表兜底”；没有色号时不需要兜底，避免把整张表都拉进来。
            allowed_sheets = set()
            if has_code and req.seq:
                for rec, tokens, sheet, _scope in dd_pool:
                    if hit_code(cn, tokens):
                        allowed_sheets.add(sheet)
            std_pats = []
            if req.std_code:
                std_pats = [re.compile(r'(?<![0-9A-Za-z])' + re.escape(f) + r'(?![0-9A-Za-z])', re.I)
                            for f in _seq_forms(req.std_code) if f]
            fb = []
            for rec, tokens, sheet, scope in dd_pool:
                if std_pats and not any(p.search(scope) for p in std_pats):
                    continue
                # 有标准色号时不能只靠款号 token 粗筛：条纹记录的款号常写成
                # “条纹619&618”，面料备注里也常缺款号；粗筛会把正确标准图漏掉。
                # 交给 score_dd 用标准色/主色+间色精确打分。
                if (has_code and not req.std_code
                        and not (hit_code(cn, tokens)
                                 or (req.seq and sheet in allowed_sheets)
                                 or (_is_color_card_seq(req.seq)))):
                    continue
                g_code, g_hits = group_meta.get(str(rec.get('sku') or '').strip(), (False, 0))
                s = score_dd(req, rec, allowed_sheets, sheet_hint=sheet_hint,
                             group_code=g_code, group_hits=g_hits)
                # 标准色集合标准卡即使图片打分偏低，也必须进候选：
                # A73/C-41428 这类测试卡颜色列为空、品名是内部编号，
                # 打分容易低于阈值，但三项证据（厂家+品名别名+标准色号）已对上。
                std_ok = bool(
                    std_req
                    and str(rec.get('sheet') or '').startswith('标准色集合')
                    and record_fabric_name(rec)
                    and rec.get('fabric_aliases')
                    and record_fabric_alias_match(rec, req, req.code)
                    and not str(rec.get('color') or '').strip()
                    and not (rec.get('colors') or [])
                    and test_table_code_exact(rec, std_req)
                    and is_test_table_standard(rec, req)
                    # 严格审查模式下，颜色列为空的测试卡不能顶替有色名的请求；
                    # HX 这种“色号本身即颜色”的系列例外。
                    and (not getattr(req, 'strict_blank', False)
                         or not str(req.target or req.color or '').strip()
                         or str(record_fabric_name(rec) or '').upper().startswith('HX')))
                if (s and s >= 50) or std_ok:
                    ensure_product(rec, req, cn)
                    # 三项证据都齐全的标准色集合标准卡（厂家/品名别名/标准色号），
                    # 图片分再低也不能显示成“低置信”。只抬这类严格卡，
                    # 不能把所有同码卡一起抬高，否则会放大同色号错图。
                    base = max(s or 0, 1)
                    if std_ok and base < 160:
                        base = 160
                    ds.append((base, rec))
                elif same_std_fallback_ok(req, rec, std_req):
                    fb.append((max(s or 0, 30), rec))
            if not ds and fb:
                # 一个都没命中但库里有同号卡：给出候选让用户确认，而不是直接判定查不到。
                ds = sorted(fb, key=lambda x: -x[0])[:8]
                for _sc, _rc in ds:
                    ensure_product(_rc, req, cn)
            ds.sort(key=lambda x: (
                0 if is_test_table_standard(x[1], req) else 1,
                0 if (std_req and std_code_in_rec(x[1], std_req, include_text=False)) else 1,
                -x[0], len(x[1]['fname'])))
            # 牛仔表有自己的“颜色中文 + 面料品名”标准行：只要表里有同色
            # 的 NZ0001–NZ0009 标准记录，优先用这张标准卡；表里没有的颜色
            # （天蓝、海军蓝）再让同布同 WF 的实拍记录胜出。
            if '牛仔' in (req.fabric or ''):
                target_raw = str(req.target or '').strip()

                def _denim_table_std(rec):
                    rc = str(rec.get('code') or '').strip().upper()
                    if not re.fullmatch(r'NZ000[1-9]', rc):
                        return False
                    rec_colors = [str(c or '').strip() for c in (rec.get('colors') or [])]
                    if rec.get('color'):
                        rec_colors.append(str(rec['color']).strip())
                    return target_raw in rec_colors

                if any(_denim_table_std(x[1]) for x in ds):
                    ds.sort(key=lambda x: (
                        0 if (std_req and std_code_in_rec(x[1], std_req, include_text=False)) else 1,
                        0 if _denim_table_std(x[1]) else 1,
                        -x[0], len(x[1]['fname'])))
            ds = ds[:dd_topn]
        # 标准色（钉钉分表）永远是第一优先级：只要标准色里有候选，
        # 就先把标准色候选排在共享盘前面；标准色完全没有候选时，
        # 才用共享盘（按厂家/色名/色号）兜底。
        if ds:
            cands = sorted(
                ds + scored,
                key=lambda x: (0 if is_test_table_standard(x[1], req) else 1,
                               0 if x[1].get('src') == 'dd' else 1,
                               0 if (std_req and x[1].get('src') == 'dd'
                                     and std_code_in_rec(x[1], std_req, include_text=False)) else 1,
                               -x[0], len(x[1]['fname'])))
            if '牛仔' in (req.fabric or ''):
                target_raw = str(req.target or '').strip()

                def _is_denim_table_std(rec):
                    rc = str(rec.get('code') or '').strip().upper()
                    if not re.fullmatch(r'NZ000[1-9]', rc):
                        return False
                    rec_colors = [str(c or '').strip() for c in (rec.get('colors') or [])]
                    if rec.get('color'):
                        rec_colors.append(str(rec['color']).strip())
                    return target_raw in rec_colors

                if any(_is_denim_table_std(x[1]) for x in cands):
                    cands = sorted(cands, key=lambda x: (
                        0 if (x[1].get('src') == 'dd' and _is_denim_table_std(x[1])) else 1,
                        0 if x[1].get('src') == 'dd' else 1,
                        -x[0], len(x[1]['fname'])))
            if getattr(req, 'is_denim', False):
                # 牛仔行首颜色是最终颜色，不能拿“特深蓝”的图去凑“雾霾蓝/牛仔蓝”。
                # 有完全同色候选时只保留同色；没有同色就明确未找到，不跨色凑图。
                target = str(req.target or '').strip()
                if target:
                    same = []
                    for s, rec in cands:
                        cs = 0
                        for c in (rec.get('colors') or []):
                            if c:
                                cs = max(cs, color_similarity(target, str(c)))
                        for k in ('color', 'pic_color'):
                            if rec.get(k):
                                cs = max(cs, color_similarity(target, str(rec[k])))
                        for seg in re.findall(r'[\u4e00-\u9fff]{2,12}', rec.get('text') or ''):
                            if is_color_text(seg):
                                cs = max(cs, color_similarity(target, seg))
                        if cs >= 100:
                            same.append((s, rec))
                    if same:
                        cands = sorted(same, key=lambda x: (-x[0], len(x[1]['fname'])))
                    else:
                        cands = []
        else:
            # 共享盘文件名可能只写 601、不写 E601；标准色没有时按
            # “厂家/底布 + 色名 + 色号”宽松兜底，避免直接空卡。
            loose = []
            for rec, _tokens in share_pool:
                s = score_share_fallback(req, rec)
                if s and s >= 110:
                    loose.append((s, rec))
            loose.sort(key=lambda x: (-x[0], len(x[1]['fname'])))
            loose_ids = {id(rec) for _s, rec in loose}
            # 宽松兜底命中的记录优先；score_one 里只靠 E 码撞上的记录排后面，
            # 避免“同品牌但不同底布”的仿貂/抓毛图抢到第一位。
            scored_extra = [(s, rec) for s, rec in scored if id(rec) not in loose_ids]
            cands = sorted(loose + scored_extra,
                           key=lambda x: (0 if id(x[1]) in loose_ids else 1,
                                          -x[0], len(x[1]['fname'])))
        out.append({'req': req, 'cands': cands[:8]})
    return out


# ---------------- 印花批量 ----------------
# 印花代码常见写法：RL-60-49 / RL-23-4号花 / 6B001-1 / WF090 / YH0419
PRINT_CODE_RE = re.compile(
    r'(?<![A-Za-z0-9])((?:RL|YH|YJ|YF)[-_ ]?\d{1,4}(?:[-_ ]\d{1,4})*'
    r'|6B\d{3}(?:[-_ ]\d{1,4})*|WF\d{3})(?![0-9A-Za-z])', re.I)


def _split_print_code(full):
    """RL-60-49 -> ('RL-60', '49')；6B001-1 -> ('6B001', '1')。"""
    full = (full or '').strip()
    m = re.match(r'((?:RL|YH|YJ|YF)[-_ ]?\d{1,4}|6B\d{3}|WF\d{3})', full, re.I)
    if not m:
        return '', ''
    base = m.group(1).replace(' ', '')
    tail = full[len(m.group(1)):].strip(' -_')
    return base, norm_code(tail) if tail else ''


def _print_std_code(fabric):
    """印花行的“标准/花型编号”。

    印花和普通标准色不同，不能只取最后一个裸数字：
      盛氏布行-定制加厚3331-3(WF003) -> 3331-3
      盛氏布行-定制加厚3331-5        -> 3331-5
      盛氏布行-SD2503-167            -> SD2503-167
      盛氏布行-SD2503-430(WF083)     -> SD2503-430
    3331-3 里的 3 是花号/配色号，3331 是花型底布；单查 3 会撞到大量无关图。
    """
    s = (fabric or '').strip()
    s = re.sub(r'/\s*[（(][^（）()]*[）)]\s*$', '', s)
    s = re.sub(r'^(?:抹胸|背心|外套|短裤|休闲裤|上衣|裤子|大身|领子|领口|袖子|袖口|'
               r'口袋|罗纹|下摆|门襟|帽|半身裙|下装)\s*[:：]\s*', '', s)
    wm = re.search(r'\(\s*WF\d{1,6}\s*\)', s, re.I)
    if wm:
        pre = s[:wm.start()].strip(' -_')
    else:
        pre = s
    # 末尾粘着“酒红彩条/活性黑”等颜色时先剥掉
    for _ in range(2):
        cm = re.search(r'[-_]\s*([\u4e00-\u9fff][^\-_（）()/]*)\s*$', pre)
        if not cm:
            break
        seg = cm.group(1).strip()
        if is_color_text(seg) or any(ch in COLOR_CHARS for ch in seg) or '色' in seg or '条' in seg:
            pre = pre[:cm.start()].strip(' -_')
        else:
            break
    # 取末尾完整花型/面料编号：RL-20-213 / 3331-3 / SD2503-167 / 6B001-1 / E730
    # 注意字母前缀后允许 2 位数字（RL-20），否则 RL-20-213 会只剩裸 213。
    m = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{0,6}[-_]?\d{2,6}(?:[-_]\d{1,4}){0,4})\s*$',
                  pre, re.I)
    if not m:
        # 潮艺HX6002印花 / HX6002印花：编号后面还跟着“印花”两个字
        m = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{1,4}\d{3,6}(?:[-_]\d{1,4}){0,2})',
                      pre, re.I)
    if m:
        code = m.group(1).replace('_', '-').strip(' -')
        if not re.fullmatch(r'20\d{2}', code):
            return code
    return ''


def parse_print_requests(text):
    """印花批量色单解析。

    先用普通解析器把 ERP 的「一行多部位」拆成一行一条（上衣/大身优先），
    再把印花编号 WFxxx / RL-xx / 6Bxxx 和完整花型编号单独标出来。
    不能把整行当面料，也不能把「3331-3」简化成裸数字 3。
    """
    reqs = []
    for req in parse_requests(text):
        req.is_print = True
        if req.color:
            req.color = re.sub(r'^[#＃号]+', '', req.color).strip()
        # 印花单行常用“面料/(花型颜色)”且前面没有“颜色-”前缀
        raw_line = req.raw or ''
        if '/' in raw_line and (not req.color or re.search(r'\d', req.color or '')):
            pre, post = raw_line.rsplit('/', 1)
            post = re.sub(r'^[（(]|[）)]$', '', post.strip()).strip()
            if post and not re.search(r'\d', post) and not re.search(
                    r'(?:WF|RL|YH|6B)\d', pre, re.I):
                req.fabric = pre.strip(' -')
                req.color = post
        s = req.fabric or req.raw or ''
        # parse_requests 已经把「抹胸:大身:」剥掉；这里再兜一层
        s = re.sub(r'^(?:抹胸|背心|外套|短裤|休闲裤|上衣|裤子|大身|领子|领口|袖子|袖口|'
                   r'口袋|罗纹|下摆|门襟|帽|半身裙|下装)\s*[:：]\s*', '', s)
        s = re.sub(r'/\s*[（(][^（）()]*[）)]\s*$', '', s)
        req.fabric = s
        std = _print_std_code(s)
        pm = PRINT_CODE_RE.search(req.raw or s)
        print_code = ''
        tail = ''
        if pm:
            print_code, tail = _split_print_code(pm.group(1))
            full_print = pm.group(1).replace('_', '-')
            req.code = print_code
            if tail:
                req.seq = tail
        if not std and pm:
            # 6B001-1 / RL-20-277：完整印花编号本身就是标准/花型编号
            std = pm.group(1).replace('_', '-')
        if tail and pm and (not std or norm_code(std) == norm_code(print_code)):
            # 6B001 / RL-60 只是印花代码，完整编号 6B001-1 / RL-60-49 才是锚点
            std = full_print
        if print_code and std and norm_code(std) == norm_code(print_code):
            # 潮艺HX6002印花-WF090：WF090 是印花编号，不是标准色/花型编号
            pre = s[:pm.start()] if pm else s
            std2 = _print_std_code(pre)
            if not std2:
                mm = re.search(r'(?<![A-Za-z0-9])([A-Za-z]{1,6}[-_]?\d{3,6}(?:[-_]\d{1,4}){0,2})',
                               pre)
                std2 = mm.group(1).replace('_', '-') if mm else ''
            if std2:
                std = std2
        if std:
            req.std_code = std
            if not print_code:
                # 没有 WF 的印花：完整花型编号就是检索锚点
                req.code = std
            if not tail and re.search(r'[-_]', std):
                # 有 WF 时，WF 后面的 3 / 4 才是花号
                sm = re.search(r'([0-9]{1,4})$', std)
                if sm:
                    req.seq = sm.group(1)
        if print_code and req.seq and norm_code(req.seq) == norm_code(print_code):
            req.seq = ''
        if req.seq and re.fullmatch(r'(?:RL|YH|YJ|YF|6B|WF)[-_]?\d+.*', req.seq, re.I):
            req.seq = ''
        reqs.append(req)
    return reqs


def _print_rec_blob(rec):
    vals = []
    for k in ('fname', 'fabric', 'folder', 'text', 'code', 'sku', 'color',
              'pic_color', 'parent', 'path', 'sheet', 'sheet_id', 'cat_id',
              'ids', 'print_code', 'flower'):
        v = rec.get(k)
        if isinstance(v, (list, tuple)):
            vals.extend(str(x or '') for x in v)
        elif v:
            vals.append(str(v))
    return ' '.join(vals)


def _print_std_forms(code):
    """印花标准/花型编号的等价写法：3331-3 / 3331_3 / 6B001-1。"""
    raw = re.sub(r'[－—_]', '-', (code or '').strip().upper()).replace(' ', '')
    if not raw:
        return []
    forms = {raw, raw.replace('-', '_'), norm_code(raw)}
    return [f for f in forms if f]


def match_print_requests(reqs, dd_recs=None, topn=8):
    """印花批量匹配：先锁完整花型编号，再用印花代码/花号/颜色核对。

    印花单常见 `3331-3(WF003)`，WF003 只是印花编号；如果只按 WF003 查，
    所有用过这块印花的衣服都会进来，结果就会很乱。所以：
    - 有完整花型编号（3331-3 / SD2503-167）时，必须先命中完整编号；
    - 记录里没有完整编号、但 WF 代码 + 颜色高度一致时，才允许兜底；
    - 颜色对不上（<55）的同编号记录不返回。
    """
    out = []
    recs = dd_recs or []
    for req in reqs:
        code = norm_code(req.code)
        code_forms = _print_std_forms(req.code)
        std_code = (req.std_code or '').strip()
        std_forms = _print_std_forms(std_code)
        seq = req.seq or ''
        target = req.target or req.color
        fabric = req.fabric or ''
        # 潮艺HX6002印花必须落在标准色集合的“潮艺6002”品名上；
        # 不能拿同样在 text 里出现 WFxxx 的南翔晴棉/高弹包芯纱卡顶替。
        is_chaoyi_print = ('潮艺' in fabric and 'HX6002' in fabric)
        brand = req.brand or ''
        cands = []
        for rec in recs:
            blob = _print_rec_blob(rec)
            if is_chaoyi_print:
                # 只认标准色集合里真正标成“潮艺6002”的标准印花卡；
                # 2-锦高弹里同样带“潮艺HX6002印花”字样的成衣图不能顶标准卡，
                # 否则 WF120 会拿 EZtrd385 的成衣图冒充，品名还变成 HX6002。
                rec_name = str(rec.get('fabric_name') or '')
                if '潮艺6002' not in rec_name:
                    continue
                name_blob = ' '.join(str(rec.get(k) or '') for k in
                                     ('fabric_name', 'fabric', 'fname', 'text'))
                if ('潮艺6002' not in name_blob
                        and '潮艺HX6002印花' not in name_blob):
                    continue
            flat = blob.upper()
            code_hit = False
            for form in code_forms:
                if form and re.search(r'(?<![0-9A-Za-z])' + re.escape(form) +
                                     r'(?![0-9A-Za-z])', blob, re.I):
                    code_hit = True
                    break
            std_hit = False
            for form in std_forms:
                if not form:
                    continue
                if re.search(r'(?<![0-9A-Za-z])' + re.escape(form) + r'(?![0-9])',
                             blob, re.I):
                    std_hit = True
                    break
            # 印花行有明确 WF/RL 花号时，花号是硬锚点；
            # 不能只靠同品名 + 颜色松相似度把别的花号图拉进来。
            if code and not (code_hit or std_hit):
                continue
            # 先做便宜的结构筛：有完整花型编号时，绝大多数记录在第一层就排掉，
            # 不再对 9000+ 条逐条算颜色相似度（否则 6 行要 20 多秒）。
            if std_forms and not (std_hit or code_hit):
                continue
            seq_hit = False
            if seq:
                scope = (rec.get('fabric') or '') + ' ' + (rec.get('fname') or '') + ' ' + (rec.get('text') or '')
                for sf in _seq_forms(seq):
                    if sf and re.search(r'(?<![0-9A-Za-z])' + re.escape(sf), scope, re.I):
                        seq_hit = True
                        break
            # 印花代码+花号写在图片名里时，必须相邻（RL-60-49、6B001-1）
            if not seq_hit and code and seq:
                digits = re.sub(r'[^0-9]', '', norm_code(seq))
                if digits and re.search(re.escape(code) + r'(?:[-_#号]*)(?:0*)' + digits, flat, re.I):
                    seq_hit = True
            fabric_hit = False
            if fabric:
                for tok in re.findall(r'[A-Za-z]{2,}\d{2,6}|[A-Za-z]{3,}|[\u4e00-\u9fff]{2,8}', fabric):
                    if tok and tok in blob:
                        fabric_hit = True
                        break
            brand_hit = bool(brand) and _brand_in(brand, blob)
            color_score = 0
            exact_color = False
            if target:
                for c in (rec.get('colors') or []):
                    if c:
                        cs = color_similarity(target, c)
                        color_score = max(color_score, cs)
                        if cs >= 100:
                            exact_color = True
                for k in ('color', 'pic_color'):
                    if rec.get(k):
                        cs = color_similarity(target, rec[k])
                        color_score = max(color_score, cs)
                        if cs >= 100:
                            exact_color = True
                # 印花图的 color 常写成英文（KhakiWhiteCombo），真正的中文色名
                # 只在 text 里；不补这一层，“棕白条纹”会 0 候选。
                for seg in re.findall(r'[\u4e00-\u9fff]{2,12}', rec.get('text') or ''):
                    if not is_color_text(seg):
                        continue
                    cs = color_similarity(target, seg)
                    color_score = max(color_score, cs)
                    if cs >= 100:
                        exact_color = True
                if not color_score and target in norm_color(blob):
                    color_score = 65

            # 先锁完整花型编号。只有“WF 代码 + 颜色高度一致”允许绕过编号，
            # 避免 WF003 把用过这块印花的所有衣服都拉进来。
            if std_forms:
                if std_hit:
                    # 完整花型编号已经精确锁死，颜色只是花型描述（白底小花/
                    # 印花213），不能因为颜色字面不一致就把唯一记录丢掉。
                    pass
                elif not (code_hit and color_score >= 85):
                    continue
            else:
                strong = code_hit or (seq_hit and color_score >= 60) or \
                    (fabric_hit and color_score >= 75)
                if not strong:
                    continue

            s = 0
            if std_hit:
                s += 210
            if code_hit:
                s += 85
            if seq_hit:
                s += 25
            if fabric_hit:
                s += 15
            if brand_hit:
                s += 8
            s += color_score
            if exact_color:
                s += 25
            # 目标是条纹/彩条时，优先明显标了 Striped/条纹的图，避免同色号的
            # 纯色套装图因为文件名更短而排在前面。
            if any(k in target for k in ('条纹', '彩条', '条子')):
                nm = (rec.get('fname') or '') + ' ' + (rec.get('color') or '')
                if 'striped' in nm.lower() or '条纹' in nm or '彩条' in nm:
                    s += 6
            # 0-印花库是补充来源；标准色分表里的记录才是要优先核对的标准色。
            # 但不能完全排除 0：RL-20-277 这类“号花”只在 0 里有完整记录。
            if rec.get('sheet') == '0-印花库':
                s -= 25
            cands.append((s, rec))
        cands.sort(key=lambda x: (-x[0], len(x[1].get('fname') or '')))
        out.append({'req': req, 'cands': cands[:topn]})
    return out


def deep_search(color='', brand='', code='', seq='', keyword='', std_code='',
                share_recs=None, dd_recs=None, strict=False, topn=40,
                category='', std_in_text=False, fabric_name=''):
    """单条深搜：按用户手动修正后的颜色/品牌/款号/色号/标准色/文件名关键词，
    在已建好的钉钉 + 共享盘索引里重新找。宽松模式只要任一字段命中，
    严格模式要求所有填写的字段都命中。共享盘只读，不会发写请求。

    category：钉钉大分类（分表名，如“2-锦高弹”）。选择后只在该分表的
    钉钉记录里搜索；共享盘仍作兜底，不会被分类过滤掉。
    std_in_text：印花记录常把完整花型编号（3331-1 / SD2503-430）只写在
    备注 text 里；印花单条/单大类标准色搜索时允许看 text。
    """
    color = (color or '').strip()
    brand = (brand or '').strip()
    code = norm_code(code)
    seq = (seq or '').strip()
    keyword = (keyword or '').strip().lower()
    category = (category or '').strip()
    # 标准色搜索：用户从“改条件再搜”里点过来的标准色/色卡代码。
    # 如果输入里还带 (WFxxx) 或尾部颜色，先剥掉颜色再取编码，避免 ZH1047 搜成 ZH1047-特深蓝。
    std_raw = (std_code or '').strip()
    if std_in_text:
        # 印花模式保留完整花型编号：SD2503-430(WF083) -> SD2503-430，
        # 不能像普通标准色那样只取 WF 前的裸数字 430。
        std_code = re.sub(r'\(\s*WF\d{1,6}\s*\)', '', std_raw, flags=re.I)
        std_code = re.sub(r'\s*[-_]\s*[\u4e00-\u9fff]+\s*$', '', std_code).strip()
        std_code = norm_code(std_code)
    else:
        std_code = norm_code(std_raw)
        if 'WF' in std_raw.upper():
            stripped = extract_wf_color_code(std_raw)
            if stripped:
                std_code = norm_code(stripped)
        elif std_code and re.search(r'\s*[-_]\s*[\u4e00-\u9fff]+\s*$', std_code):
            std_code = norm_code(re.sub(r'\s*[-_]\s*[\u4e00-\u9fff]+\s*$', '', std_code))
    fabric_name = norm_code(fabric_name)
    if not any((color, brand, code, seq, keyword, std_code, fabric_name)):
        return []

    def rec_text(rec):
        vals = []
        for k in ('fname', 'fabric', 'folder', 'text', 'code', 'sku', 'color',
                  'pic_color', 'parent', 'path', 'sheet', 'sheet_id', 'cat_id',
                  'ids'):
            v = rec.get(k)
            if isinstance(v, (list, tuple)):
                vals.extend(str(x or '') for x in v)
            elif v:
                vals.append(str(v))
        return ' '.join(vals)

    results = []
    for src, recs in (('share', share_recs or []), ('dd', dd_recs or [])):
        for rec in recs:
            if category and src == 'dd' and (rec.get('sheet') or '') != category:
                continue
            raw = rec_text(rec)
            blob = norm_code(raw)
            fabric_hit = bool(fabric_name) and (
                fabric_name in norm_code(record_fabric_name(rec) or '') or fabric_name in blob)
            # 关键词是最直观的兜底：文件名/面料/目录里出现即可
            kw_hit = bool(keyword) and keyword in raw.lower()
            code_hit = bool(code) and _code_in_text(code, raw)
            seq_hit = False
            if seq:
                scope = (rec.get('fabric') or '') + ' ' + (rec.get('fname') or '') + ' ' + (rec.get('text') or '')
                for form in _seq_forms(seq):
                    if form and re.search(r'(?<![0-9A-Za-z])' + re.escape(form), scope, re.I):
                        seq_hit = True
                        break
                if not seq_hit:
                    # 共享盘文件名里的 _618_ / -618 也要能命中
                    for form in _seq_forms(seq):
                        if form and re.search(r'(?<![0-9])' + re.escape(form) + r'(?![0-9])', raw):
                            seq_hit = True
                            break
            std_hit = bool(std_code) and std_code_in_rec(rec, std_code,
                                                         include_text=std_in_text)
            brand_hit = bool(brand) and _brand_in(brand, raw)

            color_hit = 0
            if color:
                candidates = []
                for c in (rec.get('colors') or []):
                    if c:
                        candidates.append(c)
                for k in ('color', 'pic_color'):
                    if rec.get(k):
                        candidates.append(rec[k])
                stem = re.sub(r'\.(?:jpg|jpeg|png|webp|bmp)\s*$', '', rec.get('fname') or '', flags=re.I)
                _, fcol = parse_stem(stem)
                if fcol:
                    candidates.append(fcol)
                for c in candidates:
                    color_hit = max(color_hit, color_similarity(color, c))
                if not color_hit and color in norm_color(raw):
                    color_hit = 65

            checks = [bool(code) and code_hit, bool(seq) and seq_hit,
                      bool(brand) and brand_hit, bool(color) and color_hit >= 50,
                      bool(keyword) and kw_hit, bool(std_code) and std_hit, fabric_hit]
            wanted = [bool(code), bool(seq), bool(brand), bool(color),
                      bool(keyword), bool(std_code), bool(fabric_name)]
            if strict:
                if any(w and not h for w, h in zip(wanted, checks)):
                    continue
            elif not any(checks):
                continue

            score = 0
            if code_hit:
                score += 80
            if seq_hit:
                score += 80
            if std_hit:
                # 只填标准色时是精确锁定，不应显示成“低匹配”
                only_std = bool(std_code) and not any((color, brand, code, seq, keyword, fabric_name))
                score += 160 if only_std else 85
            if brand_hit:
                score += 45
            score += color_hit
            if kw_hit:
                score += 55
            if fabric_hit:
                score += 55
            if color_hit >= 95:
                score += 10
            results.append((score, rec, src))

    # 单条深搜同样先看钉钉标准色；共享盘作为兜底。
    dd_strong = any(src == 'dd' and s >= 110 for s, _rec, src in results)
    if dd_strong:
        results.sort(key=lambda x: (0 if x[2] == 'dd' else 1,
                                    -x[0], len(x[1].get('fname') or '')))
    else:
        results.sort(key=lambda x: (-x[0], len(x[1].get('fname') or '')))
    return [(s, rec) for s, rec, src in results[:max(1, topn)]]


def search_prints(recs, query, topn=50):
    """印花库专用搜索：按印花编号/花号/颜色/文件名查，不参与标准色打分。

    支持一次输入多个词（RL-20 15号花 / YH0105 1号花），先要求全部命中，
    没有全命中时再退回任一词命中，避免印花编号和花号互相干扰。
    """
    q = (query or '').strip()
    if not q:
        return []
    tokens = [t for t in re.split(r'[\s,，;；/|]+', q) if t]
    tokens = tokens or [q]
    forms = []
    for t in tokens:
        tt = t.casefold()
        forms.append((tt, norm_code(tt)))
    rows = []
    for rec in recs or []:
        vals = [rec.get(k) for k in (
            'print_code', 'flower', 'code', 'sku', 'color', 'en', 'fname',
            'fabric', 'text', 'folder')]
        vals += list(rec.get('codes') or [])
        blob = ' '.join(str(v or '') for v in vals).casefold()
        norm_blob = norm_code(blob)
        score = 0
        hits = 0
        for tt, nt in forms:
            if not tt:
                continue
            hit = tt in blob or (nt and nt in norm_blob)
            if hit:
                hits += 1
            if hit:
                # 字段精确命中优先，文件名/备注包含次之
                for field, weight in (
                        ('print_code', 110), ('flower', 100), ('code', 80),
                        ('sku', 70), ('color', 60), ('fname', 45)):
                    fv = str(rec.get(field) or '').casefold()
                    if fv and (tt == fv or (nt and nt == norm_code(fv))):
                        score = max(score, weight)
                score += 25
        if not hits:
            continue
        if len(forms) > 1 and hits < len(forms):
            score -= 25
        score += min(20, blob.count(tokens[0].casefold()) * 4)
        rows.append((score, rec))
    rows.sort(key=lambda x: (-x[0], len(x[1].get('fname') or '')))
    return rows[:max(1, topn)]
    if score >= 150:
        return '高', '#1F7A3D'
    if score >= 110:
        return '中', '#B36B00'
    return '低', '#B03A2E'


# ---------------- 安全复制 ----------------
def assert_not_share(dest):
    d = os.path.normcase(os.path.abspath(dest))
    g = os.path.normcase(os.path.abspath(SHARE_GUARD))
    if d.startswith(g):
        raise RuntimeError('目标目录位于共享盘内，已阻止写入。请选择本地目录。')


def md5_file(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def save_as_jpeg(src, dst, quality=95):
    """把 PNG/WEBP 等统一转成白底 JPG，避免下游只认 JPG、或带透明通道的 PNG 打不开。"""
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        has_alpha = im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info)
        if has_alpha:
            rgba = im.convert('RGBA')
            bg = Image.new('RGB', rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            out = bg
        else:
            out = im.convert('RGB')
        out.save(dst, 'JPEG', quality=quality, optimize=True, subsampling=0)
    return dst


def verify_image(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        return os.path.getsize(path) > 1024
    except Exception:
        return False


def export_name_for_request(req):
    """导出文件名直接使用用户色单录入的原文，保证一行图片能对回原色单。

    例：``宏兴纺织-HX6002-49#``
    导出为：``宏兴纺织-HX6002-49#.jpg``
    部位前缀（大身:)只把冒号换成下划线，不丢部位信息；
    只有原文缺失时才退回“颜色-厂家/面料/色号”。
    """
    raw = str(getattr(req, 'raw', '') or '').strip()
    color = str(getattr(req, 'color', '') or '').strip()
    fabric = str(getattr(req, 'fabric', '') or '').strip()
    if raw:
        name = raw
    elif color and fabric and fabric != color:
        name = f'{color}-{fabric}'
    else:
        name = color or fabric or str(getattr(req, 'display', '') or '').strip()
    # Windows 文件名不能包含 : / \ * ? " < > |；部位冒号改成下划线，保留“大身”信息。
    name = name.replace('：', '_').replace(':', '_')
    name = re.sub(r'[\\/*?"<>|]', '_', name)
    name = re.sub(r'_+', '_', name).strip(' _')
    return name[:120].rstrip(' -_') or color or '标准色'


def copy_selected(items, dest, progress=None, make_manifest=True, filename_mode='stem', duplicate_mode='number'):
    assert_not_share(dest)
    os.makedirs(dest, exist_ok=True)
    rows = []
    total = len(items)
    used_names = set()

    def name_taken(name):
        return name.lower() in used_names or os.path.exists(os.path.join(dest, name))

    def unique_name(base_name, ext):
        """批量命名：优先用户命名；同批或目标目录已存在时追加 (2)(3)。"""
        candidate = re.sub(r'[\\/:*?"<>|]', '_', f'{base_name}{ext}')
        if not name_taken(candidate):
            return candidate
        if duplicate_mode == "skip":
            return None
        k = 2
        while True:
            candidate = re.sub(r'[\\/:*?"<>|]', '_', f'{base_name} ({k}){ext}')
            if not name_taken(candidate):
                return candidate
            k += 1


    # 复制前先逐张验证源图，避免复制到一半才发现坏图/占位图，留下半套文件
    # 钉钉会把限流/无权限响应包装成一张合法 JPEG，仅靠 verify_image 拦不住，
    # 这里再调用 dd.is_placeholder_file 做一次兜底（延迟导入避免循环依赖）。
    try:
        import dd as _dd
    except Exception:
        _dd = None
    bad = []
    for item in items:
        idx, color, rec = item[:3]
        src = rec.get('path') or ''
        bad_src = (not src or not os.path.exists(src) or not verify_image(src)
                   or (_dd is not None and _dd.is_placeholder_file(src)))
        if rec.get('src') == 'dd' and (_dd is None or not _dd.cached_original(rec)):
            bad_src = True
        if bad_src:
            bad.append(rec.get('fname') or src or '(空路径)')
    if bad:
        raise RuntimeError('以下源图无效、是钉钉占位图或无法读取，已停止下载：\n' + '\n'.join(bad[:10]))

    for i, item in enumerate(items, 1):
        idx, color, rec = item[:3]
        hint = str(item[3] if len(item) > 3 else '').strip()
        src = rec['path']
        src_ext = os.path.splitext(src)[1].lower()
        # 钉钉原图保留原始文件和格式，避免转码损失颜色或透明度。
        convert = rec.get('src') != 'dd' and src_ext in ('.png', '.webp', '.bmp', '.gif', '.tif', '.tiff')
        ext = '.jpg' if (convert or src_ext in ('.jpg', '.jpeg')) else src_ext
        stem = os.path.splitext(rec['fname'])[0]
        # color 模式：优先用用户色单派生名（颜色-厂家/面料/色号），
        # 没有派生名时才退回行首颜色；原文件名仍保留在清单 CSV 里。
        if filename_mode == 'color':
            base_name = hint or str(color or '').strip() or stem
        else:
            base_name = f"{color}_{stem}"
        newname = unique_name(base_name, ext)
        if newname is None:
            if progress:
                progress(i, total)
            continue
        used_names.add(newname.lower())
        dst = os.path.join(dest, newname)
        before = os.stat(src)
        if convert:
            save_as_jpeg(src, dst)
        else:
            with open(src, 'rb') as rf:
                with open(dst, 'wb') as wf:
                    shutil.copyfileobj(rf, wf)
        after = os.stat(src)
        if rec.get('src') == 'dd':
            with open(dst, 'rb') as saved:
                ok = hashlib.file_digest(saved, 'sha256').hexdigest() == rec['original_sha256']
        else:
            ok = verify_image(dst) and (convert or md5_file(src) == md5_file(dst))
        if not ok:
            try:
                os.remove(dst)
            except OSError:
                pass
            raise RuntimeError(f'下载后图片校验失败：{rec.get("fname")}')
        untouched = before.st_mtime_ns == after.st_mtime_ns and before.st_size == after.st_size
        shutil.copystat(src, dst)
        rows.append([idx, color, rec['folder'], rec['fname'], newname,
                     f'{os.path.getsize(dst) / 1024:.0f} KB',
                     ('已下载（JPG）' if ok else '校验异常') if convert else ('已下载' if ok else '校验异常'),
                     '是' if untouched else '否'])
        if progress:
            progress(i, total)
    if make_manifest:
        # 手写 CSV：不依赖 csv 模块，避免打包成 exe 后再触发标准库导入
        def _cell(v):
            s = str(v)
            if any(ch in s for ch in ',"\r\n'):
                s = '"' + s.replace('"', '""') + '"'
            return s
        lines = ['序号,颜色,面料款（共享盘目录）,源文件名,本地文件名,大小,校验,源文件未被改动']
        lines += [','.join(_cell(c) for c in r) for r in rows]
        with open(os.path.join(dest, '标准色清单.csv'), 'w', encoding='utf-8-sig', newline='') as f:
            f.write('\r\n'.join(lines) + '\r\n')
    return rows


SAMPLE = '''杏色-["短袖T恤:大身:彬盛纺织-BS-1255-HR28361-A/(杏色)", "休闲裤:大身:彬盛纺织-BS-1255-HR28361-A/(杏色)"]
黑色-["短袖T恤:大身:瑞利纺织-加厚S278-黑色/(黑色)", "休闲裤:大身:瑞利纺织-加厚S278-黑色/(黑色)"]
卡其色-["短袖T恤:大身:彬盛纺织-BS-1255-31/(卡其色)", "休闲裤:大身:彬盛纺织-BS-1255-31/(卡其色)"]
酒红色-["短袖T恤:大身:彬盛纺织-BS-1255-77/(酒红色)", "休闲裤:大身:彬盛纺织-BS-1255-77/(酒红色)"]'''


