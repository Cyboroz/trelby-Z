# -*- mode: python ; coding: utf-8 -*-

import importlib.util
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve()
sys.path.insert(0, str(ROOT))

datas = collect_data_files("trelby")
hiddenimports = collect_submodules("wx")

try:
    hiddenimports.extend(collect_submodules("keyring"))
except (ImportError, ModuleNotFoundError):
    pass

for module in (
    "keyring.backends.Windows",
    "keyring.backends.SecretService",
    "keyring.backends.kwallet",
    "keyring.backends.macOS",
):
    try:
        if importlib.util.find_spec(module) is not None:
            hiddenimports.append(module)
    except (ImportError, ModuleNotFoundError, ValueError):
        pass

icon_path = ROOT / "trelby" / "resources" / "icon256.ico"
icon = str(icon_path) if sys.platform == "win32" and icon_path.is_file() else None
console = sys.platform != "win32"

a = Analysis(
    [str(ROOT / "trelby.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Trelby",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=console,
    icon=icon,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="Trelby",
)
