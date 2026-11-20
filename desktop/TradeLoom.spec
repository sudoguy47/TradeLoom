# -*- mode: python ; coding: utf-8 -*-

import os
import sys
from pathlib import Path

# Resolve absolute paths to ensure modules are found during analysis
SPEC_ROOT = Path(SPECPATH).resolve() if "SPECPATH" in locals() else Path(os.getcwd()).resolve()
BACKEND_PATH = str(SPEC_ROOT / "backend")

if BACKEND_PATH not in sys.path:
    sys.path.insert(0, BACKEND_PATH)
if str(SPEC_ROOT) not in sys.path:
    sys.path.insert(1, str(SPEC_ROOT))

from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None

# Collect all submodules of our app package
app_submodules = collect_submodules('app')

# Collect pymupdf and reportlab packages
pymupdf_datas, pymupdf_binaries, pymupdf_hiddenimports = collect_all('pymupdf')
reportlab_datas, reportlab_binaries, reportlab_hiddenimports = collect_all('reportlab')

hidden_imports = [
    'fitz',
    'sqlalchemy',
    'sqlalchemy.orm',
    'sqlalchemy.dialects.sqlite',
    'sqlite3',
    'pydantic',
    'pydantic_settings',
    'tkinter',
    'tkinter.ttk',
    'tkinter.filedialog',
    'tkinter.messagebox',
] + app_submodules + pymupdf_hiddenimports + reportlab_hiddenimports

datas = [
    (str(SPEC_ROOT / 'backend' / 'app'), 'app'),
] + pymupdf_datas + reportlab_datas

binaries = pymupdf_binaries + reportlab_binaries

a = Analysis(
    ['desktop/tradeloom_native_gui.py'],
    pathex=[BACKEND_PATH, str(SPEC_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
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
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='TradeLoom-UCP600',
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
)
