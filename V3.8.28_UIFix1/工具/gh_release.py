# -*- coding: utf-8 -*-
"""用 GitHub API 创建 Release 并上传安装包/便携版。

token 从 git credential helper 取，不落盘、不打印。
"""
import json
import os
import subprocess
import sys
import urllib.request

REPO = 'xiaoche0907-crypto/WF-Standard-Color-Finder'
TAG = 'v3.8.28-uifix3'
BASE = 'E:\\标准色查找器\\new-chat\\标准色助手\\V3.8.28_UIFix1\\交付'

BODY = """## V3.8.28 UI Fix 3 · 业务逻辑修正

在 V3.8.28 原版基础上，只动了授权的三处，匹配引擎其余部分保持原样。

### P0-1 标准色号优先
- 深兰 / 深蓝 等色名用字差异不再导致同号标准色被排除（仅匹配时归一，不改原始色单与色库）
- 「兰花」等词已排除，不做全局「兰」字替换
- 候选为空时，按「同标准色号 + 同厂家 + 面料证据」给出待确认候选，最多 8 条

### 厂家字段解析修复
- `短袖T恤 / 大身 / 袋布 / 领 / 袖` 等品类词不再被误判为厂家
- 旧审查库中「短袖恤」110 条、「袋布领」7 条假厂家已消失

### P0-2 审查面板重构：查不到色号审查 → 色单查询审查
- 按查询批次落库：完整原始色单、行号、解析结果、候选数、未匹配原因、处理状态
- 未匹配原因八分类，只有核实缺失才进「缺失色号」统计
- 三分页：色单记录 / 缺失色号 / 异常匹配；支持复制、重查、导出 CSV、标记已处理
- 旧记录降级为「历史只读视图」，不改写、不伪造

### P0-3 全量回归（原版 vs Fix3，双引擎各 10,831 条）
| 指标 | 结果 |
| --- | --- |
| 匹配结果完全一致 | 10,751 |
| 新增命中 | 43（全部同号兜底，且全部命中请求标注色号） |
| 原有命中丢失 | 0 |
| 原有正确勾选丢失 | 0 |
| 新增错误自动勾选 | 0 |
| top1 变化 | 37（6 条转为正确，31 条两侧标注均不符需人工抽查） |

### 另含 Fix1 / Fix2
- 上下分区布局：色单输入横跨全宽、结果区 72% / 图片区 28% 可收起
- 同步时间四态 + 完整日期，重启保留，失败不覆盖上次成功时间
- 检查更新闪退修复（就绪握手、PID 跟随、sha256 双校验、失败回滚）
- 本地日志：`%LOCALAPPDATA%\\WF标准色查询助手\\logs\\`

### 使用
- 安装版：下载 `Setup.exe` 双击安装，桌面快捷方式启动，覆盖安装不影响配置与色库索引
- 便携版：解压整个目录后运行 exe，不可只拷 exe
"""

ASSETS = [
    ('WF沃芙_标准色查询助手_V3.8.28_UIFix3_安装包.exe', 'Windows 安装版（Setup.exe，普通用户用）'),
    ('WF标准色查询助手_V3.8.28_UIFix3_便携版.zip', '便携版 ZIP（解压即用，验收/内测用）'),
]


def token():
    out = subprocess.run(['git', 'credential', 'fill'],
                         input='protocol=https\nhost=github.com\n\n',
                         capture_output=True, text=True, cwd=BASE)
    for line in out.stdout.splitlines():
        if line.startswith('password='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('no token')


def api(url, data=None, method='GET'):
    tk = token()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header('Authorization', 'token ' + tk)
    req.add_header('Accept', 'application/vnd.github+json')
    req.add_header('User-Agent', 'wf-release-script')
    if data is not None:
        req.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode('utf-8'))


def upload(rid, path, label):
    tk = token()
    name = os.path.basename(path)
    size = os.path.getsize(path)
    url = 'https://uploads.github.com/repos/%s/releases/%d/assets?name=%s' % (REPO, rid, urllib.parse.quote(name))
    req = urllib.request.Request(url, data=open(path, 'rb'), method='POST')
    req.add_header('Authorization', 'token ' + tk)
    req.add_header('Content-Type', 'application/octet-stream')
    req.add_header('Content-Length', str(size))
    req.add_header('User-Agent', 'wf-release-script')
    print('uploading %s (%.1f MB) ...' % (name, size / 1048576), flush=True)
    with urllib.request.urlopen(req, timeout=3600) as r:
        d = json.loads(r.read().decode('utf-8'))
    print('  ok', d.get('name'), d.get('size'))


if __name__ == '__main__':
    import urllib.parse
    body = json.dumps({'tag_name': TAG, 'name': 'V3.8.28 UI Fix 3',
                       'body': BODY, 'draft': False, 'prerelease': False}).encode('utf-8')
    try:
        rel = api('https://api.github.com/repos/%s/releases' % REPO, body, 'POST')
    except Exception as exc:
        print('create release failed:', exc)
        sys.exit(1)
    print('release created id=%s url=%s' % (rel['id'], rel['html_url']))
    for fn, label in ASSETS:
        p = os.path.join(BASE, fn)
        if not os.path.exists(p):
            print('missing', fn)
            continue
        upload(rel['id'], p, label)
    print('done', rel['html_url'])
