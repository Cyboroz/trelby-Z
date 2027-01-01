"""
Unit tests for trelby.asset_security module.
"""

import io
import zipfile

import pytest

from trelby.asset_security import (
    ASSET_ALLOWLIST,
    CHUNK_SIZE,
    MAX_ASSET_BYTES,
    MAX_JSON_BYTES,
    MAX_TOTAL_BYTES,
    detect_asset_mime,
    is_safe_zip_path,
    is_valid_asset_filename,
    is_zip_symlink,
    read_zip_entry_limited,
    sanitize_svg,
    sha256_bytes,
    verify_asset_sha256,
)


def test_max_limits():
    """Test that default limits are correctly set."""
    assert MAX_JSON_BYTES == 10 * 1024 * 1024
    assert MAX_ASSET_BYTES == 20 * 1024 * 1024
    assert MAX_TOTAL_BYTES == 100 * 1024 * 1024
    assert CHUNK_SIZE == 64 * 1024


def test_asset_allowlist():
    """Test that asset allowlist is correctly configured."""
    expected_allowlist = {
        ".png": ("image/png", "image"),
        ".jpg": ("image/jpeg", "image"),
        ".jpeg": ("image/jpeg", "image"),
        ".webp": ("image/webp", "image"),
        ".svg": ("image/svg+xml", "image"),
        ".ogg": ("audio/ogg", "audio"),
        ".mp3": ("audio/mpeg", "audio"),
        ".pdf": ("application/pdf", "document"),
    }
    assert ASSET_ALLOWLIST == expected_allowlist


def test_is_safe_zip_path():
    """Test zip path safety checks."""
    assert is_safe_zip_path("file.txt")
    assert is_safe_zip_path("subdir/file.txt")
    assert is_safe_zip_path("file-with-dashes.txt")

    assert not is_safe_zip_path("")
    assert not is_safe_zip_path("\x00evil.txt")
    assert not is_safe_zip_path("../evil.txt")
    assert not is_safe_zip_path("assets/../../evil.txt")
    assert not is_safe_zip_path("/abs")
    assert not is_safe_zip_path("C:\\win")
    assert not is_safe_zip_path("\\\\network\\file")


def test_is_zip_symlink():
    """Test POSIX symlink detection."""
    class MockZipInfo:
        def __init__(self, external_attr):
            self.external_attr = external_attr

    assert not is_zip_symlink(MockZipInfo(0o100644 << 16))
    assert is_zip_symlink(MockZipInfo(0o120000 << 16))


def test_is_valid_asset_filename():
    """Test asset filename validation."""
    assert is_valid_asset_filename("12345678-1234-1234-1234-123456789012.png")
    assert is_valid_asset_filename("12345678-1234-1234-1234-123456789012.jpg")
    assert not is_valid_asset_filename("")
    assert not is_valid_asset_filename("invalid-filename.png")
    assert not is_valid_asset_filename("12345678-1234-1234-1234-123456789012.exe")
    assert not is_valid_asset_filename("12345678-1234-1234-1234-123456789012.txt")


def test_detect_asset_mime():
    """Test asset MIME type detection and spoofing rejection."""
    png_data = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    assert detect_asset_mime(png_data, "png") == "image/png"
    assert detect_asset_mime(png_data, ".PNG") == "image/png"

    assert detect_asset_mime(b"MZ" + b"\x00" * 32, "png") is None

    jpg_data = b"\xff\xd8\xff" + b"\x00" * 32
    assert detect_asset_mime(jpg_data, "jpg") == "image/jpeg"
    assert detect_asset_mime(b"invalid", "jpg") is None

    webp_data = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 16
    assert detect_asset_mime(webp_data, ".webp") == "image/webp"

    assert detect_asset_mime(b"OggS" + b"\x00" * 16, ".ogg") == "audio/ogg"
    assert detect_asset_mime(b"ID3" + b"\x00" * 16, ".mp3") == "audio/mpeg"
    assert detect_asset_mime(b"\xff\xfb" + b"\x00" * 16, ".mp3") == "audio/mpeg"

    svg_data = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"/>'
    assert detect_asset_mime(svg_data, "svg") == "image/svg+xml"

    pdf_data = b"%PDF-1.4\n" + b"\x00" * 16
    assert detect_asset_mime(pdf_data, "pdf") == "application/pdf"
    assert detect_asset_mime(b"data", "exe") is None


def test_sha256_and_verify():
    """Test SHA-256 digest calculation and verification."""
    payload = b"trelby-z-asset"
    digest = sha256_bytes(payload)
    assert len(digest) == 64
    assert verify_asset_sha256(payload, digest)
    assert verify_asset_sha256(payload, digest.upper())
    assert not verify_asset_sha256(payload, "0" * 64)
    assert not verify_asset_sha256(b"tampered", digest)


def test_read_zip_entry_limited():
    """Test chunked reading with per-file and total size limits."""
    buf = io.BytesIO()
    payload = b"A" * (CHUNK_SIZE + 500)
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.bin", payload)

    buf.seek(0)
    with zipfile.ZipFile(buf, "r") as zf:
        info = zf.getinfo("big.bin")
        assert read_zip_entry_limited(zf, info, len(payload), len(payload)) == payload

        with pytest.raises(ValueError, match="per-file limit"):
            read_zip_entry_limited(zf, info, 1024, len(payload))

        with pytest.raises(ValueError, match="total archive limit"):
            read_zip_entry_limited(zf, info, len(payload), 1024)


def test_sanitize_svg():
    """Test SVG sanitization strips active elements, handlers, and external links."""
    dirty = (
        b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        b'onload="alert(1)">'
        b"<script>evil()</script>"
        b"<foreignObject><body/></foreignObject>"
        b'<iframe src="https://evil.example"/>'
        b'<a href="https://evil.example" xlink:href="https://evil.example">'
        b'<rect width="10" height="10" onclick="boom()"/></a>'
        b'<use href="#local-id"/>'
        b"</svg>"
    )
    cleaned = sanitize_svg(dirty).decode("utf-8")
    assert "<script" not in cleaned.lower()
    assert "foreignobject" not in cleaned.lower()
    assert "<iframe" not in cleaned.lower()
    assert "onload" not in cleaned.lower()
    assert "onclick" not in cleaned.lower()
    assert "https://evil.example" not in cleaned
    assert "#local-id" in cleaned


def test_sanitize_svg_rejects_entity_and_non_svg():
    """Test SVG sanitization rejects DTD/ENTITY and non-SVG roots."""
    entity_svg = b'<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><svg/>'
    with pytest.raises(ValueError, match="DOCTYPE or ENTITY"):
        sanitize_svg(entity_svg)

    with pytest.raises(ValueError, match="root element"):
        sanitize_svg(b"<html><body>not svg</body></html>")