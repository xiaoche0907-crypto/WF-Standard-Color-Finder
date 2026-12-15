# -*- coding: utf-8 -*-
"""未命中标准色诊断 v2：加分「解析冲突真伪」判定。"""
import collections
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手")
sys.path.insert(0, str(ROOT / "源码"))
import core  # noqa: E402
import dd  # noqa: E402

spec = importlib.util.spec_from_file_location("reg", ROOT / "测试/全品表_递归回归.py")
reg = importlib.util.module_from_spec(spec); spec.loader.exec_module(reg)
rows = reg.fetch_rows("YndMj49yWjwmYDwjUMXlmlnlV3pmz5aA", "CwyDtSa", dd.read_cookies())
allrows = json.loads((Path.home() / "AppData/Local/标准色查询助手/dd_index.json").read_text(encoding="utf-8"))["records"]
bycat = collections.defaultdict(list)
for row in rows:
    cat = reg.text(row, "pf493z0"); raw = reg.text(row, "5fXHM6l")
    if cat in reg.CATS and raw:
        for req in core.parse_requests(raw):
            bycat[cat].append(req)

idx = {}
for sheet in set(reg.CATS.values()):
    pool = [r for r in allrows if r.get("sheet") == sheet]
    struct = collections.defaultdict(list)
    for r in pool:
        for v in [r.get("std_code"), r.get("code")] + list(r.get("codes") or []):
            c = core.norm_code(v)
            if c: struct[c].append(r)
    idx[sheet] = (pool, struct)

def color_ok(rec, req):
    colors = ([rec.get("color")] if rec.get("color") else []) + list(rec.get("colors") or []) + ([rec.get("pic_color")] if rec.get("pic_color") else [])
    return max([core.color_similarity(req.target, c) for c in colors if c] or [0]) >= 95

def fabric_has(rec, code):
    c = core.norm_code(code)
    if not c: return False
    return c in core.norm_code(" ".join(str(rec.get(k) or "") for k in ("fabric", "text", "fname", "folder")))

stats = collections.Counter(); samples = collections.defaultdict(list)
for cat, reqs in bycat.items():
    sheet = reg.CATS[cat]; pool, struct = idx[sheet]
    for req in reqs:
        std = core.norm_code(req.std_code); seq = core.norm_code(req.seq)
        if not std and not seq: continue
        want = [r for r in pool if r.get("is_std") and any(core.norm_code(x) in (std, seq) for x in [r.get("std_code"), r.get("code")] + list(r.get("codes") or [])) and color_ok(r, req)]
        if want: stats["has_expected"] += 1; continue
        stats["no_expected"] += 1
        explicit = core.extract_wf_color_code(req.fabric)
        if explicit and re.search(r"[A-Za-z]", explicit) and re.search(r"\d", explicit) and std and core.norm_code(explicit) != std:
            stats["parser_conflict"] += 1
            ex = core.norm_code(explicit)
            std_struct = bool(struct.get(std)); std_fab = any(fabric_has(r, req.std_code) for r in pool)
            ex_struct = bool(struct.get(ex)); ex_fab = any(fabric_has(r, explicit) for r in pool)
            if re.fullmatch(r"[A-Za-z]", req.std_code or ""):
                key = "single_letter"
            elif re.search(r"[\u4e00-\u9fff]", req.std_code or ""):
                key = "chinese_std"
            elif not std_struct and not std_fab and (ex_struct or ex_fab):
                key = "parse_not_in_table"
            elif std_struct or std_fab:
                key = "parse_in_table"
            else:
                key = "both_absent"
            stats["pc_" + key] += 1
            if len(samples["pc_" + key]) < 6:
                samples["pc_" + key].append((req.std_code, req.seq, explicit, req.code, req.fabric[:120]))
            continue
        sh = []
        for c in (std, seq): sh += struct.get(c, [])
        fh = [r for r in pool if fabric_has(r, req.std_code) or fabric_has(r, req.seq)]
        if sh:
            sh_color = [r for r in sh if color_ok(r, req)]
            if sh_color:
                if any(r.get("is_std") for r in sh_color): stats["std_color_ok_but_miss"] += 1
                else:
                    stats["table_record_unmarked_std"] += 1
                    if len(samples["unmarked_std"]) < 6: samples["unmarked_std"].append((req.std_code, req.color, sh_color[0].get("code"), sh_color[0].get("std_code"), sh_color[0].get("fname")))
            else:
                stats["struct_hit_color_mismatch"] += 1
                if len(samples["color_mismatch"]) < 6: samples["color_mismatch"].append((req.std_code, req.color, [(r.get("color"), r.get("pic_color")) for r in sh[:3]]))
        elif fh:
            fh_color = [r for r in fh if color_ok(r, req)]
            if fh_color and any(r.get("is_std") for r in fh_color):
                stats["fabric_only_std"] += 1
            elif fh_color:
                stats["table_record_unmarked_std"] += 1
                if len(samples["unmarked_std"]) < 6: samples["unmarked_std"].append((req.std_code, req.color, fh_color[0].get("code"), fh_color[0].get("std_code"), fh_color[0].get("fname")))
            else:
                stats["fabric_hit_color_mismatch"] += 1
        else:
            color_only = [r for r in pool if color_ok(r, req)]
            if color_only:
                stats["table_no_code_color_only"] += 1
            else:
                stats["table_no_record"] += 1
                if len(samples["no_record"]) < 6: samples["no_record"].append((req.std_code, req.color, req.fabric[:120]))

result = {"stats": dict(stats), "samples": {k: v[:6] for k, v in samples.items()}}
(ROOT / "未命中诊断_v72.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(result, ensure_ascii=False, indent=2))
