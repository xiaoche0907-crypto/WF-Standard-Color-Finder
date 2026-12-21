# -*- coding: utf-8 -*-
"""10,831 条下单色单全量回归：对指定源码目录跑一遍，落逐条结果。

用法：
    python regress_10831.py dump <源码目录> out.json
    python regress_10831.py cmp  base.json new.json report.md
"""
import io
import json
import os
import sys
import time
from types import SimpleNamespace

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

DATA = r'E:\标准色查找器\new-chat\标准色助手\26新品对色核查\20261215_全品类审计\data\order_requests.json'
IDX = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手', 'dd_index.json')
FIELDS = ('color', 'target', 'fabric', 'fabric_name', 'brand', 'vendor', 'code', 'seq',
          'std_code', 'auth_std', 'wf_code', 'inner', 'raw', 'part', 'is_denim',
          'is_print', 'is_stripe', 'stripe_codes', 'strict_blank')


def load_reqs():
    raw = json.load(open(DATA, encoding='utf-8'))['requests']
    out = []
    for r in raw:
        kw = {k: r.get(k) for k in FIELDS if k in r}
        for k in ('is_denim', 'is_print', 'is_stripe', 'strict_blank'):
            kw.setdefault(k, False)
        kw.setdefault('stripe_codes', [])
        kw.setdefault('part', '')
        out.append(SimpleNamespace(**kw))
    return out


def dump(src, out_path):
    sys.path.insert(0, src)
    os.chdir(src)
    import core
    recs = json.load(open(IDX, encoding='utf-8')).get('records') or []
    reqs = load_reqs()
    print('requests', len(reqs), 'records', len(recs))
    rows = []
    t0 = time.time()
    for i, req in enumerate(reqs):
        try:
            res = core.match_requests([req], [], dd_recs=recs, topn=3)
            item = res[0] if res else {'cands': []}
            cands = item.get('cands') or []
            top = cands[0][1] if cands else None
            rows.append({
                'i': i,
                'raw': req.raw,
                'n': len(cands),
                'score': int(cands[0][0]) if cands else 0,
                'sheet': str(top.get('sheet') or '') if top else '',
                'fname': str(top.get('fname') or '') if top else '',
                'color': str(top.get('color') or '') if top else '',
                'std': str(top.get('std') or '') if top else '',
            })
        except Exception as exc:
            rows.append({'i': i, 'raw': getattr(req, 'raw', ''), 'error': str(exc)[:120]})
        if (i + 1) % 500 == 0:
            print('  %d/%d  %.1fs' % (i + 1, len(reqs), time.time() - t0), flush=True)
    json.dump({'src': src, 'rows': rows}, open(out_path, 'w', encoding='utf-8'),
              ensure_ascii=False)
    print('dumped', out_path, len(rows), '%.1fs' % (time.time() - t0))


def cmp(base_path, new_path, out_md):
    b = json.load(open(base_path, encoding='utf-8'))['rows']
    n = json.load(open(new_path, encoding='utf-8'))['rows']
    same = diff = lost = 0
    changes = []
    for x, y in zip(b, n):
        if (x.get('sheet'), x.get('fname'), x.get('score'), x.get('n')) == \
           (y.get('sheet'), y.get('fname'), y.get('score'), y.get('n')):
            same += 1
            continue
        diff += 1
        if (x.get('n') or 0) > 0 and (y.get('n') or 0) == 0:
            lost += 1
        changes.append((x, y))
    lines = ['# V3.8.28 UI Fix 3 · 10,831 条全量回归对比', '',
             f'- 样本：{len(b)} 条（下单表 1,284 行解析出的颜色请求）',
             f'- 未变：{same} 条',
             f'- 变化：{diff} 条（其中「原本有结果→现在 0 候选」：{lost} 条）', '',
             '| # | 色单 | 原 top1 | 分 | 现 top1 | 分 | 判断 |', '| --- | --- | --- | --- | --- | --- | --- |']
    for x, y in changes[:400]:
        flag = '**丢失**' if (x.get('n') or 0) > 0 and (y.get('n') or 0) == 0 else (
            '新增命中' if (x.get('n') or 0) == 0 and (y.get('n') or 0) > 0 else '结果变化')
        lines.append('| %d | %s | %s | %s | %s | %s | %s |' % (
            x.get('i', 0),
            (x.get('raw') or '')[:70].replace('|', '/'),
            (x.get('fname') or '—')[:34], x.get('score', 0),
            (y.get('fname') or '—')[:34], y.get('score', 0), flag))
    if len(changes) > 400:
        lines.append('')
        lines.append(f'（其余 {len(changes) - 400} 条见 JSON）')
    open(out_md, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('same', same, 'diff', diff, 'lost', lost, '->', out_md)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'dump':
        dump(sys.argv[2], sys.argv[3])
    else:
        cmp(sys.argv[2], sys.argv[3], sys.argv[4])
