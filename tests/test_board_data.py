"""
Unit tests for trelby.board_data module.
"""

import pytest

from trelby.board_data import (
    BOARD_SCHEMA_VERSION,
    create_empty_board,
    get_ordered_cards,
    sync_board_with_scenes,
    upsert_card,
)


def test_create_empty_board():
    board = create_empty_board()
    assert board["version"] == BOARD_SCHEMA_VERSION
    assert board["cards"] == {}
    assert board["extensions"] == {}


def test_upsert_card_preserves_unknown_keys():
    board = create_empty_board()
    board["cards"]["s1"] = {
        "scene_id": "s1",
        "title": "Old",
        "summary": "Keep note",
        "custom_plugin_flag": True,
        "extensions": {"vendor": {"x": 1}},
    }

    updated = upsert_card(board, "s1", title="New", summary="Updated note", color="#ff0")
    card = updated["cards"]["s1"]
    assert card["title"] == "New"
    assert card["summary"] == "Updated note"
    assert card["color"] == "#ff0"
    assert card["unlinked"] is False
    assert card["custom_plugin_flag"] is True
    assert card["extensions"] == {"vendor": {"x": 1}}


def test_upsert_card_rejects_empty_scene_id():
    board = create_empty_board()
    with pytest.raises(ValueError, match="scene_id"):
        upsert_card(board, "")


def test_sync_board_marks_missing_scenes_unlinked_without_deleting():
    board = create_empty_board()
    board = upsert_card(board, "s1", title="Scene 1", summary="Note 1", order=0)
    board = upsert_card(board, "s2", title="Scene 2", summary="Important note", order=1)

    synced = sync_board_with_scenes(
        board,
        scene_order=["s3", "s1"],
        scene_titles={"s3": "Scene 3"},
    )

    assert synced["cards"]["s3"]["order"] == 0
    assert synced["cards"]["s3"]["title"] == "Scene 3"
    assert synced["cards"]["s3"]["unlinked"] is False

    assert synced["cards"]["s1"]["order"] == 1
    assert synced["cards"]["s1"]["summary"] == "Note 1"
    assert synced["cards"]["s1"]["unlinked"] is False

    # Missing scene must be preserved and flagged unlinked
    assert "s2" in synced["cards"]
    assert synced["cards"]["s2"]["summary"] == "Important note"
    assert synced["cards"]["s2"]["unlinked"] is True


def test_get_ordered_cards_filters_unlinked():
    board = create_empty_board()
    board = upsert_card(board, "s1", title="First", order=0)
    board = upsert_card(board, "s2", title="Removed", order=1, unlinked=True)
    board = upsert_card(board, "s3", title="Second", order=2)

    all_cards = get_ordered_cards(board, include_unlinked=True)
    assert [c["scene_id"] for c in all_cards] == ["s1", "s3", "s2"]

    linked_only = get_ordered_cards(board, include_unlinked=False)
    assert [c["scene_id"] for c in linked_only] == ["s1", "s3"]