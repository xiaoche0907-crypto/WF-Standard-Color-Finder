# -*- coding: utf-8 -*-
"""10,831 条全量回归（分片 + 可续跑）。

用法：
    python regress_shard.py dump <源码目录> <输出目录> <分片号> <分片数>
    python regress_shard.py merge <输出目录> <合并后json>
    python regress_shard.py cmp <base.json> <new.json> <报告.md>

特点：
- 每 100 条落盘一次（jsonl 追加），进程被杀也能从断点续跑；
- 分片后可用多进程并行；
- 关掉大对象累积，定期 gc。
"""
import gc
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = r'E:\标准色查找器\new-chat\标准色助手\26新品对色核查\20261215_全品类审计\data\order_requests.json'
IDX = os.path.join(os.environ['LOCALAPPDATA'], '标准色查询助手', 'dd_index.json')
FIELDS = ('color', 'target', 'fabric', 'fabric_name', 'brand', 'vendor', 'code', 'seq',
          'std_code', 'auth_std', 'wf_code', 'inner', 'raw', 'part', 'is_denim',
          'is_print', 'is_stripe', 'stripe_codes', 'strict_blank')


def log(*a):
    print(*a, flush=True)


def load_reqs():
    from types import SimpleNamespace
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


def dump(src, out_dir, shard, nshard):
    sys.path.insert(0, src)
    os.chdir(src)
    import core
    recs = json.load(open(IDX, encoding='utf-8')).get('records') or []
    reqs = load_reqs()
    os.makedirs(out_dir, exist_ok=True)
    part = os.path.join(out_dir, 'part_%02d.jsonl' % shard)
    done = set()
    if os.path.exists(part):
        for line in open(part, encoding='utf-8'):
            try:
                r = json.loads(line)
                done.add(r.get('sid') or '%05d' % r['i'])
            except Exception:
                pass
    todo = [(i, r) for i, r in enumerate(reqs) if i % nshard == shard and ('%05d' % i) not in done]
    log('shard %d/%d todo %d (have %d)' % (shard, nshard, len(todo), len(done)))
    t0 = time.time()
    buf = []
    BATCH = 12
    with open(part, 'a', encoding='utf-8') as f:
        for start in range(0, len(todo), BATCH):
            chunk = todo[start:start + BATCH]
            reqs_b = [r for _, r in chunk]
            try:
                # 批量送入：core 内部的候选池、分组文本只构建一次，比逐条快一个数量级
                res = core.match_requests(reqs_b, [], dd_recs=recs, topn=3)
            except Exception as exc:
                res = []
            # 用 id(req) 对齐结果，避免引擎内部过滤导致错位或丢行
            by = {}
            for x in (res or []):
                if isinstance(x, dict) and x.get('req') is not None:
                    by[id(x['req'])] = x
            for (i, req) in chunk:
                item = by.get(id(req))
                if item is None:
                    try:
                        one = core.match_requests([req], [], dd_recs=recs, topn=3)
                        item = one[0] if one else {'cands': []}
                    except Exception:
                        item = {'cands': []}
                try:
                    cands = (item or {}).get('cands') or []
                    top = cands[0][1] if cands else None
                    row = {'i': i,
                           'raw': getattr(req, 'raw', ''),
                           'n': len(cands),
                           'score': int(cands[0][0]) if cands else 0,
                           'sheet': str(top.get('sheet') or '') if top else '',
                           'fname': str(top.get('fname') or '') if top else '',
                           'color': str(top.get('color') or '') if top else '',
                           'std': str(top.get('std') or '') if top else '',
                           'sid': '%05d' % i}
                except Exception as exc:
                    row = {'i': i, 'raw': getattr(req, 'raw', ''), 'error': str(exc)[:160],
                           'sid': '%05d' % i}
                buf.append(row)
            if len(buf) >= 60:
                for r in buf:
                    f.write(json.dumps(r, ensure_ascii=False) + '\n')
                f.flush()
                buf = []
                gc.collect()
            done_n = start + len(chunk)
            if done_n % 240 < BATCH:
                log('  %d/%d %.0fs' % (done_n, len(todo), time.time() - t0))
        for r in buf:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    log('shard %d done %.0fs' % (shard, time.time() - t0))


def merge(out_dir, out_json):
    rows = {}
    for name in sorted(os.listdir(out_dir)):
        if not name.startswith('part_') or not name.endswith('.jsonl'):
            continue
        for line in open(os.path.join(out_dir, name), encoding='utf-8'):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            rows[r.get('sid') or r.get('raw', '')] = r
    data = list(rows.values())
    json.dump({'rows': data}, open(out_json, 'w', encoding='utf-8'), ensure_ascii=False)
    log('merged', len(data), '->', out_json)


def cmp(base_path, new_path, out_md):
    b = {r.get('sid') or r.get('raw'): r for r in json.load(open(base_path, encoding='utf-8'))['rows']}
    n = {r.get('sid') or r.get('raw'): r for r in json.load(open(new_path, encoding='utf-8'))['rows']}
    keys = [k for k in b if k in n]
    same = gain = lost = change = 0
    rows = []
    for k in keys:
        x, y = b[k], n[k]
        bx = (x.get('sheet'), x.get('fname'), x.get('score'), x.get('n'))
        ny = (y.get('sheet'), y.get('fname'), y.get('score'), y.get('n'))
        if bx == ny:
            same += 1
            continue
        if (x.get('n') or 0) == 0 and (y.get('n') or 0) > 0:
            gain += 1
        elif (x.get('n') or 0) > 0 and (y.get('n') or 0) == 0:
            lost += 1
        else:
            change += 1
        rows.append((k, x, y))
    lines = ['# V3.8.28 UI Fix 3 · 10,831 条全量回归对比', '',
             '- 样本：下单表 1,284 行解析出的 %d 条颜色请求' % len(keys),
             '- 未变：%d 条' % same,
             '- 新增命中（原无结果→有结果）：%d 条' % gain,
             '- 结果丢失（原有结果→0 候选）：%d 条' % lost,
             '- top1 变化：%d 条' % change, '',
             '| 色单 | 原 top1 | 分 | 现 top1 | 分 | 类型 |',
             '| --- | --- | --- | --- | --- | --- |']
    for k, x, y in rows[:500]:
        kind = '新增命中' if (x.get('n') or 0) == 0 and (y.get('n') or 0) > 0 else (
            '**丢失**' if (x.get('n') or 0) > 0 and (y.get('n') or 0) == 0 else 'top1 变化')
        lines.append('| %s | %s | %s | %s | %s | %s |' % (
            (k or '')[:70].replace('|', '/'),
            (x.get('fname') or '—')[:32], x.get('score', 0),
            (y.get('fname') or '—')[:32], y.get('score', 0), kind))
    if len(rows) > 500:
        lines.append('')
        lines.append('（其余 %d 条见 JSON）' % (len(rows) - 500))
    open(out_md, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    log('same', same, 'gain', gain, 'lost', lost, 'change', change)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'dump':
        dump(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
    elif cmd == 'merge':
        merge(sys.argv[2], sys.argv[3])
    else:
        cmp(sys.argv[2], sys.argv[3], sys.argv[4])
