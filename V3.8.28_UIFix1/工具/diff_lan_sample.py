# -*- coding: utf-8 -*-
"""抽样回归：用历史真实色单（miss_review）比对 基线引擎 vs 兰蓝修复引擎。
  python diff_lan_sample.py dump <源码目录> <输出json> [样本数]
  python diff_lan_sample.py cmp <before.json> <after.json>
"""
import json, os, sys, io, random
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
IDX = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手', 'dd_index.json')
MISS = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手', 'miss_review.json')


CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_sample_lines.json')


def corpus(limit=300):
    """固定样本：第一次生成后落盘，后续复用，避免 miss_review 增长导致样本漂移。"""
    if os.path.exists(CACHE):
        lines = json.load(open(CACHE, encoding='utf-8'))
        if isinstance(lines, list) and lines:
            return lines[:limit]
    ev = json.load(open(MISS, encoding='utf-8'))['events']
    uniq, seen = [], set()
    for e in ev:
        r = ((e.get('snap') or {}).get('raw') or '').strip()
        if r and r not in seen:
            seen.add(r)
            uniq.append(r)
    lan = [r for r in uniq if '兰' in r]
    rest = [r for r in uniq if '兰' not in r and ' [' not in r and not r.startswith('[')]
    random.seed(20261221)
    rest = random.sample(rest, min(len(rest), max(0, limit - len(lan))))
    lines = lan + rest
    json.dump(lines, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return lines[:limit]


def dump(src, out, limit=300):
    sys.path.insert(0, src)
    import core
    recs = json.load(open(IDX, encoding='utf-8')).get('records') or []
    lines = corpus(limit)
    rows = []
    for i, raw in enumerate(lines):
        try:
            reqs = core.parse_requests(raw)
            if not reqs:
                continue
            r = reqs[0]
            res = core.match_requests([r], [], dd_recs=recs, topn=3)
            cands = res[0]['cands'] if res else []
            top = cands[0] if cands else None
            rows.append({
                'raw': raw,
                'color': r.color, 'code': r.code, 'std_code': r.std_code,
                'has_lan': '兰' in raw,
                'top': None if not top else {
                    'score': top[0], 'sheet': top[1].get('sheet'), 'src': top[1].get('src'),
                    'color': top[1].get('color'), 'std': str(top[1].get('std') or ''),
                    'conf': core.confidence(top[0])[0]},
                'n': len(cands),
            })
        except Exception as exc:
            rows.append({'raw': raw, 'error': repr(exc), 'has_lan': '兰' in raw})
        if (i + 1) % 50 == 0:
            print('  ...', i + 1, flush=True)
    json.dump({'src': src, 'rows': rows}, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('dumped', out, len(rows))


def cmp(a, b):
    A = json.load(open(a, encoding='utf-8'))['rows']
    B = json.load(open(b, encoding='utf-8'))['rows']
    same = 0
    changes = []
    for x, y in zip(A, B):
        t1, t2 = x.get('top'), y.get('top')
        k1 = (t1 or {}).get('sheet'), (t1 or {}).get('score'), (t1 or {}).get('conf'), x.get('n')
        k2 = (t2 or {}).get('sheet'), (t2 or {}).get('score'), (t2 or {}).get('conf'), y.get('n')
        if k1 == k2:
            same += 1
        else:
            changes.append((x, y, k1, k2))
    print('样本 %d：未变 %d，变化 %d' % (len(A), same, len(changes)))
    lan_changed = sum(1 for c in changes if c[0]['has_lan'])
    print('变化中含「兰」的行：%d；不含「兰」的行：%d' % (lan_changed, len(changes) - lan_changed))
    for x, y, k1, k2 in changes[:40]:
        print('---', x['raw'][:90])
        print('   改前', k1)
        print('   改后', k2)


if __name__ == '__main__':
    if sys.argv[1] == 'dump':
        dump(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 300)
    else:
        cmp(sys.argv[2], sys.argv[3])
