import json
import uuid

import pytest

from trelby.arcs_data import (
    SCHEMA_VERSION,
    ArcItem,
    ArcPoint,
    ArcsDatabase,
    load_arcs_sidecar,
    save_arcs_sidecar,
    sidecar_path_for_script,
)


def new_id():
    return str(uuid.uuid4())


def test_add_storyline_and_character_arcs_with_scene_points():
    scene_id = new_id()
    storyline = ArcItem(new_id(), "storyline", "Main story", "#3B82F6")
    character = ArcItem(
        new_id(),
        "character",
        "Mara's change",
        "#EF4444",
        character_name="Mara",
    )
    db = ArcsDatabase()
    db.add_arc(storyline)
    db.add_arc(character)
    db.add_point(ArcPoint(new_id(), storyline.id, scene_id, 0, "setup"))
    db.add_point(ArcPoint(new_id(), character.id, scene_id, 1, "inciting"))

    assert [point.arc_id for point in db.get_points_for_scene(scene_id)] == [
        storyline.id,
        character.id,
    ]
    assert [point.scene_id for point in db.get_points_for_arc(character.id)] == [scene_id]
    assert db.to_dict()["version"] == SCHEMA_VERSION


def test_round_trip_preserves_unknown_fields_and_extensions():
    arc = ArcItem(
        new_id(),
        "storyline",
        "A story",
        "#3B82F6",
        extensions={"arc_extension": [1, {"value": "kept"}]},
    )
    point = ArcPoint(
        new_id(),
        arc.id,
        new_id(),
        2,
        extensions={"point_extension": {"kept": True}},
    )
    data = ArcsDatabase(
        [arc],
        [point],
        extensions={"root_extension": {"enabled": True}},
    ).to_dict()
    data["future_root"] = {"kept": [1, 2]}
    data["arcs"][0]["future_arc_field"] = {"kept": "as-is"}
    data["points"][0]["future_point_field"] = ["as-is"]

    serialized = ArcsDatabase.from_dict(data).to_dict()

    assert serialized == data


def test_mark_unlinked_scenes_keeps_user_notes():
    arc = ArcItem(new_id(), "character", "Mara", "#EF4444", character_name="Mara")
    scene_id = new_id()
    note = "She decides to reveal the truth."
    db = ArcsDatabase([arc], [ArcPoint(new_id(), arc.id, scene_id, 0, state_note=note)])

    assert db.mark_unlinked_scenes(set()) == 1
    assert db.points[0].unlinked is True
    assert db.points[0].state_note == note
    assert db.mark_unlinked_scenes(set()) == 0


def test_save_and_load_sidecar(tmp_path):
    arc = ArcItem(new_id(), "subplot", "The missing key", "#3B82F6")
    scene_id = new_id()
    db = ArcsDatabase([arc], [ArcPoint(new_id(), arc.id, scene_id, 3, state_note="Found.")])
    path = tmp_path / "script.arcs.json"

    save_arcs_sidecar(path, db)
    loaded = load_arcs_sidecar(path)

    assert loaded.to_dict() == db.to_dict()
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == SCHEMA_VERSION
    assert sidecar_path_for_script(tmp_path / "script.trelby") == str(path)


def test_order_rejects_bool():
    with pytest.raises(TypeError):
        ArcPoint(new_id(), new_id(), new_id(), True)
