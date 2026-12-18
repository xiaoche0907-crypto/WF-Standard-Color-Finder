# -*- coding: utf-8 -*-
"""P0-04 过度拒绝专项分析。

只读 shadow_v2 产物和 Golden 清单，不调用旧 match_expected 作为真值：
- 3,559 条按拒绝原因、实体和厂家聚合；
- 17 条旧判错仍自动与 36 条旧口径冲突自动的重叠关系；
- 颜色缺失 + 唯一身份的证据补偿提案（不自动放行，等待人工确认）。
"""
import collections
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'V4.0' / 'data'
OUT = ROOT / 'V4.0'


def load_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields=None):
    rows = list(rows)
    fields = fields or (list(rows[0].keys()) if rows else [])
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(r)


def compact(s):
    return re.sub(r'[\s_\-—–·,，。.;；:：/\\]+', '', str(s or '')).upper()


def std_forms(std):
    s = compact(std)
    if not s:
        return set()
    forms = {s}
    if s.isdigit() and len(s) >= 3:
        forms.add('E' + s)
    elif s.startswith('E') and s[1:].isdigit():
        forms.add(s[1:])
    return forms


def identity_key(c):
    ev = c.get('evidence', {})
    std = c.get('std_code') or c.get('code') or ''
    return (ev.get('manufacturer_id', ''), ev.get('fabric_id', ''),
            tuple(sorted(std_forms(std))))


def is_color_missing_identity(c):
    ev = c.get('evidence', {})
    return (
        ev.get('manufacturer_status') == 'exact'
        and ev.get('fabric_status') in ('exact', 'alias')
        and ev.get('product_status') == 'exact'
        and ev.get('std_code_status') == 'exact'
        and ev.get('color_status') == 'missing'
        and ev.get('pattern_status') == 'exact'
        and ev.get('source_status') == 'reliable'
        and set(ev.get('conflict_codes') or []) <= {'color_missing'}
    )


