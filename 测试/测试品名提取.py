# -*- coding: utf-8 -*-
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd
from core import extract_fabric_name

notes = [
    '瑞利针织-彩棉拉架 C-41428-B.png',
    '瑞利-彩棉拉架-D-12-灰色；罗纹：瑞利-潮牌棉11-335#灰色.jpg',
    '瑞利纺织-瑞利180g彩棉拉架-(20)酒红色.jpg',
    '瑞利世博绒_20_深灰色-EZtrd180.jpg',
    '瑞利纺织-世博绒-92.jpg',
    '驼色-[__大身_佳润泰纺织-Z30097（高牢度）-20.jpg',
    '肉蔻色-[_大身_天壹毛纱-2_28S高弹包芯纱-9547(WF125)_(肉蔻色)_].png',
    '黑色-[_大身_杰盛毛纱-2_28S 高弹包芯纱-E601(WF006)_(黑色)_].png',
    '盛氏布行-SD322_-世博绒优化版-100(WF003)_(咖啡灰).jpg',
    '白色-[_大身_宏兴布行-宏兴布行-HX6002-39(WF036)_(固色黑)_].jpg',
]
for n in notes:
    print(repr(n))
    print('  extract', repr(extract_fabric_name(n)))
    print('  product', repr(dd._test_note_product(n)))
