import json
import os
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import List, Optional


SCHEMA_VERSION = 1
DEFAULT_COLORS = ("blue", "green", "yellow", "red", "purple")
DEFAULT_GROUPS = (
    ("act-1", "Act I"),
    ("act-2a", "Act II-A"),
    ("act-2b", "Act II-B"),
    ("act-3", "Act III"),
)


class BeatBoardError(ValueError):
    pass


@dataclass
class BeatGroup:
    id: str
    title: str
    order: int


@dataclass
class BeatCard:
    id: str
    title: str
    summary: str
    color: str
    group_id: str
    order: int
    linked_scene_index: Optional[int] = None
    linked_scene_slug: Optional[str] = None
    image_path: Optional[str] = None
    notes: str = ""
    tags: List[str] = field(default_factory=list)


@dataclass
class BeatBoardModel:
    groups: List[BeatGroup] = field(
        default_factory=lambda: [
            BeatGroup(group_id, title, index)
            for index, (group_id, title) in enumerate(DEFAULT_GROUPS)
        ]
    )
    cards: List[BeatCard] = field(default_factory=list)
    version: int = SCHEMA_VERSION

    def add_group(self, title):
        title = _require_text(title, "Group title")
        order = max((group.order for group in self.groups), default=-1) + 1
        group = BeatGroup(uuid.uuid4().hex, title, order)
        self.groups.append(group)
        return group

    def rename_group(self, group_id, title):
        group = self._get_group(group_id)
        group.title = _require_text(title, "Group title")

    def add_card(
        self,
        group_id,
        title="",
        summary="",
        color=DEFAULT_COLORS[0],
        linked_scene_index=None,
        linked_scene_slug=None,
    ):
        self._get_group(group_id)
        if linked_scene_index is not None and (
            type(linked_scene_index) is not int or linked_scene_index < 1
        ):
            raise BeatBoardError("Invalid linked scene index.")
        linked_scene_slug = _optional_text(
            linked_scene_slug, "Linked scene slug"
        )
        order = len(self.cards_in_group(group_id))
        card = BeatCard(
            id=uuid.uuid4().hex,
            title=_require_text(title, "Card title", allow_empty=True),
            summary=_require_text(summary, "Card summary", allow_empty=True),
            color=_require_text(color, "Card color"),
            group_id=group_id,
            order=order,
            linked_scene_index=linked_scene_index,
            linked_scene_slug=linked_scene_slug,
        )
        self.cards.append(card)
        return card

    def delete_card(self, card_id):
        card = self._get_card(card_id)
        self.cards.remove(card)
        self._normalize_group_orders(card.group_id)

    def move_card(self, card_id, target_group_id, target_order):
        card = self._get_card(card_id)
        self._get_group(target_group_id)
        target_order = _require_order(target_order, "Card order")
        source_group_id = card.group_id
        self.cards.remove(card)

        target_cards = self.cards_in_group(target_group_id)
        target_order = min(target_order, len(target_cards))
        card.group_id = target_group_id
        target_cards.insert(target_order, card)
        self.cards.append(card)

        for order, item in enumerate(target_cards):
            item.order = order
        if source_group_id != target_group_id:
            self._normalize_group_orders(source_group_id)

    def remap_scene_links(self, old_to_new_scene_index, scenes_before):
        scenes_by_slug = {}
        for scene in scenes_before:
            scenes_by_slug.setdefault(scene.slugline, []).append(scene)

        changes = {}
        for card in self.cards:
            old_index = card.linked_scene_index
            if old_index is None:
                continue

            old_target_index = old_index
            if card.linked_scene_slug in scenes_by_slug:
                matching_scenes = scenes_by_slug[card.linked_scene_slug]
                old_target_index = min(
                    matching_scenes,
                    key=lambda scene: abs(scene.number - old_index),
                ).number

            new_index = old_to_new_scene_index.get(old_target_index)
            if new_index is not None and new_index != old_index:
                changes[card.id] = (old_index, new_index)
                card.linked_scene_index = new_index

        return changes

    def restore_scene_links(self, changes, undo):
        cards_by_id = {card.id: card for card in self.cards}
        changed = False
        for card_id, (before_index, after_index) in changes.items():
            card = cards_by_id.get(card_id)
            if card is None:
                continue

            expected_index, target_index = (
                (after_index, before_index)
                if undo
                else (before_index, after_index)
            )
            if card.linked_scene_index == expected_index:
                card.linked_scene_index = target_index
                changed = True

        return changed

    def cards_in_group(self, group_id):
        return sorted(
            (card for card in self.cards if card.group_id == group_id),
            key=lambda card: (card.order, card.id),
        )

    def groups_in_order(self):
        return sorted(self.groups, key=lambda group: (group.order, group.id))

    def to_dict(self):
        return {
            "version": SCHEMA_VERSION,
            "groups": [
                {"id": group.id, "title": group.title, "order": group.order}
                for group in self.groups_in_order()
            ],
            "cards": [
                {
                    "id": card.id,
                    "title": card.title,
                    "summary": card.summary,
                    "color": card.color,
                    "group_id": card.group_id,
                    "order": card.order,
                    "linked_scene_index": card.linked_scene_index,
                    "linked_scene_slug": card.linked_scene_slug,
                    "image_path": card.image_path,
                    "notes": card.notes,
                    "tags": list(card.tags),
                }
                for group in self.groups_in_order()
                for card in self.cards_in_group(group.id)
            ],
        }

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise BeatBoardError("The board data must be a JSON object.")

        version = data.get("version")
        if type(version) is not int or version != SCHEMA_VERSION:
            raise BeatBoardError(
                "Unsupported Beat Board schema version: {!r}.".format(version)
            )

        raw_groups = data.get("groups")
        raw_cards = data.get("cards")
        if not isinstance(raw_groups, list) or not isinstance(raw_cards, list):
            raise BeatBoardError("The board must contain groups and cards lists.")

        groups = []
        group_ids = set()
        for raw_group in raw_groups:
            if not isinstance(raw_group, dict):
                raise BeatBoardError("Each board group must be a JSON object.")
            group_id = _require_text(raw_group.get("id"), "Group id")
            if group_id in group_ids:
                raise BeatBoardError("Duplicate group id: {}.".format(group_id))
            group_ids.add(group_id)
            groups.append(
                BeatGroup(
                    group_id,
                    _require_text(raw_group.get("title"), "Group title"),
                    _require_order(raw_group.get("order"), "Group order"),
                )
            )

        if not groups:
            raise BeatBoardError("The board must contain at least one group.")

        cards = []
        card_ids = set()
        for raw_card in raw_cards:
            if not isinstance(raw_card, dict):
                raise BeatBoardError("Each beat card must be a JSON object.")
            card_id = _require_text(raw_card.get("id"), "Card id")
            if card_id in card_ids:
                raise BeatBoardError("Duplicate card id: {}.".format(card_id))
            card_ids.add(card_id)

            group_id = _require_text(raw_card.get("group_id"), "Card group id")
            if group_id not in group_ids:
                raise BeatBoardError(
                    "Card '{}' refers to an unknown group.".format(card_id)
                )

            linked_scene_index = raw_card.get("linked_scene_index")
            if linked_scene_index is not None and (
                type(linked_scene_index) is not int or linked_scene_index < 1
            ):
                raise BeatBoardError("Invalid linked scene index.")

            tags = raw_card.get("tags", [])
            if not isinstance(tags, list) or any(
                not isinstance(tag, str) for tag in tags
            ):
                raise BeatBoardError("Card tags must be a list of strings.")

            cards.append(
                BeatCard(
                    id=card_id,
                    title=_require_text(
                        raw_card.get("title", ""), "Card title", allow_empty=True
                    ),
                    summary=_require_text(
                        raw_card.get("summary", ""), "Card summary", allow_empty=True
                    ),
                    color=_require_text(raw_card.get("color", "blue"), "Card color"),
                    group_id=group_id,
                    order=_require_order(raw_card.get("order"), "Card order"),
                    linked_scene_index=linked_scene_index,
                    linked_scene_slug=_optional_text(
                        raw_card.get("linked_scene_slug"), "Linked scene slug"
                    ),
                    image_path=_optional_text(
                        raw_card.get("image_path"), "Image path"
                    ),
                    notes=_require_text(
                        raw_card.get("notes", ""), "Card notes", allow_empty=True
                    ),
                    tags=list(tags),
                )
            )

        return cls(groups=groups, cards=cards, version=version)

    def _get_group(self, group_id):
        for group in self.groups:
            if group.id == group_id:
                return group
        raise KeyError("Unknown board group: {}".format(group_id))

    def _get_card(self, card_id):
        for card in self.cards:
            if card.id == card_id:
                return card
        raise KeyError("Unknown beat card: {}".format(card_id))

    def _normalize_group_orders(self, group_id):
        for order, card in enumerate(self.cards_in_group(group_id)):
            card.order = order


