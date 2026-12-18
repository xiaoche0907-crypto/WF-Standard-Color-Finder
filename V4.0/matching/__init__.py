# -*- coding: utf-8 -*-
"""WF Matching Engine 2.0（离线、确定性、可解释）。

本包默认不写生产表；通过 `ui_adapter.py` 和 `WF_MATCH_ENGINE=v2` 在本地
Qt 测试版接入，默认生产行为仍是 legacy。"""

from .engine import evaluate_request, evaluate_requests, EngineConfig
from .auto_select import decide_auto
from .model import RequestDecision, CandidateDecision, Evidence

__all__ = [
    'evaluate_request', 'evaluate_requests', 'EngineConfig',
    'decide_auto',
    'RequestDecision', 'CandidateDecision', 'Evidence',
]
