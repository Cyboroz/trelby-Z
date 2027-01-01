"""Pure data models and persistence helpers for story arcs."""

import json
import os
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import List, Optional, Set


SCHEMA_VERSION = "1.2.0"
_ARC_KINDS = {"storyline", "character", "subplot", "theme"}
_ARC_FIELDS = {
    "id",
    "kind",
    "name",
    "color",
    "description",
    "character_name",
    "extensions",
}
_POINT_FIELDS = {
    "id",
    "arc_id",
    "scene_id",
    "order",
    "phase",
    "state_note",
    "unlinked",
    "extensions",
}
_ROOT_FIELDS = {"version", "arcs", "points", "extensions"}


def _validate_uuid4(value: str, field_name: str) -> None:
    if type(value) is not str:
        raise TypeError("{} must be a string".format(field_name))
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        raise ValueError("{} must be a UUID v4".format(field_name))
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("{} must be a canonical UUID v4".format(field_name))


def _validate_string(value: str, field_name: str) -> None:
    if type(value) is not str:
        raise TypeError("{} must be a string".format(field_name))


def _validate_dict(value: dict, field_name: str) -> None:
    if type(value) is not dict:
        raise TypeError("{} must be a dictionary".format(field_name))


@dataclass
class ArcItem:
    id: str
    kind: str
    name: str
    color: str
    description: str = ""
    character_name: Optional[str] = None
    extensions: dict = field(default_factory=dict)
    _unknown: dict = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        _validate_uuid4(self.id, "id")
        if type(self.kind) is not str:
            raise TypeError("kind must be a string")
        if self.kind not in _ARC_KINDS:
            raise ValueError("kind must be one of {}".format(sorted(_ARC_KINDS)))
        _validate_string(self.name, "name")
        _validate_string(self.color, "color")
        _validate_string(self.description, "description")
        if self.character_name is not None:
            _validate_string(self.character_name, "character_name")
        _validate_dict(self.extensions, "extensions")
        _validate_dict(self._unknown, "_unknown")


@dataclass
class ArcPoint:
    id: str
    arc_id: str
    scene_id: str
    order: int
    phase: str = ""
    state_note: str = ""
    unlinked: bool = False
    extensions: dict = field(default_factory=dict)
    _unknown: dict = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        _validate_uuid4(self.id, "id")
        _validate_uuid4(self.arc_id, "arc_id")
        _validate_uuid4(self.scene_id, "scene_id")
        if type(self.order) is not int:
            raise TypeError("order must be an integer")
        _validate_string(self.phase, "phase")
        _validate_string(self.state_note, "state_note")
        if type(self.unlinked) is not bool:
            raise TypeError("unlinked must be a boolean")
        _validate_dict(self.extensions, "extensions")
        _validate_dict(self._unknown, "_unknown")


def _item_to_dict(item, known_fields: set) -> dict:
    result = dict(item._unknown)
    result.update(
        (key, value)
        for key, value in vars(item).items()
        if key in known_fields and key != "_unknown"
    )
    return result


def _dict_to_item(data: dict, item_type, known_fields: set):
    if type(data) is not dict:
        raise TypeError("{} entries must be dictionaries".format(item_type.__name__))
    values = {key: value for key, value in data.items() if key in known_fields}
    values["_unknown"] = {key: value for key, value in data.items() if key not in known_fields}
    return item_type(**values)


