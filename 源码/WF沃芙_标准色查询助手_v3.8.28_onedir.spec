# -*- mode: python ; coding: utf-8 -*-
# v3.8.28 安装版：onedir 打包，QtWebEngine 资源全部落到安装目录，避免 onefile
# 在其他机器解压时被安全软件拦掉 QtWebEngine 组件。
# 帮助中心内置视频走 QtMultimedia，随包带 29 秒 MP4。

SRC = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
PROJECT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'

a = Analysis(
    [SRC + r'\app_qt_v2.py'],
    pathex=[SRC],
    binaries=[],
    datas=[
        (SRC + r'\WF沃芙.ico', '.'),
        (SRC + r'\brand_mark.png', '.'),
        (SRC + r'\brand_mark_512.png', '.'),
        (SRC + r'\empty_cards.png', '.'),
        (SRC + r'\check_white.png', '.'),
        (SRC + r'\chevron_down.png', '.'),
        (SRC + r'\update_config.json', '.'),
        (SRC + r'\contact_xiaoche.png', '.'),
        (PROJECT + r'\使用视频\使用视频_30秒.mp4', '使用视频'),
    ],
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
    name='WF沃芙_标准色查询助手_v3.8.28',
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
    name='WF沃芙_标准色查询助手_v3.8.28',
)
