"""
Asset security module for Trelby-Z (.trelbyz).

Provides pure-Python validation and sanitization helpers for ZIP entries and
embedded binary assets (Zip Slip, symlinks, Zip Bombs, MIME spoofing, SHA-256
verification, and basic SVG sanitization).
"""

import hashlib
import hmac
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Dict, Optional, Tuple

try:
    import defusedxml.ElementTree as SafeET
except ImportError:
    SafeET = None


# Default limits (configurable constants)
MAX_JSON_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_ASSET_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_TOTAL_BYTES = 100 * 1024 * 1024  # 100 MB
CHUNK_SIZE = 64 * 1024  # 64 KB


# Allowlist of asset types: extension -> (mime_type, kind)
ASSET_ALLOWLIST: Dict[str, Tuple[str, str]] = {
    ".png": ("image/png", "image"),
    ".jpg": ("image/jpeg", "image"),
    ".jpeg": ("image/jpeg", "image"),
    ".webp": ("image/webp", "image"),
    ".svg": ("image/svg+xml", "image"),
    ".ogg": ("audio/ogg", "audio"),
    ".mp3": ("audio/mpeg", "audio"),
    ".pdf": ("application/pdf", "document"),
}

_ASSET_FILENAME_RE = re.compile(r"^[0-9a-f-]{36}\.[a-z0-9]+$")
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")
_FORBIDDEN_SVG_TAGS = {"script", "foreignobject", "iframe"}


def _local_tag(tag: str) -> str:
    """Return XML tag name without namespace prefix, in lowercase."""
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def _local_attr(attr: str) -> str:
    """Return XML attribute name without namespace prefix, in lowercase."""
    if "}" in attr:
        return attr.split("}", 1)[1].lower()
    return attr.lower()


def is_safe_zip_path(name: str) -> bool:
    """Return True if a ZIP entry path is safe against Zip Slip / traversal."""
    if not name or "\x00" in name:
        return False

    if name.startswith("/") or name.startswith("\\"):
        return False

    if _WINDOWS_DRIVE_RE.match(name):
        return False

    normalized = name.replace("\\", "/")
    parts = normalized.split("/")
    for part in parts:
        if part == "..":
            return False

    return True


def is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    """Return True if the ZipInfo represents a POSIX symbolic link."""
    mode = (info.external_attr >> 16) & 0o170000
    return mode == 0o120000


def is_valid_asset_filename(filename: str) -> bool:
    """Return True if filename matches `<uuid>.<ext>` with an allowed extension."""
    if not filename or not _ASSET_FILENAME_RE.match(filename):
        return False

    _, dot, ext = filename.rpartition(".")
    if not dot:
        return False

    return f".{ext}" in ASSET_ALLOWLIST


def detect_asset_mime(data: bytes, extension: str) -> Optional[str]:
    """
    Validate magic bytes against the given extension (case-insensitive).

    Returns the expected MIME type if valid, or None if the extension is not
    allowlisted or the file signature does not match.
    """
    if not data or not extension:
        return None

    ext = extension.lower()
    if not ext.startswith("."):
        ext = f".{ext}"

    entry = ASSET_ALLOWLIST.get(ext)
    if entry is None:
        return None

    expected_mime = entry[0]

    if ext == ".png":
        return expected_mime if data.startswith(b"\x89PNG\r\n\x1a\n") else None

    if ext in (".jpg", ".jpeg"):
        return expected_mime if data.startswith(b"\xff\xd8\xff") else None

    if ext == ".webp":
        if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return expected_mime
        return None

    if ext == ".ogg":
        return expected_mime if data.startswith(b"OggS") else None

    if ext == ".mp3":
        if data.startswith(b"ID3") or data.startswith((b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
            return expected_mime
        return None

    if ext == ".pdf":
        return expected_mime if data.startswith(b"%PDF-") else None

    if ext == ".svg":
        head = data[:4096].decode("utf-8", errors="ignore").lstrip().lower()
        if head.startswith("<svg") or ("<svg" in head and head.startswith("<?xml")):
            return expected_mime
        return None

    return None


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase 64-character hex SHA-256 digest of data."""
    return hashlib.sha256(data).hexdigest()


def verify_asset_sha256(data: bytes, expected_hex: str) -> bool:
    """Verify SHA-256 digest using constant-time, case-insensitive comparison."""
    if not expected_hex or not isinstance(expected_hex, str):
        return False

    actual = sha256_bytes(data)
    return hmac.compare_digest(actual, expected_hex.strip().lower())


def read_zip_entry_limited(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    max_bytes: int,
    total_remaining: int,
) -> bytes:
    """
    Read a ZIP entry in fixed-size chunks to guard against Zip Bombs.

    Raises ValueError if the decompressed size exceeds max_bytes or
    total_remaining.
    """
    if max_bytes < 0 or total_remaining < 0:
        raise ValueError("Byte limits must be non-negative")

    chunks = []
    read_total = 0

    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(CHUNK_SIZE)
            if not chunk:
                break
            read_total += len(chunk)
            if read_total > max_bytes:
                raise ValueError(
                    f"ZIP entry '{info.filename}' exceeds per-file limit ({max_bytes} bytes)"
                )
            if read_total > total_remaining:
                raise ValueError(
                    f"ZIP entry '{info.filename}' exceeds total archive limit ({total_remaining} bytes)"
                )
            chunks.append(chunk)

    return b"".join(chunks)


def _is_external_href(value: str) -> bool:
    """Return True if an href/xlink:href points outside local SVG fragments."""
    cleaned = value.strip()
    if not cleaned:
        return False
    # Only allow internal fragment references like "#gradient-1"
    return not cleaned.startswith("#")


def sanitize_svg(data: bytes) -> bytes:
    """
    Sanitize an SVG payload by removing active content and external links.

    Rejects payloads with DOCTYPE/ENTITY declarations or without an <svg> root.
    """
    if not data:
        raise ValueError("Empty SVG payload")

    text = data.decode("utf-8")
    upper = text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("SVG must not contain DOCTYPE or ENTITY declarations")

    parser_module = SafeET if SafeET is not None else ET
    try:
        root = parser_module.fromstring(text)
    except Exception as exc:
        raise ValueError(f"Invalid SVG XML: {exc}") from exc

    if _local_tag(root.tag) != "svg":
        raise ValueError("SVG root element must be <svg>")

    def _clean(element: ET.Element) -> None:
        # Remove forbidden child elements
        for child in list(element):
            if _local_tag(child.tag) in _FORBIDDEN_SVG_TAGS:
                element.remove(child)
            else:
                _clean(child)

        # Remove event handlers and external href/xlink:href attributes
        for attr in list(element.attrib.keys()):
            local_name = _local_attr(attr)
            if local_name.startswith("on"):
                del element.attrib[attr]
            elif local_name == "href" and _is_external_href(element.attrib[attr]):
                del element.attrib[attr]

    _clean(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)