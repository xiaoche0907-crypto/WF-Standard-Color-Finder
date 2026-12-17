# -*- coding: utf-8 -*-
"""输出某一版 core.py 在固定快照上的逐请求候选结果。

用法：
  python engine_snapshot.py --source-dir <源码目录> --out <jsonl>

不读钉钉、不写共享盘，只读固定快照。
"""
import argparse
import collections
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAP = ROOT / '26新品对色核查' / '20261215_全品类审计' / 'data'


def load_audit(core):
    path = ROOT / '测试' / '全品类准确度审计.py'
    spec = importlib.util.spec_from_file_location('wf_snapshot_audit', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def same_code_color_mismatch(core, rec, req):
    if not rec or rec.get('src') != 'dd':
        return False
    if core.is_test_table_standard(rec, req):
        return False
    std = (getattr(req, 'std_code', '') or getattr(req, 'seq', '') or '').strip()
    if not std or not core.std_code_in_rec(rec, std, include_text=False):
        return False
    colors = ([rec.get('color')] if rec.get('color') else []) + \
             list(rec.get('colors') or []) + \
             ([rec.get('pic_color')] if rec.get('pic_color') else [])
    target = getattr(req, 'target', '')
    if not target or not colors:
        return False
    score = max(core.color_similarity(target, c) for c in colors if c)
    return score < 95


def auto_selected(core, item, req):
    cands = item.get('cands') or []
    if not cands:
        return False
    top = cands[0][1]
    return (len(cands) == 1 or cands[0][0] >= 150) and not same_code_color_mismatch(core, top, req)


def rec_dict(rec):
    return {
        'rid': rec.get('rid') or '',
        'code': rec.get('code') or '',
        'fabric_name': rec.get('fabric_name') or rec.get('fabric') or '',
        'color': rec.get('color') or '',
        'color2': rec.get('color2') or '',
        'brand': rec.get('brand') or '',
        'vendor': rec.get('vendor') or '',
        'cat': rec.get('cat') or '',
        'fname': rec.get('fname') or '',
        'folder': rec.get('folder') or '',
        'src': rec.get('src') or '',
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source-dir', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    sys.path.insert(0, str(Path(args.source_dir).resolve()))
    import core  # noqa: E402
    audit = load_audit(core)

    test_raw = json.loads((SNAP / 'test_records.json').read_text(encoding='utf-8'))
    order_raw = json.loads((SNAP / 'order_requests.json').read_text(encoding='utf-8'))
    test = test_raw['records'] if isinstance(test_raw, dict) else test_raw
    reqs = order_raw['requests'] if isinstance(order_raw, dict) else order_raw
    for rec in test:
        rec['sheet'] = '测试表 · 全品类'
        rec['is_std'] = True
        rec['src'] = 'dd'
        rec['fname'] = rec.get('fname') or ''
        rec['folder'] = rec.get('folder') or ''
        rec['sku'] = rec.get('sku') or ''
        rec['fabric'] = rec.get('fabric_name') or rec.get('fabric_note') or ''
        rec['colors'] = [rec['color']] if rec.get('color') else []
    core.heal_test_fields(test)
    core.prepare_fabric_aliases(test)

    by_cat = collections.defaultdict(list)
    for i, req in enumerate(reqs):
        by_cat[req.get('cat') or ''].append((i, req))

    out = open(args.out, 'w', encoding='utf-8')
    try:
        for cat, items in sorted(by_cat.items()):
            pool = [rec for rec in test if rec['cat'] == cat] if cat else test
            req_objs = []
            for i, x in items:
                r = core.Request(x['color'], x['fabric'], x['raw'], x['raw'])
                r.code = x.get('code') or ''
                r.seq = x.get('seq') or ''
                r.std_code = x.get('std_code') or ''
                r.brand = audit.effective_brand(x) or ''
                r.vendor = x.get('vendor') or ''
                req_objs.append((i, r))
            results = core.match_requests([r for _i, r in req_objs], [], dd_recs=pool)
            for (i, r), item in zip(req_objs, results):
                cands = item.get('cands') or []
                row = {
                    'i': i,
                    'cat': cat,
                    'raw': reqs[i].get('raw') or '',
                    'auto': auto_selected(core, item, r),
                    'cand': [
                        {'rank': n + 1, 'score': round(float(c[0]), 6),
                         **rec_dict(c[1])}
                        for n, c in enumerate(cands)
                    ],
                }
                out.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')
    finally:
        out.close()
    print(args.out)


if __name__ == '__main__':
    main()
