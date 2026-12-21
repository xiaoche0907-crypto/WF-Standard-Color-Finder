# -*- coding: utf-8 -*-
import io
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, r'E:\标准色查找器\new-chat\标准色助手\V3.8.28_UIFix1\源码')
import core

tests = [
    '东方红，撞-["短袖T恤:大身:南翔纺织-2_28支腈棉-条纹CA066&CA079/(东方红，撞)"]',
    '大身:杰盛毛纱-2/28S高弹包芯纱-(莲花粉)',
    '短袖恤-杰盛毛纱-2/28S高弹包芯纱-E936/(莲花粉)',
    '上衣:佳润泰纺织-31016-430/(活性黑)',
    '大身:袋布领-盛氏布行-SD322/(粉色)',
    '黑色-["短袖T恤:大身:瑞利纺织-RL-20-条纹268&269/(黑色)"]',
]
for t in tests:
    for r in core.parse_requests(t):
        print('%-38s brand=%-8s vendor=%-10s std=%s color=%s' % (
            t[:36], r.brand, r.vendor, r.std_code, r.color))
