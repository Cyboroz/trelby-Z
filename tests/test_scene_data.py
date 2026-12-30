from types import SimpleNamespace

import tests.u as u
import trelby.screenplay as screenplay
import trelby.translations as translations
from trelby.line import Line
from trelby.scene_reorder import reorder_script_scene
from trelby.toolpanels.scene_data import (
    extract_scenes,
    reorder_scene_blocks,
    scene_ranges,
)

translations.trelby_translations_load()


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


def make_script_with_scenes():
    preamble = line(ACTION, LB_LAST, "Opening note")
    scenes = [
        [
            line(SCENE, LB_LAST, "Scene one"),
            line(ACTION, LB_LAST, "Action one"),
        ],
        [
            line(SCENE, LB_LAST, "Scene two"),
            line(ACTION, LB_LAST, "Action two"),
        ],
        [
            line(SCENE, LB_LAST, "Scene three"),
            line(ACTION, LB_LAST, "Action three"),
        ],
    ]
    return [preamble] + [item for block in scenes for item in block], preamble, scenes


def scene_names(lines):
    return [
        scene.slugline
        for scene in extract_scenes(lines, SCENE, LB_LAST)
    ]


def test_scene_ranges_keep_preamble_outside_the_scene_blocks():
    lines, preamble, blocks = make_script_with_scenes()

    assert scene_ranges(lines, SCENE, LB_LAST) == (
        (1, 3),
        (3, 5),
        (5, 7),
    )
    assert lines[0] is preamble
    assert len(blocks) == 3


def test_reorder_first_scene_to_last_preserves_line_objects_and_flags():
    lines, preamble, _ = make_script_with_scenes()
    original_objects = list(lines)
    original_values = [(item.lb, item.lt, item.text) for item in lines]

    result = reorder_scene_blocks(lines, SCENE, LB_LAST, 0, 3)

    assert result is not None
    assert scene_names(result.lines) == [
        "Scene two",
        "Scene three",
        "Scene one",
    ]
    assert result.old_to_new_scene_index == {1: 3, 2: 1, 3: 2}
    assert result.lines[0] is preamble
    assert {id(item) for item in result.lines} == {
        id(item) for item in original_objects
    }
    assert [(item.lb, item.lt, item.text) for item in lines] == original_values
    assert [(item.lb, item.lt, item.text) for item in result.lines] == [
        original_values[0],
        original_values[3],
        original_values[4],
        original_values[5],
        original_values[6],
        original_values[1],
        original_values[2],
    ]


def test_reorder_last_to_first_and_move_middle_scene_to_front():
    lines, _, _ = make_script_with_scenes()

    last_to_first = reorder_scene_blocks(lines, SCENE, LB_LAST, 2, 0)
    assert scene_names(last_to_first.lines) == [
        "Scene three",
        "Scene one",
        "Scene two",
    ]

    middle_to_front = reorder_scene_blocks(lines, SCENE, LB_LAST, 1, 0)
    assert scene_names(middle_to_front.lines) == [
        "Scene two",
        "Scene one",
        "Scene three",
    ]


def test_adjacent_slots_and_dropping_on_same_scene_are_no_ops():
    lines, _, _ = make_script_with_scenes()

    assert reorder_scene_blocks(lines, SCENE, LB_LAST, 1, 1) is None
    assert reorder_scene_blocks(lines, SCENE, LB_LAST, 1, 2) is None
    assert reorder_scene_blocks(lines, SCENE, LB_LAST, 1, 3) is not None


def test_zero_or_one_scene_cannot_be_reordered():
    assert reorder_scene_blocks(
        [line(ACTION, LB_LAST, "Preamble")], SCENE, LB_LAST, 0, 0
    ) is None
    assert reorder_scene_blocks(
        [line(SCENE, LB_LAST, "Only scene")], SCENE, LB_LAST, 0, 0
    ) is None


def screenplay_lines():
    return [
        Line(screenplay.LB_LAST, screenplay.ACTION, "Opening note"),
        Line(screenplay.LB_LAST, screenplay.SCENE, "Scene one"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "Action one"),
        Line(screenplay.LB_LAST, screenplay.SCENE, "Scene two"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "Action two"),
        Line(screenplay.LB_LAST, screenplay.SCENE, "Scene three"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "Action three"),
    ]


def line_values(lines):
    return [(item.lb, item.lt, item.text) for item in lines]


def test_scene_reorder_is_one_fullcopy_undo_and_redo_operation():
    sp = u.new()
    sp.lines = screenplay_lines()
    sp.line = 2
    sp.column = 1
    original_lines = line_values(sp.lines)

    result = reorder_script_scene(
        sp, 0, 3, screenplay.SCENE, screenplay.LB_LAST
    )
    assert result is not None
    reordered_lines = line_values(sp.lines)
    assert sp.isModified()
    assert sp.canUndo()
    assert sp.firstUndo is sp.lastUndo

    sp.cmd("undo")
    sp.paginate()
    assert line_values(sp.lines) == original_lines
    assert (sp.line, sp.column) == (2, 1)
    assert sp.canRedo()

    sp.cmd("redo")
    sp.paginate()
    assert line_values(sp.lines) == reordered_lines
    assert sp.canUndo()


def test_scene_reorder_undo_redo_restores_beat_link_mapping_for_its_document():
    sp = u.new()
    sp.lines = screenplay_lines()
    link_state = {7: 1}
    callback_documents = []

    def remap_links(document, index_map, scenes_before):
        assert scenes_before[0].number == 1
        callback_documents.append(document)
        old_index = link_state[7]
        link_state[7] = index_map[old_index]
        return {7: (old_index, link_state[7])}

    def restore_links(document, changes, undo):
        callback_documents.append(document)
        before, after = changes[7]
        expected, target = (after, before) if undo else (before, after)
        if link_state.get(7) == expected:
            link_state[7] = target

    reorder_script_scene(
        sp,
        0,
        3,
        screenplay.SCENE,
        screenplay.LB_LAST,
        on_scenes_reordered=remap_links,
        restore_scene_links=restore_links,
    )
    assert link_state[7] == 3

    sp.cmd("undo")
    assert link_state[7] == 1
    sp.cmd("redo")
    assert link_state[7] == 3
    assert all(document is sp for document in callback_documents)
