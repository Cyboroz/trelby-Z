"""
Pure-Python Beat Board data model and sync logic for Trelby-Z (.trelbyz).

Manages `board.json` entries linked to screenplay `scene_id` UUIDs while
preserving user notes, unknown JSON keys, and marking removed scenes as
`unlinked` instead of deleting data.
"""

from copy import deepcopy
from typing import Any, Dict, Iterable, List, Optional

BOARD_SCHEMA_VERSION = "1.1.0"


def create_empty_board() -> Dict[str, Any]:
    """Return a default empty `board.json` payload."""
    return {
        "version": BOARD_SCHEMA_VERSION,
        "cards": {},
        "extensions": {},
    }


def _ensure_board_shape(board: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Normalize a board dict while preserving unknown top-level keys."""
    if board is None:
        return create_empty_board()

    result = deepcopy(board)
    result.setdefault("version", BOARD_SCHEMA_VERSION)
    if not isinstance(result.get("cards"), dict):
        result["cards"] = {}
    if not isinstance(result.get("extensions"), dict):
        result["extensions"] = {}
    return result


def upsert_card(
    board: Dict[str, Any],
    scene_id: str,
    title: str = "",
    summary: str = "",
    color: Optional[str] = None,
    order: Optional[int] = None,
    unlinked: bool = False,
) -> Dict[str, Any]:
    """Create or update a Beat Board card for `scene_id`, preserving unknown keys."""
    if not scene_id:
        raise ValueError("scene_id must be a non-empty string")

    updated = _ensure_board_shape(board)
    existing = deepcopy(updated["cards"].get(scene_id, {}))
    existing.setdefault("extensions", {})

    existing["scene_id"] = scene_id
    existing["title"] = title
    existing["summary"] = summary
    if color is not None:
        existing["color"] = color
    else:
        existing.setdefault("color", "")
    if order is not None:
        existing["order"] = order
    else:
        existing.setdefault("order", len(updated["cards"]))
    existing["unlinked"] = bool(unlinked)

    updated["cards"][scene_id] = existing
    return updated


def sync_board_with_scenes(
    board: Dict[str, Any],
    scene_order: Iterable[str],
    scene_titles: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Synchronize `board.json` cards with the current screenplay `scene_order`.

    - Existing scenes keep their notes, color, and unknown keys, have `unlinked`
      set to False, and get updated `order` values matching `scene_order`.
    - Missing scenes are NOT deleted: they are marked `"unlinked": True`.
    - New scenes get a lightweight default card entry.
    """
    updated = _ensure_board_shape(board)
    cards = updated["cards"]
    titles = scene_titles or {}
    active_ids: List[str] = list(scene_order)
    active_set = set(active_ids)

    # Update or create cards for active scenes
    for index, scene_id in enumerate(active_ids):
        card = deepcopy(cards.get(scene_id, {}))
        card.setdefault("extensions", {})
        card["scene_id"] = scene_id
        card.setdefault("title", titles.get(scene_id, ""))
        if not card["title"] and scene_id in titles:
            card["title"] = titles[scene_id]
        card.setdefault("summary", "")
        card.setdefault("color", "")
        card["order"] = index
        card["unlinked"] = False
        cards[scene_id] = card

    # Mark missing scenes as unlinked without deleting user data
    for scene_id, card in cards.items():
        if scene_id not in active_set:
            card["unlinked"] = True

    return updated


def get_ordered_cards(
    board: Dict[str, Any],
    include_unlinked: bool = True,
) -> List[Dict[str, Any]]:
    """Return board cards sorted by `(unlinked, order, scene_id)`."""
    normalized = _ensure_board_shape(board)
    items = [
        deepcopy(card)
        for card in normalized["cards"].values()
        if include_unlinked or not card.get("unlinked", False)
    ]
    items.sort(
        key=lambda c: (
            1 if c.get("unlinked", False) else 0,
            c.get("order", 0),
            c.get("scene_id", ""),
        )
    )
    return items