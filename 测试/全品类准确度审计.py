# -*- coding: utf-8 -*-
"""测试表全品类打包 + 全部下单色覆盖审计。

数据源：
  测试表     EpGBa2Lm8aRje3RyCEeRbNO6WgN7R35y / Hkt23W8
  全部下单色 YndMj49yWjwmYDwjUMXlmlnlV3pmz5aA / CwyDtSa

输出：
  26新品对色核查/20261215_全品类审计/
    data/test_records.json
    data/order_requests.json
    data/summary.json
    data/missing.csv
    data/coverage.csv
    data/category_packages/*.csv
"""
import argparse
import collections
import csv
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import core  # noqa: E402
import dd  # noqa: E402

OUT = ROOT / '26新品对色核查' / '20261215_全品类审计'
DATA = OUT / 'data'
TEST_SHEET = 'Hkt23W8'
ORDER_NODE = 'YndMj49yWjwmYDwjUMXlmlnlV3pmz5aA'
ORDER_SHEET = 'CwyDtSa'

# 测试表 1~9、11 号图片列的字段 ID。10-牛仔没有图片列，是测试表的整类缺口。
IMAGE_CAT = {
    'W7setjA': ('1', '1-世博绒&卫衣料'),
    'u13eVj5': ('2', '2-锦高弹'),
    'VmmVKKH': ('3', '3-彩棉拉架'),
    'fZXpAmO': ('4', '4-坑条'),
    '37utRMt': ('5', '5-羊毛拉架'),
    'U9Tq7iS': ('6', '6-日本棉&棉氨&锦棉'),
    'ud2xlhC': ('7', '7-云感绒&包芯纱'),
    '0CWcRvB': ('8', '8-涤罗马&锦棉罗马'),
    'jqdZe4F': ('9', '9-莫代尔'),
    'yE6ao5y': ('11', '11-皮革&针织印花&雪纺'),
}
CAT_ORDER = [
    ('1', '1-世博绒&卫衣料'),
    ('2', '2-锦高弹'),
    ('3', '3-彩棉拉架'),
    ('4', '4-坑条'),
    ('5', '5-羊毛拉架'),
    ('6', '6-日本棉&棉氨&锦棉'),
    ('7', '7-云感绒&包芯纱'),
    ('8', '8-涤罗马&锦棉罗马'),
    ('9', '9-莫代尔'),
    ('10', '10-牛仔（测试表无此列）'),
    ('11', '11-皮革&针织印花&雪纺'),
]
CAT_LABEL = dict(CAT_ORDER)
SHEET_TO_CAT = {
    '1-世博绒&卫衣料': '1',
    '2-锦高弹': '2',
    '3-彩棉拉架': '3',
    '4-坑条': '4',
    '5-羊毛拉架': '5',
    '6-日本棉&棉氨&锦棉': '6',
    '7-云感绒&包芯纱': '7',
    '8-涤罗马&锦棉罗马': '8',
    '9-莫代尔': '9',
    '10-牛仔': '10',
    '11-皮革&针织印花&雪纺': '11',
}

