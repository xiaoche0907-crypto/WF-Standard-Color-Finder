# -*- coding: utf-8 -*-
"""P0-02D 四份专项分析：只描述证据、算法推断和待人工确认，不改规则。"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / 'V4.0' / 'data' / 'baseline_cases_all.csv'
DATA = ROOT / 'V4.0' / 'data'
OUT = ROOT / 'V4.0'


def b(v):
    return str(v).strip().lower() in ('1', 'true', 'yes', 'y')


def rows():
    with CASES.open('r', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def details(r, note):
    return {
        'request_id': r.get('request_id') or '',
        'product_id': r.get('product_id') or '',
        'category': r.get('cat') or '',
        'target': r.get('target') or r.get('color') or '',
        'brand': r.get('brand') or '',
        'code': r.get('code') or '',
        'std_code': r.get('std_code') or '',
        'expected_n': r.get('expected_n') or 0,
        'returned': b(r.get('returned')),
        'correct': b(r.get('correct')),
        'auto_selected': b(r.get('auto_selected')),
        'reason': r.get('reason') or '',
        'missing_fields': r.get('missing_fields') or '',
        'top1_code': r.get('top1_code') or '',
        'top1_color': r.get('top1_color') or '',
        'top1_score': r.get('top1_score') or '',
        'candidate_n': r.get('candidate_n') or '',
        'manual_note': note,
    }


def write_cases(name, selected, note):
    fields = list(details(selected[0], '').keys()) if selected else []
    with (DATA / name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in selected:
            w.writerow(details(r, note))


def metric_table(rows, cat):
    rr = [r for r in rows if r.get('cat') == cat]
    return {
        'requests': len(rr),
        'expected': sum(1 for r in rr if int(r.get('expected_n') or 0) > 0),
        'returned': sum(1 for r in rr if b(r.get('returned'))),
        'correct': sum(1 for r in rr if b(r.get('correct'))),
        'wrong': sum(1 for r in rr if b(r.get('returned')) and not b(r.get('correct'))),
        'none': sum(1 for r in rr if not b(r.get('returned'))),
        'auto': sum(1 for r in rr if b(r.get('auto_selected'))),
    }


def sample(selected, n=10):
    selected = list(selected)
    if len(selected) <= n:
        return selected
    step = max(1, len(selected) // n)
    return selected[::step][:n]


def main():
    rs = rows()
    m = {cat: metric_table(rs, cat) for cat in ('7', '4', '6', '10')}
    test = json.loads((ROOT / '26新品对色核查' / '20261215_全品类审计' / 'data' /
                      'test_records.json').read_text(encoding='utf-8'))['records']
    test_cat = Counter(str(x.get('cat') or '') for x in test)

    yungan = [r for r in rs if r.get('cat') == '7'
              and b(r.get('returned')) and not b(r.get('correct'))]
    yungan_sample = sample(yungan)
    yungan_reasons = Counter(r.get('reason') for r in yungan)
    yungan_cand = Counter(r.get('candidate_n') for r in yungan)
    write_cases('special_yungan_cases.csv', yungan,
                '无旧口径标准卡却返回；需人工确认测试表是否真的缺卡')
    yungan_md = f'''# P0-02D 专项：云感绒/包芯纱 162 条错误返回

## 口径

来源：`V4.0/data/baseline_cases_all.csv`，固定快照 `20261215_全品类审计`。
“错误返回”= 有 Top-1 返回，但与旧 `match_expected` 不一致；这不是独立人工真值。

## 证据

| 项目 | 值 |
|---|---:|
| 品类 7 请求 | {m['7']['requests']} |
| 旧口径有卡 | {m['7']['expected']} |
| 返回 | {m['7']['returned']} |
| 正确 | {m['7']['correct']} |
| 错误返回 | {m['7']['wrong']} |
| 无结果 | {m['7']['none']} |
| 错误返回中自动选中 | {sum(1 for r in yungan if b(r.get('auto_selected')))} |
| 错误返回 `expected_n=0` | {sum(1 for r in yungan if int(r.get('expected_n') or 0)==0)} |

- 162 条错误返回全部带 Top-1，全部被自动勾选；
- 162 条全部在旧口径下“无标准卡”；
- Top-1 颜色为空字符串的有 156 条，候选字段缺失是明显线索；
- 返回原因的旧分类：{dict(yungan_reasons)}；
- 候选数量分布（前几档）：{dict(yungan_cand.most_common(8))}。

## 样本（前 10 条，不含人工真值）

| request_id | 款号 | 目标色 | 款号/色号 | Top-1 颜色 | 候选数 | 旧原因 |
|---|---|---|---|---|---|---|
''' + '\n'.join(
        f"| {r.get('request_id')} | {r.get('product_id')} | {r.get('target') or r.get('color')} | "
        f"{r.get('code')} / {r.get('std_code')} | {r.get('top1_color') or '空'} | "
        f"{r.get('candidate_n')} | {r.get('reason')} |" for r in yungan_sample) + f'''

## 判断边界

- **证据**：请求字段大多存在，但 Top-1 颜色字段为空；返回卡与旧口径不一致。
- **算法推断**：可能在颜色证据不足时，靠款号/厂家/近似候选进入 Top-1，并由现有自动勾选规则勾选。
- **待人工确认**：逐条对照测试表，确认是真实缺卡、已有卡未召回，还是颜色字段/图片字段缺失。
- **禁止**：不得把“候选数少”当作“结果可靠”，也不得为了提高召回而降低颜色守卫。

完整逐条清单：`V4.0/data/special_yungan_cases.csv`。
'''
    (OUT / 'P0-02D_云感绒_162条错误返回.md').write_text(yungan_md, encoding='utf-8')

    kongtiao = [r for r in rs if r.get('cat') == '4'
                and int(r.get('expected_n') or 0) > 0 and not b(r.get('returned'))]
    kongtiao_sample = sample(kongtiao)
    write_cases('special_kongtiao_cases.csv', kongtiao,
                '旧口径有卡但未返回；需人工确认守卫/召回原因，不得放宽守卫')
    kongtiao_md = f'''# P0-02D 专项：坑条 75 条已有卡未召回

## 证据

| 项目 | 值 |
|---|---:|
| 品类 4 请求 | {m['4']['requests']} |
| 旧口径有卡 | {m['4']['expected']} |
| 返回 | {m['4']['returned']} |
| 正确 | {m['4']['correct']} |
| 旧口径有卡但未返回 | {len(kongtiao)} |
| 无结果 | {m['4']['none']} |
| 测试表品类 4 记录 | {test_cat.get('4', 0)} |

- 不是“测试表完全没有坑条数据”：快照里仍有 {test_cat.get('4', 0)} 条品类 4 记录；
- 75 条请求全部为 `expected_n>0`、`returned=False`，属于“已有卡未召回”候选；
- 75 条 `missing_fields` 全为空，说明不是缺色名/厂家/色号的直接字段问题；
- 涉及不同面料款号仅 3 个、下单款号 6 个，问题可能集中在少数面料款号的召回路径。

## 样本（前 10 条）

| request_id | 款号 | 目标色 | 款号/色号 | 厂家 | 候选数 |
|---|---|---|---|---|---|
''' + '\n'.join(
        f"| {r.get('request_id')} | {r.get('product_id')} | {r.get('target') or r.get('color')} | "
        f"{r.get('code')} / {r.get('std_code')} | {r.get('brand')} | {r.get('candidate_n')} |"
        for r in kongtiao_sample) + f'''

## 判断边界

- **证据**：测试表有品类记录，请求字段完整，旧口径能匹配到卡，但算法没有返回。
- **算法推断**：可能被硬守卫/款号粗筛/品类分表提示挡住；尚未定位到具体规则。
- **待人工确认**：抽 10–20 条对照测试表原卡，确认是召回失败、字段口径不同，还是旧 `match_expected` 过宽。
- **禁止**：不得直接放宽硬守卫来把这 75 条“变回”召回；先定位失败层级。

完整逐条清单：`V4.0/data/special_kongtiao_cases.csv`。
'''
    (OUT / 'P0-02D_坑条_75条已有卡未召回.md').write_text(kongtiao_md, encoding='utf-8')

    rib = [r for r in rs if r.get('cat') == '6' and not (r.get('code') or '')]
    rib_field = [r for r in rs if r.get('cat') == '6' and r.get('reason') == 'field_missing']
    rib_sample = sample(rib)
    write_cases('special_rib_cases.csv', rib,
                '缺 code 字段；需补字段或确认是否其他字段可替代，不得直接放宽')
    rib_md = f'''# P0-02D 专项：日本棉 168 条缺 code 字段

## 证据

| 项目 | 值 |
|---|---:|
| 品类 6 请求 | {m['6']['requests']} |
| 旧口径有卡 | {m['6']['expected']} |
| 返回 | {m['6']['returned']} |
| 正确 | {m['6']['correct']} |
| 错误返回 | {m['6']['wrong']} |
| 无结果 | {m['6']['none']} |
| `reason=field_missing` | {len(rib_field)} |
| 全品类 6 中 code 为空 | {len(rib)} |
| 测试表品类 6 记录 | {test_cat.get('6', 0)} |

- 168 条是旧审计口径的 `field_missing`；其中 code 为空是最主要的字段缺口；
- 另有部分 code 为空但仍有返回的请求，说明“缺 code”不一定等于“无标准卡”，需要人工区分；
- 这是字段/数据覆盖问题，不是颜色相似度问题。

## 样本（前 10 条）

| request_id | 款号 | 目标色 | 款号/色号 | 厂家 | 旧原因 | 返回/正确 |
|---|---|---|---|---|---|---|
''' + '\n'.join(
        f"| {r.get('request_id')} | {r.get('product_id')} | {r.get('target') or r.get('color')} | "
        f"{r.get('code') or '空'} / {r.get('std_code') or '空'} | {r.get('brand')} | "
        f"{r.get('reason')} | {r.get('returned')} / {r.get('correct')} |" for r in rib_sample) + f'''

## 判断边界

- **证据**：code 字段缺失可直接从请求行核对；测试表品类 6 有 {test_cat.get('6', 0)} 条记录，不能直接断言“整品类缺卡”。
- **算法推断**：缺少 code 后，召回只能依赖颜色/品名/厂家，容易产生低证据候选。
- **待人工确认**：哪些请求的 code 可从原始面料备注恢复，哪些确实没有可检索字段。
- **禁止**：不得把字段缺失归因于匹配算法，也不得用放宽规则掩盖输入缺口。

完整逐条清单：`V4.0/data/special_rib_cases.csv`。
'''
    (OUT / 'P0-02D_日本棉_168条缺code字段.md').write_text(rib_md, encoding='utf-8')

    denim = [r for r in rs if r.get('cat') == '10']
    denim_sample = sample(denim, 12)
    write_cases('special_denim_cases.csv', denim,
                '测试表无品类 10 记录/图片，属于源数据缺口，不进入匹配算法结论')
    denim_md = f'''# P0-02D 专项：牛仔 150 条源数据缺口

## 证据

| 项目 | 值 |
|---|---:|
| 品类 10 请求 | {m['10']['requests']} |
| 旧口径有卡 | {m['10']['expected']} |
| 返回 | {m['10']['returned']} |
| 正确 | {m['10']['correct']} |
| 无结果 | {m['10']['none']} |
| 测试表品类 10 记录 | {test_cat.get('10', 0)} |

- 150 条全部无结果；测试表快照中没有品类 10 记录；
- 这不是“牛仔匹配召回率低”，而是**测试表数据源没有可返回的标准卡**；
- 本轮不修改测试表、不补共享盘原始数据，只生成缺口清单。

## 样本（前 12 条）

| request_id | 款号 | 目标色 | 面料 | 厂家 | 旧原因 |
|---|---|---|---|---|---|
''' + '\n'.join(
        f"| {r.get('request_id')} | {r.get('product_id')} | {r.get('target') or r.get('color')} | "
        f"{r.get('fabric')} | {r.get('brand')} | {r.get('reason')} |" for r in denim_sample) + f'''

## 判断边界

- **证据**：品类 10 测试表记录为 0，返回为 0；
- **算法推断**：无标准卡可召回，算法没有可比较的正确候选；
- **待人工确认**：由业务确认牛仔表是否应并入测试表，以及图片列/标准卡字段如何补齐；
- **禁止**：不得用其他品类近似图冒充牛仔标准色，也不得把此缺口算成算法精度。

完整逐条清单：`V4.0/data/special_denim_cases.csv`。
'''
    (OUT / 'P0-02D_牛仔_150条源数据缺口.md').write_text(denim_md, encoding='utf-8')

    summary = f'''# P0-02D 专项分析汇总

| 专项 | 核心事实 | 定性 | 本轮动作 |
|---|---|---|---|
| 云感绒/包芯纱 | 162 条错误返回，全部自动勾选、全部旧口径无卡 | 证据不足仍返回 | 不调规则；待人工逐条确认 |
| 坑条 | 75 条有卡未召回，字段完整 | 召回/守卫问题候选 | 不改守卫；定位失败层级 |
| 日本棉 | 168 条 field_missing；品类 6 表有 {test_cat.get('6', 0)} 条记录 | 字段/数据缺口 | 生成补字段清单，不改源表 |
| 牛仔 | 150 条无结果；品类 10 测试表 0 条 | 源数据缺口 | 只读分析，不补原始数据 |

## 统一结论

这四类不能混为一谈：云感绒是“有返回但证据不足”，坑条是“有卡未召回”，
日本棉是“输入字段缺失”，牛仔是“测试表没有该类标准卡”。
在人工确认前，任何一项都不能直接转化为匹配规则改动。
'''
    (OUT / 'P0-02D_SPECIAL_ANALYSIS_SUMMARY.md').write_text(summary, encoding='utf-8')
    print(json.dumps({'counts': {k: len(v) for k, v in {
        'yungan': yungan, 'kongtiao': kongtiao, 'rib': rib, 'denim': denim}.items()},
        'test_cat': dict(test_cat)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
