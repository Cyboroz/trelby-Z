import os
import tempfile

import pytest

from trelby.beatboard import (
    BeatBoardError,
    BeatBoardModel,
    load_board,
    save_board,
    sidecar_path,
)
from trelby.toolpanels.scene_data import SceneSnapshot


def test_model_round_trip_keeps_optional_storyboard_fields():
    model = BeatBoardModel()
    card = model.add_card(
        "act-1",
        title="Opening image",
        summary="The hero sees the city wake up.",
        color="purple",
        linked_scene_index=2,
        linked_scene_slug="EXT. ROOFTOP - DAWN",
    )
    card.image_path = "images/opening.png"
    card.notes = "Keep the skyline simple."
    card.tags = ["visual", "opening"]
    model.add_card("act-2a", title="Midpoint")

    loaded = BeatBoardModel.from_dict(model.to_dict())

    assert loaded.to_dict() == model.to_dict()


def test_move_and_delete_keep_card_orders_contiguous():
    model = BeatBoardModel()
    first = model.add_card("act-1", title="First")
    second = model.add_card("act-1", title="Second")
    model.add_card("act-2a", title="Third")

    model.move_card(second.id, "act-2a", 0)
    assert [(card.title, card.order) for card in model.cards_in_group("act-1")] == [
        ("First", 0)
    ]
    assert [
        (card.title, card.order) for card in model.cards_in_group("act-2a")
    ] == [("Second", 0), ("Third", 1)]

    model.delete_card(second.id)
    assert [(card.title, card.order) for card in model.cards_in_group("act-2a")] == [
        ("Third", 0)
    ]
    assert first.id in {card.id for card in model.cards}


def test_model_rejects_unsupported_versions_and_dangling_group_references():
    model_data = BeatBoardModel().to_dict()
    model_data["version"] = 99
    with pytest.raises(BeatBoardError, match="Unsupported"):
        BeatBoardModel.from_dict(model_data)

    model_data = BeatBoardModel().to_dict()
    model_data["cards"] = [
        {
            "id": "beat-1",
            "title": "Beat",
            "summary": "",
            "color": "blue",
            "group_id": "missing",
            "order": 0,
        }
    ]
    with pytest.raises(BeatBoardError, match="unknown group"):
        BeatBoardModel.from_dict(model_data)


def test_sidecar_save_is_atomic_and_does_not_change_script_contents():
    with tempfile.TemporaryDirectory(dir=os.path.dirname(__file__)) as temp_dir:
        script_path = os.path.join(temp_dir, "draft.trelby")
        with open(script_path, "wb") as script_file:
            script_file.write(b"unchanged screenplay")

        board_path = sidecar_path(script_path)
        model = BeatBoardModel()
        model.add_card("act-1", title="Opening")
        save_board(board_path, model)

        assert board_path.endswith("draft.board.json")
        assert load_board(board_path) == model
        with open(script_path, "rb") as script_file:
            assert script_file.read() == b"unchanged screenplay"
        assert sorted(os.listdir(temp_dir)) == [
            "draft.board.json",
            "draft.trelby",
        ]


def test_sidecar_path_requires_a_saved_script():
    assert sidecar_path(None) is None
    assert sidecar_path(r"C:\scripts\Film.trelby") == r"C:\scripts\Film.board.json"


def test_scene_link_remap_prefers_slug_and_preserves_duplicate_resolution():
    model = BeatBoardModel()
    by_slug = model.add_card(
        "act-1", title="Slug", linked_scene_index=1, linked_scene_slug="INT. D"
    )
    duplicate = model.add_card(
        "act-1",
        title="Duplicate",
        linked_scene_index=2,
        linked_scene_slug="INT. DUP",
    )
    by_index = model.add_card(
        "act-1",
        title="Index",
        linked_scene_index=4,
        linked_scene_slug="Old slug",
    )

    scenes = (
        SceneSnapshot(1, 0, "INT. A"),
        SceneSnapshot(2, 4, "INT. DUP"),
        SceneSnapshot(3, 8, "INT. DUP"),
        SceneSnapshot(4, 12, "INT. D"),
    )
    changes = model.remap_scene_links({1: 3, 2: 4, 3: 1, 4: 2}, scenes)

    assert changes == {
        by_slug.id: (1, 2),
        duplicate.id: (2, 4),
        by_index.id: (4, 2),
    }
    assert [card.linked_scene_index for card in model.cards] == [2, 4, 2]


def test_scene_link_undo_skips_deleted_or_manually_changed_cards():
    model = BeatBoardModel()
    unchanged = model.add_card(
        "act-1", title="Undo", linked_scene_index=1, linked_scene_slug="Scene"
    )
    manually_changed = model.add_card(
        "act-1", title="Manual", linked_scene_index=2, linked_scene_slug="Scene"
    )
    deleted = model.add_card(
        "act-1", title="Deleted", linked_scene_index=3, linked_scene_slug="Scene"
    )
    changes = {
        unchanged.id: (1, 2),
        manually_changed.id: (2, 3),
        deleted.id: (3, 1),
    }
    unchanged.linked_scene_index = 2
    manually_changed.linked_scene_index = 99
    model.cards.remove(deleted)

    assert model.restore_scene_links(changes, undo=True)
    assert unchanged.linked_scene_index == 1
    assert manually_changed.linked_scene_index == 99
    assert deleted not in model.cards

    assert model.restore_scene_links(changes, undo=False)
    assert unchanged.linked_scene_index == 2
    assert manually_changed.linked_scene_index == 99
