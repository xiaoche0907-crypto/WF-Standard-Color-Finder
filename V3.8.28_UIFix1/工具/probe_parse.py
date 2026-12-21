# -*- coding: utf-8 -*-
"""探测色单解析结果，用于挑选验收用的真实样例。"""
import os
import sys

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '源码')
sys.path.insert(0, SRC)
import core  # noqa: E402

SAMPLES = [
    '黑色-["短袖T恤:大身:瑞利纺织-加厚S278-黑色/(黑色)"]',
    '黑色-["短袖T恤:大身:南翔纺织-条纹C026&C402/(黑色)"]',
    '黑色-["短袖T恤:大身:南翔纺织-2-32支棉纱-条纹C026&C402/(黑色)"]',
    '黑色-["短袖T恤:大身:南翔纺织-2-32支棉纱-条纹C026&C052&C294&C145&C377/(黑色)"]',
    '奶白-["短袖T恤:大身:盛氏-62134-1号条纹/(奶白)"]',
]

for s in SAMPLES:
    reqs = core.parse_requests(s)
    print('RAW:', s)
    for r in reqs:
        print('   color=%r code=%r fabric=%r std=%r display=%r' % (
            getattr(r, 'color', ''), getattr(r, 'code', ''),
            getattr(r, 'fabric_name', ''), getattr(r, 'std_display', ''),
            getattr(r, 'display', '')[:60]))
    print('-' * 60)