class ArcsDatabase:
    def __init__(
        self,
        arcs: Optional[List[ArcItem]] = None,
        points: Optional[List[ArcPoint]] = None,
        extensions: Optional[dict] = None,
        _unknown: Optional[dict] = None,
        version: str = SCHEMA_VERSION,
    ) -> None:
        _validate_string(version, "version")
        _validate_dict(extensions if extensions is not None else {}, "extensions")
        _validate_dict(_unknown if _unknown is not None else {}, "_unknown")
        self.version = version
        self.extensions = {} if extensions is None else extensions
        self._unknown = {} if _unknown is None else _unknown
        self.arcs = []
        self.points = []
        for arc in arcs or []:
            self.add_arc(arc)
        for point in points or []:
            self.add_point(point)

    def add_arc(self, arc: ArcItem) -> ArcItem:
        if not isinstance(arc, ArcItem):
            raise TypeError("arc must be an ArcItem")
        arc.__post_init__()
        if any(existing.id == arc.id for existing in self.arcs):
            raise ValueError("an arc with this id already exists")
        self.arcs.append(arc)
        return arc

    def remove_arc(self, arc_id: str) -> bool:
        _validate_uuid4(arc_id, "arc_id")
        for index, arc in enumerate(self.arcs):
            if arc.id == arc_id:
                del self.arcs[index]
                self.points[:] = [point for point in self.points if point.arc_id != arc_id]
                return True
        return False

    def add_point(self, point: ArcPoint) -> ArcPoint:
        if not isinstance(point, ArcPoint):
            raise TypeError("point must be an ArcPoint")
        point.__post_init__()
        if not any(arc.id == point.arc_id for arc in self.arcs):
            raise ValueError("point references an unknown arc")
        if any(existing.id == point.id for existing in self.points):
            raise ValueError("a point with this id already exists")
        self.points.append(point)
        return point

    def get_points_for_scene(self, scene_id: str) -> List[ArcPoint]:
        _validate_uuid4(scene_id, "scene_id")
        return [point for point in self.points if point.scene_id == scene_id]

    def get_points_for_arc(self, arc_id: str) -> List[ArcPoint]:
        _validate_uuid4(arc_id, "arc_id")
        return [point for point in self.points if point.arc_id == arc_id]

    def mark_unlinked_scenes(self, valid_scene_ids: Set[str]) -> int:
        if type(valid_scene_ids) is not set:
            raise TypeError("valid_scene_ids must be a set")
        for scene_id in valid_scene_ids:
            _validate_uuid4(scene_id, "scene_id")
        changed = 0
        for point in self.points:
            if point.scene_id not in valid_scene_ids and not point.unlinked:
                point.unlinked = True
                changed += 1
        return changed

    def to_dict(self) -> dict:
        result = dict(self._unknown)
        result.update(
            {
                "version": self.version,
                "arcs": [_item_to_dict(arc, _ARC_FIELDS) for arc in self.arcs],
                "points": [_item_to_dict(point, _POINT_FIELDS) for point in self.points],
                "extensions": self.extensions,
            }
        )
        return result

    @classmethod
    def from_dict(cls, data: dict) -> "ArcsDatabase":
        if type(data) is not dict:
            raise TypeError("arcs database data must be a dictionary")
        version = data.get("version", SCHEMA_VERSION)
        arcs_data = data.get("arcs", [])
        points_data = data.get("points", [])
        extensions = data.get("extensions", {})
        if type(arcs_data) is not list:
            raise TypeError("arcs must be a list")
        if type(points_data) is not list:
            raise TypeError("points must be a list")
        _validate_dict(extensions, "extensions")
        return cls(
            arcs=[_dict_to_item(item, ArcItem, _ARC_FIELDS) for item in arcs_data],
            points=[_dict_to_item(item, ArcPoint, _POINT_FIELDS) for item in points_data],
            extensions=extensions,
            _unknown={key: value for key, value in data.items() if key not in _ROOT_FIELDS},
            version=version,
        )


def sidecar_path_for_script(script_path: str) -> str:
    return os.path.splitext(os.fspath(script_path))[0] + ".arcs.json"


def save_arcs_sidecar(path: str, db: ArcsDatabase) -> None:
    if not isinstance(db, ArcsDatabase):
        raise TypeError("db must be an ArcsDatabase")
    destination = os.fspath(path)
    directory = os.path.dirname(os.path.abspath(destination))
    descriptor, temporary_path = tempfile.mkstemp(
        prefix=os.path.basename(destination) + ".",
        suffix=".tmp",
        dir=directory,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as sidecar:
            json.dump(db.to_dict(), sidecar, ensure_ascii=False, indent=2)
            sidecar.write("\n")
            sidecar.flush()
            os.fsync(sidecar.fileno())
        os.replace(temporary_path, destination)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


def load_arcs_sidecar(path: str) -> ArcsDatabase:
    with open(path, "r", encoding="utf-8") as sidecar:
        return ArcsDatabase.from_dict(json.load(sidecar))
