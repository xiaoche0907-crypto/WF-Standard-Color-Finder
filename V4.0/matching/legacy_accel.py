# -*- coding: utf-8 -*-
"""Legacy 引擎加速：只给纯函数加记忆化，绝不改动匹配算法与判定顺序。

原则（监工 P1）：
- 不重写匹配、不改阈值、不改排序键、不改召回范围；
- 只对「同一个输入必然得到同一个输出」的纯函数做缓存：
  `core.norm_code`（字符串 → 字符串）、`core.norm_color`（字符串 → 字符串）、
  `core.color_signature`（记录对象 → 字符串）；
- 缓存按对象 id + 关键字段做键，避免同一记录被反复解析；
- 可随时 `uninstall()` 还原，便于 A/B 与回归。

安装前后必须跑全量一致性回归，结果必须逐条一致。
"""
from typing import Dict

_installed = False
_originals: Dict[str, object] = {}
_norm_code: Dict[str, str] = {}
_norm_color: Dict[str, str] = {}
_color_sig: Dict[tuple, str] = {}
_stats = {'norm_code_hit': 0, 'norm_code_miss': 0,
          'norm_color_hit': 0, 'norm_color_miss': 0,
          'color_sig_hit': 0, 'color_sig_miss': 0}


def install(core_module=None) -> bool:
    """幂等安装；返回是否本次新安装。"""
    global _installed
    if _installed:
        return False
    if core_module is None:
        import core as core_module  # type: ignore

    _originals['norm_code'] = core_module.norm_code
    _originals['norm_color'] = core_module.norm_color
    _originals['color_signature'] = core_module.color_signature
    _originals['module'] = core_module

    orig_norm_code = core_module.norm_code
    orig_norm_color = core_module.norm_color
    orig_color_signature = core_module.color_signature

    def norm_code(value):
        key = value
        try:
            hit = _norm_code.get(key)
        except TypeError:
            return orig_norm_code(value)
        if hit is not None:
            _stats['norm_code_hit'] += 1
            return hit
        _stats['norm_code_miss'] += 1
        out = orig_norm_code(value)
        _norm_code[key] = out
        return out

    def norm_color(value):
        key = value
        try:
            hit = _norm_color.get(key)
        except TypeError:
            return orig_norm_color(value)
        if hit is not None:
            _stats['norm_color_hit'] += 1
            return hit
        _stats['norm_color_miss'] += 1
        out = orig_norm_color(value)
        _norm_color[key] = out
        return out

    def color_signature(rec):
        try:
            key = (id(rec), rec.get('rid'), rec.get('color'), rec.get('fname'))
        except Exception:
            return orig_color_signature(rec)
        hit = _color_sig.get(key)
        if hit is not None:
            _stats['color_sig_hit'] += 1
            return hit
        _stats['color_sig_miss'] += 1
        out = orig_color_signature(rec)
        _color_sig[key] = out
        return out

    core_module.norm_code = norm_code
    core_module.norm_color = norm_color
    core_module.color_signature = color_signature
    _installed = True
    return True


def uninstall() -> bool:
    global _installed
    if not _installed:
        return False
    module = _originals.get('module')
    if module is not None:
        module.norm_code = _originals['norm_code']
        module.norm_color = _originals['norm_color']
        module.color_signature = _originals['color_signature']
    _norm_code.clear()
    _norm_color.clear()
    _color_sig.clear()
    _installed = False
    return True


def stats() -> dict:
    return dict(_stats)


def clear_caches() -> None:
    """批次之间调用；缓存只用于"同一批请求 + 同一个池"内的重复计算。"""
    _norm_code.clear()
    _norm_color.clear()
    _color_sig.clear()
    _score_dd.clear()
    _code_exact.clear()
    _tt_candidate.clear()


_deep_installed = False
_score_dd: Dict[tuple, float] = {}
_code_exact: Dict[tuple, bool] = {}
_tt_candidate: Dict[tuple, bool] = {}


def install_deep(core_module=None) -> bool:
    """在 install() 之上，再缓存「请求对象 × 记录对象」级别的判定结果。

    这些函数在同一次批量查询里会被重复调用（主池一次、回退池一次、候选收窄一次），
    结果只依赖请求对象与记录对象本身，因此可以按对象 id 记忆化。
    `clear_caches()` 负责在批次结束时清空，不会跨批次复用。
    """
    global _deep_installed
    if _deep_installed:
        return False
    if core_module is None:
        import core as core_module  # type: ignore
    install(core_module)

    orig_score_dd = core_module.score_dd
    orig_code_exact = core_module.test_table_code_exact
    orig_tt_candidate = core_module.test_table_candidate

    def score_dd(req, rec, *a, **kw):
        # 额外参数可能包含 set/dict（allowed_sheets、group_hits），用对象 id 组键；
        # 同一批次内这些对象不会被回收，id 复用不会造成错配，批次结束统一 clear。
        key = (id(req), id(rec), tuple(id(x) for x in a),
               tuple((k, id(v)) for k, v in sorted(kw.items())))
        hit = _score_dd.get(key, KeyError)
        if hit is not KeyError:
            return hit
        out = orig_score_dd(req, rec, *a, **kw)
        _score_dd[key] = out
        return out

    def test_table_code_exact(req, rec, *a, **kw):
        key = (id(req), id(rec), a, tuple(sorted(kw.items())))
        hit = _code_exact.get(key, KeyError)
        if hit is not KeyError:
            return hit
        out = orig_code_exact(req, rec, *a, **kw)
        _code_exact[key] = out
        return out

    def test_table_candidate(rec, req, *a, **kw):
        key = (id(rec), id(req), a, tuple(sorted(kw.items())))
        hit = _tt_candidate.get(key, KeyError)
        if hit is not KeyError:
            return hit
        out = orig_tt_candidate(rec, req, *a, **kw)
        _tt_candidate[key] = out
        return out

    core_module.score_dd = score_dd
    core_module.test_table_code_exact = test_table_code_exact
    core_module.test_table_candidate = tt_candidate_guard = test_table_candidate
    _originals['score_dd'] = orig_score_dd
    _originals['test_table_code_exact'] = orig_code_exact
    _originals['test_table_candidate'] = orig_tt_candidate
    _deep_installed = True
    return True