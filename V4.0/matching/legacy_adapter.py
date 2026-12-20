# -*- coding: utf-8 -*-
"""Legacy First 适配层：把 V3.8.28 的完整查询引擎原样接到新版 UI。

设计原则（监工指令 P0）：
- 不复制、不近似、不重写旧版召回/评分/排序/收窄逻辑，直接调用
  `源码/app_qt.py::search_dd_test_first` 这一个原始入口；
- 只补 `engine='legacy'` 标记，让新版界面走旧版自动勾选判据
  （候选唯一 或 首位分>=150，且非同码异色），其余字段原样透传；
- 本模块只读，不写库、不下载图片。
"""
from typing import Iterable, List, Sequence


def run_legacy_requests(reqs: Iterable, records: Sequence[dict],
                        category: str = '', shared: Sequence[dict] = None,
                        topn: int = 6, dd_topn: int = 5) -> List[dict]:
    import app_qt  # 源码目录下的旧版 Qt 应用模块，只借用其查询函数

    out = app_qt.search_dd_test_first(
        list(reqs or []), list(shared or []), list(records or []),
        category=category or '', topn=topn, dd_topn=dd_topn,
    )
    for item in out:
        item['engine'] = 'legacy'
    return out