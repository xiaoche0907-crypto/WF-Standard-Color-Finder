# -*- coding: utf-8 -*-
"""把 Release 附件改成可读的 ASCII 文件名（中文名会被 GitHub 换成点号）。"""
import json
import os
import subprocess
import urllib.parse
import urllib.request

REPO = 'xiaoche0907-crypto/WF-Standard-Color-Finder'
BASE = 'E:\\标准色查找器\\new-chat\\标准色助手\\V3.8.28_UIFix1\\交付'

PAIRS = [
    ('WF沃芙_标准色查询助手_V3.8.28_UIFix3_安装包.exe',
     'WF-Standard-Color-Finder-V3.8.28-UIFix3-Setup.exe',
     'Windows 安装版 V3.8.28 UI Fix 3（覆盖安装即可）'),
    ('WF标准色查询助手_V3.8.28_UIFix3_便携版.zip',
     'WF-Standard-Color-Finder-V3.8.28-UIFix3-Portable.zip',
     '便携版 ZIP V3.8.28 UI Fix 3（解压整包后运行）'),
]


def token():
    out = subprocess.run(['git', 'credential', 'fill'],
                         input='protocol=https\nhost=github.com\n\n',
                         capture_output=True, text=True, cwd=BASE)
    for line in out.stdout.splitlines():
        if line.startswith('password='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('no token')


def req(url, method='GET', data=None, raw=None, ctype=None):
    r = urllib.request.Request(url, data=data, method=method)
    r.add_header('Authorization', 'token ' + token())
    r.add_header('Accept', 'application/vnd.github+json')
    r.add_header('User-Agent', 'wf-release-script')
    if ctype:
        r.add_header('Content-Type', ctype)
    with urllib.request.urlopen(r, timeout=3600) as resp:
        body = resp.read()
    return json.loads(body.decode('utf-8')) if body else {}


def main():
    rel = req('https://api.github.com/repos/%s/releases/tags/v3.8.28-uifix3' % REPO)
    rid = rel['id']
    for a in req('https://api.github.com/repos/%s/releases/%d/assets' % (REPO, rid)) or []:
        print('delete', a['name'])
        req('https://api.github.com/repos/%s/releases/assets/%d' % (REPO, a['id']), 'DELETE')

    for local, name, label in PAIRS:
        p = os.path.join(BASE, local)
        size = os.path.getsize(p)
        url = ('https://uploads.github.com/repos/%s/releases/%d/assets?name=%s&label=%s'
               % (REPO, rid, urllib.parse.quote(name), urllib.parse.quote(label)))
        r = urllib.request.Request(url, data=open(p, 'rb'), method='POST')
        r.add_header('Authorization', 'token ' + token())
        r.add_header('Content-Type', 'application/octet-stream')
        r.add_header('Content-Length', str(size))
        r.add_header('User-Agent', 'wf-release-script')
        print('uploading %s (%.1f MB) ...' % (name, size / 1048576), flush=True)
        with urllib.request.urlopen(r, timeout=3600) as resp:
            d = json.loads(resp.read().decode('utf-8'))
        print('  ok', d['name'], d['size'])

    final = req('https://api.github.com/repos/%s/releases/%d/assets' % (REPO, rid))
    for a in final:
        print('asset:', a['name'], '%.1f MB' % (a['size'] / 1048576), a['browser_download_url'])
    print('release:', rel['html_url'])


if __name__ == '__main__':
    main()
