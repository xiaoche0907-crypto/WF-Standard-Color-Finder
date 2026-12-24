"""构建 V4.0 工作台并校验便携包与安装包。"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parent
source = (ROOT / '源码/app_qt_v2.py').read_text(encoding='utf-8-sig')
version = re.search(r"^APP_VERSION = 'V(\d+\.\d+\.\d+)'", source, re.M)[1]
name = f'WF标准色查询助手_V{version}'
folder = ROOT / 'dist' / name
exe = folder / (name + '.exe')
output = ROOT.parent / '安装包/输出'
installer = output / f'WF沃芙_标准色查询助手_V{version}_安装包.exe'
portable = output / f'{name}_便携版.zip'
checksums = output / f'{name}_SHA256.txt'


def check_program():
    for item in ('python313.dll', 'brand_mark.png', 'update_config.json', 'WF沃芙.ico'):
        if not (folder / '_internal' / item).is_file():
            raise FileNotFoundError(item)
    recipient = 'feedback_recipient.cer'
    if (folder / '_internal' / recipient).read_bytes() != (ROOT / '源码' / recipient).read_bytes():
        raise RuntimeError('反馈接收证书与源码不一致')
    archive = CArchiveReader(str(exe))
    if ('V' + version).encode() not in archive.extract('app_qt_v2'):
        raise ValueError('EXE 与源码版本不一致')
    modules = archive.open_embedded_archive('PYZ.pyz')
    for mod in ('app_qt', 'core', 'workbench', 'workspace_ui', 'review2', 'feedback_store', 'feedback_ui', 'feedback_images', 'sync_schedule'):
        if mod not in modules.toc:
            raise ValueError('缺少模块 ' + mod)
    for file in folder.rglob('*'):
        if file.name.lower() in {'cookies.txt', 'dd_index.json', '.env'} or file.suffix.lower() in {
                '.log', '.cookie', '.sqlite', '.sqlite3', '.db', '.pem', '.key', '.pfx', '.dpapi', '.cms', '.jsonl'}:
            raise ValueError(f'禁止打包本地数据 {file.name}')
    with tempfile.TemporaryDirectory() as tmp:
        shot = Path(tmp) / 'startup.png'
        env = dict(os.environ, LOCALAPPDATA=tmp, APPDATA=tmp, QT_QPA_PLATFORM='offscreen')
        subprocess.run([exe, '--v2shot=' + str(shot)], cwd=folder, env=env, timeout=45, check=True)
        if shot.stat().st_size < 5000:
            raise RuntimeError('主程序启动截图异常')


def release():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reuse-build', action='store_true', help='使用已生成的同版本程序目录')
    args = parser.parse_args()
    iscc = shutil.which('ISCC.exe') or next((p for p in (
        Path(os.environ['LOCALAPPDATA']) / 'Programs/Inno Setup 6/ISCC.exe',
        Path(os.environ['ProgramFiles(x86)']) / 'Inno Setup 6/ISCC.exe') if p.is_file()), None)
    if not iscc:
        raise FileNotFoundError('请安装 Inno Setup 6 或将 ISCC.exe 加入 PATH')
    output.mkdir(parents=True, exist_ok=True)
    for target in (portable, installer, checksums):
        if target.exists():
            raise FileExistsError(target)
    if not args.reuse_build:
        if folder.exists():
            raise FileExistsError(folder)
        subprocess.run([sys.executable, '-m', 'PyInstaller', '--workpath', 'build/V' + version,
                        '标准色助手.spec'], cwd=ROOT, check=True)
    check_program()
    print('EXE verified', flush=True)
    subprocess.run([iscc, '/Qp', '/DAppVersion=' + version, '安装包.iss'], cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        path = Path(tmp) / portable.name
        with zipfile.ZipFile(path, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for file in sorted(folder.rglob('*')):
                if file.is_file():
                    z.write(file, file.relative_to(folder.parent))
        with zipfile.ZipFile(path) as z:
            if z.testzip() or z.read(name + '/' + exe.name) != exe.read_bytes():
                raise ValueError('便携包校验失败')
        path.rename(portable)
    with checksums.open('x', encoding='utf-8') as out:
        for file in (installer, portable):
            with file.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            print(digest, file.name, sep='  ', file=out)
            print(file.name, file.stat().st_size, digest)


if __name__ == '__main__':
    release()
