"""
Unit tests for trelby.ai_alternatives module.
"""

import pytest

from trelby.ai_alternatives import (
    ALTERNATIVES_SCHEMA_VERSION,
    add_alternative,
    create_empty_alternatives,
    hash_block_text,
    realign_alternatives_by_hash,
    swap_alternative,
    verify_hashes,
)


def test_hash_block_text():
    """Hash must be deterministic, lowercase hex, and 16 characters long."""
    h1 = hash_block_text("Put it down!")
    h2 = hash_block_text("Put it down!")
    assert h1 == h2
    assert len(h1) == 16
    assert h1 == h1.lower()
    int(h1, 16)  # Raises ValueError if not valid hex
    assert h1 != hash_block_text("Don't move!")


def test_create_empty_alternatives():
    data = create_empty_alternatives()
    assert data["version"] == ALTERNATIVES_SCHEMA_VERSION
    assert data["items"] == []
    assert data["extensions"] == {}


def test_add_alternative_dedup_and_preserve_unknown():
    data = create_empty_alternatives()
    data["custom_top"] = "keep"

    data = add_alternative(
        data,
        scene_id="s1",
        start_line=10,
        line_type="DIALOGUE",
        current_text="Original line.",
        alternative_text="Alt line 1.",
    )
    assert len(data["items"]) == 1
    entry = data["items"][0]
    entry["custom_item_flag"] = True
    entry["extensions"]["vendor"] = {"x": 1}

    # Add same alternative again (should deduplicate) and a new one
    data = add_alternative(
        data,
        scene_id="s1",
        start_line=10,
        line_type="DIALOGUE",
        current_text="Original line.",
        alternative_text="Alt line 1.",
    )
    data = add_alternative(
        data,
        scene_id="s1",
        start_line=10,
        line_type="DIALOGUE",
        current_text="Original line.",
        alternative_text="Alt line 2.",
    )

    assert len(data["items"]) == 1
    updated_entry = data["items"][0]
    assert updated_entry["alternatives"] == ["Alt line 1.", "Alt line 2."]
    assert updated_entry["custom_item_flag"] is True
    assert updated_entry["extensions"] == {"vendor": {"x": 1}}
    assert data["custom_top"] == "keep"


def test_swap_alternative_bidirectional_and_errors():
    data = create_empty_alternatives()
    data = add_alternative(
        data,
        scene_id="s1",
        start_line=10,
        line_type="DIALOGUE",
        current_text="Original line.",
        alternative_text="Alt line.",
    )
    entry_id = data["items"][0]["id"]

    swapped, new_current = swap_alternative(data, entry_id, 0, "Original line.")
    assert new_current == "Alt line."
    assert swapped["items"][0]["alternatives"] == ["Original line."]
    assert swapped["items"][0]["current_hash"] == hash_block_text("Alt line.")

    # Swap back
    restored, back_current = swap_alternative(swapped, entry_id, 0, new_current)
    assert back_current == "Original line."
    assert restored["items"][0]["alternatives"] == ["Alt line."]
    assert restored["items"][0]["current_hash"] == hash_block_text("Original line.")

    with pytest.raises(KeyError):
        swap_alternative(restored, "missing-id", 0, "Original line.")

    with pytest.raises(IndexError):
        swap_alternative(restored, entry_id, 5, "Original line.")


def test_verify_hashes_detects_mismatches():
    data = create_empty_alternatives()
    data = add_alternative(data, "s1", 10, "DIALOGUE", "Line A", "Alt A")
    data = add_alternative(data, "s1", 20, "ACTION", "Line B", "Alt B")

    current_texts = {
        ("s1", 10): "Line A",
        ("s1", 20): "Line B edited",
    }

    mismatched = verify_hashes(
        data,
        lambda item: current_texts[(item["scene_id"], item["start_line"])],
    )
    assert len(mismatched) == 1
    assert mismatched[0]["start_line"] == 20


def test_realign_alternatives_by_hash_and_nearest_duplicate():
    class TestLine:
        def __init__(self, line_type, text):
            self.lt = line_type
            self.text = text

    data = create_empty_alternatives()
    data["items"] = [
        {
            "id": "moved",
            "start_line": 4,
            "line_type": "DIALOGUE",
            "current_hash": hash_block_text("Same line."),
            "alternatives": ["An alternative."],
            "extensions": {"vendor": {"keep": True}},
        },
        {
            "id": "already-correct",
            "start_line": 1,
            "line_type": "DIALOGUE",
            "current_hash": hash_block_text("Same line."),
            "alternatives": ["Another alternative."],
            "extensions": {"keep": True},
        },
    ]
    lines = [
        TestLine(2, "Action before."),
        TestLine(4, "Same line."),
        TestLine(2, "Action between."),
        TestLine(4, "Same line."),
        TestLine(2, "Action after."),
    ]
    original_user_data = [
        (item["id"], item["alternatives"][:], item["extensions"].copy())
        for item in data["items"]
    ]

    moved = realign_alternatives_by_hash(lines, data)

    assert moved == 1
    assert data["items"][0]["start_line"] == 3
    assert data["items"][1]["start_line"] == 1
    assert [
        (item["id"], item["alternatives"], item["extensions"])
        for item in data["items"]
    ] == original_user_data


def test_realign_alternatives_by_hash_is_noop_when_location_matches():
    class TestLine:
        def __init__(self, line_type, text):
            self.lt = line_type
            self.text = text

    data = {
        "items": [
            {
                "id": "in-place",
                "start_line": 1,
                "line_type": "DIALOGUE",
                "current_hash": hash_block_text("Current line."),
                "alternatives": ["Alternative."],
                "extensions": {},
            }
        ]
    }
    lines = [
        TestLine(2, "Action."),
        TestLine(4, "Current line."),
        TestLine(2, "Another action."),
    ]

    assert realign_alternatives_by_hash(lines, data) == 0
    assert data["items"][0]["start_line"] == 1