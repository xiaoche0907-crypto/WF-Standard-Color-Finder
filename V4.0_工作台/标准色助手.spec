# -*- mode: python ; coding: utf-8 -*-
import os
import re
from pathlib import Path
from PyInstaller.utils.win32 import versioninfo as vi
PROJECT = os.path.dirname(SPECPATH)
SRC = os.path.join(SPECPATH, '源码')
source = (Path(SRC) / 'app_qt_v2.py').read_text(encoding='utf-8-sig')
version = re.search(r"^APP_VERSION = 'V(\d+\.\d+\.\d+)'", source, re.M)[1]
program = 'WF标准色查询助手_V' + version
numbers = tuple(map(int, version.split('.'))) + (0,)
metadata = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers, fileType=1),
    kids=[
        vi.StringFileInfo([vi.StringTable('080404B0', [
            vi.StringStruct('CompanyName', 'WF沃芙'),
            vi.StringStruct('FileDescription', '沃芙标准色查询助手'),
            vi.StringStruct('ProductName', 'WF标准色查询助手'),
            vi.StringStruct('ProductVersion', version),
            vi.StringStruct('FileVersion', version + '.0'),
            vi.StringStruct('OriginalFilename', program + '.exe'),
        ])]),
        vi.VarFileInfo([vi.VarStruct('Translation', [2052, 1200])]),
    ])
VIDEO = os.path.join(PROJECT, r'使用视频\使用视频_30秒.mp4')

datas = [
    (SRC + r'\WF沃芙.ico', '.'),
    (SRC + r'\brand_mark.png', '.'),
    (SRC + r'\brand_mark_512.png', '.'),
    (SRC + r'\empty_cards.png', '.'),
    (SRC + r'\check_white.png', '.'),
    (SRC + r'\chevron_down.png', '.'),
    (SRC + r'\feedback_recipient.cer', '.'),
    (SRC + r'\update_config.json', '.'),
    (SRC + r'\contact_xiaoche.png', '.'),
]
if os.path.isfile(VIDEO):
    datas.append((VIDEO, '使用视频'))

a = Analysis(
    [SRC + r'\app_qt_v2.py'],
    pathex=[SRC],
    binaries=[],
    datas=datas,
    hiddenimports=[
        'color_map_data',
        'denim_data',
        'app_qt',
        'review',
        'fabric_names',
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebEngineCore',
        'PySide6.QtMultimedia',
        'PySide6.QtMultimediaWidgets',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=program,
    version=metadata,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[SRC + r'\WF沃芙.ico'],
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=program,
)



