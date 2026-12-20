# -*- coding: utf-8 -*-
"""WF Color Inspector 只读索引 × 桌面查色器（Preview 3 数据增强）

定位：插件索引只做两件事——
  1) 补全 dd 索引里空着的厂家 / 面料 / 色号（单选字段的真实文字）；
  2) 在“查不到”时告诉用户：是色库根本没这条，还是有记录但缺标准色原图。

硬约束：
  * 只读：不写源表、不写插件索引、不下载图片。
  * 候选永不自动勾选：`identified_no_std` 走 pending，不进 auto_select。
  * 产品成图不冒充标准色图：证据分级里只有标准色原图算 strong。
"""
import json
import os
import re
import sys
import time

INDEX_NAME = 'latest.json'
_ENV = 'WF_PLUGIN_INDEX'
_TTL_ENV = 'WF_PLUGIN_CACHE_TTL_HOURS'
DEFAULT_TTL_H = 168.0   # 7 天：超过即视为「缓存过期」，避免把旧色库当最新用

STATE = {
    'loaded': False,
    'path': '',
    'source': '',          # custom / cache / bundled / dev
    'state': 'offline',    # connected / cache / stale / offline
    'version': '',
    'generated_at': '',
    'records': 0,
    'mtime': 0,
    'cache_mtime': 0,
    'cache_age_h': 0.0,
    'ttl_h': DEFAULT_TTL_H,
    'error': '',
    'enriched': 0,
    'filled': {'manufacturer': 0, 'fabric_name': 0, 'code': 0},
    'cached_at': '',
}
_ROWS = []          # 每行：dict（只保留需要的字段）
_BY_KEY = {}        # (sheet_id, rid) -> row
_BY_CODE = {}       # 归一化色号 -> [row]
_LOAD_MS = 0.0

SOURCE_LABEL = {
    'custom': '自定义索引文件',
    'cache': '本地缓存',
    'bundled': '安装包内置索引',
    'dev': '开发机索引',
}
STATE_LABEL = {
    'connected': '已连接',
    'cache': '离线缓存',
    'stale': '缓存过期',
    'offline': '未连接',
}
STATE_TONE = {
    'connected': 'success',
    'cache': 'warn',
    'stale': 'warn',
    'offline': 'danger',
}

STD_FIELD_RE = re.compile(r'标准色图片|标准色图|标准卡|对色图|色卡图')
PRINT_FIELD_RE = re.compile(r'印花图|印花')
PRODUCT_FIELD_RE = re.compile(r'产品图片|产品图|成图|模特|详情图|产品成片')


def _norm(s):
    return re.sub(r'\s+', '', str(s or '')).strip().upper()


def _candidate_paths():
    """按优先级返回 (路径, 来源) 列表。

    优先级：自定义索引 → 安装包/程序目录内置索引（数据源） → 本地缓存（兜底）。
    缓存排在最后，避免把「上次写下的副本」当成数据源，导致状态永远显示缓存。
    """
    names = []
    env = os.environ.get(_ENV, '').strip()
    if env:
        names.append((env, 'custom'))
    roots = []
    meipass = getattr(sys, '_MEIPASS', '')
    if meipass:
        roots.append((meipass, 'bundled'))
    if getattr(sys, 'frozen', False):
        roots.append((os.path.dirname(sys.executable), 'bundled'))
    here = os.path.dirname(os.path.abspath(__file__))
    roots.extend([(here, 'dev'), (os.path.dirname(here), 'dev')])
    for root, src in roots:
        names.append((os.path.join(root, 'plugin_index', INDEX_NAME), src))
        names.append((os.path.join(root, 'plugin_index',
                                   'wf-standard-colors-4190e0a4.json'), src))
    # 开发机直接读冻结索引（只读）
    names.append((r'E:\美工助手\WF-Color-Inspector\data\index\latest.json', 'dev'))
    data_name = os.environ.get('WF_APP_DATA_NAME', '标准色查询助手')
    la = os.environ.get('LOCALAPPDATA', '')
    if la:
        names.append((os.path.join(la, data_name, 'plugin_index', INDEX_NAME), 'cache'))
        names.append((os.path.join(la, '标准色查询助手_V4.1Preview',
                                   'plugin_index', INDEX_NAME), 'cache'))
    return names


def cache_ttl_hours():
    try:
        v = float(os.environ.get(_TTL_ENV, '') or DEFAULT_TTL_H)
        return v if v > 0 else DEFAULT_TTL_H
    except Exception:
        return DEFAULT_TTL_H


