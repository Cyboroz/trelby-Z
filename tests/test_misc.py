import os

from trelby import misc


def test_program_path_uses_pyinstaller_bundle(monkeypatch, tmp_path):
    bundle_path = str(tmp_path / "bundle")
    monkeypatch.setattr(misc.sys, "frozen", True, raising=False)
    monkeypatch.setattr(misc.sys, "_MEIPASS", bundle_path, raising=False)

    assert misc._get_program_path() == os.path.abspath(bundle_path)


def test_program_path_keeps_source_layout_outside_bundle(monkeypatch):
    monkeypatch.setattr(misc.sys, "frozen", False, raising=False)
    monkeypatch.delattr(misc.sys, "_MEIPASS", raising=False)

    expected = os.path.dirname(os.path.dirname(os.path.abspath(misc.__file__)))
    assert misc._get_program_path() == expected
