# -*- coding: utf-8 -*-
"""全品表递归回归：读取钉钉全品表 CwyDtSa，按正式分表的标准色做首选准确率测试。

用法：
  python 全品表_递归回归.py
  python 全品表_递归回归.py --node YndMj49yWjwmYDwjUMXlmlnlV3pmz5aA --sheet CwyDtSa
"""
import argparse
import collections
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "源码"))
import core  # noqa: E402
import dd  # noqa: E402

CATS = {
    "世博绒": "1-世博绒&卫衣料",
    "大卫衣": "1-世博绒&卫衣料",
    "锦高弹": "2-锦高弹",
    "彩棉拉架": "3-彩棉拉架",
    "彩棉小卫衣": "3-彩棉拉架",
    "坑条": "4-坑条",
    "羊毛拉架坑条": "4-坑条",
    "羊毛拉架磨毛": "5-羊毛拉架",
    "日本棉": "6-日本棉&棉氨&锦棉",
    "棉拉架": "6-日本棉&棉氨&锦棉",
    "棉氨平纹": "6-日本棉&棉氨&锦棉",
    "包芯纱": "7-云感绒&包芯纱",
    "膨体腈棉": "7-云感绒&包芯纱",
    "云感绒": "7-云感绒&包芯纱",
    "仿牛绒": "7-云感绒&包芯纱",
    "锦棉罗马": "8-涤罗马&锦棉罗马",
    "涤罗马": "8-涤罗马&锦棉罗马",
    "仿莫代尔": "9-莫代尔",
    "1*1仿莫代尔": "9-莫代尔",
    "莫代尔空气层": "9-莫代尔",
    "牛仔": "10-牛仔",
    "皮革": "11-皮革&针织印花&雪纺",
    "网布植绒": "11-皮革&针织印花&雪纺",
    "针织间条": "11-皮革&针织印花&雪纺",
}


def fetch_rows(node, sheet, cookies):
    """全品表属于另一个文档节点，不能复用 dd 的旧 DOC_NODE。"""
    def get(path):
        req = urllib.request.Request("https://alidocs.dingtalk.com" + path)
        req.add_header("A-DENTRY-UUID", node)
        req.add_header("Referer", f"https://alidocs.dingtalk.com/i/nodes/{node}")
        req.add_header("User-Agent", "Mozilla/5.0")
        req.add_header("Cookie", cookies)
        return json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))

    preset = get("/nt/api/docs/preset?version=0")
    version = (preset.get("data") or {}).get("sheetPreset", {}).get("latestVersion") or 0
    data = get(f"/nt/api/sheets/{sheet}/records?version={version}&limit=2001")
    return dd.parse_records((data.get("data") or {}).get("records") or "")


def text(row, field):
    return (row.get("cells", {}).get(field, ("", []))[0] or "").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default="YndMj49yWjwmYDwjUMXlmlnlV3pmz5aA")
    ap.add_argument("--sheet", default="CwyDtSa")
    ap.add_argument("--out", default=str(ROOT / "全品表_回归结果_v68.json"))
    args = ap.parse_args()

    rows = fetch_rows(args.node, args.sheet, dd.read_cookies())
    allrows = json.loads((Path.home() / "AppData/Local/标准色查询助手/dd_index.json")
                         .read_text(encoding="utf-8"))["records"]

    bycat = collections.defaultdict(list)
    for row in rows:
        cat = text(row, "pf493z0")
        raw = text(row, "5fXHM6l")
        if cat not in CATS or not raw:
            continue
        for req in core.parse_requests(raw):
            bycat[cat].append(req)

    def code_match(rec, req):
        vals = [rec.get("std_code"), rec.get("code")] + list(rec.get("codes") or [])
        for wanted in (req.std_code, req.seq):
            wanted = core.norm_code(wanted).replace("#", "")
            if not wanted:
                continue
            for val in vals:
                if core.norm_code(val).replace("#", "") == wanted:
                    return True
        return False

    def color_ok(rec, req):
        colors = ([rec.get("color")] if rec.get("color") else []) + \
                  list(rec.get("colors") or []) + \
                  ([rec.get("pic_color")] if rec.get("pic_color") else [])
        return max([core.color_similarity(req.target, c) for c in colors if c] or [0]) >= 95

    def valid_expected(rec, req):
        # EZls553 这类记录 code=2024 是年份，不是色号；不能当标准色基准
        if str(rec.get("code") or "").isdigit() and 1900 <= int(rec["code"]) <= 2100 \
                and str(rec.get("fabric") or "") == "image.png":
            return False
        return code_match(rec, req) and color_ok(rec, req)

    stats = collections.Counter()
    for cat, reqs in bycat.items():
        sheet = CATS[cat]
        pool = [r for r in allrows if r.get("sheet") == sheet]
        std = [r for r in pool if r.get("is_std")]
        expected = []
        for req in reqs:
            expected.append({r["rid"] for r in std if valid_expected(r, req)})

        out = core.match_requests(reqs, [], pool, topn=6)
        for i, item in enumerate(out):
            want = expected[i]
            if not want:
                stats["no_exp"] += 1
                continue
            top = item["cands"][0][1] if item["cands"] else None
            if top and top.get("is_std") and top.get("rid") in want:
                stats["top_ok"] += 1
                stats["amb_ok" if len(want) > 1 else "unique_ok"] += 1
            else:
                stats["top_bad"] += 1
                stats["amb_bad" if len(want) > 1 else "unique_bad"] += 1
            if want & {r.get("rid") for s, r in item["cands"]}:
                stats["any"] += 1
            else:
                stats["miss"] += 1
            stats["amb" if len(want) > 1 else "unique"] += 1

    valid = stats["unique"] + stats["amb"]
    result = {
        "rows": len(rows),
        "requests": sum(len(v) for v in bycat.values()),
        "valid": valid,
        "unique": stats["unique"],
        "ambiguous": stats["amb"],
        "top_ok": stats["top_ok"],
        "top_bad": stats["top_bad"],
        "miss": stats["miss"],
        "no_exp": stats["no_exp"],
        "accuracy": round(stats["top_ok"] / valid * 100, 3) if valid else 0,
    }
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
