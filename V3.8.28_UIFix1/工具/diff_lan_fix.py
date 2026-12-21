# -*- coding: utf-8 -*-
"""改前/改后比对：兰→蓝 归一化只应让含「兰」的色单变准，其他行不得变动。

用法：
  python diff_lan_fix.py dump <源码目录> <输出json>
  python diff_lan_fix.py cmp <before.json> <after.json>
"""
import json, os, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

IDX = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手', 'dd_index.json')

LINES = [
    # 现场反馈的 8 行
    '佳润泰纺织31018棉氨-#6活性黑',
    '佳润泰纺织31018棉氨-#10花灰',
    '佳润泰纺织31018棉氨-#8白色',
    '佳润泰纺织31018棉氨-#7蓝色',
    '佳润泰纺织31018棉氨-#9浅黄色',
    '佳润泰纺织31018棉氨-#1粉色',
    '佳润泰纺织31018棉氨-#2深蓝',
    '佳润泰纺织31018棉氨-3#焦糖色',
    # 兰/蓝 混写补充样本（真实车间写法）
    '佳润泰纺织31018棉氨-2#深兰',
    '佳润泰纺织31018棉氨-19#彩兰',
    '佳润泰纺织31018棉氨-11#深棕',
    '宏兴布行HX6002-30#浅兰',
    '盛氏布行SD2503-147#藏兰',
    '杰盛毛纱2/28S高弹包芯纱-E846#盛天兰',
    '杰盛毛纱2/28S高弹包芯纱-E641#淡兰',
]

def dump(src, out):
    sys.path.insert(0, src)
    import core
    recs = json.load(open(IDX, encoding='utf-8')).get('records') or []
    reqs = core.parse_requests('\n'.join(LINES))
    res = core.match_requests(reqs, [], dd_recs=recs, topn=4)
    rows = []
    for item in res:
        req = item['req']
        cands = []
        for s, rec in item['cands']:
            cands.append({
                'score': s, 'std': str(rec.get('std') or ''), 'sheet': rec.get('sheet'),
                'src': rec.get('src'), 'color': rec.get('color'), 'fname': rec.get('fname'),
                'conf': core.confidence(s)[0],
            })
        rows.append({'raw': req.raw, 'color': req.color, 'std_code': req.std_code, 'cands': cands})
    json.dump({'src': src, 'rows': rows}, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('dumped', out, len(rows))

def cmp(a, b):
    A = json.load(open(a, encoding='utf-8'))['rows']
    B = json.load(open(b, encoding='utf-8'))['rows']
    changed = same = 0
    for x, y in zip(A, B):
        t1 = x['cands'][0] if x['cands'] else None
        t2 = y['cands'][0] if y['cands'] else None
        k1 = (t1 or {}).get('std'), (t1 or {}).get('sheet'), (t1 or {}).get('score'), (t1 or {}).get('conf'), len(x['cands'])
        k2 = (t2 or {}).get('std'), (t2 or {}).get('sheet'), (t2 or {}).get('score'), (t2 or {}).get('conf'), len(y['cands'])
        if k1 == k2:
            same += 1
            continue
        changed += 1
        print('--- 变化:', x['raw'])
        print('    改前', k1, (t1 or {}).get('color'))
        print('    改后', k2, (t2 or {}).get('color'))
    print('\n共 %d 行：未变 %d，变化 %d' % (len(A), same, changed))

if __name__ == '__main__':
    if sys.argv[1] == 'dump':
        dump(sys.argv[2], sys.argv[3])
    else:
        cmp(sys.argv[2], sys.argv[3])
