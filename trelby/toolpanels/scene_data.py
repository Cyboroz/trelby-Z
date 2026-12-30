from dataclasses import dataclass
from typing import Protocol, Sequence, Tuple


class SceneLine(Protocol):
    lb: int
    lt: int
    text: str


@dataclass(frozen=True)
class SceneSnapshot:
    number: int
    line: int
    slugline: str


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