def main():
    cases = {r['request_id']: r for r in load_csv(DATA / 'shadow_v2_cases_all.csv')}
    regs = load_csv(DATA / 'shadow_v2_regressions.csv')
    old_wrong = load_csv(DATA / 'shadow_v2_old_wrong_still_auto.csv')
    legacy = load_csv(DATA / 'shadow_v2_legacy_conflicts.csv')
    decisions = {}
    with open(DATA / 'shadow_v2_decisions_all.jsonl', encoding='utf-8') as f:
        for line in f:
            d = json.loads(line)
            decisions[d['request_id']] = d

    # 1) 3,559 条按请求状态 + 候选证据聚合。
    groups = collections.defaultdict(lambda: {
        'count': 0, 'auto': 0, 'old_auto_correct': 0, 'old_auto_wrong': 0,
        'no_result': 0, 'examples': [],
    })
    for r in regs:
        d = decisions.get(r['request_id']) or {}
        top = (d.get('candidates') or [{}])[0]
        ev = top.get('evidence') or {}
        reasons = tuple(x for x in (r.get('v2_reject_reasons') or r.get('conflict_codes') or '').split('|') if x)
        key = (
            r.get('status') or '',
            '|'.join(reasons) or 'none',
            ev.get('manufacturer_status', '') + '/' + ev.get('fabric_status', '') +
            '/' + ev.get('product_status', '') + '/' + ev.get('std_code_status', '') +
            '/' + ev.get('color_status', ''),
            r.get('brand') or '',
        )
        g = groups[key]
        g['count'] += 1
        g['auto'] += int(str(r.get('auto_selected')).lower() == 'true')
        g['old_auto_correct'] += int(str(r.get('old_correct')).lower() == 'true'
                                     and str(r.get('old_auto_selected')).lower() == 'true')
        g['old_auto_wrong'] += int(str(r.get('old_correct')).lower() != 'true'
                                   and str(r.get('old_auto_selected')).lower() == 'true')
        g['no_result'] += int(str(r.get('old_returned')).lower() != 'true')
        if len(g['examples']) < 3:
            g['examples'].append(r['request_id'])

    group_rows = []
    for key, g in sorted(groups.items(), key=lambda kv: (-kv[1]['count'], kv[0])):
        group_rows.append({
            'status': key[0],
            'reason_codes': key[1],
            'evidence_profile': key[2],
            'brand': key[3],
            'count': g['count'],
            'old_auto_correct': g['old_auto_correct'],
            'old_auto_wrong': g['old_auto_wrong'],
            'old_no_result': g['no_result'],
            'example_request_ids': '|'.join(g['examples']),
        })
    write_csv(DATA / 'p0_04_overrejection_groups.csv', group_rows)

    # 2) 17 与 36 重叠；36 是 17 的超集，不能相加。
    s17 = {r['request_id'] for r in old_wrong}
    s36 = {r['request_id'] for r in legacy}
    overlap_rows = []
    for rid in sorted(s17 | s36):
        r = cases.get(rid, {})
        overlap_rows.append({
            'request_id': rid,
            'in_17_old_wrong': int(rid in s17),
            'in_36_legacy_conflict': int(rid in s36),
            'old_auto_selected': r.get('old_auto_selected', ''),
            'old_correct': r.get('old_correct', ''),
            'old_reason': r.get('old_reason', ''),
            'v2_status': r.get('v2_status', ''),
            'v2_selected_rid': r.get('v2_selected_rid', ''),
            'v2_auto_selected': r.get('v2_auto_selected', ''),
        })
    write_csv(DATA / 'p0_04_high_risk_overlap.csv', overlap_rows)
    (DATA / 'p0_04_high_risk_overlap.json').write_text(json.dumps({
        'old_wrong_still_auto': len(s17),
        'legacy_conflicts': len(s36),
        'overlap': len(s17 & s36),
        'union': len(s17 | s36),
        'only_17': len(s17 - s36),
        'only_36': len(s36 - s17),
        'note': '36 是 17 的超集；三组数字不能相加为 53。',
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    # 3) 颜色缺失 + 实体完整的补偿提案。只提案，不写 auto_selected。
    proposal_rows = []
    proposal_stats = collections.Counter()
    for rid, d in decisions.items():
        cands = d.get('candidates') or []
        eligible = [c for c in cands if is_color_missing_identity(c)]
        if not eligible:
            continue
        keys = {identity_key(c) for c in eligible}
        same = [c for c in cands if identity_key(c) in keys]
        unique = len(same) == 1
        c = same[0] if same else eligible[0]
        ev = c.get('evidence') or {}
        r = cases.get(rid, {})
        old_correct = str(r.get('old_correct')).lower() == 'true'
        old_auto_wrong = (str(r.get('old_auto_selected')).lower() == 'true'
                          and not old_correct)
        old_no_expected = not old_correct and not old_auto_wrong
        proposal_stats['requests'] += 1
        proposal_stats['unique_identity'] += int(unique)
        proposal_stats['duplicate_identity'] += int(not unique)
        proposal_stats['old_correct'] += int(old_correct)
        proposal_stats['old_auto_wrong'] += int(old_auto_wrong)
        proposal_stats['old_no_expected'] += int(old_no_expected)
        proposal_rows.append({
            'request_id': rid,
            'raw': d.get('raw', ''),
            'target': d.get('target', ''),
            'brand': d.get('manufacturer_text', ''),
            'fabric': d.get('fabric_text', ''),
            'code': d.get('code', ''),
            'std_code': d.get('std_code', ''),
            'candidate_rid': c.get('rid', ''),
            'candidate_code': c.get('code', ''),
            'candidate_std_code': c.get('std_code', ''),
            'candidate_color': c.get('color', ''),
            'candidate_manufacturer': c.get('manufacturer', ''),
            'candidate_fabric': c.get('fabric_name', ''),
            'candidate_status': c.get('status', ''),
            'manufacturer_status': ev.get('manufacturer_status', ''),
            'fabric_status': ev.get('fabric_status', ''),
            'product_status': ev.get('product_status', ''),
            'std_code_status': ev.get('std_code_status', ''),
            'color_status': ev.get('color_status', ''),
            'pattern_status': ev.get('pattern_status', ''),
            'source_status': ev.get('source_status', ''),
            'conflict_codes': '|'.join(ev.get('conflict_codes') or []),
            'identity_unique': 'yes' if unique else 'no',
            'same_identity_candidate_count': len(same),
            'proposal_rule': 'color_missing_unique_identity_v1',
            'proposal_status': 'pending_human_review' if unique else 'ambiguous_identity',
            'old_reason': r.get('old_reason', ''),
            'old_correct': r.get('old_correct', ''),
            'old_auto_selected': r.get('old_auto_selected', ''),
            'review_decision': '',
            'reviewer': '',
            'review_reason': '',
        })
    write_csv(DATA / 'p0_04_color_missing_compensation_proposals.csv', proposal_rows, proposal_rows[0].keys() if proposal_rows else None)
    (DATA / 'p0_04_color_missing_compensation_stats.json').write_text(json.dumps({
        'proposal_count': len(proposal_rows),
        'unique_identity': proposal_stats['unique_identity'],
        'duplicate_identity': proposal_stats['duplicate_identity'],
        'old_correct_proxy': proposal_stats['old_correct'],
        'old_auto_wrong_proxy': proposal_stats['old_auto_wrong'],
        'old_no_expected_proxy': proposal_stats['old_no_expected'],
        'auto_enabled': False,
        'rule': '仅厂家、面料、款号、标准色号、花型、来源全部 exact；颜色为空；唯一身份；待人工确认',
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    # 4) 人工复核清单：17/36 全量，不含 3,559 全量。
    review_rows = []
    for rid in sorted(s17 | s36):
        d = decisions.get(rid) or {}
        top = (d.get('candidates') or [{}])[0]
        ev = top.get('evidence') or {}
        review_rows.append({
            'request_id': rid,
            'raw': d.get('raw', ''),
            'target': d.get('target', ''),
            'brand': d.get('manufacturer_text', ''),
            'fabric': d.get('fabric_text', ''),
            'std_code': d.get('std_code', ''),
            'candidate_rid': top.get('rid', ''),
            'candidate_code': top.get('code', ''),
            'candidate_color': top.get('color', ''),
            'candidate_maker': top.get('manufacturer', ''),
            'candidate_fabric': top.get('fabric_name', ''),
            'manufacturer_status': ev.get('manufacturer_status', ''),
            'fabric_status': ev.get('fabric_status', ''),
            'product_status': ev.get('product_status', ''),
            'std_code_status': ev.get('std_code_status', ''),
            'color_status': ev.get('color_status', ''),
            'pattern_status': ev.get('pattern_status', ''),
            'source_status': ev.get('source_status', ''),
            'conflict_codes': '|'.join(ev.get('conflict_codes') or []),
            'v2_status': d.get('status', ''),
            'v2_auto_selected': d.get('auto_selected', False),
            'v2_selected_rid': d.get('selected_rid', ''),
            'old_reason': cases.get(rid, {}).get('old_reason', ''),
            'old_correct': cases.get(rid, {}).get('old_correct', ''),
            'old_auto_selected': cases.get(rid, {}).get('old_auto_selected', ''),
            'review_decision': '',
            'reviewer': '',
            'review_reason': '',
        })
    write_csv(DATA / 'p0_04_high_risk_review.csv', review_rows, review_rows[0].keys() if review_rows else None)

    (DATA / 'p0_04_analysis.json').write_text(json.dumps({
        'regression_count': len(regs),
        'group_count': len(group_rows),
        'old_wrong_still_auto': len(s17),
        'legacy_conflicts': len(s36),
        'overlap': len(s17 & s36),
        'union': len(s17 | s36),
        'compensation_proposals': len(proposal_rows),
        'compensation_unique_identity': proposal_stats['unique_identity'],
        'compensation_duplicate_identity': proposal_stats['duplicate_identity'],
        'compensation_old_correct_proxy': proposal_stats['old_correct'],
        'compensation_old_auto_wrong_proxy': proposal_stats['old_auto_wrong'],
        'compensation_old_no_expected_proxy': proposal_stats['old_no_expected'],
        'compensation_auto_enabled': False,
        'notes': [
            '3,559 条是旧口径判对但新引擎未自动，不等于人工真值中的错误。',
            '17 条与 36 条不是相加关系：36 包含 17。',
            '补偿提案没有修改 auto_selected；必须人工确认后才能启用。',
        ],
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({
        'groups': len(group_rows),
        'overlap': len(s17 & s36),
        'union': len(s17 | s36),
        'proposals': len(proposal_rows),
        'unique': proposal_stats['unique_identity'],
        'duplicate': proposal_stats['duplicate_identity'],
        'old_correct_proxy': proposal_stats['old_correct'],
        'old_auto_wrong_proxy': proposal_stats['old_auto_wrong'],
        'old_no_expected_proxy': proposal_stats['old_no_expected'],
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
