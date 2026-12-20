# -*- coding: utf-8 -*-
"""稳定的数据结构：请求、候选、逐项证据与决策。

所有字段均为普通 Python 值，方便写入 JSONL、CSV 和回归测试；
不在此层加载 Qt、不修改记录、不做网络访问。
"""
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Tuple


@dataclass(frozen=True)
class Evidence:
    """一条候选的逐项证据。状态使用固定枚举，便于统计和审计。"""

    manufacturer_status: str = 'unknown'   # exact / alias / conflict / unknown / missing
    fabric_status: str = 'unknown'         # exact / alias / conflict / unknown / missing
    product_status: str = 'unknown'        # 款号/面料品名是否对上
    code_status: str = 'unknown'           # 面料款号是否对上
    std_code_status: str = 'unknown'       # 标准色号是否对上
    color_status: str = 'unknown'          # exact / similar / conflict / missing
    pattern_status: str = 'unknown'        # exact / conflict / unknown
    source_status: str = 'unknown'         # reliable / unreliable / unknown
    standard_source: bool = False
    manufacturer_id: str = ''
    fabric_id: str = ''
    color_score: int = 0
    conflict_codes: Tuple[str, ...] = ()
    notes: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CandidateDecision:
    rid: str
    record: Dict[str, Any]
    score: int
    evidence: Evidence
    status: str
    auto_eligible: bool
    reject_reasons: List[str] = field(default_factory=list)
    recall_paths: List[str] = field(default_factory=list)
    # 双池模式下的身份查重复核：完整标准色池里与本候选共享身份的记录数
    identity_peer_count: int = 0
    # 辅助证据池给出的冲突证据（如 aux_same_identity_diff_color）
    aux_conflict_codes: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {
            'rid': self.rid,
            'code': self.record.get('code') or '',
            'std_code': self.record.get('std_code') or '',
            'color': self.record.get('color') or '',
            'fabric_name': self.record.get('fabric_name') or '',
            'manufacturer': self.record.get('manufacturer') or '',
            'image_url': self.record.get('image_url') or '',
            'score': self.score,
            'status': self.status,
            'auto_eligible': self.auto_eligible,
            'reject_reasons': list(self.reject_reasons),
            'recall_paths': list(self.recall_paths),
            'identity_peer_count': int(self.identity_peer_count),
            'aux_conflict_codes': list(self.aux_conflict_codes),
            'evidence': self.evidence.to_dict(),
        }


@dataclass
class RequestDecision:
    request_id: str
    raw: str
    product_id: str
    category: str
    color_name: str
    target: str
    manufacturer_text: str
    fabric_text: str
    code: str
    std_code: str
    pattern_type: str
    status: str
    decision_reason: str
    selected_rid: str
    auto_selected: bool
    candidates: List[CandidateDecision] = field(default_factory=list)
    reason_codes: List[str] = field(default_factory=list)
    snapshot_version: str = ''
    elapsed_ms: float = 0.0

    def to_dict(self, include_candidates: bool = True) -> Dict[str, Any]:
        payload = {
            'request_id': self.request_id,
            'raw': self.raw,
            'product_id': self.product_id,
            'category': self.category,
            'color_name': self.color_name,
            'target': self.target,
            'manufacturer_text': self.manufacturer_text,
            'fabric_text': self.fabric_text,
            'code': self.code,
            'std_code': self.std_code,
            'pattern_type': self.pattern_type,
            'status': self.status,
            'decision_reason': self.decision_reason,
            'selected_rid': self.selected_rid,
            'auto_selected': self.auto_selected,
            'reason_codes': list(self.reason_codes),
            'candidate_count': len(self.candidates),
            'snapshot_version': self.snapshot_version,
            'elapsed_ms': round(self.elapsed_ms, 3),
        }
        if include_candidates:
            payload['candidates'] = [c.to_dict() for c in self.candidates]
        return payload