# 下单表的「品类」单选到测试表品类。未列出的走面料关键词兜底。
ORDER_CAT = {
    '世博绒': '1', '大卫衣': '1', '小卫衣': '1', '卫衣加绒': '1',
    '日本卫衣抓毛': '1', '加厚小卫衣': '1', '卫衣加绒复合': '1', '大卫衣抓毛': '1',
    'TR卫衣': '1',
    '锦高弹': '2', '涤高弹': '2',
    '彩棉拉架': '3', '彩棉小卫衣': '3',
    '坑条': '4', '羊毛拉架坑条': '4', '人棉坑条': '4', '针织坑条': '4',
    '羊毛拉架磨毛': '5', '仿莫代尔抓毛': '5', '涤氨双面磨毛': '5',
    '日本棉': '6', '棉氨平纹': '6', '棉拉架': '6', '棉平纹': '6',
    '密根日本棉': '6', '仿棉拉架': '6', '密根棉': '6', '棉布绣花': '6',
    '针织棉': '6', '棉麻': '6', '梭织棉': '6',
    '包芯纱': '7', '膨体腈棉': '7', '云感绒': '7', '仿牛绒': '7',
    '羊羔绒': '7', '仿貂毛': '7', '腈棉': '7', '普通棉纱': '7',
    '花纱阳离子': '7', '美利奴羊毛混纺': '7', '毛织': '7', '德绒': '7',
    '锦棉罗马': '8', '涤罗马': '8', '斜纹涤罗马': '8', '空气层': '8',
    '涤氨空气层': '8',
    '1*1仿莫代尔': '9', '仿莫代尔': '9', '莫代尔空气层': '9',
    '人棉空气层': '9', '1*1天丝': '9',
    '牛仔': '10', '梭织牛仔': '10',
    '网布植绒': '11', '针织间条': '11', '皮革': '11', '40D涤氨网': '11',
    '网布': '11', '雪纺': '11', '缎面': '11', '网纱印花': '11',
    '蕾丝': '11', '麂皮绒': '11', '针织提花': '11',
}


def norm_name(s):
    s = str(s or '').strip()
    s = re.sub(r'[（(].*?[）)]', '', s)
    s = re.sub(r'(纺织|布行|织造|实业|针织|染厂|集团|公司|面料|布业)$', '', s)
    return re.sub(r'[\s\-_/—:：]', '', s)


def effective_brand(req):
    """色单里“黑色(Black)大身:宏兴…”这种写法会把黑色误解析成厂家；
    这里从“大身/里布/内衬”后面的真实厂家名兜底，避免把标准色误报为缺失。"""
    b = str(req.get('brand') or req.get('vendor') or '').strip()
    vendor = str(req.get('vendor') or '').strip()
    # “口袋”“短袖恤”“大身”这类是部件/品类词，不是厂家；优先用 vendor 里的真实公司名。
    if vendor and re.search(r'(纺织|布行|毛纱|针织|服饰|实业|贸易|科技)$', vendor) \
            and (not b or b != vendor):
        return vendor
    if b and not core.is_color_text(b) and '大身' not in b \
            and not re.match(r'^(口袋|里布|内衬|配料|短袖)', b):
        return b
    fabric = str(req.get('fabric') or '')
    m = re.search(r'(?:大身|里布|内衬|配料)(?:[,，][^:：]*)?[:：]\s*([^\-—]+)', fabric)
    if m:
        return re.split(r'[,，]', m.group(1))[-1].strip()
    return b


def code_forms(s):
    s = core.norm_code(s or '').strip().strip('#＃')
    if not s:
        return []
    out = {s}
    if re.fullmatch(r'[A-Za-z]\d{2,4}', s):
        out.add(s[1:])
    if re.fullmatch(r'\d{1,4}', s):
        out.add(str(int(s)))
    return list(out)


def color_score(req_color, rec_colors):
    vals = [c for c in (rec_colors or []) if c]
    if not req_color or not vals:
        return None
    return max(core.color_similarity(req_color, c) for c in vals)


def fetch_test():
    cookies = dd.read_cookies()
    ver = dd.fetch_version(cookies)
    rows = dd.fetch_sheet_rows(cookies, TEST_SHEET, ver)
    items = dd.sheet_items(dd.TEST_SHEET[0], TEST_SHEET, rows)
    byrid = {r['rid']: r for r in rows}
    records = []
    for it in items:
        row = byrid.get(it['rid']) or {}
        cat = ''
        image_url = it.get('url') or ''
        for fid, (cid, _label) in IMAGE_CAT.items():
            cell = (row.get('cells') or {}).get(fid) or ('', [])
            if cell[1]:
                cat = cid
                if not image_url:
                    image_url = cell[1][0].get('url') or ''
                break
        if not cat:
            continue
        code = str(it.get('code') or it.get('std_code') or '').strip()
        color = str(it.get('color') or it.get('pic_color') or '').strip()
        records.append({
            'rid': it['rid'],
            'cat': cat,
            'code': code,
            'color': color,
            'manufacturer': str(it.get('manufacturer') or '').strip(),
            'fabric_name': str(it.get('fabric_name') or '').strip(),
            'fabric_note': str(it.get('fabric') or '').strip(),
            'text': str(it.get('text') or '').strip(),
            'image_url': image_url,
            'thumb': it.get('thumb') or '',
        })
    return ver, records


