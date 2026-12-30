from dataclasses import dataclass
from typing import Dict, Protocol, Sequence, Tuple


class SceneLine(Protocol):
    lb: int
    lt: int
    text: str


@dataclass(frozen=True)
class SceneSnapshot:
    number: int
    line: int
    slugline: str


@dataclass(frozen=True)
class SceneReorderResult:
    lines: Tuple[SceneLine, ...]
    old_to_new_scene_index: Dict[int, int]


def extract_scenes(
    lines: Sequence[SceneLine], scene_type: int, element_end: int
) -> Tuple[SceneSnapshot, ...]:
    if not any(line.text.strip() for line in lines):
        return ()

    scenes = []

    for line_index, line in enumerate(lines):
        if line.lt != scene_type:
            continue
        if line_index > 0 and lines[line_index - 1].lb != element_end:
            continue

        parts = []
        current_index = line_index
        while current_index < len(lines) and lines[current_index].lt == scene_type:
            parts.append(lines[current_index].text.strip())
            if lines[current_index].lb == element_end:
                break
            current_index += 1

        slugline = " ".join(part for part in parts if part)
        scenes.append(SceneSnapshot(len(scenes) + 1, line_index, slugline))

    return tuple(scenes)


def scene_ranges(
    lines: Sequence[SceneLine], scene_type: int, element_end: int
) -> Tuple[Tuple[int, int], ...]:
    scenes = extract_scenes(lines, scene_type, element_end)
    return tuple(
        (
            scene.line,
            scenes[index + 1].line if index + 1 < len(scenes) else len(lines),
        )
        for index, scene in enumerate(scenes)
    )


def reorder_scene_blocks(
    lines: Sequence[SceneLine],
    scene_type: int,
    element_end: int,
    source_index: int,
    insertion_slot: int,
):
    ranges = scene_ranges(lines, scene_type, element_end)
    scene_count = len(ranges)
    if scene_count < 2:
        return None

    if type(source_index) is not int or not 0 <= source_index < scene_count:
        raise ValueError("Invalid source scene index.")
    if type(insertion_slot) is not int or not 0 <= insertion_slot <= scene_count:
        raise ValueError("Invalid scene insertion slot.")

    scene_order = list(range(scene_count))
    moved_scene = scene_order.pop(source_index)
    if insertion_slot > source_index:
        insertion_slot -= 1
    scene_order.insert(insertion_slot, moved_scene)

    if scene_order == list(range(scene_count)):
        return None

    reordered_lines = list(lines[: ranges[0][0]])
    for scene_index in scene_order:
        start, end = ranges[scene_index]
        reordered_lines.extend(lines[start:end])

    old_to_new_scene_index = {
        old_index + 1: new_index + 1
        for new_index, old_index in enumerate(scene_order)
    }
    return SceneReorderResult(
        tuple(reordered_lines), old_to_new_scene_index
    )
