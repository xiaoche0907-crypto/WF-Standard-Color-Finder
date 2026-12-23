# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core

TEXT = '''杏色-["短袖T恤:大身:彬盛纺织-BS-1255-HR28361-A/(杏色)", "休闲裤:大身:彬盛纺织-BS-1255-HR28361-A/(杏色)"]
黑色-["短袖T恤:大身:瑞利纺织-加厚S278-黑色/(黑色)", "休闲裤:大身:瑞利纺织-加厚S278-黑色/(黑色)"]
卡其色-["短袖T恤:大身:彬盛纺织-BS-1255-31/(卡其色)", "休闲裤:大身:彬盛纺织-BS-1255-31/(卡其色)"]
酒红色-["短袖T恤:大身:彬盛纺织-BS-1255-77/(酒红色)", "休闲裤:大身:彬盛纺织-BS-1255-77/(酒红色)"]
黑灰色-["短袖T恤:大身:彬盛纺织-BS-1255-70/(黑灰色)", "休闲裤:大身:彬盛纺织-BS-1255-70/(黑灰色)"]
绿色-["短袖T恤:大身:彬盛纺织-BS-1255-41/(绿色)", "休闲裤:大身:彬盛纺织-BS-1255-41/(绿色)"]
浅蓝色-["短袖T恤:大身:彬盛纺织-BS-1255-83/(浅蓝色)", "休闲裤:大身:彬盛纺织-BS-1255-83/(浅蓝色)"]
紫色-["短袖T恤:大身:彬盛纺织-BS-1255-62/(紫色)", "休闲裤:大身:彬盛纺织-BS-1255-62/(紫色)"]
深粉色-["短袖T恤:大身:彬盛纺织-BS-1255-4/(深粉色)", "休闲裤:大身:彬盛纺织-BS-1255-4/(深粉色)"]
巧克力色-["短袖T恤:大身:彬盛纺织-BS-1255-HT30441-A/(深咖色)", "休闲裤:大身:彬盛纺织-BS-1255-HT30441-A/(深咖色)"]
灰杏色-["短袖T恤:大身:彬盛纺织-BS-1255-HT30557-A/(浅花灰)", "休闲裤:大身:彬盛纺织-BS-1255-HT30557-A/(浅花灰)"]
杏色 彬盛纺织-BS-1255-HR28361-A'''

reqs = core.parse_requests(TEXT)
print('解析条数', len(reqs))
for r in reqs:
    print(' -', r.color, '| 面料', r.fabric, '| 品牌', r.brand, '| 款号', r.code, '| 色号', r.seq, '| 括号色名', r.inner)

data = core.load_cache()
if not data:
    print('重建索引...')
    recs = core.scan_share()
    core.save_cache(recs)
    data = core.load_cache()
recs = data['records']
print('索引', len(recs), '条')

res = core.match_requests(reqs, recs, topn=5)
for item in res:
    req = item['req']
    cands = item['cands']
    print(f"\n=== {req.color}  {req.code} {req.seq} ===")
    if not cands:
        print('  未找到')
    for s, rec in cands:
        lvl, _ = core.confidence(s)
        print(f"  {s:>4} [{lvl}] {rec['fname']}")
