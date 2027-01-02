"""
Trelbyz project format handling module.
This is a pure module without wxPython or external dependencies.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from trelby.asset_security import (
    MAX_ASSET_BYTES,
    MAX_JSON_BYTES,
    MAX_TOTAL_BYTES,
    detect_asset_mime,
    is_safe_zip_path,
    is_zip_symlink,
    read_zip_entry_limited,
    sha256_bytes,
    verify_asset_sha256,
)
from trelby.board_data import create_empty_board
from trelby.ai_alternatives import create_empty_alternatives

# Constants
FORMAT_NAME = "trelbyz"
SCHEMA_VERSION = "1.2.0"
MIN_READER_VERSION = "1.0.0"

KNOWN_ARCHIVE_FILES = (
    "manifest.json",
    "script.trelby",
    "metadata.json",
    "board.json",
    "alternatives.json",
    "storyboard.json",
    "assets.json",
    "continuity.json",
    "arcs.json",
    "props.json",
)
KNOWN_ARCHIVE_DIRS = ("scenes/", "assets/", "extensions/")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_semver(version: str) -> Tuple[int, int, int]:
    """Parse semantic version string into tuple of integers (major, minor, patch)."""
    parts = str(version).strip().split(".")
    if len(parts) != 3:
        raise ValueError(f"Invalid semantic version format: {version}")
    return (int(parts[0]), int(parts[1]), int(parts[2]))


def _compare_semver(v1: str, v2: str) -> int:
    """Compare two semantic version strings. Returns -1, 0, or 1."""
    p1 = parse_semver(v1)
    p2 = parse_semver(v2)
    return (p1 > p2) - (p1 < p2)


@dataclass
class TrelbyzProject:
    """Represents an in-memory .trelbyz container project."""

    manifest: Dict[str, Any]
    script_text: str
    json_modules: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    scenes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    assets: Dict[str, bytes] = field(default_factory=dict)
    unknown_entries: Dict[str, bytes] = field(default_factory=dict)


def get_board_data(project: TrelbyzProject) -> Dict[str, Any]:
    """Get board data from project, returning empty board if not present."""
    return project.json_modules.get("board.json", create_empty_board())


def set_board_data(project: TrelbyzProject, board: Dict[str, Any]) -> None:
    """Set board data in project without modifying other json_modules or unknown_entries."""
    project.json_modules["board.json"] = board


def create_default_manifest(
    title: str,
    app_version: str,
    script_text: str,
    project_id: Optional[str] = None,
    scene_order: Optional[List[Dict[str, Any]]] = None,
    author: str = "local",
) -> Dict[str, Any]:
    """Create a valid v1.2.0 manifest.json dictionary."""
    now = _utc_now_iso()
    script_bytes = script_text.encode("utf-8")
    return {
        "format": FORMAT_NAME,
        "schema_version": SCHEMA_VERSION,
        "min_reader_version": MIN_READER_VERSION,
        "project_id": project_id or str(uuid.uuid4()),
        "title": title,
        "created_with": {
            "app": "Trelby-Z",
            "version": app_version,
            "timestamp": now,
        },
        "last_saved_with": {
            "app": "Trelby-Z",
            "version": app_version,
            "timestamp": now,
            "author": author,
        },
        "sync_state": {
            "max_seen_version": app_version,
            "downgrade_edit_detected": False,
            "needs_reindex": False,
            "script_sha256": sha256_bytes(script_bytes),
            "reasons": [],
        },
        "core_files": {
            "script_fallback": "script.trelby",
            "scenes_dir": "scenes/",
        },
        "scene_order": list(scene_order) if scene_order is not None else [],
        "extensions": {},
    }


def update_manifest_on_save(
    manifest: Dict[str, Any],
    app_version: str,
    script_text: str,
    author: str = "local",
) -> Dict[str, Any]:
    """Return an updated copy of manifest reflecting the current save operation."""
    updated = copy.deepcopy(manifest)
    now = _utc_now_iso()
    script_sha = sha256_bytes(script_text.encode("utf-8"))

    last_saved = updated.setdefault("last_saved_with", {})
    last_saved["app"] = last_saved.get("app", "Trelby-Z")
    last_saved["version"] = app_version
    last_saved["timestamp"] = now
    last_saved["author"] = author

    sync_state = updated.setdefault("sync_state", {})
    max_seen = sync_state.get("max_seen_version", app_version)
    sync_state["script_sha256"] = script_sha
    reasons: List[str] = list(sync_state.get("reasons", []))

    cmp_result = _compare_semver(app_version, max_seen)
    if cmp_result > 0:
        sync_state["max_seen_version"] = app_version
    elif cmp_result < 0:
        sync_state["downgrade_edit_detected"] = True
        sync_state["needs_reindex"] = True
        msg = f"Saved by older version {app_version} after being edited by {max_seen}"
        if msg not in reasons:
            reasons.append(msg)

    sync_state["reasons"] = reasons
    return updated


def needs_reindex_check(
    manifest: Dict[str, Any],
    script_text: str,
) -> Tuple[bool, List[str]]:
    """Check whether the project needs re-indexing after open."""
    reasons: List[str] = []
    sync_state = manifest.get("sync_state", {})
    last_saved = manifest.get("last_saved_with", {})

    if sync_state.get("needs_reindex"):
        reasons.append("needs_reindex_flag")

    last_ver = last_saved.get("version")
    max_seen = sync_state.get("max_seen_version")
    if last_ver and max_seen:
        try:
            if _compare_semver(last_ver, max_seen) < 0:
                reasons.append("last_saved_with_version_older")
        except ValueError:
            reasons.append("invalid_version_format")

    expected_sha = sync_state.get("script_sha256")
    if expected_sha:
        actual_sha = sha256_bytes(script_text.encode("utf-8"))
        if actual_sha != expected_sha:
            reasons.append("script_sha256_mismatch")

    return (len(reasons) > 0, reasons)


def _dump_json_bytes(data: Dict[str, Any]) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def pack_trelbyz(project: TrelbyzProject, out_path: str | Path) -> None:
    """Atomically write a TrelbyzProject to a .trelbyz ZIP archive."""
    dest = Path(out_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_path = tempfile.mkstemp(dir=str(dest.parent), prefix=".trelbyz-", suffix=".tmp")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            # Required core files
            zf.writestr("manifest.json", _dump_json_bytes(project.manifest))
            zf.writestr("script.trelby", project.script_text.encode("utf-8"))

            # Optional known JSON modules
            for name, payload in project.json_modules.items():
                if name in ("manifest.json", "script.trelby"):
                    continue
                zf.writestr(name, _dump_json_bytes(payload))

            # Per-scene JSON files
            for scene_id, scene_data in project.scenes.items():
                rel = scene_id if scene_id.startswith("scenes/") else f"scenes/{scene_id}"
                if not rel.endswith(".json"):
                    rel += ".json"
                zf.writestr(rel, _dump_json_bytes(scene_data))

            # Binary assets
            for asset_name, blob in project.assets.items():
                rel = asset_name if asset_name.startswith("assets/") else f"assets/{asset_name}"
                zf.writestr(rel, blob)

            # Preserved unknown entries (including extensions/)
            for entry_name, blob in project.unknown_entries.items():
                zf.writestr(entry_name, blob)

        with open(tmp_path, "r+b") as fh:
            os.fsync(fh.fileno())
        os.replace(tmp_path, dest)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def unpack_trelbyz(zip_path: str | Path) -> TrelbyzProject:
    """Safely load a .trelbyz ZIP archive into a TrelbyzProject."""
    src = Path(zip_path)
    manifest: Optional[Dict[str, Any]] = None
    script_text: Optional[str] = None
    json_modules: Dict[str, Dict[str, Any]] = {}
    scenes: Dict[str, Dict[str, Any]] = {}
    assets: Dict[str, bytes] = {}
    unknown_entries: Dict[str, bytes] = {}

    with zipfile.ZipFile(src, mode="r") as zf:
        total_remaining = MAX_TOTAL_BYTES
        for info in zf.infolist():
            name = info.filename
            if not is_safe_zip_path(name):
                raise ValueError(f"Unsafe ZIP entry path rejected: {name}")
            if is_zip_symlink(info):
                raise ValueError(f"Symlink ZIP entry rejected: {name}")
            if info.is_dir():
                continue

            entry_limit = MAX_ASSET_BYTES if name.startswith("assets/") else MAX_JSON_BYTES
            raw = read_zip_entry_limited(zf, info, entry_limit, total_remaining)
            total_remaining -= len(raw)

            if name == "manifest.json":
                manifest = json.loads(raw.decode("utf-8"))
            elif name == "script.trelby":
                script_text = raw.decode("utf-8")
            elif name in KNOWN_ARCHIVE_FILES:
                json_modules[name] = json.loads(raw.decode("utf-8"))
            elif name.startswith("scenes/") and name.endswith(".json"):
                scene_key = name[len("scenes/") : -len(".json")]
                scenes[scene_key] = json.loads(raw.decode("utf-8"))
            elif name.startswith("assets/"):
                asset_key = name[len("assets/") :]
                extension = Path(asset_key).suffix
                if detect_asset_mime(raw, extension) is None:
                    raise ValueError(f"Invalid asset type or signature: {name}")
                assets[asset_key] = raw
            else:
                unknown_entries[name] = raw

    assets_module = json_modules.get("assets.json")
    if isinstance(assets_module, dict):
        items = assets_module.get("items", [])
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                filename = item.get("filename")
                expected_sha = item.get("sha256")
                if (
                    isinstance(filename, str)
                    and filename in assets
                    and "sha256" in item
                    and not verify_asset_sha256(assets[filename], expected_sha)
                ):
                    raise ValueError(f"Asset SHA-256 mismatch: {filename}")

    if manifest is None:
        raise ValueError("Missing required file: manifest.json")
    if script_text is None:
        raise ValueError("Missing required file: script.trelby")

    return TrelbyzProject(
        manifest=manifest,
        script_text=script_text,
        json_modules=json_modules,
        scenes=scenes,
        assets=assets,
        unknown_entries=unknown_entries,
    )
def get_alternatives_data(project: TrelbyzProject) -> Dict[str, Any]:
    """Return alternatives.json payload from project, or an empty default."""
    data = project.json_modules.get("alternatives.json")
    if isinstance(data, dict):
        return data
    return create_empty_alternatives()


def set_alternatives_data(project: TrelbyzProject, data: Dict[str, Any]) -> None:
    """Store alternatives.json payload in project without altering other modules."""
    project.json_modules["alternatives.json"] = data