# -*- coding: utf-8 -*-
"""一键检查更新 / 静默安装（UI Fix 2 加固版）。

更新源是一个 update.json，可以放在共享盘目录，也可以放在 HTTP 静态目录。
manifest 示例：
{
  "version": "3.8.28",
  "installer": "WF沃芙_标准色查询助手_安装包_v3.8.28.exe",   # Inno Setup 安装包
  "package":   "WF标准色查询助手_v3.8.28_portable.zip",       # 便携包（二选一）
  "sha256": "...",
  "size": 165694314,
  "notes": "本次更新内容",
  "published_at": "2026-12-15 10:00:00",
  "relaunch": "%LOCALAPPDATA%\\Programs\\标准色查询助手V2\\WF沃芙_标准色查询助手_v3.8.28.exe"
}

加固要点（UI Fix 2）：
  1. 检查/下载/安装全程不主动退出主程序；只有更新助手确认接管后才退出。
  2. 更新助手用「就绪握手文件」确认已启动，握手失败则放弃安装、主程序继续运行。
  3. 助手按 PID 等待主程序退出，不再按进程名误杀同名程序。
  4. 安装器退出码非 0 / 便携包解压失败 → 回滚并重新拉起旧版本。
  5. 全流程写 update.log。
"""
import hashlib
import json
import logging
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

APP_DIR = os.path.join(os.environ.get('LOCALAPPDATA', ''), '标准色查询助手')
CONFIG_FILE = os.path.join(APP_DIR, 'update_config.json')
UPDATE_DIR = os.path.join(APP_DIR, 'updates')

# 公司共享盘；管理员把 update.json 和安装包放到这个目录即可。
DEFAULT_MANIFEST = r'\\172.21.11.221\后期部\美工一组\_标准色查询助手软件更新\update.json'
LEGACY_MANIFEST = r'\\172.21.11.221\后期部\标准色\_软件更新\update.json'

USER_AGENT = 'WFColorHelper-Updater/2.0'


def _log():
    try:
        import wf_logging
        return wf_logging.update()
    except Exception:
        return logging.getLogger('wf.update')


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


def normalize_manifest(source):
    """只做路径转换，启动读取配置时不访问共享盘。"""
    source = source.strip()
    if not source or source.lower().startswith(('http:', 'https:', 'file:')):
        return source
    path = os.path.normpath(source)
    for manifest in (DEFAULT_MANIFEST, LEGACY_MANIFEST):
        if os.path.normcase(path) in (os.path.normcase(manifest),
                                     os.path.normcase(os.path.dirname(manifest))):
            return DEFAULT_MANIFEST
    return source


def load_config():
    for path in _config_candidates():
        if path and os.path.isfile(path):
            try:
                with open(path, 'r', encoding='utf-8-sig') as f:
                    data = json.load(f)
                source = str(data.get('manifest') or data.get('url') or '').strip()
                if source:
                    return {'manifest': normalize_manifest(source), 'path': path}
            except Exception:
                continue
    return {'manifest': DEFAULT_MANIFEST, 'path': ''}


def save_config(manifest):
    os.makedirs(APP_DIR, exist_ok=True)
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump({'manifest': normalize_manifest(manifest)}, f, ensure_ascii=False, indent=2)
    return CONFIG_FILE


def _read_url(url, timeout=8):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_manifest(source=None, timeout=8):
    source = normalize_manifest(source or load_config()['manifest'])
    log = _log()
    if not source:
        raise RuntimeError('未配置更新源')
    parsed = urllib.parse.urlparse(source)
    log.info('读取更新清单：%s', source)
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
    package = str(data.get('package') or '').strip()
    if not version or not (installer or package):
        raise RuntimeError('更新清单缺少 version 与 installer/package')
    sha = str(data.get('sha256') or '').strip().lower()
    if sha and len(sha) != 64:
        raise RuntimeError('更新清单 sha256 长度不正确')
    target = installer or package
    if parsed.scheme in ('http', 'https'):
        base = source.rsplit('/', 1)[0]
        target_url = urllib.parse.urljoin(base + '/', target)
    else:
        target_url = os.path.join(os.path.dirname(source), os.path.basename(target))
    data.update({
        'version': version,
        'installer': installer,
        'package': package,
        'installer_url': target_url,
        'sha256': sha,
        'notes': str(data.get('notes') or '').strip(),
        'relaunch': str(data.get('relaunch') or '').strip(),
        'source': source,
    })
    log.info('清单版本=%s 目标=%s sha256=%s', version, target,
             (sha[:12] + '…') if sha else '(未提供)')
    return data


