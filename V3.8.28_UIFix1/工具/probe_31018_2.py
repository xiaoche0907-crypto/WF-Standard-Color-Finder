# -*- coding: utf-8 -*-
"""单条取证：佳润泰纺织31018棉氨-#2深蓝 为什么只拿到低置信度。"""
import json, os, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, r'E:\标准色查找器\new-chat\标准色助手\V3.8.28_UIFix1\源码')
import core

IDX = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手', 'dd_index.json')
data = json.load(open(IDX, encoding='utf-8'))
recs = data.get('records') or []
print('总记录数', len(recs), 'sheet字段样例', sorted({str(r.get('sheet')) for r in recs})[:12])

print('\n=== 佳润泰 31018 相关记录 ===')
for r in recs:
    blob = json.dumps(r, ensure_ascii=False)
    if '31018' in blob and '佳润泰' in blob:
        print({k: r.get(k) for k in ('sheet', 'maker', 'brand', 'fabric_name', 'std', 'seq', 'color', 'pic_color', 'colors', 'title', 'fname') if k in r})

line = '佳润泰纺织31018棉氨-#2深蓝'
print('\n=== 解析 ===')
reqs = core.parse_requests(line)
for q in reqs:
    print({k: getattr(q, k) for k in q.__slots__})
    print('family=', core.color_family(q.color), 'sim(深蓝,深兰)=', core.color_similarity('深蓝', '深兰'))

print('\n=== 匹配（全量，topn=6） ===')
res = core.match_requests(reqs, [], dd_recs=recs, topn=6)
for item in res:
    req = item['req']
    cands = item['cands']
    print('req color=%s fabric=%s std=%s' % (req.color, req.fabric, req.std_code))
    for s, rec in cands:
        print('  score=%-5s std=%-4s sheet=%-12s src=%-4s conf=%-8s color=%s pic=%s fname=%s' % (
            s, rec.get('std'), rec.get('sheet'), rec.get('src'), core.confidence(s),
            rec.get('color'), rec.get('pic_color'), str(rec.get('fname'))[:38]))
