# -*- coding: utf-8 -*-
"""V3.8.28 原版基准实跑（唯一匹配基准）。

要点：
- 只加载 `E:\\标准色查找器\\baseline_v3.8.28_src\\源码`（= 提交 d044e14，与 V3.8.28 EXE 打包源码逐行一致）；
- 数据走生产目录 %LOCALAPPDATA%\\标准色查询助手（V3.8.28 EXE 实际读取的索引 11,714 条）；
- 直接用 app_qt.search_dd_test_first（V3.8.28 的 SearchThread 内部就是它）；
- 自动勾选判据用 V3.8.28 自己的 app_qt_v2.same_code_color_mismatch，不用新代码复刻；
- 分批 + 断点续跑，结果逐批追加到 CSV。

用法：python -u V4.1/audit/v3828_baseline_run.py [--limit N] [--batch 500]
"""
import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

BASE_SRC = r'E:\标准色查找器\baseline_v3.8.28_src\源码'
ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / 'V4.0' / 'data' / 'baseline_cases_all.csv'
OUT_CSV = ROOT / 'V4.1' / 'audit' / 'v3828_baseline_records.csv'
OUT_JSON = ROOT / 'V4.1' / 'audit' / 'v3828_baseline_summary.json'

if not os.path.isdir(BASE_SRC):
    raise SystemExit('基线源码缺失：' + BASE_SRC)
sys.path.insert(0, BASE_SRC)

import core            # noqa: E402  基线版
import dd              # noqa: E402  基线版
import app_qt          # noqa: E402  基线版
import app_qt_v2       # noqa: E402  基线版（只为拿 auto 判据）

assert Path(core.__file__).parent == Path(BASE_SRC), core.__file__
assert Path(app_qt.__file__).parent == Path(BASE_SRC), app_qt.__file__
assert Path(dd.__file__).parent == Path(BASE_SRC), dd.__file__

FIELDS = ['i', 'color', 'fabric', 'brand', 'std_code', 'n_cands', 'top_rid', 'top_score',
          'auto', 'rids', 'scores']


def build_req(c):
    q = core.Request(c.get('color', ''), c.get('fabric', ''), '', c.get('raw', ''))
    if c.get('brand'):
        q.brand = c['brand']
        q.vendor = c['brand']
    if c.get('code'):
        q.code = c['code']
    if c.get('std_code'):
        q.std_code = c['std_code']
    return q


def auto_of(item, req):
    cands = item.get('cands') or []
    if not cands:
        return False
    if len(cands) == 1 or (cands[0][0] or 0) >= 150:
        return not app_qt_v2.same_code_color_mismatch(cands[0][1], req)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--batch', type=int, default=500)
    ap.add_argument('--start', type=int, default=0, help='起始下标（含），用于分段并行')
    ap.add_argument('--end', type=int, default=0, help='结束下标（不含），0 表示到末尾')
    ap.add_argument('--out', default=str(OUT_CSV), help='输出 CSV 路径')
    args = ap.parse_args()
    out_csv = Path(args.out)

    cases = list(csv.DictReader(open(CASES, encoding='utf-8-sig')))
    if args.limit:
        cases = cases[:args.limit]
    if args.end:
        cases = cases[args.start:args.end]
    else:
        cases = cases[args.start:]

    done = {}
    if out_csv.exists():
        for r in csv.DictReader(open(out_csv, encoding='utf-8-sig')):
            done[int(r['i'])] = r
        print('断点续跑：已有 %d 条' % len(done), flush=True)

    recs = list((dd.load_index() or {}).get('records') or [])
    print('基线索引 %d 条 | 请求 %d 条 | 基线源码 %s' % (len(recs), len(cases), BASE_SRC), flush=True)

    base_i = args.start
    mode = 'a' if out_csv.exists() else 'w'
    f = open(out_csv, mode, encoding='utf-8-sig', newline='')
    w = csv.DictWriter(f, fieldnames=FIELDS)
    if mode == 'w':
        w.writeheader()
        f.flush()

    t_all = time.perf_counter()
    n_new = 0
    for s in range(0, len(cases), args.batch):
        chunk = cases[s:s + args.batch]
        idxs = [base_i + s + k for k in range(len(chunk))]
        todo = [(i, c) for i, c in zip(idxs, chunk) if i not in done]
        if not todo:
            continue
        reqs = [build_req(c) for _, c in todo]
        t0 = time.perf_counter()
        out = app_qt.search_dd_test_first(reqs, [], recs)
        dt = time.perf_counter() - t0
        for (i, c), req, item in zip(todo, reqs, out):
            cands = item.get('cands') or []
            row = {
                'i': i,
                'color': c.get('color', ''),
                'fabric': c.get('fabric', ''),
                'brand': c.get('brand', ''),
                'std_code': c.get('std_code', ''),
                'n_cands': len(cands),
                'top_rid': cands[0][1].get('rid') if cands else '',
                'top_score': cands[0][0] if cands else '',
                'auto': int(bool(auto_of(item, req))),
                'rids': '|'.join(str(r.get('rid')) for _, r in cands),
                'scores': '|'.join('%.2f' % (sc or 0) for sc, _ in cands),
            }
            w.writerow(row)
            n_new += 1
        f.flush()
        print('批 %d-%d | %.1f ms/条 | 新增 %d' % (s, s + len(todo) - 1,
                                                dt * 1000 / max(1, len(todo)), n_new), flush=True)
    f.close()

    rows = list(csv.DictReader(open(out_csv, encoding='utf-8-sig')))
    auto_n = sum(int(r['auto']) for r in rows)
    has_n = sum(1 for r in rows if int(r['n_cands']) > 0)
    summary = {
        'baseline_commit': 'd044e14',
        'baseline_src': BASE_SRC,
        'app_dir': core.APP_DIR,
        'index_records': len(recs),
        'requests': len(rows),
        'has_candidates': has_n,
        'auto_checked': auto_n,
        'auto_rate': round(auto_n / max(1, len(rows)), 4),
        'elapsed_sec': round(time.perf_counter() - t_all, 1),
        'out': str(out_csv),
    }
    out_json = OUT_JSON if out_csv == OUT_CSV else out_csv.with_suffix('.summary.json')
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print('完成：', json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()