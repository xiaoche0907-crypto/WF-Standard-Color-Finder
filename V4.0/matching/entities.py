# -*- coding: utf-8 -*-
"""最小实体索引：厂家/面料身份只做“精确或已登记别名”，不做模糊猜测。"""
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .compat import core

DEFAULT_ENTITIES = Path(__file__).resolve().parents[1] / 'entities' / 'entities_min.json'
DEFAULT_APPROVED_ALIASES = Path(__file__).resolve().parents[1] / 'entities' / 'approved_aliases.json'


def _norm(s: str) -> str:
    s = str(s or '').strip().lower()
    s = s.replace('（', '(').replace('）', ')')
    s = re.sub(r'[\s_\-—–·,，。.;；:：/\\]+', '', s)
    return s


def _root(s: str) -> str:
    try:
        return _norm(core._brand_root(str(s or '')))
    except Exception:
        return _norm(s)


class EntityIndex:
    """厂商和面料实体表。

    - 厂商：canonical/alias 精确匹配，或用品牌根名匹配；
    - 面料：同一厂商下的 code 精确匹配，或已登记约定别名；
    - 未登记实体返回 unknown，不自动升格为 exact。
    """

    def __init__(self, path: Path | str = DEFAULT_ENTITIES,
                 approved_path: Path | str = DEFAULT_APPROVED_ALIASES):
        self.path = Path(path)
        self.approved_path = Path(approved_path)
        data = json.loads(self.path.read_text(encoding='utf-8'))
        self.version = data.get('version') or ''
        self.manufacturers: List[dict] = list(data.get('manufacturers') or [])
        self.fabrics: List[dict] = list(data.get('fabrics') or [])
        self._mfr_exact: Dict[str, str] = {}
        self._mfr_root: Dict[str, str] = {}
        self._fab_by_mfr: Dict[Tuple[str, str], str] = {}
        self._fab_root: Dict[str, str] = {}
        for m in self.manufacturers:
            mid = m.get('manufacturer_id') or ''
            names = [m.get('canonical_name')] + list(m.get('aliases') or [])
            for n in names:
                if not n:
                    continue
                self._mfr_exact.setdefault(_norm(n), mid)
                self._mfr_root.setdefault(_root(n), mid)
        for f in self.fabrics:
            fid = f.get('fabric_id') or ''
            mid = f.get('manufacturer_id') or ''
            code = f.get('code') or ''
            if code:
                self._fab_by_mfr.setdefault((mid, _norm(code)), fid)
                self._fab_root.setdefault(_norm(code), fid)
            for n in f.get('fabric_names') or []:
                # 形如“厂家-面料-色号”的完整名，取中间可识别的 code 片段。
                for part in re.split(r'[-－—]', str(n)):
                    if part and part == code:
                        self._fab_root.setdefault(_norm(part), fid)
        # 已审核别名表为空时，显式表示“没有人工审核通过的颜色/面料别名”。
        self.approved = {'color_aliases': [], 'fabric_aliases': []}
        if self.approved_path.exists():
            try:
                raw = json.loads(self.approved_path.read_text(encoding='utf-8'))
                self.approved = {
                    'color_aliases': list(raw.get('color_aliases') or []),
                    'fabric_aliases': list(raw.get('fabric_aliases') or []),
                }
            except Exception:
                pass
        self._approved_color_pairs = set()
        for item in self.approved.get('color_aliases') or []:
            a = _norm(item.get('from') if isinstance(item, dict) else '')
            b = _norm(item.get('to') if isinstance(item, dict) else '')
            if a and b:
                self._approved_color_pairs.add((a, b))
                self._approved_color_pairs.add((b, a))
        self._mfr_cache: Dict[Tuple[str], Tuple[str, str]] = {}
        self._fab_cache: Dict[Tuple[str, str], Tuple[str, str]] = {}

    def resolve_manufacturer(self, text: str) -> Tuple[str, str]:
        """返回 (id, status): exact / alias / unknown。"""
        key = (_norm(text),)
        if key in self._mfr_cache:
            return self._mfr_cache[key]
        result = self._resolve_manufacturer(text)
        self._mfr_cache[key] = result
        return result

    def _resolve_manufacturer(self, text: str) -> Tuple[str, str]:
        n = _norm(text)
        if not n:
            return '', 'missing'
        if n in self._mfr_exact:
            return self._mfr_exact[n], 'exact'
        r = _root(text)
        if r and r in self._mfr_root:
            return self._mfr_root[r], 'alias'
        # 复合文本中找已登记厂家名，仍是精确身份，不做模糊相似。
        for key, mid in self._mfr_exact.items():
            if key and (key in n or n in key) and min(len(key), len(n)) >= 2:
                return mid, 'alias'
        return '', 'unknown'

    def resolve_fabric(self, text: str, manufacturer_id: str = '') -> Tuple[str, str]:
        key = (_norm(text), str(manufacturer_id or ''))
        if key in self._fab_cache:
            return self._fab_cache[key]
        result = self._resolve_fabric(text, manufacturer_id)
        self._fab_cache[key] = result
        return result

    def _resolve_fabric(self, text: str, manufacturer_id: str = '') -> Tuple[str, str]:
        n = _norm(text)
        if not n:
            return '', 'missing'
        if manufacturer_id:
            for (mid, code), fid in self._fab_by_mfr.items():
                if mid != manufacturer_id:
                    continue
                if code and (code in n or n in code):
                    return fid, 'exact'
        for code, fid in self._fab_root.items():
            if code and len(code) >= 2 and (code in n or n in code):
                return fid, 'alias'
        # 只接受已审核的面料别名；未登记返回 unknown。
        for item in self.approved.get('fabric_aliases') or []:
            a = _norm(item.get('from') if isinstance(item, dict) else '')
            b = _norm(item.get('to') if isinstance(item, dict) else '')
            if a and b and a in n and b:
                return b, 'alias'
        return '', 'unknown'

    def color_is_approved_alias(self, request_color: str, record_color: str) -> bool:
        a, b = _norm(request_color), _norm(record_color)
        return bool(a and b and (a, b) in self._approved_color_pairs)
