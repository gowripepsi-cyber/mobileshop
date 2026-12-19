# -*- mode: python ; coding: utf-8 -*-
import os, sys

block_cipher = None
_py3t = os.path.join(sys.base_prefix, 'abi3t-compat', 'python3t.dll')
_extra_bins = [(_py3t, '.')] if os.path.exists(_py3t) else []

a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=_extra_bins,
    datas=[
        ('icon.ico', '.'),
        ('assets/calendar.png', 'assets'),
    ],
    hiddenimports=[
        'sqlalchemy.dialects.sqlite',
        'reportlab',
        'reportlab.lib',
        'reportlab.lib.colors',
        'reportlab.lib.pagesizes',
        'reportlab.lib.styles',
        'reportlab.platypus',
        'reportlab.graphics',
        'cryptography',
        'PySide6.QtSvg',
        'ui.sales.sales_orders',
        'utils.excel_utils',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Mobile Shop Management System',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Mobile Shop Management System',
)
