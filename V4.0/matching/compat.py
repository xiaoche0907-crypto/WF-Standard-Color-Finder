# -*- coding: utf-8 -*-
"""只读复用 V3.8.28 的解析/字段工具，不导入 Qt。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_SRC = ROOT / '源码'
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import core  # noqa: E402,F401
