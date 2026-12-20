# -*- coding: utf-8 -*-
"""四种连接状态的实测脚本：default / bad-custom / stale-cache / offline。"""
import os
import sys
import tempfile

SRC = r'E:\标准色查找器\new-chat\标准色助手\源码'
sys.path.insert(0, SRC)
os.environ.setdefault('WF_APP_DATA_NAME', '标准色查询助手_V4.1Preview')

mode = sys.argv[1] if len(sys.argv) > 1 else 'default'
bad = os.path.join(tempfile.gettempdir(), 'wf_bad_index.json')
if mode in ('bad', 'stale'):
    open(bad, 'w', encoding='utf-8').write('not json')
    os.environ['WF_PLUGIN_INDEX'] = bad
if mode == 'stale':
    os.environ['WF_PLUGIN_CACHE_TTL_HOURS'] = '0.001'

import plugin_index

if mode == 'offline':
    plugin_index._candidate_paths = lambda: []
elif mode in ('cache_only', 'stale_cache_only'):
    bad2 = os.path.join(tempfile.gettempdir(), 'wf_bad_index2.json')
    open(bad2, 'w', encoding='utf-8').write('not json')
    cache = plugin_index.cache_path()
    plugin_index._candidate_paths = lambda: [(bad2, 'custom'), (cache, 'cache')]
    if mode == 'stale_cache_only':
        os.environ['WF_PLUGIN_CACHE_TTL_HOURS'] = '0.001'

st = plugin_index.load()
print(mode)
print('  state      =', st.get('state'), plugin_index.state_label() if st.get('loaded') else '')
print('  source     =', st.get('source'))
print('  health     =', plugin_index.health_text())
print('  detail     =', plugin_index.detail_text())
print('  cache_age_h=', st.get('cache_age_h'), 'ttl=', st.get('ttl_h'))
print('  usable     =', plugin_index.is_usable())