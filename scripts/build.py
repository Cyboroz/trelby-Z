#!/usr/bin/env python3
"""Build Trelby as a PyInstaller onedir application."""

import importlib.util
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXECUTABLE = ROOT / "dist" / "Trelby" / (
    "Trelby.exe" if sys.platform == "win32" else "Trelby"
)


def main():
    if importlib.util.find_spec("PyInstaller") is None:
        print(
            "PyInstaller is not installed for this Python interpreter. "
            "Install it with: python -m pip install pyinstaller",
            file=sys.stderr,
        )
        return 2

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            str(ROOT / "trelby.spec"),
        ],
        cwd=str(ROOT),
        check=False,
    )
    if result.returncode:
        return result.returncode

    if not EXECUTABLE.is_file():
        print(
            "PyInstaller completed but the expected executable was not found: "
            f"{EXECUTABLE}",
            file=sys.stderr,
        )
        return 1

    print(f"Build completata: {EXECUTABLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
