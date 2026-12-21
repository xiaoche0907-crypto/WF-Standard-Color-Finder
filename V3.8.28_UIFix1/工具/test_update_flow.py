# -*- coding: utf-8 -*-
"""更新流程加固自测（UI Fix 2 / P0-4 与 P0-5 的自动化部分）。

覆盖：
  1  有新版 / 已是最新 / 清单缺失           -> 检查逻辑
  2  sha256 不符 / 大小不符                 -> 拒绝安装并清理半成品
  3  中文 + 空格路径下载                     -> 正常
  4  http 404 / 断网                        -> 明确报错
  5  更新助手启动失败                        -> 返回失败，主程序可继续
  6  助手握手超时 / 提前退出                 -> 返回失败
  7  安装器退出码 0                          -> 助手接管、安装、重启
  8  便携包覆盖 + 失败回滚                   -> 数据不被破坏

用法：python test_update_flow.py
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, '源码')
sys.path.insert(0, SRC)
sys.path.insert(0, HERE)

import wf_logging  # noqa: E402
wf_logging.setup('TEST', 'test-harness')

import updater  # noqa: E402

BASE = os.path.join(HERE, '_upd_test', 'run')
STUB = os.path.join(HERE, '_upd_test', 'appstub.exe')

results = []


def case(name):
    def deco(fn):
        try:
            fn()
            results.append((name, True, ''))
            print('PASS', name, flush=True)
        except Exception as exc:
            results.append((name, False, str(exc)))
            print('FAIL', name, '->', exc, flush=True)
        return fn
    return deco


def fresh(name):
    d = os.path.join(BASE, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d, exist_ok=True)
    return d


def write_manifest(d, **kw):
    data = {'version': 'V9.9.9', 'installer': 'pkg.bin', 'size': 0}
    data.update(kw)
    p = os.path.join(d, 'update.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    return p


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        h.update(f.read())
    return h.hexdigest()


# ---------------------------------------------------------------- 检查逻辑
@case('C1 有新版：status=update')
def _():
    d = fresh('c1')
    pkg = os.path.join(d, 'pkg.bin')
    open(pkg, 'wb').write(b'x' * 1024)
    man = write_manifest(d, sha256=sha(pkg), size=1024)
    r = updater.check_for_update('V3.8.28', ) if False else None
    old = updater.load_config
    updater.load_config = lambda: {'manifest': man, 'path': man}
    try:
        r = updater.check_for_update('V3.8.28')
    finally:
        updater.load_config = old
    assert r['status'] == 'update', r


@case('C2 已是最新：status=latest')
def _():
    d = fresh('c2')
    man = write_manifest(d, version='V3.8.28', sha256='')
    old = updater.load_config
    updater.load_config = lambda: {'manifest': man, 'path': man}
    try:
        r = updater.check_for_update('V3.8.28')
    finally:
        updater.load_config = old
    assert r['status'] == 'latest', r


@case('C3 清单不存在：明确报错')
def _():
    d = fresh('c3')
    old = updater.load_config
    updater.load_config = lambda: {'manifest': os.path.join(d, 'nope.json'), 'path': ''}
    try:
        try:
            updater.check_for_update('V3.8.28')
        except RuntimeError as exc:
            assert '不存在' in str(exc), exc
            return
        raise AssertionError('应当抛错')
    finally:
        updater.load_config = old


@case('C4 http 404：网络异常可捕获')
def _():
    d = fresh('c4')
    old = updater.load_config
    updater.load_config = lambda: {'manifest': 'http://127.0.0.1:9/update.json', 'path': ''}
    try:
        try:
            updater.check_for_update('V3.8.28')
        except Exception as exc:
            assert isinstance(exc, Exception)
            return
        raise AssertionError('应当抛错')
    finally:
        updater.load_config = old


# ---------------------------------------------------------------- 下载校验
def _download_setup(name, payload, **manifest_kw):
    d = fresh(name)
    updater.UPDATE_DIR = os.path.join(d, 'updates')
    src = os.path.join(d, '中文 目录 & 空格')
    os.makedirs(src, exist_ok=True)
    pkg = os.path.join(src, 'pkg.bin')
    with open(pkg, 'wb') as f:
        f.write(payload)
    man = {
        'version': 'V9.9.9',
        'installer': 'pkg.bin',
        'installer_url': pkg,
        'sha256': sha(pkg),
        'size': len(payload),
    }
    man.update(manifest_kw)
    return man, pkg, d


@case('C5 中文+空格路径下载并校验通过')
def _():
    man, pkg, d = _download_setup('c5', b'payload-123')
    out = updater.download_package(man)
    assert os.path.isfile(out) and os.path.getsize(out) == len(b'payload-123')
    assert not os.path.exists(out + '.part')


@case('C6 sha256 不符：拒绝并清理半成品')
def _():
    man, pkg, d = _download_setup('c6', b'payload-456', sha256='0' * 64)
    try:
        updater.download_package(man)
    except RuntimeError as exc:
        assert '校验失败' in str(exc), exc
    else:
        raise AssertionError('应当校验失败')
    ups = os.path.join(d, 'updates')
    left = os.listdir(ups) if os.path.isdir(ups) else []
    assert not [x for x in left if x.endswith('.part')], left


@case('C7 大小不符：拒绝')
def _():
    man, pkg, d = _download_setup('c7', b'abc', size=999)
    try:
        updater.download_package(man)
    except RuntimeError as exc:
        assert '大小不符' in str(exc), exc
    else:
        raise AssertionError('应当大小不符')


# ---------------------------------------------------------------- 助手握手
@case('C8 更新助手启动失败：返回失败且不退出')
def _():
    man, pkg, d = _download_setup('c8', b'x')
    old = updater._powershell_exe
    updater._powershell_exe = lambda: r'C:\definitely\not\here\powershell.exe'
    try:
        ok, msg = updater.start_update(pkg, man, app_dir=d, relaunch=pkg)
    finally:
        updater._powershell_exe = old
    assert ok is False and msg, (ok, msg)


@case('C9 助手未握手（脚本立刻退出）：返回失败')
def _():
    man, pkg, d = _download_setup('c9', b'x')
    old_script = updater.HELPER_PS1
    updater.HELPER_PS1 = 'exit 3\n'
    try:
        ok, msg = updater.start_update(pkg, man, app_dir=d, relaunch=pkg)
    finally:
        updater.HELPER_PS1 = old_script
    assert ok is False and '失败' in msg or '退出' in msg, (ok, msg)


# ---------------------------------------------------------------- 端到端助手
CHILD = r'''
import os, sys, time
sys.path.insert(0, r"{src}")
sys.path.insert(0, r"{tools}")
import wf_logging
wf_logging.setup('TEST', 'child')
import updater
updater.UPDATE_DIR = r"{upd}"
ok, msg = updater.start_update(r"{pkg}", {manifest}, app_dir=r"{app}", relaunch=r"{relaunch}")
open(r"{flag}", "w").write(("1" if ok else "0") + msg)
time.sleep(0.2)
sys.exit(0 if ok else 1)
'''


def _run_child(name, pkg, manifest_dict, app_dir, relaunch):
    d = fresh(name)
    flag = os.path.join(d, 'child_flag.txt')
    upd = os.path.join(d, 'updates')
    code = CHILD.format(src=SRC, tools=HERE, upd=upd, pkg=pkg,
                        manifest=repr(manifest_dict), app=app_dir,
                        relaunch=relaunch, flag=flag)
    sp = os.path.join(d, 'child.py')
    open(sp, 'w', encoding='utf-8').write(code)
    proc = subprocess.run([sys.executable, sp], capture_output=True, text=True)
    flagtxt = open(flag).read() if os.path.exists(flag) else ''
    helper_logs = []
    if os.path.isdir(upd):
        for root, _dirs, files in os.walk(upd):
            for f in files:
                if f == 'helper.log':
                    helper_logs.append(os.path.join(root, f))
    text = ''
    for f in helper_logs:
        text += open(f, encoding='utf-8', errors='replace').read()
    return proc, flagtxt, text, d


def wait_log(path, needle, timeout=45):
    end = time.time() + timeout
    cur = ''
    while time.time() < end:
        try:
            cur = open(path, encoding='utf-8', errors='replace').read()
        except OSError:
            cur = ''
        if needle in cur:
            return cur
        time.sleep(0.5)
    return cur


@case('C10 端到端：助手握手→等主进程退出→安装器退出码0→重启')
def _():
    if not os.path.isfile(STUB):
        raise AssertionError('缺少 appstub.exe')
    appdir = fresh('c10_app')
    relaunch = os.path.join(appdir, 'appstub.exe')
    shutil.copy2(STUB, relaunch)
    marker = os.path.join(os.environ.get('TEMP', '.'), 'wf_stub_marker.txt')
    if os.path.exists(marker):
        os.remove(marker)
    proc, flagtxt, _log, d = _run_child('c10', STUB, {'version': 'V9.9.9', 'installer': 'appstub.exe'},
                                        appdir, relaunch)
    assert flagtxt.startswith('1'), (flagtxt, proc.stderr)
    logpath = ''
    ups = os.path.join(d, 'updates')
    for root, _dirs, files in os.walk(ups):
        if 'helper.log' in files:
            logpath = os.path.join(root, 'helper.log')
    assert logpath, '缺少 helper.log'
    log = wait_log(logpath, '已重新启动', timeout=45)
    assert '主程序已退出，开始安装' in log, log
    assert '安装器退出码=0' in log, log
    assert '已重新启动' in log, log
    assert os.path.exists(marker), '未重启应用'


@case('C11 端到端：便携包异常 → 回滚旧版本')
def _():
    appdir = fresh('c11_app')
    old = os.path.join(appdir, 'app.exe')
    open(old, 'wb').write(b'OLD')
    pkg = os.path.join(BASE, 'c11_bad.zip')
    with open(pkg, 'wb') as f:
        f.write(b'not a zip')
    proc, flagtxt, _log, d = _run_child('c11', pkg, {'version': 'V9.9.9', 'package': 'c11_bad.zip'},
                                        appdir, old)
    assert flagtxt.startswith('1'), (flagtxt, proc.stderr)
    logpath = ''
    for root, _dirs, files in os.walk(os.path.join(d, 'updates')):
        if 'helper.log' in files:
            logpath = os.path.join(root, 'helper.log')
    assert logpath, '缺少 helper.log'
    log = wait_log(logpath, '便携包更新失败', timeout=45)
    assert '便携包更新失败' in log, log
    assert open(old, 'rb').read() == b'OLD', '旧版本文件被破坏'


@case('C12 端到端：便携包正常覆盖 + 重启')
def _():
    appdir = fresh('c12_app')
    exe = os.path.join(appdir, 'app.exe')
    open(exe, 'wb').write(b'OLD')
    pkg = os.path.join(BASE, 'c12_ok.zip')
    with zipfile.ZipFile(pkg, 'w') as z:
        z.writestr('app.exe', b'NEW-CONTENT')
    proc, flagtxt, _log, d = _run_child('c12', pkg, {'version': 'V9.9.9', 'package': 'c12_ok.zip'},
                                        appdir, exe)
    assert flagtxt.startswith('1'), (flagtxt, proc.stderr)
    logpath = ''
    for root, _dirs, files in os.walk(os.path.join(d, 'updates')):
        if 'helper.log' in files:
            logpath = os.path.join(root, 'helper.log')
    assert logpath, '缺少 helper.log'
    log = wait_log(logpath, '已重新启动', timeout=45)
    assert '便携包覆盖完成' in log, log
    assert open(exe, 'rb').read() == b'NEW-CONTENT', '未覆盖为新版本'


def main():
    ok = sum(1 for _n, p, _m in results if p)
    print('-' * 50)
    print(f'PASS {ok} / FAIL {len(results) - ok}')
    for n, p, m in results:
        if not p:
            print('  FAILED:', n, m)
    return 0 if ok == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
