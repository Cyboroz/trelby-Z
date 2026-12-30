from types import SimpleNamespace

from trelby.toolpanels.scene_data import extract_scenes


SCENE = 1
ACTION = 2
LB_SPACE = 1
LB_LAST = 5


def line(line_type, line_break, text):
    return SimpleNamespace(lt=line_type, lb=line_break, text=text)


def test_extracts_scene_numbers_lines_and_multiline_sluglines():
    lines = [
        line(SCENE, LB_SPACE, "INT. KITCHEN"),
        line(SCENE, LB_LAST, "- NIGHT"),
        line(ACTION, LB_LAST, "A light turns on."),
        line(SCENE, LB_LAST, "EXT. GARDEN - DAY"),
    ]

    scenes = extract_scenes(lines, SCENE, LB_LAST)

    assert [(scene.number, scene.line, scene.slugline) for scene in scenes] == [
        (1, 0, "INT. KITCHEN - NIGHT"),
        (2, 3, "EXT. GARDEN - DAY"),
    ]


def test_extracts_no_scenes_from_an_empty_or_action_only_script():
    assert extract_scenes([], SCENE, LB_LAST) == ()
    assert extract_scenes([line(ACTION, LB_LAST, "Action")], SCENE, LB_LAST) == ()
    assert extract_scenes([line(SCENE, LB_LAST, "  ")], SCENE, LB_LAST) == ()
