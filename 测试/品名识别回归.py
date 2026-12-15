# -*- coding: utf-8 -*-
"""面料品名识别回归：只测“厂家/品名/色号不能拆错”。

规则：色单里没有中文品类词时，产品编码本身就是品名，不能留空；
      有中文品类词时，不能把款号、克重、WF 色组编号顶成品名。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import core  # noqa: E402

CASES = [
    # 色单原文                        期望品名
    ('宏兴布行-HX6002-3', 'HX6002'),
    ('盛氏布行-SD2503-DSC139282-A', 'SD2503'),
    ('杰盛纺织-V3118不抓毛-27', 'V3118'),
    ('佳润泰纺织-31018棉氨-9', '31018棉氨'),
    ('宏兴布行-锦仿棉4级牢度-固色黑', '锦仿棉4级牢度'),
    ('泰森纺织-0996#滑滑棉-93', '0996#滑滑棉'),
    ('瑞利纺织-加厚RL1293（抓毛）撞白牢度-6', 'RL1293'),
    ('瑞利纺织-加厚1293（抓毛）撞白牢度-88', '1293'),
    ('荣兴纺织-月季-4', '月季'),
    ('尚典纺织-格子面料-2', '格子面料'),
    ('三加纺织-619-6', '619'),
    ('佛山市盛扬纺织科技有限公司-6B002-2', '6B002'),
    ('广州市毛呢纺纺织品有限公司-WM2A671-3', 'WM2A671'),
    ('纤艺纺织-QY-1280A-白色', 'QY-1280A'),
    ('瑞利纺织-RL-20-42', 'RL-20'),
    ('佳润泰纺织-30099-A73', '30099'),
    ('华楹满江红纺织-10027-190g牛奶丝双面磨毛-1', '10027（牛奶丝双面磨毛）'),
    ('盛氏布行-盛氏彩棉拉架SD301-1', '彩棉拉架'),
    ('杰盛毛纱-2/28S 高弹包芯纱-E601', '2/28S高弹包芯纱'),
    ('瑞利纺织-瑞利230g彩棉拉架-A73号定制白', '彩棉拉架'),
]


def main():
    bad = []
    for fabric, expect in CASES:
        got = core.extract_fabric_name(fabric)
        if got != expect:
            bad.append((fabric, expect, got))
    print(f'规则样例 {len(CASES) - len(bad)}/{len(CASES)}')
    for fabric, expect, got in bad:
        print('  FAIL', fabric, '期望', repr(expect), '实际', repr(got))

    # 全部下单色的真实色单：除掉空行 nan，不允许品名为空。
    data = ROOT / '26新品对色核查' / '20261215_全品类审计' / 'data' / 'order_requests.json'
    empty = []
    seen = set()
    if data.exists():
        reqs = json.loads(data.read_text(encoding='utf-8'))['requests']
        for x in reqs:
            raw = (x.get('raw') or '').strip()
            if raw in seen:
                continue
            seen.add(raw)
            if raw.lower() == 'nan':
                continue
            rs = core.parse_requests(raw)
            if not rs or not (rs[0].fabric_name or '').strip():
                empty.append(raw)
        print(f'全部下单色 {len(seen)} 条，品名为空 {len(empty)} 条')
        for raw in empty[:10]:
            print('  EMPTY', raw[:100])
    if bad or empty:
        return 1
    print('PASS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
