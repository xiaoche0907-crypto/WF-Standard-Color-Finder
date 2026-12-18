# -*- coding: utf-8 -*-
"""WF Matching Engine 2.0（离线、确定性、可解释）。

本包不接入 UI、不修改生产引擎；只向影子对照与单元测试提供稳定的请求判定结果。
"""
from .engine import evaluate_request, evaluate_requests, EngineConfig
from .auto_select import decide_auto
from .model import RequestDecision, CandidateDecision, Evidence

__all__ = [
    'evaluate_request', 'evaluate_requests', 'EngineConfig',
    'decide_auto',
    'RequestDecision', 'CandidateDecision', 'Evidence',
]
