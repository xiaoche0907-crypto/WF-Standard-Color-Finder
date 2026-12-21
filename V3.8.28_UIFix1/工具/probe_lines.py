# -*- coding: utf-8 -*-
"""打印指定色单在指定引擎下的 topN 细节。用法：python probe_lines.py <源码目录> "<色单行>" ..."""
import json, os, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
src = sys.argv[1]
sys.path.insert(0, src)
import core
IDX = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手', 'dd_index.json')
recs = json.load(open(IDX, encoding='utf-8')).get('records') or []
for raw in sys.argv[2:]:
    reqs = core.parse_requests(raw)
    if not reqs:
        print('解析失败:', raw[:60]); continue
    res = core.match_requests([reqs[0]], [], dd_recs=recs, topn=4)
    print('===', raw[:80])
    print('  color=%s code=%s std=%s' % (reqs[0].color, reqs[0].code, reqs[0].std_code))
    for item in res:
        for s, rec in item['cands']:
            print('  %-5s %-9s sheet=%-14s maker=%-10s 品名=%-10s 色名=%-8s std=%-6s src=%s' % (
                s, core.confidence(s)[0], rec.get('sheet'), core.record_maker(rec),
                core.record_fabric_name(rec), rec.get('color'), rec.get('std'), rec.get('src')))
