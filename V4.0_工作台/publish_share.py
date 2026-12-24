"""将 release.py 已验证的工作台版本发布到公司更新目录。"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

import release

sys.path.insert(0, str(release.ROOT / '源码'))
import updater

ROOT = Path(r'\\172.21.11.221\后期部\美工一组\_标准色查询助手软件更新')
VERSION = 'V' + release.version


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate_packages():
    if Path(updater.DEFAULT_MANIFEST) != ROOT / 'update.json':
        raise ValueError('默认更新地址与指定的共享盘发布目录不一致')
    checks = {}
    for line in release.checksums.read_text(encoding='utf-8-sig').splitlines():
        digest, name = line.split('  ', 1)
        checks[name] = digest
    for path in (release.installer, release.portable):
        if sha256(path) != checks[path.name]:
            raise ValueError(f'本地文件校验失败 {path}')
    with zipfile.ZipFile(release.portable) as package:
        prefix = release.name + '/_internal/'
        config = json.loads(package.read(prefix + 'update_config.json'))
        if config['manifest'] != updater.DEFAULT_MANIFEST:
            raise ValueError('便携版的更新地址不正确')
        if package.read(prefix + 'feedback_recipient.cer') != (release.ROOT / '源码/feedback_recipient.cer').read_bytes():
            raise ValueError('反馈证书不一致')
        if any(n.lower().endswith(('.pfx', '.dpapi', '.cms', '.jsonl', '.status')) for n in package.namelist()):
            raise ValueError('便携包中含有私有数据')
    return checks


def deliver(path, folder):
    target = folder / path.name
    expected = sha256(path)
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=folder, suffix='.part', delete=False) as stream:
            temp = Path(stream.name)
        try:
            shutil.copyfile(path, temp)
            if sha256(temp) != expected:
                raise IOError(f'共享盘校验失败 {target}')
            temp.rename(target)  # Windows 下不覆盖已存在的版本文件
        finally:
            temp.unlink(missing_ok=True)
    elif sha256(target) != expected:
        raise FileExistsError(f'同名文件内容不同，已停止发布 {target}')
    print('校验通过', target, flush=True)


def replace_manifest(path, payload):
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix='.tmp', delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_bytes(payload)
        if temp.read_bytes() != payload:
            raise IOError(f'更新清单校验失败 {temp}')
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def activate(manifests, payload):
    changed = []
    try:
        for path, old in manifests.items():
            if path.read_bytes() != old:
                raise RuntimeError(f'发布期间清单已变化 {path}')
            replace_manifest(path, payload)
            changed.append(path)
            remote = updater.fetch_manifest(str(path))
            installer = Path(remote['installer_url'])
            if (path.read_bytes() != payload or remote['version'] != VERSION
                    or installer.stat().st_size != remote['size']
                    or sha256(installer) != remote['sha256']):
                raise IOError(f'更新源校验失败 {path}')
    except Exception:
        for path in reversed(changed):
            if path.read_bytes() == payload:
                replace_manifest(path, manifests[path])
        raise


def publish(notes):
    checks = validate_packages()
    sub = ROOT / 'V4.0_工作台'
    manifests = {folder / 'update.json': (folder / 'update.json').read_bytes()
                 for folder in (sub, ROOT)}
    versions = {json.loads(data.decode('utf-8-sig'))['version'] for data in manifests.values()}
    if len(versions) != 1 or not updater.is_newer(VERSION, next(iter(versions))):
        raise RuntimeError(f'两个清单必须同版且低于 {VERSION}，当前为 {versions}')
    guide = release.output / f'使用说明_{VERSION}.txt'
    text = f"""WF 沃芙标准色查询助手 {VERSION}

{notes}

适用于 Windows 10 及以上 x64。已安装工作台的用户可在公司内网点击「更多 → 检查更新」。
首次安装请双击 {release.installer.name}。使用便携版请完整解压 ZIP，保留同级 _internal 文件夹。
共享盘查色默认关闭。提交反馈请点击「更多 → 意见反馈」。
更新清单地址
{updater.DEFAULT_MANIFEST}
"""
    if guide.exists() and guide.read_text(encoding='utf-8-sig') != text:
        raise FileExistsError(f'此版本已有不同的使用说明 {guide}')
    guide.write_text(text, encoding='utf-8-sig')
    for path in (release.installer, release.portable, release.checksums, guide):
        deliver(path, sub)
    deliver(release.installer, ROOT)
    manifest = dict(version=VERSION, installer=release.installer.name,
                    size=release.installer.stat().st_size, sha256=checks[release.installer.name],
                    published_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'), notes=notes)
    activate(manifests, json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
    print('已发布', VERSION, manifest['sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--notes', required=True, help='本次用户可见的更新内容')
    args = parser.parse_args()
    if not args.notes.strip():
        parser.error('更新内容不能为空')
    publish(args.notes.strip())