def order_get(path, node, cookies):
    req = urllib.request.Request('https://alidocs.dingtalk.com' + path)
    req.add_header('A-DENTRY-UUID', node)
    req.add_header('Referer', 'https://alidocs.dingtalk.com/i/nodes/' + node)
    req.add_header('User-Agent', 'Mozilla/5.0')
    req.add_header('Cookie', cookies)
    return json.loads(urllib.request.urlopen(req, timeout=60).read().decode('utf-8'))


def fetch_order():
    cookies = dd.read_cookies()
    preset = order_get('/nt/api/docs/preset?version=0', ORDER_NODE, cookies)
    ver = (preset.get('data') or {}).get('sheetPreset', {}).get('latestVersion') or 0
    data = order_get(f'/nt/api/sheets/{ORDER_SHEET}/records?version={ver}&limit=2001',
                     ORDER_NODE, cookies)
    rows = dd.parse_records((data.get('data') or {}).get('records') or '')
    reqs = []
    rows_meta = []
    for ri, row in enumerate(rows):
        cells = row.get('cells') or {}
        cat = str((cells.get('pf493z0') or ('', []))[0] or '').strip()
        raw = str((cells.get('5fXHM6l') or ('', []))[0] or '').strip()
        product_id = str((cells.get('DMVsQHJ') or ('', []))[0] or '').strip()
        if not raw:
            continue
        rr = core.parse_requests(raw)
        rows_meta.append({'rid': row.get('rid'), 'cat': cat, 'product_id': product_id,
                          'n': len(rr)})
        for j, r in enumerate(rr):
            hint = core.fabric_sheet_hint(r.fabric)
            cat2 = SHEET_TO_CAT.get(hint, '')
            if not cat2 and '牛仔' in (r.fabric or ''):
                cat2 = '10'
            if not cat2:
                cat2 = ORDER_CAT.get(cat, '')
            reqs.append({
                'row': ri,
                'row_rid': row.get('rid'),
                'cat_order': cat,
                'cat': cat2,
                'product_id': product_id,
                'idx': j,
                'color': r.color,
                'target': r.target,
                'fabric': r.fabric,
                'brand': r.brand,
                'vendor': r.vendor,
                'code': r.code,
                'seq': r.seq,
                'std_code': r.std_code,
                'raw': r.raw,
                'is_denim': bool(r.is_denim),
            })
    return ver, reqs, rows_meta


