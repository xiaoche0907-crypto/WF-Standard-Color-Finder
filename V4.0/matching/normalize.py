# -*- coding: utf-8 -*-
"""字段标准化（无损层）。

原则（对应监工 P1 要求）：
- 只做**无损**规范化：全角/半角、首尾空白、连续空白、分隔符写法（／ _ — – · → -）。
- **绝不**删除款号后缀（DSC139282-A 与 DSC139282 是不同身份）、
  不删纱支/成分/规格（2/16支膨体晴棉 与 2/16支晴棉 不同）。
- 本模块只产出「规范化键」和一个别名候选清单，不直接改判定结果；
  任何别名只有在人工确认写入 aliases 文件后才参与匹配。
"""
import json
import os
import re
import unicodedata
from typing import Dict, Iterable, List

_SEP = re.compile(r'[\uFF0F/\u005C_\u2014\u2013\u00B7\u30FB]+')
_DASH = re.compile(r'[\-‐‑‒–—―]+')
_SPACE = re.compile(r'\s+')


def nfkc(s) -> str:
    """全角转半角、兼容字符归一（NFKC），不改字符内容。"""
    return unicodedata.normalize('NFKC', str(s or ''))


def canon(s) -> str:
    """无损规范化：空白折叠 + 分隔符统一为 '-'，不删任何后缀与规格。"""
    t = nfkc(s).strip()
    t = _SPACE.sub(' ', t)
    t = _SEP.sub('-', t)
    t = _DASH.sub('-', t)
    t = re.sub(r'-{2,}', '-', t)
    t = re.sub(r'\s*-\s*', '-', t)
    return t.strip(' -')


def key(s) -> str:
    """用于同键比较的规范化键：大写 + 去空白。仅用于提出别名候选。"""
    return re.sub(r'\s+', '', canon(s)).upper()


def alias_candidates(records: Iterable[dict], sheet_prefix: str = '测试表') -> Dict[str, list]:
    """在标准色池内找出「同一规范化键、多种原始写法」的厂家/面料簇。

    只提出候选，不做合并；同一键若对应多个不同款号，标记为冲突，需人工判定。
    """
    makers: Dict[str, Dict[str, set]] = {}
    fabrics: Dict[str, Dict[str, set]] = {}
    for r in records or []:
        sheet = str(r.get('sheet') or '')
        if sheet_prefix and not sheet.startswith(sheet_prefix):
            continue
        mk = str(r.get('manufacturer') or '').strip()
        if mk:
            k = key(mk)
            makers.setdefault(k, {'raw': set(), 'codes': set()})
            makers[k]['raw'].add(mk)
            makers[k]['codes'].add(str(r.get('std_code') or ''))
        fb = str(r.get('fabric_name') or '').strip()
        if fb:
            k = key(fb)
            fabrics.setdefault(k, {'raw': set(), 'codes': set()})
            fabrics[k]['raw'].add(fb)
            fabrics[k]['codes'].add(str(r.get('code') or ''))

    def pack(d, label):
        out = []
        for k, v in d.items():
            if len(v['raw']) > 1:
                out.append({'key': k, 'kind': label, 'variants': sorted(v['raw']),
                            'codes': sorted(c for c in v['codes'] if c),
                            'conflict': len([c for c in v['codes'] if c]) > 1})
        out.sort(key=lambda x: (-len(x['variants']), x['key']))
        return out

    return {'manufacturer_alias_candidates': pack(makers, 'manufacturer'),
            'fabric_alias_candidates': pack(fabrics, 'fabric')}


def load_aliases(path: str = '') -> dict:
    p = path or os.path.join(os.path.dirname(__file__), '..', 'aliases', 'confirmed_aliases.json')
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {'manufacturer': {}, 'fabric': {}, 'color': {}}


def save_aliases(data: dict, path: str = '') -> str:
    p = path or os.path.join(os.path.dirname(__file__), '..', 'aliases', 'confirmed_aliases.json')
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
    return p