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

# These values mirror Trelby's stable screenplay line-type constants without
# importing screenplay.py, which depends on wxPython.
_LINE_TYPE_NAMES_BY_ID = {
    1: "SCENE",
    2: "ACTION",
    3: "CHARACTER",
    4: "DIALOGUE",
    5: "PAREN",
    6: "TRANSITION",
    7: "SHOT",
    8: "NOTE",
    9: "ACTBREAK",
}


def hash_block_text(text: str) -> str:
    """Return the first 16 lowercase hex chars of the UTF-8 SHA-256 digest."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _line_value(line: Any, name: str) -> Any:
    if isinstance(line, dict):
        return line.get(name)
    return getattr(line, name, None)


def _line_type_name(line: Any) -> Optional[str]:
    line_type = _line_value(line, "lt")
    if line_type is None:
        line_type = _line_value(line, "type")
    if type(line_type) is int:
        return _LINE_TYPE_NAMES_BY_ID.get(line_type)
    if isinstance(line_type, str):
        normalized = line_type.strip().upper()
        return "PAREN" if normalized == "PARENTHETICAL" else normalized
    return None


def realign_alternatives_by_hash(
    lines: List[Any], alternatives_data: Dict[str, Any]
) -> int:
    """Move alternative entries to matching same-type screenplay blocks.

    Wrapped line text is checked both as stored and as whitespace-normalized
    text to support entries created by the different alternative workflows.
    """
    if not isinstance(lines, (list, tuple)) or not isinstance(alternatives_data, dict):
        return 0
    items = alternatives_data.get("items")
    if not isinstance(items, list):
        return 0

    blocks = []
    index = 0
    while index < len(lines):
        line_type = _line_type_name(lines[index])
        if line_type is None:
            index += 1
            continue

        end = index + 1
        while end < len(lines) and _line_type_name(lines[end]) == line_type:
            end += 1

        raw_parts = []
        normalized_parts = []
        for line in lines[index:end]:
            text = _line_value(line, "text")
            if not isinstance(text, str):
                raw_parts = []
                normalized_parts = []
                break
            raw_parts.append(text)
            normalized = " ".join(text.split())
            if normalized:
                normalized_parts.append(normalized)

        if raw_parts:
            candidate_hashes = {
                hash_block_text("\n".join(raw_parts)),
                hash_block_text(" ".join(normalized_parts)),
            }
            blocks.append(
                {
                    "start": index,
                    "end": end,
                    "line_type": line_type,
                    "hashes": candidate_hashes,
                }
            )
        index = end

    moved = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        old_start = item.get("start_line")
        line_type = item.get("line_type")
        current_hash = item.get("current_hash")
        if (
            type(old_start) is not int
            or not isinstance(line_type, str)
            or not isinstance(current_hash, str)
        ):
            continue

        normalized_type = line_type.strip().upper()
        if normalized_type == "PARENTHETICAL":
            normalized_type = "PAREN"
        matching_blocks = [
            block
            for block in blocks
            if block["line_type"] == normalized_type
            and current_hash in block["hashes"]
        ]
        if any(
            block["start"] <= old_start < block["end"]
            for block in matching_blocks
        ):
            continue
        if not matching_blocks:
            continue

        closest = min(
            matching_blocks,
            key=lambda block: (abs(block["start"] - old_start), block["start"]),
        )
        if closest["start"] != old_start:
            item["start_line"] = closest["start"]
            moved += 1

    return moved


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
        