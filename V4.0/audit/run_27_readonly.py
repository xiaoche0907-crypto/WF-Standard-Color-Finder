# -*- coding: utf-8 -*-
"""只读运行 27 年新品全链路，输出到 V4.0/validation27，不覆盖原审查库。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '源码'))
import review  # noqa: E402

path = ROOT / '测试' / '27年新品审查.py'
spec = importlib.util.spec_from_file_location('wf_27_readonly', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

out = ROOT / 'V4.0' / 'validation27'
out.mkdir(parents=True, exist_ok=True)
mod.OUT = out
mod.DATA = out / 'data'
mod.DATA.mkdir(parents=True, exist_ok=True)

# 不碰用户真实 miss_review.json，只写本次只读验证临时库。
orig_store = review.ReviewStore
review.ReviewStore = lambda path=None: orig_store(str(out / 'miss_review_validation.json'))
try:
    mod.main()
finally:
    review.ReviewStore = orig_store
