# -*- coding: utf-8 -*-
"""更新入口 UI 自测（离屏运行）：驱动真实 MainWindow，自动应答对话框。

覆盖 P0-5 中的界面相关场景：
  G1 已是最新 -> 正常提示，不退出
  G2 清单不存在 -> 提示失败，不退出
  G3 有新版 -> 确认后下载 -> 暂不安装（按钮变“安装更新”）
  G4 有新版 -> 下载 -> 立即安装 -> 助手接管后正常退出
  G5 连续点击 3 次 -> 只处理一次，不闪退
  G6 下载中取消 -> 安全失败，不退出
  G7 清单 sha256 非法 -> 明确报错，不退出

用法：python test_update_ui.py
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, '源码')
BASE = os.path.join(HERE, '_upd_test', 'ui')

CASES = ['G1', 'G2', 'G3', 'G4', 'G5', 'G6', 'G7']


CHILD = r'''
# -*- coding: utf-8 -*-
import json, os, sys, time
sys.path.insert(0, r"{src}")
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtWidgets
import wf_logging
wf_logging.setup('TEST', 'ui-harness')
import app_qt_v2 as m
import updater

CASE = r"{case}"
WORK = r"{work}"
RESULT = os.path.join(WORK, 'result.json')
os.makedirs(WORK, exist_ok=True)

result = {{'case': CASE, 'steps': [], 'ok': False, 'dialogs': [], 'injected': []}}


def note(*a):
    result['steps'].append(' '.join(str(x) for x in a))


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
m.base.force_light(app)
app.setStyleSheet(m.base.QSS + m.V2_QSS)

pkg_new = os.path.join(WORK, 'new.bin')
open(pkg_new, 'wb').write(b'NEW-PACKAGE')
pkg_same = os.path.join(WORK, 'same.bin')
open(pkg_same, 'wb').write(b'SAME')
manifest = os.path.join(WORK, 'update.json')


def write_manifest(version, pkg=None, extra=None):
    data = {{'version': version, 'installer': os.path.basename(pkg or pkg_new),
            'sha256': '', 'size': 0, 'notes': '测试更新'}}
    if extra:
        data.update(extra)
    with open(manifest, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)


if CASE == 'G1':
    write_manifest('V3.8.28', pkg_same)
elif CASE == 'G2':
    manifest = os.path.join(WORK, 'no-such-manifest.json')
elif CASE == 'G3':
    write_manifest('V9.9.9', pkg_new)
elif CASE == 'G4':
    write_manifest('V9.9.9', pkg_new)
elif CASE == 'G5':
    write_manifest('V3.8.28', pkg_same)
elif CASE == 'G6':
    write_manifest('V9.9.9', pkg_new)
elif CASE == 'G7':
    write_manifest('V9.9.9', pkg_new, {{'sha256': 'x'}})

updater.load_config = lambda: {{'manifest': manifest, 'path': manifest}}


def fake_start(pkg, man, app_dir=None, relaunch=None, timeout=8):
    result['injected'].append(pkg)
    note('start_update', pkg)
    return True, ''


if CASE == 'G4':
    updater.start_update = fake_start

if CASE == 'G6':
    def slow_download(man, progress=None, cancelled=None):
        for i in range(80):
            if cancelled and cancelled():
                raise RuntimeError('已取消下载')
            if progress:
                progress(min(99, i))
            time.sleep(0.1)
        raise RuntimeError('未取消却走完了？')
    updater.download_package = slow_download

POLICY = {{
    'G1': ['ok'],
    'G2': ['ok'],
    'G3': ['yes', 'no'],
    'G4': ['yes', 'yes'],
    'G5': ['ok'],
    'G6': ['cancel', 'ok'],
    'G7': ['ok'],
}}
policy = list(POLICY[CASE])

w = m.MainWindow()
w.show()
note('window shown')


def pick(box, want):
    texts = [(b.text().replace('&', ''), b) for b in box.buttons()]
    keys = dict(texts)
    table = dict()
    table['yes'] = ['是', 'Yes', '确定', 'OK']
    table['no'] = ['否', 'No']
    table['ok'] = ['确定', 'OK', '关闭', 'Close']
    for cand in table.get(want, []):
        if cand in keys:
            return keys[cand]
    return texts[0][1] if texts else None


def pump_once():
    for t in QtWidgets.QApplication.topLevelWidgets():
        if not t.isVisible():
            continue
        if isinstance(t, QtWidgets.QProgressDialog):
            if policy and policy[0] == 'cancel':
                policy.pop(0)
                note('cancel progress')
                t.reject()
            continue
        if isinstance(t, (QtWidgets.QMessageBox, QtWidgets.QInputDialog)):
            title = t.windowTitle()
            text = t.text() if isinstance(t, QtWidgets.QMessageBox) else ''
            result['dialogs'].append(title + '|' + text.replace('\n', ' ')[:70])
            note('dialog', title, text.replace('\n', ' ')[:50])
            want = policy.pop(0) if policy else 'ok'
            btn = pick(t, want)
            if btn is not None:
                note('answer', want)
                btn.click()


def done():
    if CASE == 'G1':
        return any('当前已是最新版本' in d for d in result['dialogs'])
    if CASE == 'G2':
        return any('检查更新失败' in d for d in result['dialogs'])
    if CASE == 'G3':
        return '安装更新' in w.update_btn.text()
    if CASE == 'G4':
        return bool(result['injected'])
    if CASE == 'G5':
        return len(result['dialogs']) >= 1
    if CASE == 'G6':
        return any(('更新失败' in d) or ('已取消' in d) for d in result['dialogs'])
    if CASE == 'G7':
        return any('检查更新失败' in d for d in result['dialogs'])
    return False


def trigger():
    note('click', w.update_btn.text())
    w.update_btn.click()
    if CASE == 'G5':
        for _ in range(2):
            w.update_btn.click()


tm = QtCore.QTimer()
tm.timeout.connect(pump_once)
tm.start(80)

QtCore.QTimer.singleShot(600, trigger)

stop_at = [None]


def watch():
    if stop_at[0] is None and done():
        stop_at[0] = time.time() + 0.6
    if stop_at[0] and time.time() > stop_at[0]:
        app.quit()


tm2 = QtCore.QTimer()
tm2.timeout.connect(watch)
tm2.start(150)
QtCore.QTimer.singleShot(30000, app.quit)

app.exec()

result['btn_text'] = w.update_btn.text()
result['app_state'] = getattr(w, '_update_state', '')
result['really_quit'] = bool(getattr(w, '_really_quit', False))

if CASE == 'G1':
    result['ok'] = any('当前已是最新版本' in d for d in result['dialogs']) and not result['really_quit']
elif CASE == 'G2':
    result['ok'] = any('检查更新失败' in d for d in result['dialogs']) and not result['really_quit']
elif CASE == 'G3':
    result['ok'] = (len(result['dialogs']) >= 2 and '安装更新' in w.update_btn.text()
                    and not result['really_quit'])
elif CASE == 'G4':
    result['ok'] = bool(result['injected']) and result['really_quit']
elif CASE == 'G5':
    result['ok'] = len(result['dialogs']) == 1 and not result['really_quit']
elif CASE == 'G6':
    result['ok'] = any(('更新失败' in d) or ('已取消' in d) for d in result['dialogs']) and not result['really_quit']
elif CASE == 'G7':
    result['ok'] = any('检查更新失败' in d for d in result['dialogs']) and not result['really_quit']

with open(RESULT, 'w', encoding='utf-8') as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
sys.exit(0 if result['ok'] else 2)
'''


def run_case(case):
    work = os.path.join(BASE, case)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    script = os.path.join(work, 'child.py')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(CHILD.format(src=SRC, case=case, work=work))
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = 'offscreen'
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.run([sys.executable, script], capture_output=True, text=True,
                          env=env, timeout=150)
    res_path = os.path.join(work, 'result.json')
    data = {}
    if os.path.isfile(res_path):
        data = json.load(open(res_path, encoding='utf-8'))
    return proc, data


def main():
    results = []
    for case in CASES:
        proc, data = run_case(case)
        ok = bool(data.get('ok'))
        results.append((case, ok))
        print(('PASS ' if ok else 'FAIL ') + case,
              '| dialogs=', [d.split('|')[0] for d in data.get('dialogs', [])],
              '| btn=', data.get('btn_text', ''),
              '| state=', data.get('app_state', ''),
              '| quit=', data.get('really_quit'), flush=True)
        if not ok:
            print('   steps:', data.get('steps'), flush=True)
            print('   stderr:', (proc.stderr or '')[-600:], flush=True)
    good = sum(1 for _c, ok in results if ok)
    print('-' * 50)
    print('PASS %d / FAIL %d' % (good, len(results) - good))
    return 0 if good == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