def sidecar_path(script_path):
    if not script_path:
        return None
    stem, extension = os.path.splitext(script_path)
    if extension.lower() != ".trelby":
        stem = script_path
    return stem + ".board.json"


def load_board(path):
    try:
        with open(path, "r", encoding="utf-8") as board_file:
            data = json.load(board_file)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise BeatBoardError("Unable to read Beat Board '{}': {}".format(path, error))
    return BeatBoardModel.from_dict(data)


def save_board(path, model):
    payload = json.dumps(model.to_dict(), ensure_ascii=False, indent=2) + "\n"
    directory = os.path.dirname(os.path.abspath(path))
    descriptor, temporary_path = tempfile.mkstemp(
        prefix=".trelby-board-", suffix=".tmp", dir=directory
    )

    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as board_file:
            board_file.write(payload)
            board_file.flush()
            os.fsync(board_file.fileno())
        os.replace(temporary_path, path)
    finally:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)


def _require_text(value, field_name, allow_empty=False):
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise BeatBoardError("{} must be a non-empty string.".format(field_name))
    return value


def _optional_text(value, field_name):
    if value is not None and not isinstance(value, str):
        raise BeatBoardError("{} must be a string or null.".format(field_name))
    return value


def _require_order(value, field_name):
    if type(value) is not int or value < 0:
        raise BeatBoardError("{} must be a non-negative integer.".format(field_name))
    return value
#changed just to be able to commit! nothing changed here in this line!