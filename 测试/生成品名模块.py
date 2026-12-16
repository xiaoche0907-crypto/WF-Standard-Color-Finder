# -*- coding: utf-8 -*-
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
ui = json.loads((ROOT / '测试' / 'option_fabric_ui.json').read_text(encoding='utf-8'))
OVERRIDE = {
 'ZzJKjiblFT':'世博绒', 'SwVFmlfIwr':'彩棉拉架', 'o0DUWyPLUB':'HX6002',
 '9JjdifjzzR':'Z30097彩棉小卫衣', 'oSq3Sw3qcT':'HX9006',
 'X30pFoEl2C':'V3118不抓毛', 'uDdltOCBRY':'N86776-AS260407010',
 'TzcrSAFoKe':'RL-60', 'E80Aoup1Hw':'潮艺6002', 'oVhjGhM4kJ':'v31109锦双磨',
 'gLTVG7fkYI':'SD322', 'DC7jSq4TWD':'Z30097彩棉小卫衣',
 'BuOVT3cKz3':'KS060698CM-D-C1', 'YUoGh5rCQc':'SD2548',
 'WgxDThCX79':'10027（牛奶丝双面磨毛）', 'CbzYSZk2Xs':'RL-60',
 'mfFZCSWkaY':'SD301', 'WpVcwmwtCz':'SJ240841409-G',
 'H4c6Tc1WcU':'RL-20', 'WHiegl76Wa':'SD3118',
 'MP77MERHSK':'N86776-AS260407010', 'c7FgaubHXm':'A313',
 'jZnfNmTGKK':'JL061799CM', 'Rc1UiMdJQG':'V5766',
 '71JAdiJQCj':'2_48NM 美利奴羊毛混纺', 'xfHSiPtV5Q':'8258#日本棉卫衣',
 'OyLITQwH9K':'62138',
}
for k, v in OVERRIDE.items():
    ui[k] = v
from importlib import util
spec = util.spec_from_file_location('wl', ROOT / '测试' / '测试表面料品名白名单.py')
wl = util.module_from_spec(spec); spec.loader.exec_module(wl)
NAMES = list(wl.NAMES)
for v in ui.values():
    if v and v not in NAMES:
        NAMES.append(v)
print('NAMES', len(NAMES), 'mapped', sum(1 for v in ui.values() if v))
out = ['# -*- coding: utf-8 -*-',
       '"""测试表真实面料品名白名单与选项映射（从钉钉测试表筛选值读取）。"""',
       '', 'TEST_FABRIC_NAMES = (']
for n in NAMES:
    out.append('    %r,' % n)
out += [')', '', 'TEST_FABRIC_OPTION_MAP = {']
for k in sorted(ui):
    out.append('    %r: %r,' % (k, ui[k]))
out += ['}', '']
out += ['TEST_FABRIC_ALIASES = {',
        "    'C-41428': '彩棉拉架',",
        "    'EZTRD180': '世博绒',",
        "    'Z30097': 'Z30097彩棉小卫衣',",
        "    '瑞利加厚密根日本棉': '密根日本棉',",
        "    '支抗起球云感绒': '2_26支抗起球云感绒',",
        "    'N86776': 'N86776-AS260407010',",
        "    'RL757': 'RL757（磨毛）',",
        "    'RL702': 'RL702（磨毛）',",
        "    'RL1293': 'RL1293（抓毛）',",
        "    'YF1416': '14NM_仿牛绒',",
        "    'LS063': '2/28S高弹包芯纱',",
        "    'B0501': '6B0501',",
        "    '滑滑棉': '0996',",
        "    'V31109': 'v31109锦双磨',",
        "    'C026': '2-32支棉纱',",
        "    'WF021': '2/28仿羊绒',",
        "    'AC039': '2_16支腈棉',",
        "    'AC119': '2_28支腈棉',",
        '}', '',
        'def _norm(s):',
        "    return ''.join(str(s or '').split()).upper()",
        '',
        '_NORM = {_norm(n): n for n in TEST_FABRIC_NAMES}',
        '_ALIAS = {_norm(k): v for k, v in TEST_FABRIC_ALIASES.items()}',
        '',
        'def canonical_test_fabric(value):',
        '    """把任意旧值收敛到测试表真实品名；无法确定时返回空串，绝不编造。"""',
        "    s = str(value or '').strip()",
        '    if not s:',
        "        return ''",
        '    n = _norm(s)',
        '    if n in _NORM:',
        '        return _NORM[n]',
        '    if n in _ALIAS:',
        '        return _ALIAS[n]',
        '    # 带色号/后缀的写法（62090（...）、61086（...））：只接受唯一前缀匹配',
        '    hits = [name for key, name in _NORM.items() if key.startswith(n) or n.startswith(key)]',
        '    if len(set(hits)) == 1:',
        '        return hits[0]',
        '    # 中文别名片段（例如 瑞利彩棉拉架 -> 彩棉拉架）只接受唯一包含匹配',
        "    if any('\\u4e00' <= ch <= '\\u9fff' for ch in s):",
        '        hits = [name for key, name in _NORM.items() if n in key or key in n]',
        '        if len(set(hits)) == 1:',
        '            return hits[0]',
        "    return ''",
        '']
(ROOT / '源码' / 'fabric_names.py').write_text('\n'.join(out), encoding='utf-8')
print('written')
