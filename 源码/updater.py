# -*- coding: utf-8 -*-
"""一键检查更新 / 静默安装。

更新源是一个 update.json，可以放在共享盘目录，也可以放在 HTTP 静态目录。
manifest 示例：
{
  "version": "3.8.6",
  "installer": "WF沃芙_标准色查询助手_安装包_v3.8.6.exe",
  "sha256": "...",
  "size": 165694314,
  "notes": "本次更新内容",
  "published_at": "2026-12-15 10:00:00"
}
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

APP_DIR = os.path.join(os.environ.get('LOCALAPPDATA', ''),
                       os.environ.get('WF_APP_DATA_NAME', '标准色查询助手'))
CONFIG_FILE = os.path.join(APP_DIR, 'update_config.json')
UPDATE_DIR = os.path.join(APP_DIR, 'updates')

# 公司共享盘；管理员把 update.json 和安装包放到这个目录即可。
DEFAULT_MANIFEST = r'\\172.21.11.221\后期部\标准色\_软件更新\update.json'


def version_tuple(v):
    nums = []
    for part in str(v or '').strip().lstrip('vV').replace('-', '.').split('.'):
        digits = ''.join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 4:
        nums.append(0)
    return tuple(nums[:4])


def is_newer(remote, current):
    return version_tuple(remote) > version_tuple(current)


def _config_candidates():
    return [
        CONFIG_FILE,
        os.path.join(os.path.dirname(os.path.abspath(sys.executable)), 'update_config.json'),
        os.path.join(getattr(sys, '_MEIPASS', ''), 'update_config.json'),
    ]


def load_config():
    for path in _config_candidates():
        if path and os.path.isfile(path):
            try:
                with open(path, 'r', encoding='utf-8-sig') as f:
                    data = json.load(f)
                source = str(data.get('manifest') or data.get('url') or '').strip()
                if source:
                    return {'manifest': source, 'path': path}
            except Exception:
                continue
    return {'manifest': DEFAULT_MANIFEST, 'path': ''}


def save_config(manifest):
    os.makedirs(APP_DIR, exist_ok=True)
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump({'manifest': manifest}, f, ensure_ascii=False, indent=2)
    return CONFIG_FILE


def _read_url(url, timeout=8):
    req = urllib.request.Request(url, headers={'User-Agent': 'WFColorHelper-Updater/1.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_manifest(source=None, timeout=8):
    source = (source or load_config()['manifest']).strip()
    if not source:
        raise RuntimeError('未配置更新源')
    parsed = urllib.parse.urlparse(source)
    if parsed.scheme in ('http', 'https'):
        raw = _read_url(source, timeout=timeout)
    else:
        path = source
        if parsed.scheme == 'file':
            path = urllib.request.url2pathname(parsed.path)
        if not os.path.isfile(path):
            raise RuntimeError('更新清单不存在：' + path)
        with open(path, 'rb') as f:
            raw = f.read()
    try:
        data = json.loads(raw.decode('utf-8-sig'))
    except Exception as exc:
        raise RuntimeError('更新清单格式错误：%s' % exc)
    version = str(data.get('version') or '').strip()
    installer = str(data.get('installer') or '').strip()
    if not version or not installer:
        raise RuntimeError('更新清单缺少 version / installer')
    sha = str(data.get('sha256') or '').strip().lower()
    if sha and len(sha) != 64:
        raise RuntimeError('更新清单 sha256 长度不正确')
    if parsed.scheme in ('http', 'https'):
        base = source.rsplit('/', 1)[0]
        installer_url = urllib.parse.urljoin(base + '/', installer)
    else:
        installer_url = os.path.join(os.path.dirname(source), os.path.basename(installer))
    data.update({
        'version': version,
        'installer': installer,
        'installer_url': installer_url,
        'sha256': sha,
        'notes': str(data.get('notes') or '').strip(),
        'source': source,
    })
    return data


def check_for_update(current_version):
    manifest = fetch_manifest()
    return {
        'status': 'update' if is_newer(manifest['version'], current_version) else 'latest',
        'manifest': manifest,
    }


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def download_installer(manifest, progress=None, cancelled=None):
    os.makedirs(UPDATE_DIR, exist_ok=True)
    name = os.path.basename(manifest['installer'])
    safe = ''.join(ch for ch in name if ch not in '\\/:*?"<>|').strip() or 'installer.exe'
    target = os.path.join(UPDATE_DIR, safe)
    part = target + '.part'
    if os.path.exists(part):
        os.remove(part)
    url = manifest['installer_url']
    total = int(manifest.get('size') or 0)
    done = 0
    if url.startswith(('http://', 'https://')):
        req = urllib.request.Request(url, headers={'User-Agent': 'WFColorHelper-Updater/1.0'})
        with urllib.request.urlopen(req, timeout=15) as r:
            total = int(r.headers.get('Content-Length') or total or 0)
            with open(part, 'wb') as f:
                while True:
                    if cancelled and cancelled():
                        raise RuntimeError('已取消下载')
                    chunk = r.read(512 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress and total:
                        progress(min(99, int(done * 100 / total)))
    else:
        if not os.path.isfile(url):
            raise RuntimeError('安装包不存在：' + url)
        total = total or os.path.getsize(url)
        with open(url, 'rb') as src, open(part, 'wb') as dst:
            while True:
                if cancelled and cancelled():
                    raise RuntimeError('已取消下载')
                chunk = src.read(512 * 1024)
                if not chunk:
                    break
                dst.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(min(99, int(done * 100 / total)))
    if progress:
        progress(100)
    if manifest.get('sha256'):
        if _sha256(part).lower() != manifest['sha256']:
            os.remove(part)
            raise RuntimeError('安装包校验失败，已删除下载文件')
    os.replace(part, target)
    return target


def launch_installer(installer_path):
    """启动一个延迟脚本：等当前程序退出后静默安装，再启动最新版。"""
    exe_name = os.path.basename(sys.executable)
    process_name = os.path.splitext(exe_name)[0]
    fd, helper = tempfile.mkstemp(prefix='wf_update_', suffix='.ps1')
    os.close(fd)
    script = r'''param([string]$Installer, [string]$ProcessName)
$ErrorActionPreference = 'SilentlyContinue'
Start-Sleep -Seconds 2
Get-Process -Name $ProcessName | Stop-Process -Force
Start-Sleep -Seconds 1
Start-Process -FilePath $Installer -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait
$appDir = Join-Path $env:LOCALAPPDATA 'Programs\标准色查询助手V2'
$app = Get-ChildItem -LiteralPath $appDir -File -Filter 'WF沃芙_标准色查询助手_v*.exe' |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($app) { Start-Process -FilePath $app.FullName }
Start-Sleep -Seconds 1
Remove-Item -LiteralPath $PSCommandPath -Force
'''
    with open(helper, 'w', encoding='utf-8-sig') as f:
        f.write(script)
    creationflags = 0
    if os.name == 'nt':
        creationflags = getattr(subprocess, 'DETACHED_PROCESS', 0) | \
            getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    subprocess.Popen(
        ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
         '-File', helper, '-Installer', installer_path, '-ProcessName', process_name],
        close_fds=True, creationflags=creationflags)
    return helper
