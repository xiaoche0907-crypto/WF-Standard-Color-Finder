# -*- mode: python ; coding: utf-8 -*-
# V4.1 UIUX Preview：独立测试版，不与 V3.8.28 生产程序、安装目录或更新链路共用。
# onedir 保留 QtWebEngine 组件，避免 onefile 解压被安全软件拦截。
import os

SRC = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\源码'
PROJECT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'
V4 = PROJECT + r'\V4.0'

a = Analysis(
    [SRC + r'\app_qt_v2.py'],
    pathex=[SRC, V4],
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
        (V4 + r'\matching', 'V4.0/matching'),
        (V4 + r'\entities', 'V4.0/entities'),
    ],
    hiddenimports=[
        'color_map_data',
        'denim_data',
        'app_qt',
        'review',
        'fabric_names',
        'matching',
        'matching.ui_adapter',
        'matching.engine',
        'matching.auto_select',
        'matching.entities',
        'matching.evidence',
        'matching.model',
        'matching.recall',
        'matching.record_view',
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
    name='WF标准色查询助手_V4.1Preview',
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
    name='WF标准色查询助手_V4.1Preview',
)