def _kind(item):
    field = str((item or {}).get('field') or '')
    kind = str((item or {}).get('kind') or '')
    if kind in ('standard', 'product', 'print', 'other'):
        return kind
    if STD_FIELD_RE.search(field):
        return 'standard'
    if PRINT_FIELD_RE.search(field):
        return 'print'
    if PRODUCT_FIELD_RE.search(field):
        return 'product'
    return 'other'


def _is_real_attachment(item):
    if item.get('resourceId'):
        return True
    return '/core/api/resources/' in str(item.get('url') or '')


def load(force=False):
    """读取冻结索引；失败不抛异常，返回空数据并记录原因（断连可降级）。"""
    global _ROWS, _BY_KEY, _BY_CODE, _LOAD_MS
    if STATE['loaded'] and not force:
        return STATE
    _ROWS, _BY_KEY, _BY_CODE = [], {}, {}
    t0 = time.time()
    path = ''
    source = ''
    doc = None
    errors = []
    for cand, src in _candidate_paths():
        if not cand or not os.path.isfile(cand):
            continue
        try:
            with open(cand, 'r', encoding='utf-8') as fh:
                doc = json.load(fh)
            path = cand
            source = src
            break
        except Exception as exc:  # 单个来源损坏时继续找下一个（含本地缓存）
            errors.append(f'{os.path.basename(cand)}: {exc}')
            doc = None
    if doc is None or not path:
        STATE.update(loaded=False, error='; '.join(errors[:2]) or 'index_missing',
                     path='', source='', state='offline')
        return STATE

    rows = doc.get('rows') or []
    tables = {t.get('name'): t.get('sheetId') for t in (doc.get('tables') or [])}
    for raw in rows:
        if str(raw.get('tier') or '') == 'excluded':
            continue
        sheet = str(raw.get('sheet') or '')
        sid = raw.get('sheetId') or tables.get(sheet) or ''
        rid = str(raw.get('recordId') or '')
        images = [i for i in (raw.get('images') or []) if _is_real_attachment(i)]
        kinds = [_kind(i) for i in images]
        row = {
            'sheet': sheet,
            'sheet_id': sid,
            'rid': rid,
            'tier': str(raw.get('tier') or 'candidate'),
            'vendor': str(raw.get('vendor') or '').strip(),
            'fabric': str(raw.get('fabric') or '').strip(),
            'code': str(raw.get('code') or '').strip(),
            'color': str(raw.get('color') or '').strip(),
            'brand': str(raw.get('brand') or '').strip(),
            'std_images': [i for i, k in zip(images, kinds) if k == 'standard'],
            'product_images': [i for i, k in zip(images, kinds) if k == 'product'],
            'print_images': [i for i, k in zip(images, kinds) if k == 'print'],
            'updated': raw.get('lastModifiedTime') or 0,
        }
        row['has_std'] = bool(row['std_images'])
        row['has_product'] = bool(row['product_images'])
        _ROWS.append(row)
        if sid and rid:
            _BY_KEY[(sid, rid)] = row
        for key in {_norm(row['code']), _norm(row['fabric'])}:
            if key:
                _BY_CODE.setdefault(key, []).append(row)

    _LOAD_MS = (time.time() - t0) * 1000
    ttl = cache_ttl_hours()
    age_h = 0.0
    if source == 'cache':
        try:
            age_h = max(0.0, (time.time() - os.path.getmtime(path)) / 3600.0)
        except Exception:
            age_h = 0.0
    if source == 'cache':
        state = 'stale' if age_h > ttl else 'cache'
    else:
        state = 'connected'
    STATE.update(
        loaded=True, path=path, source=source, state=state,
        version=str(doc.get('indexVersion') or ''),
        generated_at=str(doc.get('generatedAt') or raw_generated(doc)),
        records=len(_ROWS), mtime=os.path.getmtime(path), error='',
        cache_age_h=round(age_h, 1), ttl_h=ttl,
    )
    _write_cache(path, doc)
    return STATE


def cache_path():
    data_name = os.environ.get('WF_APP_DATA_NAME', '标准色查询助手')
    la = os.environ.get('LOCALAPPDATA', '')
    if not la:
        return ''
    return os.path.join(la, data_name, 'plugin_index', INDEX_NAME)


