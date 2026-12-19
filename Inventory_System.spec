# -*- mode: python ; coding: utf-8 -*-
import os, sys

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
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Inventory and Accounting Management System',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)
