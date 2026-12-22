# -*- mode: python ; coding: utf-8 -*-
import os
PROJECT = os.path.dirname(SPECPATH)
SRC = os.path.join(SPECPATH, '源码')
VIDEO = os.path.join(PROJECT, r'使用视频\使用视频_30秒.mp4')

datas = [
    (SRC + r'\WF沃芙.ico', '.'),
    (SRC + r'\brand_mark.png', '.'),
    (SRC + r'\brand_mark_512.png', '.'),
    (SRC + r'\empty_cards.png', '.'),
    (SRC + r'\check_white.png', '.'),
    (SRC + r'\chevron_down.png', '.'),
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
    name='WF标准色查询助手_V3.9.5',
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
    name='WF标准色查询助手_V3.9.5',
)



