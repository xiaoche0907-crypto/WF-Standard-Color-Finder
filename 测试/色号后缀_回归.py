# -*- coding: utf-8 -*-
"""WF 前「底码-单字母」标准色回归。

覆盖用户反馈：XXX456-A-（WFxxx）里的 A 不是独立标准色，必须与前面的
底码一起作为标准色整码；同时不能破坏 120-A / T-044989-A / RL062-BNR223181-A
等既有正确路径。

用法：
  python 测试\色号后缀_回归.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "源码"))
import core  # noqa: E402

CACHE = Path.home() / "AppData/Local/标准色查询助手/dd_index.json"

CASES = [
    # (输入面料, 期望标准色, 期望款号, 说明)
    ("测试新厂-ABC456-A(WF123)", "ABC456-A", "ABC456", "WF 前只有底码-A"),
    ("测试新厂-ABC456-A-（WF123）", "ABC456-A", "ABC456", "WF 括号前多一个横线"),
    ("测试新厂-ABC456-A－（WF123）", "ABC456-A", "ABC456", "中文连字符紧贴 WF 括号"),
    ("测试新厂-ABC456-A—（WF123）", "ABC456-A", "ABC456", "长横线紧贴 WF 括号"),
    ("布谷牛仔-XXX456-A(WF001)", "XXX456-A", "XXX456", "牛仔底码-A"),
    ("腾发毛绒-金托卡088-A80867-C(WF005)", "A80867-C", "A80867", "原来被拆成 C"),
    ("中恒大耀-双层绉布-M217538-E(WF017)", "M217538-E", "M217538", "原来被拆成 E"),
    ("世博绒优化版-DSH141766-A(WF132)", "DSH141766-A", "DSH141766", "原来被拆成 A"),
    ("福建宇邦纺织科技有限公司-KS060698CM-D-C1-Y09408L-A(WF008)",
     "Y09408L-A", "KS060698CM", "D/C1 工艺段不能并进标准色"),
    # 既有正确路径，不能被本次修复带坏
    ("盛丰纺织-SF3550-120-A(WF023)", "120-A", "SF3550", "纯数字底码-A"),
    ("杰盛纺织-V5766-266303-A(WF002)", "266303-A", "V5766", "六位数字-A"),
    ("瑞利纺织-RL062-BNR223181-A(WF017)", "BNR223181-A", "RL062", "款号+底码-A"),
    ("林胜纺织-B530-AD5957-B(WF006)", "AD5957-B", "B530", "字母底码-B"),
    ("瑞利纺织-RL757#磨毛-T-044989-A(WF038)", "T-044989-A", "RL757", "T- 前缀不能丢"),
    ("宏兴布行-HX6002-（52）TH250832349-A(WF065)", "52", "HX6002", "括号 52 才是标准色"),
    ("瑞利纺织-RL707+RL708复合-RL707-A0877-C+RL708-6(WF014)",
     "A0877-C", "RL707", "复合面料只取主料第一段，保留 -C"),
    ("瑞利纺织-RL707+RL708复合-RL707-189+RL708-6(WF002)",
     "189", "RL707", "复合面料不能把 +RL708-6 并进标准色"),
]


def parse(fabric):
    return core.parse_requests(f'米色-["大身:{fabric}/(米色)"]')


def main():
    failures = []
    rows = []
    for fabric, want_std, want_code, note in CASES:
        reqs = parse(fabric)
        if not reqs:
            failures.append((fabric, "无解析结果", note))
            continue
        req = reqs[0]
        ok = core.norm_code(req.std_code) == core.norm_code(want_std)
        rows.append({
            "fabric": fabric,
            "std": req.std_code,
            "code": req.code,
            "seq": req.seq,
            "want_std": want_std,
            "want_code": want_code,
            "ok": ok,
            "note": note,
        })
        if not ok:
            failures.append((fabric, f"{req.std_code} != {want_std}", note))

    # 用真实色库全量扫一遍：任何标准色都不能只剩一个字母
    single = []
    total = 0
    if CACHE.exists():
        recs = json.loads(CACHE.read_text(encoding="utf-8")).get("records") or []
        for rec in recs:
            fabric = str(rec.get("fabric") or "")
            if not fabric or fabric == "image.png":
                continue
            color = str(rec.get("color") or rec.get("pic_color") or "灰色")
            for req in core.parse_requests(f'{color}-["大身:{fabric}/({color})"]'):
                total += 1
                std = (req.std_code or "").strip()
                if std and re.fullmatch(r"[A-Za-z]", std):
                    single.append({
                        "std": std, "code": req.code,
                        "fabric": fabric[:180], "sheet": rec.get("sheet"),
                    })

    result = {
        "cases": len(CASES),
        "case_pass": len(CASES) - len([r for r in rows if not r["ok"]]),
        "case_fail": len([r for r in rows if not r["ok"]]),
        "real_requests": total,
        "single_letter_std": len(single),
        "failures": [list(x) for x in failures],
        "single_examples": single[:10],
        "rows": rows,
    }
    out = ROOT / "色号后缀_回归_v71.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False, indent=2))
    if failures or single:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