def check_for_update(current_version):
    log = _log()
    log.info('开始检查更新，当前版本=%s', current_version)
    manifest = fetch_manifest()
    newer = is_newer(manifest['version'], current_version)
    log.info('检查结果：远端=%s 当前=%s 有新版=%s', manifest['version'], current_version, newer)
    return {
        'status': 'update' if newer else 'latest',
        'manifest': manifest,
        'current': current_version,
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


def download_package(manifest, progress=None, cancelled=None):
    """下载安装包/便携包到 %LOCALAPPDATA%\\标准色查询助手\\updates。

    返回本地路径；校验失败抛异常并清理半成品。
    """
    log = _log()
    os.makedirs(UPDATE_DIR, exist_ok=True)
    url = manifest['installer_url']
    name = os.path.basename(manifest.get('installer') or manifest.get('package') or url)
    safe = ''.join(ch for ch in name if ch not in '\\/:*?"<>|').strip() or 'update.bin'
    target = os.path.join(UPDATE_DIR, safe)
    part = target + '.part'
    if os.path.exists(part):
        try:
            os.remove(part)
        except OSError:
            pass
    total = int(manifest.get('size') or 0)
    done = 0
    log.info('开始下载：%s -> %s（预期 %s 字节）', url, target, total or '未知')
    try:
        if url.startswith(('http://', 'https://')):
            req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
            with urllib.request.urlopen(req, timeout=20) as r:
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
                raise RuntimeError('更新包不存在：' + url)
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
        if manifest.get('size') and int(manifest['size']) != done:
            raise RuntimeError('更新包大小不符：下载 %d 字节，清单 %s 字节' % (done, manifest['size']))
        if manifest.get('sha256'):
            got = _sha256(part).lower()
            if got != manifest['sha256']:
                raise RuntimeError('更新包校验失败（sha256 不一致），已删除下载文件')
        os.replace(part, target)
    except Exception as exc:
        log.error('下载失败：%s', exc)
        try:
            if os.path.exists(part):
                os.remove(part)
        except OSError:
            pass
        raise
    if progress:
        progress(100)
    log.info('下载完成并校验通过：%s（%d 字节）', target, done)
    return target


# 兼容旧接口名
def download_installer(manifest, progress=None, cancelled=None):
    return download_package(manifest, progress=progress, cancelled=cancelled)


HELPER_PS1 = r'''param(
  [int]$TargetPid,
  [string]$Package,
  [string]$Kind,
  [string]$AppDir,
  [string]$Relaunch,
  [string]$FlagFile,
  [string]$LogFile,
  [string]$WorkDir
)
$ErrorActionPreference = 'Continue'

function Write-Log([string]$msg) {
  try {
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
    Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8
  } catch {}
}

function Start-App([string]$path) {
  try {
    if ($path -and (Test-Path -LiteralPath $path)) {
      Start-Process -FilePath $path -WorkingDirectory (Split-Path -Parent $path)
      Write-Log "已重新启动：$path"
      return $true
    }
  } catch {
    Write-Log "重启失败：$($_.Exception.Message)"
  }
  return $false
}

Write-Log "更新助手启动 pid=$TargetPid kind=$Kind package=$Package appdir=$AppDir"
# 就绪握手：主程序看到该文件才允许退出
try {
  Set-Content -LiteralPath $FlagFile -Value 'ready' -Encoding ASCII
  Write-Log '就绪握手已写入'
} catch {
  Write-Log "握手文件写入失败：$($_.Exception.Message)"
  exit 9
}

# 等待主程序退出（最多 120 秒）
$deadline = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $deadline) {
  $p = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
  if (-not $p) { break }
  Start-Sleep -Milliseconds 500
}
$still = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
if ($still) {
  Write-Log '主程序 120 秒内未退出，放弃安装'
  Start-App $Relaunch
  exit 10
}
Write-Log '主程序已退出，开始安装'

$ok = $false
if ($Kind -eq 'installer') {
  try {
    $args = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CLOSEAPPLICATIONS', '/NOCANCEL')
    $p = Start-Process -FilePath $Package -ArgumentList $args -Wait -PassThru
    $code = $p.ExitCode
    Write-Log "安装器退出码=$code"
    if ($code -eq 0 -or $code -eq 3010) { $ok = $true }
  } catch {
    Write-Log "安装器启动失败：$($_.Exception.Message)"
  }
} else {
  # 便携包：备份 -> 解压覆盖 -> 校验 -> 失败回滚
  $backup = Join-Path $WorkDir 'backup'
  $stage = Join-Path $WorkDir 'stage'
  try {
    Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive -LiteralPath $Package -DestinationPath $stage -Force
    $root = $stage
    $inner = Get-ChildItem -LiteralPath $stage -Directory | Select-Object -First 1
    if ($inner -and -not (Get-ChildItem -LiteralPath $stage -File | Select-Object -First 1)) { $root = $inner.FullName }
    if (Test-Path -LiteralPath $backup) { Remove-Item -LiteralPath $backup -Recurse -Force }
    Copy-Item -LiteralPath $AppDir -Destination $backup -Recurse -Force
    Write-Log "已备份到 $backup"
    Get-ChildItem -LiteralPath $root -Force | ForEach-Object {
      Copy-Item -LiteralPath $_.FullName -Destination $AppDir -Recurse -Force
    }
    if (Test-Path -LiteralPath $Relaunch) {
      $ok = $true
      Write-Log '便携包覆盖完成'
    } else {
      Write-Log "覆盖后未找到主程序：$Relaunch"
    }
  } catch {
    Write-Log "便携包更新失败：$($_.Exception.Message)"
  }
  if (-not $ok -and (Test-Path -LiteralPath $backup)) {
    try {
      Get-ChildItem -LiteralPath $backup -Force | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $AppDir -Recurse -Force
      }
      Write-Log '已回滚到备份版本'
    } catch {
      Write-Log "回滚失败：$($_.Exception.Message)"
    }
  }
}

if ($ok) {
  Write-Log '更新成功，准备重启'
  Start-Sleep -Seconds 1
  Start-App $Relaunch
} else {
  Write-Log '更新失败，恢复旧版本运行'
  Start-App $Relaunch
}
Start-Sleep -Seconds 2
Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
'''


def _powershell_exe():
    p = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'),
                     r'System32\WindowsPowerShell\v1.0\powershell.exe')
    return p if os.path.isfile(p) else 'powershell'