def _write_cache(src, doc):
    """把最后一次有效索引留成本地缓存：来源断开后仍能按上次快照查询。"""
    dst = cache_path()
    if not dst:
        return
    try:
        if os.path.abspath(src) == os.path.abspath(dst):
            return
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)
        os.replace(tmp, dst)
        STATE['cached_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        try:
            STATE['cache_mtime'] = os.path.getmtime(dst)
        except Exception:
            pass
    except Exception:
        pass


def raw_generated(doc):
    ts = doc.get('generatedAt') or doc.get('scannedAt') or ''
    if ts:
        return ts
    try:
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(
            STATE.get('path') or '')))
    except Exception:
        return ''


def meta():
    if not STATE['loaded']:
        load()
    st = dict(STATE)
    st['load_ms'] = round(_LOAD_MS, 1)
    st['generated_at'] = st['generated_at'] or raw_generated({})
    st['state_label'] = STATE_LABEL.get(st.get('state') or 'offline', '未连接')
    st['state_tone'] = STATE_TONE.get(st.get('state') or 'offline', 'danger')
    st['source_label'] = SOURCE_LABEL.get(st.get('source') or '', '')
    return st


def state_label():
    return meta()['state_label']


def state_tone():
    return meta()['state_tone']


def is_usable():
    """离线缓存与过期缓存仍可查询，只是要明确告诉用户不是最新。"""
    return bool(meta().get('loaded'))


def health_text():
    """状态文案：四种状态必须能一眼区分，不允许把缓存说成已连接。"""
    st = meta()
    src = st.get('source_label') or ''
    if not st.get('loaded'):
        return '未连接 · 无可用索引'
    head = st['state_label']
    ver = st.get('version') or '—'
    n = st.get('records') or 0
    if st['state'] == 'cache':
        return f"{head} · {ver} · {n:,} 条 · 缓存 {_age_text(st['cache_age_h'])}"
    if st['state'] == 'stale':
        ttl = float(st['ttl_h'] or 0)
        limit = f'{ttl / 24:.0f} 天' if ttl >= 48 else f'{max(1, round(ttl))} 小时'
        return (f"{head} · {ver} · {n:,} 条 · 缓存 {_age_text(st['cache_age_h'])}"
                f"（有效期 {limit}，已过期）")
    return f"{head} · {ver} · {n:,} 条" + (f" · {src}" if src == '自定义索引文件' else '')


def detail_text():
    """状态下方的一行解释：说清「你现在拿到的是什么」。"""
    st = meta()
    src = st.get('source_label') or ''
    if not st.get('loaded'):
        return '查色器按原有钉钉数据运行：无字段补全、无「已识别·缺标准图」诊断。'
    if st['state'] == 'connected':
        return f'数据源正常可用（{src}）· 字段补全与缺标准图诊断已启用。'
    if st['state'] == 'cache':
        return (f'数据源当前不可用，正在使用最后一次有效索引（{_age_text(st["cache_age_h"])}前的快照）。'
                '字段补全照常，但可能不是最新色库。')
    return ('本地缓存已超过有效期，正在使用旧快照；'
            '请重新同步或指定最新索引，否则字段补全与诊断可能过时。')


def _age_text(hours):
    h = float(hours or 0)
    if h < 1:
        return f'{max(1, int(round(h * 60)))} 分钟'
    if h < 48:
        return f'{h:.0f} 小时'
    return f'{h / 24:.0f} 天'


def stats():
    load()
    std = sum(1 for r in _ROWS if r['has_std'])
    prod = sum(1 for r in _ROWS if r['has_product'])
    base = sum(1 for r in _ROWS if r['tier'] == 'baseline')
    cand = len(_ROWS) - base
    return {
        'records': len(_ROWS), 'baseline': base, 'candidate': cand,
        'with_std_image': std, 'with_product_image': prod,
        'version': STATE['version'], 'path': STATE['path'],
        'state': STATE['state'], 'state_label': STATE_LABEL.get(STATE['state'], '未连接'),
        'source': STATE['source'], 'cache_age_h': STATE['cache_age_h'],
        'ttl_h': STATE['ttl_h'], 'load_ms': round(_LOAD_MS, 1),
    }


