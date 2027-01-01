"""
Pure-Python management for alternate dialogue/action blocks (`alternatives.json`)
in Trelby-Z (.trelbyz) projects.

Stores alternative rewrites without mutating the native script text, tracks
16-char SHA-256 prefixes to detect drift, and preserves unknown JSON keys.
"""

from copy import deepcopy
import hashlib
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

ALTERNATIVES_SCHEMA_VERSION = "1.1.0"


def hash_block_text(text: str) -> str:
    """Return the first 16 lowercase hex chars of the UTF-8 SHA-256 digest."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def create_empty_alternatives() -> Dict[str, Any]:
    """Return a default empty `alternatives.json` payload."""
    return {
        "version": ALTERNATIVES_SCHEMA_VERSION,
        "items": [],
        "extensions": {},
    }


def _ensure_shape(data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Normalize an alternatives dict while preserving unknown top-level keys."""
    if data is None:
        return create_empty_alternatives()

    result = deepcopy(data)
    result.setdefault("version", ALTERNATIVES_SCHEMA_VERSION)
    if not isinstance(result.get("items"), list):
        result["items"] = []
    if not isinstance(result.get("extensions"), dict):
        result["extensions"] = {}
    return result


def add_alternative(
    data: Dict[str, Any],
    scene_id: str,
    start_line: int,
    line_type: str,
    current_text: str,
    alternative_text: str,
) -> Dict[str, Any]:
    """
    Add an alternative text entry for a script block.

    Reuses an existing entry matching `(scene_id, start_line, line_type)` with
    the same `current_hash`, or creates a new entry with a UUID v4 id. Duplicate
    alternatives are skipped and unknown keys/extensions are preserved.
    """
    updated = _ensure_shape(data)
    current_hash = hash_block_text(current_text)

    target: Optional[Dict[str, Any]] = None
    for item in updated["items"]:
        if (
            isinstance(item, dict)
            and item.get("scene_id") == scene_id
            and item.get("start_line") == start_line
            and item.get("line_type") == line_type
            and item.get("current_hash") == current_hash
        ):
            target = item
            break

    if target is None:
        target = {
            "id": str(uuid.uuid4()),
            "scene_id": scene_id,
            "start_line": start_line,
            "line_type": line_type,
            "current_hash": current_hash,
            "alternatives": [],
            "extensions": {},
        }
        updated["items"].append(target)
    else:
        if not isinstance(target.get("alternatives"), list):
            target["alternatives"] = []
        if not isinstance(target.get("extensions"), dict):
            target["extensions"] = {}

    if alternative_text not in target["alternatives"]:
        target["alternatives"].append(alternative_text)

    return updated


def swap_alternative(
    data: Dict[str, Any],
    entry_id: str,
    alt_index: int,
    current_text: str,
) -> Tuple[Dict[str, Any], str]:
    """
    Swap `current_text` with `alternatives[alt_index]` for the given entry id.

    Updates `current_hash` to match the newly active text and returns
    `(updated_data, new_current_text)` without losing either version.
    """
    updated = _ensure_shape(data)
    target: Optional[Dict[str, Any]] = None

    for item in updated["items"]:
        if isinstance(item, dict) and item.get("id") == entry_id:
            target = item
            break

    if target is None:
        raise KeyError(f"Alternative entry not found: {entry_id}")

    alternatives = target.get("alternatives")
    if not isinstance(alternatives, list) or alt_index < 0 or alt_index >= len(alternatives):
        raise IndexError(f"Alternative index out of range: {alt_index}")

    new_current_text = alternatives[alt_index]
    alternatives[alt_index] = current_text
    target["current_hash"] = hash_block_text(new_current_text)
    target.setdefault("extensions", {})

    return updated, new_current_text


def verify_hashes(
    data: Dict[str, Any],
    text_provider: Callable[[Dict[str, Any]], str],
) -> List[Dict[str, Any]]:
    """
    Return a list of items whose `current_hash` no longer matches the hash of
    `text_provider(item)`.
    """
    normalized = _ensure_shape(data)
    mismatched: List[Dict[str, Any]] = []

    for item in normalized["items"]:
        if not isinstance(item, dict):
            continue
        actual_text = text_provider(item)
        if item.get("current_hash") != hash_block_text(actual_text):
            mismatched.append(item)

    return mismatched
        