def match_expected(req, records):
    cands = []
    req_brand = norm_name(effective_brand(req))
    req_brand_root = core._brand_root(req_brand)
    req_code = core.norm_code(req.get('code') or '').replace('-', '')
    req_codes = code_forms(req.get('code') or '')
    req_std_text = str(req.get('std_code') or req.get('seq') or '')
    req_target = req.get('target') or ''
    for rec in records:
        if req.get('cat') and rec['cat'] != req['cat']:
            continue
        rb = norm_name(rec.get('manufacturer'))
        rb_root = core._brand_root(rb)
        # HX6002 这类厂内共用色卡会标不同供样厂（宏兴/瑞利/潮艺）；
        # 面料编码完全一致时，厂家字段不同不能判成“测试表无此色”。
        product_exact = bool(
            req_code and
            core.product_code_key(rec.get('fabric_name') or '') == req_code)
        if req_brand and rb and not (req_brand in rb or rb in req_brand
                                     or (req_brand_root and rb_root
                                         and req_brand_root == rb_root)):
            if not product_exact:
                continue
        product = core.norm_code(rec.get('fabric_name') or '').replace('-', '')
        product_name = norm_name(rec.get('fabric_name') or '')
        req_fabric_name = norm_name(req.get('fabric') or '')
        raw_rec = core.norm_code(' '.join(str(rec.get(k) or '') for k in
                                         ('text', 'fname', 'fabric', 'pic_color',
                                          'fabric_note')))
        rec_colors = [rec.get('color')] + list(rec.get('colors') or [])
        rec_colors = [c for c in rec_colors if c]
        if not rec_colors:
            rec_colors = core._note_color_hints(rec)
        cs = color_score(req_target, rec_colors)
        if req_code and product:
            product_ok = (req_code in product or product in req_code
                          or (product_name and product_name in req_fabric_name)
                          # 测试表品名是 C-41428 / AC039 这类内部编码时，
                          # 同品名组的真实品类（彩棉拉架 / 膨体晴棉）也要认。
                          or core.fabric_alias_matches(
                              rec, req.get('fabric') or '', req.get('code') or ''))
            # 测试表部分记录的面料品名填的是 WF002/C-41428 这类内部色组编号，
            # 真正的款号 99308 只写在备注/图片文件名里；按备注里的款号认这条标准色。
            if not product_ok and req_code in raw_rec and (
                    re.fullmatch(r'WF\d+', product, re.I) or re.fullmatch(r'C-\d+', product, re.I)):
                product_ok = True
            # 印花行：色单写「潮艺HX6002印花-WF090」，测试表品名写「潮艺6002」，
            # 花号 WF090 只出现在备注里；花号命中且品名是潮艺6002即为同一条标准色。
            if (not product_ok and re.fullmatch(r'WF\d{2,6}', req_code or '', re.I)
                    and '印花' in req_fabric_name and req_code in raw_rec
                    and '潮艺6002' in product_name):
                product_ok = True
            if not product_ok:
                # 测试表的「面料品名」有时只写“40d涤氨网布”，款号 HY246 只出现在色单里；
                # 同厂家 + 同标准色号 + 颜色对得上时，仍认这条标准色（用户已人工验收过这类 5/5）。
                if not (req_brand and rb and req_std_text and cs is not None and cs >= 95):
                    continue
        elif req_code and not product:
            # 测试表有些标准卡只填了厂家和色号，面料品名留空；同厂家+同色号仍可认定为
            # 这条标准色存在，不能把“字段没填”误报成“标准色缺失”。
            if not (req_brand and rb and req_std_text):
                continue
        if req_std_text and not core.test_table_code_exact(rec, req_std_text):
            continue
        if cs is not None and cs < 90:
            continue
        cands.append(rec)
    return cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--refresh', action='store_true')
    args = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    cache_test = DATA / 'test_records.json'
    cache_order = DATA / 'order_requests.json'
    if args.refresh or not cache_test.exists() or not cache_order.exists():
        tv, test = fetch_test()
        ov, reqs, rows_meta = fetch_order()
        cache_test.write_text(json.dumps({'version': tv, 'records': test}, ensure_ascii=False, indent=1), encoding='utf-8')
        cache_order.write_text(json.dumps({'version': ov, 'requests': reqs, 'rows': rows_meta}, ensure_ascii=False, indent=1), encoding='utf-8')
    else:
        test = json.loads(cache_test.read_text(encoding='utf-8'))['records']
        reqs = json.loads(cache_order.read_text(encoding='utf-8'))['requests']
    print('test records', len(test), 'order requests', len(reqs))

    # 精确覆盖：测试表里是否存在同品类/同厂家/同品名/同色号的记录。
    found = 0
    found_by_cat = collections.Counter()
    total_by_cat = collections.Counter()
    missing = []
    for req in reqs:
        total_by_cat[req.get('cat') or '未分类'] += 1
        cands = match_expected(req, test)
        if cands:
            found += 1
            found_by_cat[req.get('cat') or '未分类'] += 1
            continue
        missing.append({
            'cat': CAT_LABEL.get(req.get('cat'), req.get('cat') or '未分类'),
            'cat_code': req.get('cat') or '',
            'order_cat': req.get('cat_order') or '',
            'product_id': req.get('product_id') or '',
            'color': req.get('color') or '',
            'target': req.get('target') or '',
            'fabric': req.get('fabric') or '',
            'brand': effective_brand(req) or '',
            'code': req.get('code') or '',
            'seq': req.get('seq') or '',
            'std_code': req.get('std_code') or '',
            'raw': req.get('raw') or '',
            'count': 1,
        })
    print('exact found', found, '/', len(reqs), round(found / len(reqs) * 100, 2) if reqs else 0)

    # 用软件真实检索逻辑跑一遍：返回第一张图是否就是测试表里同厂商/同品名/同色号的标准色。
    for rec in test:
        rec['sheet'] = '测试表 · 全品类'
        rec['is_std'] = True
        rec['src'] = 'dd'
        rec['fname'] = ''
        rec['folder'] = ''
        rec['sku'] = ''
        rec['fabric'] = rec.get('fabric_name') or rec.get('fabric_note') or ''
        rec['colors'] = [rec['color']] if rec.get('color') else []
    # 与软件真实加载一致：先补测试表空白厂家/品名，再生成品名别名。
    core.heal_test_fields(test)
    core.prepare_fabric_aliases(test)
    by_cat_req = collections.defaultdict(list)
    for i, req in enumerate(reqs):
        by_cat_req[req.get('cat') or ''].append((i, req))
    top1_by_index = {}
    algorithm_seconds = 0.0
    for cat, items in by_cat_req.items():
        pool = [rec for rec in test if rec['cat'] == cat] if cat else test
        req_objs = []
        for i, x in items:
            r = core.Request(x['color'], x['fabric'], x['raw'], x['raw'])
            r.code = x.get('code') or ''
            r.seq = x.get('seq') or ''
            r.std_code = x.get('std_code') or ''
            r.brand = effective_brand(x) or ''
            r.vendor = x.get('vendor') or ''
            req_objs.append((i, r))
        t0 = __import__('time').time()
        results = core.match_requests([r for _i, r in req_objs], [], dd_recs=pool)
        algorithm_seconds += __import__('time').time() - t0
        for (i, _r), item in zip(req_objs, results):
            cands = item.get('cands') or []
            top1_by_index[i] = cands[0][1] if cands else None

    correct = 0
    returned = 0
    wrong_return = 0
    no_result = 0
    strict_by_index = {}
    top1_by_cat = collections.Counter()
    correct_by_cat = collections.Counter()
    wrong_by_cat = collections.Counter()
    none_by_cat = collections.Counter()
    for i, req in enumerate(reqs):
        strict = match_expected(req, test)
        strict_by_index[i] = {r['rid'] for r in strict}
    wrong_list = []
    for i, req in enumerate(reqs):
        cat = req.get('cat') or '未分类'
        top = top1_by_index.get(i)
        if not top:
            no_result += 1
            none_by_cat[cat] += 1
            continue
        returned += 1
        top1_by_cat[cat] += 1
        if top.get('rid') in strict_by_index[i]:
            correct += 1
            correct_by_cat[cat] += 1
        else:
            wrong_return += 1
            wrong_by_cat[cat] += 1
            wrong_list.append({
                'cat': cat,
                'color': req.get('color'),
                'fabric': req.get('fabric'),
                'brand': effective_brand(req),
                'code': req.get('code'),
                'seq': req.get('seq'),
                'std_code': req.get('std_code'),
                'raw': req.get('raw'),
                'top_rid': top.get('rid'),
                'top_fabric': top.get('fabric_name'),
                'top_code': top.get('code'),
                'top_color': top.get('color'),
                'top_brand': core.record_maker(top),
            })
    (DATA / 'wrong_top1.json').write_text(
        json.dumps(wrong_list, ensure_ascii=False, indent=1), encoding='utf-8')
    precision = round(correct / returned * 100, 2) if returned else 0
    recall = round(correct / len(reqs) * 100, 2) if reqs else 0
    print(f'algorithm: returned={returned} correct={correct} wrong={wrong_return} none={no_result} precision={precision}% recall={recall}% {algorithm_seconds:.1f}s')

    # 同一条标准色在多张下单里重复出现：按色单行合并，方便直接看要补哪些标准色。
    groups = {}
    for m in missing:
        key = (m['cat_code'], norm_name(m['brand']), core.norm_code(m['code']),
               core.norm_code(m['std_code'] or m['seq']), m['target'])
        if key not in groups:
            groups[key] = dict(m, count=0, product_ids=[], row_ids=[])
        groups[key]['count'] += 1
        if m['product_id'] not in groups[key]['product_ids']:
            groups[key]['product_ids'].append(m['product_id'])
    miss_groups = sorted(groups.values(), key=lambda x: (-x['count'], x['cat'], x['brand'], x['code']))

    summary = {
        'test_records': len(test),
        'test_by_cat': dict(collections.Counter(r['cat'] for r in test)),
        'order_rows': len(json.loads(cache_order.read_text(encoding='utf-8'))['rows']),
        'order_requests': len(reqs),
        'exact_found': found,
        'exact_coverage': round(found / len(reqs) * 100, 2) if reqs else 0,
        'missing_requests': len(missing),
        'missing_unique': len(miss_groups),
        'algorithm_returned': returned,
        'algorithm_correct': correct,
        'algorithm_wrong_return': wrong_return,
        'algorithm_no_result': no_result,
        'algorithm_precision': precision,
        'algorithm_recall': recall,
        'algorithm_seconds': round(algorithm_seconds, 2),
        'found_by_cat': dict(found_by_cat),
        'total_by_cat': dict(total_by_cat),
        'categories': {cid: {'label': label, 'test': sum(1 for r in test if r['cat'] == cid),
                             'requests': total_by_cat.get(cid, 0),
                             'found': found_by_cat.get(cid, 0),
                             'returned': top1_by_cat.get(cid, 0),
                             'correct': correct_by_cat.get(cid, 0),
                             'wrong': wrong_by_cat.get(cid, 0),
                             'none': none_by_cat.get(cid, 0)}
                       for cid, label in CAT_ORDER},
        'uncategorized': {'label': '未分类（品类为空/未映射）', 'test': 0,
                          'requests': total_by_cat.get('未分类', 0),
                          'found': found_by_cat.get('未分类', 0),
                          'returned': top1_by_cat.get('未分类', 0),
                          'correct': correct_by_cat.get('未分类', 0),
                          'wrong': wrong_by_cat.get('未分类', 0),
                          'none': none_by_cat.get('未分类', 0)},
    }
    (DATA / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    (DATA / 'missing_groups.json').write_text(json.dumps(miss_groups, ensure_ascii=False, indent=1), encoding='utf-8')
    with open(DATA / 'missing.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=['cat', 'cat_code', 'order_cat', 'product_id', 'color',
                                          'target', 'fabric', 'brand', 'code', 'seq', 'std_code',
                                          'count', 'product_ids', 'raw'])
        w.writeheader()
        for m in miss_groups:
            w.writerow({**{k: m.get(k, '') for k in w.fieldnames[:-2]},
                        'count': m['count'],
                        'product_ids': ' / '.join(m['product_ids']),
                        'raw': m['raw'].replace('\n', ' ')})

    # 逐品类 CSV + 一个总包，供后续回归时直接按品类喂给软件。
    pkg = OUT / 'category_packages'
    pkg.mkdir(parents=True, exist_ok=True)
    fields = ['rid', 'category', 'manufacturer', 'fabric_name', 'fabric_note', 'code',
              'color', 'text', 'image_url']
    all_rows = []
    counts = collections.Counter()
    for cid, label in CAT_ORDER:
        rows = [r for r in test if r['cat'] == cid]
        counts[cid] = len(rows)
        for r in rows:
            all_rows.append({'rid': r['rid'], 'category': label,
                             'manufacturer': r['manufacturer'], 'fabric_name': r['fabric_name'],
                             'fabric_note': r['fabric_note'], 'code': r['code'],
                             'color': r['color'], 'text': r['text'], 'image_url': r['image_url']})
        fn = f'{cid}_{label.split("-", 1)[-1].replace("&", "_").replace("/", "_")}.csv'
        with open(pkg / fn, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.DictWriter(f, fieldnames=['rid', 'manufacturer', 'fabric_name', 'fabric_note',
                                              'code', 'color', 'text', 'image_url'])
            w.writeheader()
            for r in rows:
                w.writerow({k: r[k] for k in w.fieldnames})
    with open(pkg / '全部品类.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(all_rows)
    manifest = {
        'generated_at': '2026-12-15',
        'test_sheet': {'node': 'EpGBa2Lm8aRje3RyCEeRbNO6WgN7R35y', 'sheet': TEST_SHEET},
        'order_sheet': {'node': ORDER_NODE, 'sheet': ORDER_SHEET},
        'test_rows_with_image': len(test),
        'expected_image_rows': 1410,
        'missing_image_rows': 1410 - len(test),
        'categories': [{'code': cid, 'label': label, 'rows': counts[cid],
                        'image_field': next((fid for fid, (c, _l) in IMAGE_CAT.items() if c == cid), ''),
                        'in_test_table': counts[cid] > 0} for cid, label in CAT_ORDER],
        'note': '测试表字段管理只有 1-9、11 号标准色图片；10 号牛仔整类缺失。',
    }
    (pkg / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (pkg / 'README.md').write_text(
        '# 标准色测试表 · 全品类数据包\n\n'
        '每个品类一个 CSV；`全部品类.csv` 为合并索引。CSV 里的 `image_url` 为钉钉原图地址，'
        '需要登录态才能打开。测试表当前有 1410 条图片行，解析到 1408 条（2 条缺图片地址）。\n\n'
        '字段：`rid` 钉钉记录 ID，`manufacturer` 厂家，`fabric_name` 面料品名，`code` 色号，'
        '`color` 颜色列，`text` 原始文本，`image_url` 图片地址。\n',
        encoding='utf-8')

    import zipfile
    zpath = OUT / '标准色测试表_全品类包_20261215.zip'
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in pkg.rglob('*'):
            if p.is_file():
                z.write(p, p.relative_to(pkg))

    # 每个品类的覆盖/返回/正确/错误统计，方便直接看哪一类最需要补标准色。
    with open(DATA / 'coverage.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['品类', '测试表标准色', '下单请求', '测试表精确存在', '算法返回', '正确', '错误返回', '无结果', '覆盖率%', '返回精确率%'])
        for cid, label in CAT_ORDER:
            c = summary['categories'][cid]
            cov = round(c['found'] / c['requests'] * 100, 2) if c['requests'] else 0
            prec = round(c['correct'] / c['returned'] * 100, 2) if c['returned'] else 0
            w.writerow([label, c['test'], c['requests'], c['found'], c['returned'],
                        c['correct'], c['wrong'], c['none'], cov, prec])
        c = summary['uncategorized']
        cov = round(c['found'] / c['requests'] * 100, 2) if c['requests'] else 0
        prec = round(c['correct'] / c['returned'] * 100, 2) if c['returned'] else 0
        w.writerow([c['label'], c['test'], c['requests'], c['found'], c['returned'],
                    c['correct'], c['wrong'], c['none'], cov, prec])

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print('missing groups', len(miss_groups))


if __name__ == '__main__':
    main()
