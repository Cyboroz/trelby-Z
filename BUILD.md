# Standalone builds

Install PyInstaller into the Python environment used for Trelby, then run the
build script from the repository root. It creates an onedir application under
`dist/Trelby/`. Build separately on each target operating system; PyInstaller
does not cross-compile between Windows and Linux.

Windows:

```powershell
python -m pip install pyinstaller
python scripts/build.py
```

Linux:

```sh
python3 -m pip install pyinstaller
python3 scripts/build.py
```

The same build and test commands are available as VS Code/VSCodium tasks.