def start_update(package_path, manifest, app_dir=None, relaunch=None, timeout=8):
    """启动更新助手并等待其就绪握手。

    返回 (ok, message)。ok=False 时主程序必须保持运行。
    """
    log = _log()
    app_dir = os.path.abspath(app_dir or os.path.dirname(os.path.abspath(sys.executable)))
    rel = relaunch or manifest.get('relaunch') or os.path.join(
        app_dir, os.path.basename(sys.executable))
    kind = 'package' if manifest.get('package') else 'installer'
    work = os.path.join(UPDATE_DIR, 'helper_%d' % int(time.time()))
    os.makedirs(work, exist_ok=True)
    helper = os.path.join(work, 'wf_update_helper.ps1')
    flag = os.path.join(work, 'ready.flag')
    logfile = os.path.join(work, 'helper.log')
    try:
        with open(helper, 'w', encoding='utf-8-sig') as f:
            f.write(HELPER_PS1)
    except Exception as exc:
        log.error('写更新助手脚本失败：%s', exc)
        return False, '写更新助手脚本失败：%s' % exc

    args = [
        _powershell_exe(), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
        '-File', helper,
        '-TargetPid', str(os.getpid()),
        '-Package', package_path,
        '-Kind', kind,
        '-AppDir', app_dir,
        '-Relaunch', rel,
        '-FlagFile', flag,
        '-LogFile', logfile,
        '-WorkDir', work,
    ]
    creationflags = 0
    if os.name == 'nt':
        # 注意：不能带 DETACHED_PROCESS —— PowerShell 5.1 在无控制台时会静默退出（返回码 0、脚本不执行）。
        creationflags = (getattr(subprocess, 'CREATE_NO_WINDOW', 0) |
                         getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
    try:
        proc = subprocess.Popen(args, close_fds=True, creationflags=creationflags,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except Exception as exc:
        log.error('启动更新助手失败：%s', exc)
        return False, '启动更新助手失败：%s' % exc

    deadline = time.time() + timeout
    while time.time() < deadline:
        if os.path.exists(flag):
            log.info('更新助手已就绪（pid=%s），可以退出主程序', proc.pid)
            return True, ''
        if proc.poll() is not None:
            detail = ''
            try:
                with open(logfile, 'r', encoding='utf-8', errors='replace') as f:
                    detail = f.read()[-600:]
            except OSError:
                pass
            log.error('更新助手提前退出，返回码=%s，日志：%s', proc.returncode, detail)
            return False, '更新助手启动后立即退出（返回码 %s）。%s' % (proc.returncode, detail)
        time.sleep(0.2)
    log.error('更新助手 %s 秒内未就绪，放弃本次安装', timeout)
    try:
        proc.kill()
    except Exception:
        pass
    return False, '更新助手未能在 %d 秒内就绪，已取消安装，程序继续运行。' % timeout


def launch_installer(installer_path, manifest=None, app_dir=None):
    """兼容旧调用：启动助手并返回 (ok, msg)。退出主程序由调用方在 ok=True 后决定。"""
    return start_update(installer_path, manifest or {}, app_dir=app_dir)