def enrich(records):
    """把插件索引里存在的记录，补上 dd 索引空着的结构化字段（就地修改）。

    只填空，不覆盖已有值——查色器自己的解析结果优先，避免把已验证数据改坏。
    """
    load()
    filled = {'manufacturer': 0, 'fabric_name': 0, 'code': 0}
    touched = 0
    if not _ROWS:
        STATE['enriched'] = 0
        STATE['filled'] = filled
        return filled
    for rec in records or []:
        sid = str(rec.get('sheet_id') or '')
        rid = str(rec.get('rid') or '')
        if not sid or not rid:
            continue
        row = _BY_KEY.get((sid, rid))
        if not row:
            continue
        changed = []
        if not str(rec.get('manufacturer') or '').strip() and row['vendor']:
            rec['_manufacturer_before'] = ''
            rec['manufacturer'] = row['vendor']
            filled['manufacturer'] += 1
            changed.append('manufacturer')
        if not str(rec.get('fabric_name') or '').strip() and row['fabric']:
            rec['_fabric_name_before'] = ''
            rec['fabric_name'] = row['fabric']
            filled['fabric_name'] += 1
            changed.append('fabric_name')
        has_code = str(rec.get('code') or '').strip() or str(rec.get('std_code') or '').strip()
        if not has_code and row['code']:
            rec['code'] = row['code']
            rec['codes'] = list(dict.fromkeys(list(rec.get('codes') or []) + [row['code']]))
            filled['code'] += 1
            changed.append('code')
        if changed:
            touched += 1
            rec['_plugin'] = {
                'version': STATE['version'],
                'filled': changed,
                'record_id': rid,
                'sheet_id': sid,
                'has_std_image': row['has_std'],
                'has_product_image': row['has_product'],
                'tier': row['tier'],
            }
    STATE['enriched'] = touched
    STATE['filled'] = filled
    return filled


def _req_vendor(req):
    return str(getattr(req, 'vendor', '') or getattr(req, 'brand', '') or '').strip()


def identify(req, limit=6):
    """查「色库有没有这条记录」：只用色号 + 面料做硬匹配，不做模糊猜测。"""
    load()
    codes = [c for c in (getattr(req, 'std_code', ''), getattr(req, 'code', '')) if c]
    fabric = str(getattr(req, 'fabric_name', '') or getattr(req, 'fabric', '') or '').strip()
    vendor = _req_vendor(req)
    keys = [k for k in (_norm(c) for c in codes) if k]
    if not keys:
        return []
    hits = {}
    for key in keys:
        for row in _BY_CODE.get(key, []):
            rid = row['rid']
            if row['code'] and _norm(row['code']) not in keys:
                continue
            score = 0
            if row['code'] and _norm(row['code']) in keys:
                score += 3
            if fabric and (fabric in row['fabric'] or row['fabric'] in fabric):
                score += 2
            if vendor and (vendor in row['vendor'] or row['vendor'] in vendor):
                score += 2
            if row['tier'] == 'baseline':
                score += 1
            if row['has_std']:
                score += 1
            best = hits.get(rid)
            if best is None or score > best[0]:
                hits[rid] = (score, row)
    ranked = sorted(hits.values(), key=lambda x: (-x[0], -int(x[1]['has_std'])))
    return [r for _s, r in ranked[:limit]]


def augment_results(results, max_rows=400):
    """给「查不到」的行补一条诊断：有记录但缺标准色原图。"""
    load()
    if not _ROWS:
        return results
    filled = 0
    for item in results or []:
        if filled >= max_rows:
            break
        st = str(item.get('v2_status') or '')
        if st not in ('no_card', 'coverage_gap', 'single_candidate_insufficient',
                      'color_missing_identity_candidate', 'ambiguous_color_missing_identity'):
            continue
        req = item.get('req')
        hits = identify(req)
        if not hits:
            continue
        std_hits = [h for h in hits if h['has_std']]
        if std_hits:
            # 有标准色原图的记录本该被引擎召回，这里不越权改判，只记诊断。
            item['plugin_hits'] = hits[:4]
            continue
        item['plugin_status_before'] = st
        item['v2_status'] = 'identified_no_std'
        item['v2_reason_codes'] = list(dict.fromkeys(
            list(item.get('v2_reason_codes') or []) + ['plugin_identified_no_std_image']))
        item['plugin_hits'] = hits[:4]
        filled += 1
    return results


def hits_payload(hits):
    """给 UI 用的精简结构（不带原始附件数组，避免详情面板卡顿）。"""
    out = []
    for h in hits or []:
        out.append({
            'sheet': h['sheet'], 'rid': h['rid'], 'vendor': h['vendor'],
            'fabric': h['fabric'], 'code': h['code'], 'color': h['color'],
            'tier': h['tier'], 'has_std': h['has_std'], 'has_product': h['has_product'],
            'std_url': (h['std_images'][0] or {}).get('url', '') if h['std_images'] else '',
            'product_url': (h['product_images'][0] or {}).get('url', '') if h['product_images'] else '',
        })
    return out

