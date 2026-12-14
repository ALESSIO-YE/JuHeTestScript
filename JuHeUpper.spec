# JuHeUpper.spec
# -*- mode: python ; coding: utf-8 -*-
import os

block_cipher = None

# 项目根目录
project_root = os.path.abspath(os.getcwd())

a = Analysis(
    ['JuHeUpper.py'],
    pathex=[project_root],
    binaries=[
        # ZLG 动态库
        ('resources/zlgcan.dll', 'resources'),
        ('resources/zlgcan.lib', 'resources'),
        # kerneldlls 整个目录
        ('resources/kerneldlls', 'resources/kerneldlls'),
    ],
    datas=[
        # dev_info.json
        ('resources/dev_info.json', 'resources'),
        # 图标
        ('resources/LiangZhi_Icon.ico', 'resources'),
    ],
    hiddenimports=[
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtWidgets',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='JuHeUpper',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # 不显示控制台；调试时改成 True
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='resources/LiangZhi_Icon.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='JuHeUpper',
)