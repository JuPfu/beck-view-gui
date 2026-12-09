
# -*- mode: python ; coding: utf-8 -*-

import os
from pathlib import Path

from PyInstaller.building.build_main import Analysis, PYZ, EXE, COLLECT


# ------------------------------------------------------------
# Project paths
# ------------------------------------------------------------

project_dir = Path(SPECPATH).resolve()

extension_dir = project_dir / "build" / "cython_ext"

entry_point = project_dir / "beck_view_gui.py"
icon_file = project_dir / "beck-view-gui.ico"

# ------------------------------------------------------------
# Validate required files
# ------------------------------------------------------------

if not entry_point.is_file():
    raise FileNotFoundError(
        f"Application entry point not found: {entry_point}"
    )

if not icon_file.is_file():
    raise FileNotFoundError(
        f"Application icon not found: {icon_file}"
    )

if not extension_dir.is_dir():
    raise FileNotFoundError(
        f"Cython extension directory not found: {extension_dir}"
    )

# ------------------------------------------------------------
# Collect Cython extensions
# ------------------------------------------------------------

extension_pattern = "*.pyd" if os.name == "nt" else "*.so"

extension_files = sorted(extension_dir.glob(extension_pattern))

if not extension_files:
    raise RuntimeError(
        f"No compiled extensions found in {extension_dir}"
    )

cython_binaries = [
    (str(extension), ".")
    for extension in extension_files
]

print("Cython extensions included:")

for extension in extension_files:
    print(f"  - {extension.name}")

# ------------------------------------------------------------
# Hidden imports
# ------------------------------------------------------------

hidden_imports = []

if os.name == "posix":
    hidden_imports.extend([
        "PIL._tkinter_finder",
        "PIL._imagingtk",
    ])

# ------------------------------------------------------------
# PyInstaller analysis
# ------------------------------------------------------------

a = Analysis(
    [str(entry_point)],
    pathex=[str(project_dir)],
    binaries=cython_binaries,
    datas=[],
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

# ------------------------------------------------------------
# Python archive
# ------------------------------------------------------------

pyz = PYZ(a.pure)

# ------------------------------------------------------------
# Executable
# ------------------------------------------------------------

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='beck-view-gui',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_file),
)

# ------------------------------------------------------------
# Distribution collection
# ------------------------------------------------------------

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="beck-view-gui-bundle",
)
