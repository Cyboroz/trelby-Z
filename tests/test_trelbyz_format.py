"""
Unit tests for trelbyz_format module.
"""

import zipfile

import pytest

from trelby.trelbyz_format import (
    TrelbyzProject,
    create_default_manifest,
    is_safe_zip_path,
    needs_reindex_check,
    pack_trelbyz,
    sha256_bytes,
    unpack_trelbyz,
    update_manifest_on_save,
)


def test_create_default_manifest():
    script = "Test script content"
    manifest = create_default_manifest(
        title="Test Project",
        app_version="2.6.0",
        script_text=script,
    )

    assert manifest["format"] == "trelbyz"
    assert manifest["schema_version"] == "1.2.0"
    assert manifest["min_reader_version"] == "1.0.0"
    assert manifest["title"] == "Test Project"
    assert manifest["created_with"]["version"] == "2.6.0"
    assert manifest["last_saved_with"]["version"] == "2.6.0"
    assert "project_id" in manifest
    assert manifest["sync_state"]["script_sha256"] == sha256_bytes(script.encode("utf-8"))
    assert manifest["sync_state"]["max_seen_version"] == "2.6.0"
    assert manifest["sync_state"]["needs_reindex"] is False
    assert manifest["sync_state"]["downgrade_edit_detected"] is False
    assert manifest["sync_state"]["reasons"] == []
    assert manifest["scene_order"] == []


def test_update_manifest_on_save():
    manifest = create_default_manifest(
        title="Test Project",
        app_version="2.6.0",
        script_text="Test script content",
    )

    updated = update_manifest_on_save(manifest, "2.6.0", "Test script content")
    assert updated["last_saved_with"]["version"] == "2.6.0"
    assert updated["sync_state"]["max_seen_version"] == "2.6.0"
    assert updated["sync_state"]["downgrade_edit_detected"] is False
    assert updated["sync_state"]["needs_reindex"] is False

    updated_newer = update_manifest_on_save(manifest, "2.7.0", "Test script content")
    assert updated_newer["last_saved_with"]["version"] == "2.7.0"
    assert updated_newer["sync_state"]["max_seen_version"] == "2.7.0"
    assert updated_newer["sync_state"]["downgrade_edit_detected"] is False

    updated_older = update_manifest_on_save(manifest, "2.5.0", "Test script content")
    assert updated_older["last_saved_with"]["version"] == "2.5.0"
    assert updated_older["sync_state"]["max_seen_version"] == "2.6.0"
    assert updated_older["sync_state"]["downgrade_edit_detected"] is True
    assert updated_older["sync_state"]["needs_reindex"] is True
    assert len(updated_older["sync_state"]["reasons"]) == 1


def test_needs_reindex_check():
    manifest = create_default_manifest(
        title="Test Project",
        app_version="2.6.0",
        script_text="Test script content",
    )

    needs_reindex, reasons = needs_reindex_check(manifest, "Test script content")
    assert needs_reindex is False
    assert reasons == []

    needs_reindex, reasons = needs_reindex_check(manifest, "Different script content")
    assert needs_reindex is True
    assert "script_sha256_mismatch" in reasons

    manifest["last_saved_with"]["version"] = "2.5.0"
    needs_reindex, reasons = needs_reindex_check(manifest, "Test script content")
    assert needs_reindex is True
    assert "last_saved_with_version_older" in reasons


def test_is_safe_zip_path():
    assert is_safe_zip_path("manifest.json") is True
    assert is_safe_zip_path("script.trelby") is True
    assert is_safe_zip_path("scenes/abc123.json") is True
    assert is_safe_zip_path("assets/image.png") is True
    assert is_safe_zip_path("extensions/custom/data.bin") is True

    assert is_safe_zip_path("../evil.txt") is False
    assert is_safe_zip_path("/abs/path") is False
    assert is_safe_zip_path("\\abs\\path") is False
    assert is_safe_zip_path("C:\\win\\path") is False
    assert is_safe_zip_path("C:/win/path") is False
    assert is_safe_zip_path("\x00") is False
    assert is_safe_zip_path("test/../evil") is False


def test_pack_unpack_roundtrip(tmp_path):
    script = "Test script content"
    manifest = create_default_manifest(
        title="Test Project",
        app_version="2.6.0",
        script_text=script,
    )
    scene_id = "11111111-2222-4333-8444-555555555555"
    project = TrelbyzProject(
        manifest=manifest,
        script_text=script,
        json_modules={
            "arcs.json": {"version": "1.2.0", "arcs": [], "points": [], "extensions": {}},
        },
        scenes={scene_id: {"scene_id": scene_id, "heading": "INT. ROOM - DAY"}},
        assets={"test.png": b"\x89PNG\r\n\x1a\n"},
        unknown_entries={"extensions/custom_plugin/data.bin": b"custom binary data"},
    )

    out_file = tmp_path / "project.trelbyz"
    pack_trelbyz(project, out_file)
    unpacked = unpack_trelbyz(out_file)

    assert unpacked.manifest["title"] == "Test Project"
    assert unpacked.script_text == script
    assert "arcs.json" in unpacked.json_modules
    assert scene_id in unpacked.scenes
    assert unpacked.assets["test.png"] == b"\x89PNG\r\n\x1a\n"
    assert unpacked.unknown_entries["extensions/custom_plugin/data.bin"] == b"custom binary data"


@pytest.mark.parametrize("bad_name", ["../evil.txt", "/abs/path", "C:\\win\\path"])
def test_unsafe_zip_paths_rejected_on_unpack(tmp_path, bad_name):
    out_file = tmp_path / "bad.trelbyz"
    with zipfile.ZipFile(out_file, "w") as zf:
        zf.writestr("manifest.json", "{}")
        zf.writestr("script.trelby", "")
        zf.writestr(bad_name, b"evil")

    with pytest.raises(ValueError, match="Unsafe ZIP entry path rejected"):
        unpack_trelbyz(out_file)