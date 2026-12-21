# -*- mode: python ; coding: utf-8 -*-
# V3.8.28 Recovery：唯一匹配基准的独立重建版。
# 源码 = E:\标准色查找器\baseline_v3.8.28_src\源码（git d044e14，与 V3.8.28 EXE 打包源码逐行一致）
# 本 spec 不改动任何一行源码，只做独立目录重建，用于"原版 vs 恢复版"逐条比对。
import os

SRC = r'E:\标准色查找器\baseline_v3.8.28_src\源码'
PROJECT = r'E:\标准色查找器\new-chat\标准色助手'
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
    name='WF标准色查询助手_V3828Recovery',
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
    name='WF标准色查询助手_V3828Recovery',
)