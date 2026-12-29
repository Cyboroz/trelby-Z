import builtins
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import tests.u as u
import trelby.ai_context as ai_context
import trelby.ai_rewrite as ai_rewrite
import trelby.mcp_server as mcp_server
import trelby.screenplay as screenplay
from trelby.line import Line
from trelby.mcp_server import (
    _insert_script_blocks,
    _replace_selection_blocks,
    _script_context,
)


@pytest.fixture
def screenplay_fixture(monkeypatch):
    monkeypatch.setattr(builtins, "_", lambda text: text, raising=False)
    return u.new()


def test_get_character_list_preserves_first_spelling_and_order(screenplay_fixture):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "JOSÉ"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Hello."),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "José"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "MARC"),
    ]

    assert sp.getCharacterList() == ["JOSÉ", "MARC"]


def test_script_context_returns_scene_and_lines_before_cursor(screenplay_fixture):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. CAFÉ - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "A light flickers."),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "JOSIE"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Did you see that?"),
    ]
    sp.line = 3

    context = _script_context(sp, 2)

    assert context == {
        "current_scene": "INT. CAFÉ - NIGHT",
        "cursor_line": 3,
        "lines": [
            {"index": 1, "type": "ACTION", "text": "A light flickers."},
            {"index": 2, "type": "CHARACTER", "text": "JOSIE"},
        ],
    }


def test_insert_script_blocks_is_one_undoable_paste(screenplay_fixture):
    sp = screenplay_fixture
    sp.lines = [Line(screenplay.LB_LAST, screenplay.ACTION, "Start")]
    sp.line = 0
    sp.column = len(sp.lines[0].text)
    before = [(line.lb, line.lt, line.text) for line in sp.lines]

    _insert_script_blocks(
        sp,
        [
            {"type": "ACTION", "text": " continues."},
            {"type": "CHARACTER", "text": "JOSIE"},
            {"type": "DIALOGUE", "text": "We should go."},
        ],
    )
    after = [(line.lb, line.lt, line.text) for line in sp.lines]

    assert after != before
    assert sp.canUndo()
    sp.undoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before
    sp.redoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == after


def test_insert_script_blocks_validates_all_blocks_before_mutating(screenplay_fixture):
    sp = screenplay_fixture
    before = [(line.lb, line.lt, line.text) for line in sp.lines]

    with pytest.raises(ValueError):
        _insert_script_blocks(
            sp,
            [
                {"type": "ACTION", "text": "Valid"},
                {"type": "NOT_A_TYPE", "text": "Invalid"},
            ],
        )

    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before
    assert not sp.canUndo()


def test_replace_selection_blocks_is_one_undoable_single_line_replacement(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.ACTION, "Hello wonderful world.")
    ]
    sp.line, sp.column = 0, 15
    sp.setMark(0, 6)
    before = [(line.lb, line.lt, line.text) for line in sp.lines]

    result = _replace_selection_blocks(
        sp,
        [{"type": "ACTION", "text": "clever "}],
    )
    after = [(line.lb, line.lt, line.text) for line in sp.lines]

    assert result == {
        "replaced_lines": 1,
        "inserted_blocks": 1,
        "cursor_line": sp.line,
    }
    assert sp.lines[0].text == "Hello clever world."
    assert sp.canUndo()
    sp.undoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before
    sp.redoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == after


def test_replace_selection_blocks_is_one_undoable_multiline_replacement(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.ACTION, "Before"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "remove first"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "remove second"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "After"),
    ]
    sp.line, sp.column = 2, len(sp.lines[2].text) - 1
    sp.setMark(1, 0)
    before = [(line.lb, line.lt, line.text) for line in sp.lines]

    result = _replace_selection_blocks(
        sp,
        [
            {"type": "ACTION", "text": "Replacement."},
            {"type": "DIALOGUE", "text": "Second block."},
        ],
    )
    after = [(line.lb, line.lt, line.text) for line in sp.lines]

    assert result["replaced_lines"] == 2
    assert result["inserted_blocks"] == 2
    assert any(line.text == "Replacement." for line in sp.lines)
    assert any(line.text == "Second block." for line in sp.lines)
    assert sp.canUndo()
    sp.undoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before
    sp.redoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == after


def test_replace_selection_blocks_preserves_every_dialogue_line_type(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "Prefix removed"),
    ]
    sp.line, sp.column = 1, len(sp.lines[1].text) - 1
    sp.setMark(1, 7)
    before = [(line.lb, line.lt, line.text) for line in sp.lines]

    _replace_selection_blocks(
        sp,
        [
            {"type": "DIALOGUE", "text": "First dialogue line."},
            {"type": "DIALOGUE", "text": "Second dialogue line."},
        ],
    )
    after = [(line.lb, line.lt, line.text) for line in sp.lines]

    dialogue_lines = sp.lines[1:]
    assert [line.lt for line in dialogue_lines] == [
        screenplay.DIALOGUE,
        screenplay.DIALOGUE,
    ]
    assert [line.text for line in dialogue_lines] == [
        "Prefix First dialogue line.",
        "Second dialogue line.",
    ]
    sp.undoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before
    sp.redoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == after


def test_replace_dialogue_block_keeps_following_action_separate_and_undoable(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "JASON"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Old line one."),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Old line two."),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Old line three."),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Old line four."),
        Line(
            screenplay.LB_LAST,
            screenplay.ACTION,
            "Jason turns the TV off.",
        ),
    ]
    sp.setMark(2, 0)
    sp.line, sp.column = 5, len(sp.lines[5].text) - 1
    before = [(line.lb, line.lt, line.text) for line in sp.lines]

    _replace_selection_blocks(
        sp,
        [{"type": "DIALOGUE", "text": "Cataclysmic act of vandalism."}],
    )
    after = [(line.lb, line.lt, line.text) for line in sp.lines]

    dialogue_lines = [
        line for line in sp.lines if line.text == "Cataclysmic act of vandalism."
    ]
    assert len(dialogue_lines) == 1
    assert all(line.lt == screenplay.DIALOGUE for line in dialogue_lines)
    assert [
        (line.text, line.lt)
        for line in sp.lines
        if line.text == "Jason turns the TV off."
    ] == [("Jason turns the TV off.", screenplay.ACTION)]
    assert sp.lines[sp.lines.index(dialogue_lines[0]) + 1].text == (
        "Jason turns the TV off."
    )

    sp.undoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before
    sp.redoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == after


def test_replace_dialogue_block_at_eof_keeps_character_before_dialogue_and_undoes(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "JASON"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Old line one."),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Old line two."),
    ]
    sp.setMark(2, 0)
    sp.line, sp.column = 3, len(sp.lines[3].text)
    before = [(line.lb, line.lt, line.text) for line in sp.lines]
    blocks = ai_rewrite.parse_rewritten_blocks(
        "A new line.",
        "DIALOGUE",
    )

    _replace_selection_blocks(sp, blocks)
    after = [(line.lb, line.lt, line.text) for line in sp.lines]

    assert [(line.lt, line.text) for line in sp.lines] == [
        (screenplay.SCENE, "INT. ROOM - NIGHT"),
        (screenplay.CHARACTER, "JASON"),
        (screenplay.DIALOGUE, "A new line."),
    ]
    assert sp.canUndo()
    sp.undoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before
    assert not sp.canUndo()


def test_reformat_range_handles_end_inside_start_paragraph(screenplay_fixture):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_NONE, screenplay.DIALOGUE, "First line"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Second line"),
    ]

    sp.reformatRange(0, 1)

    assert sp.lines
    assert sp.lines[-1].lb == screenplay.LB_LAST
    assert all(not hasattr(line, "reformatMarker") for line in sp.lines)


@pytest.mark.parametrize("collapsed_mark", [False, True])
def test_replace_selection_blocks_requires_active_selection_without_side_effects(
    screenplay_fixture, collapsed_mark
):
    sp = screenplay_fixture
    sp.lines = [Line(screenplay.LB_LAST, screenplay.ACTION, "Unchanged.")]
    sp.line, sp.column = 0, 3
    if collapsed_mark:
        sp.setMark(sp.line, sp.column)
    else:
        sp.clearMark()
    before_lines = [(line.lb, line.lt, line.text) for line in sp.lines]
    before_cursor = (sp.line, sp.column)
    before_mark = None if sp.mark is None else (sp.mark.line, sp.mark.column)
    before_undo = (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed)

    with pytest.raises(ValueError, match="selection"):
        _replace_selection_blocks(sp, [{"type": "ACTION", "text": "Replacement."}])

    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before_lines
    assert (sp.line, sp.column) == before_cursor
    assert (
        None if sp.mark is None else (sp.mark.line, sp.mark.column)
    ) == before_mark
    assert (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed) == before_undo


@pytest.mark.parametrize(
    "blocks",
    [
        [],
        [{"type": "UNKNOWN", "text": "Invalid."}],
        [{"type": "ACTION"}],
    ],
)
def test_replace_selection_blocks_validates_all_blocks_before_mutating(
    screenplay_fixture, blocks
):
    sp = screenplay_fixture
    sp.lines = [Line(screenplay.LB_LAST, screenplay.ACTION, "Keep this.")]
    sp.line, sp.column = 0, 4
    sp.setMark(0, 1)
    before_lines = [(line.lb, line.lt, line.text) for line in sp.lines]
    before_cursor = (sp.line, sp.column)
    before_mark = (sp.mark.line, sp.mark.column)
    before_undo = (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed)

    with pytest.raises(ValueError):
        _replace_selection_blocks(sp, blocks)

    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before_lines
    assert (sp.line, sp.column) == before_cursor
    assert (sp.mark.line, sp.mark.column) == before_mark
    assert (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed) == before_undo


def test_global_mcp_port_defaults_to_8765(screenplay_fixture):
    assert screenplay_fixture.cfgGl.mcpPort == 8765


def test_mcp_tools_use_active_screenplay_and_refresh_editor(
    screenplay_fixture, monkeypatch
):
    sp = screenplay_fixture
    sp.lines = [Line(screenplay.LB_LAST, screenplay.CHARACTER, "JOSÉ")]
    ctrl = Mock()
    ctrl.sp = sp
    frame = SimpleNamespace(panel=SimpleNamespace(ctrl=ctrl))
    server = object.__new__(mcp_server.MCPServer)
    server.frame = frame
    monkeypatch.setattr(mcp_server, "run_on_main_thread", lambda fn: fn())

    assert server.get_characters() == ["JOSÉ"]
    result = server.insert_script_blocks(
        [{"type": "DIALOGUE", "text": "Let's go."}]
    )

    assert result["blocks_inserted"] == 1
    ctrl.makeLineVisible.assert_called_once_with(sp.line)
    ctrl.updateScreen.assert_called_once_with()


def test_selection_context_returns_partial_multiline_selection_and_clamps_context(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. FIRST - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "alpha"),
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. SECOND - DAY"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "bravo"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "after"),
    ]
    sp.setMark(1, 2)
    sp.line, sp.column = 3, 2

    context = ai_context.get_selection_context(sp, lines_before=10, lines_after=10)

    assert context == {
        "current_scene": "INT. FIRST - NIGHT",
        "cursor_line": 3,
        "selection": {
            "start_line": 1,
            "end_line": 3,
            "lines": [
                {"index": 1, "type": "ACTION", "text": "pha"},
                {"index": 2, "type": "SCENE", "text": "INT. SECOND - DAY"},
                {"index": 3, "type": "DIALOGUE", "text": "bra"},
            ],
        },
        "context_before": [
            {"index": 0, "type": "SCENE", "text": "INT. FIRST - NIGHT"}
        ],
        "context_after": [{"index": 4, "type": "ACTION", "text": "after"}],
    }


def test_selection_context_without_selection_and_empty_screenplay(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [Line(screenplay.LB_LAST, screenplay.SCENE, "")]
    sp.line = 0
    sp.column = 0
    sp.clearMark()

    assert ai_context.get_selection_context(sp) == {
        "current_scene": "",
        "cursor_line": 0,
        "selection": None,
        "context_before": [],
        "context_after": [],
    }

    sp.setMark(0, 0)
    assert ai_context.get_selection_context(sp)["selection"] is None

    sp.lines = []
    with pytest.raises(RuntimeError, match="invalid cursor line"):
        ai_context.get_selection_context(sp)


@pytest.mark.parametrize(
    ("parameter", "value"),
    [
        ("lines_before", True),
        ("lines_before", False),
        ("lines_before", 1.5),
        ("lines_before", "1"),
        ("lines_before", -1),
        ("lines_after", True),
        ("lines_after", False),
        ("lines_after", 1.5),
        ("lines_after", "1"),
        ("lines_after", -1),
    ],
)
def test_selection_context_rejects_invalid_line_counts(
    screenplay_fixture, parameter, value
):
    with pytest.raises(ValueError):
        ai_context.get_selection_context(screenplay_fixture, **{parameter: value})


def test_selection_context_is_read_only_and_mcp_tool_uses_main_thread(
    screenplay_fixture, monkeypatch
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "A door opens."),
    ]
    sp.setMark(1, 0)
    sp.line, sp.column = 1, 4
    before_lines = [(line.lb, line.lt, line.text) for line in sp.lines]
    before_cursor = (sp.line, sp.column)
    before_mark = (sp.mark.line, sp.mark.column)
    before_undo = (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed)
    selected_as_cd_calls = []
    original_get_selected_as_cd = sp.getSelectedAsCD

    def get_selected_as_cd(do_delete):
        selected_as_cd_calls.append(do_delete)
        return original_get_selected_as_cd(do_delete)

    monkeypatch.setattr(sp, "getSelectedAsCD", get_selected_as_cd)

    registered_tools = []

    class FakeFastMCP:
        def __init__(self, *args, **kwargs):
            pass

        def tool(self):
            return lambda function: registered_tools.append(function)

    monkeypatch.setattr(mcp_server, "FastMCP", FakeFastMCP)
    monkeypatch.setattr(mcp_server, "MCP_AVAILABLE", True)
    main_thread_calls = []

    def run_on_main_thread(function):
        main_thread_calls.append(function)
        return function()

    monkeypatch.setattr(mcp_server, "run_on_main_thread", run_on_main_thread)
    ctrl = SimpleNamespace(sp=sp)
    server = mcp_server.MCPServer(
        SimpleNamespace(panel=SimpleNamespace(ctrl=ctrl)),
        8765,
    )

    context = server.get_selection_context()

    assert registered_tools[-1] == server.get_selection_context
    assert len(main_thread_calls) == 1
    assert selected_as_cd_calls == [False]
    assert context["selection"]["lines"] == [
        {"index": 1, "type": "ACTION", "text": "A doo"}
    ]
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before_lines
    assert (sp.line, sp.column) == before_cursor
    assert (sp.mark.line, sp.mark.column) == before_mark
    assert (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed) == before_undo


def test_character_samples_returns_limited_multiline_speeches(screenplay_fixture):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. KITCHEN - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "MAYA"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "We should leave."),
        Line(screenplay.LB_LAST, screenplay.PAREN, "(quietly)"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Now."),
        Line(screenplay.LB_LAST, screenplay.ACTION, "She grabs her coat."),
        Line(screenplay.LB_LAST, screenplay.SCENE, "EXT. STREET - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "MAYA"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Did you hear that?"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "JON"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "No."),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "MAYA"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Then keep moving."),
    ]

    result = ai_context.get_character_samples(sp, "Maya", limit=2)

    assert result == {
        "character": "Maya",
        "total_found": 3,
        "returned": 2,
        "samples": [
            {
                "index": 1,
                "scene": "INT. KITCHEN - NIGHT",
                "lines": [
                    {"index": 2, "type": "DIALOGUE", "text": "We should leave."},
                    {"index": 3, "type": "PAREN", "text": "(quietly)"},
                    {"index": 4, "type": "DIALOGUE", "text": "Now."},
                ],
            },
            {
                "index": 7,
                "scene": "EXT. STREET - NIGHT",
                "lines": [
                    {
                        "index": 8,
                        "type": "DIALOGUE",
                        "text": "Did you hear that?",
                    }
                ],
            },
        ],
    }


def test_character_samples_matches_case_and_common_parenthetical_extensions(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "ALEX (V.O.)"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "I can hear you."),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "Alex (CONT'D)"),
        Line(screenplay.LB_LAST, screenplay.PAREN, "(into phone)"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Stay where you are."),
    ]

    result = ai_context.get_character_samples(sp, "  alex  ")

    assert result["total_found"] == 2
    assert result["returned"] == 2
    assert [sample["index"] for sample in result["samples"]] == [0, 2]
    assert result["samples"][1]["lines"] == [
        {"index": 3, "type": "PAREN", "text": "(into phone)"},
        {"index": 4, "type": "DIALOGUE", "text": "Stay where you are."},
    ]


def test_character_samples_returns_empty_for_unknown_character(screenplay_fixture):
    screenplay_fixture.lines = [
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "MAYA"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Hello."),
    ]

    assert ai_context.get_character_samples(screenplay_fixture, "JON") == {
        "character": "JON",
        "total_found": 0,
        "returned": 0,
        "samples": [],
    }


@pytest.mark.parametrize(
    ("character_name", "limit"),
    [
        ("", 1),
        (" \t ", 1),
        (None, 1),
        (12, 1),
        ("MAYA", 0),
        ("MAYA", -1),
        ("MAYA", True),
        ("MAYA", False),
        ("MAYA", 1.5),
        ("MAYA", "1"),
    ],
)
def test_character_samples_rejects_invalid_parameters(
    screenplay_fixture, character_name, limit
):
    with pytest.raises(ValueError):
        ai_context.get_character_samples(screenplay_fixture, character_name, limit)


def test_character_samples_is_read_only_and_mcp_tool_uses_main_thread(
    screenplay_fixture, monkeypatch
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "MAYA"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "I'm fine."),
    ]
    sp.line, sp.column = 2, 3
    sp.setMark(1, 0)
    before_lines = [(line.lb, line.lt, line.text) for line in sp.lines]
    before_cursor = (sp.line, sp.column)
    before_mark = (sp.mark.line, sp.mark.column)
    before_undo = (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed)

    registered_tools = []

    class FakeFastMCP:
        def __init__(self, *args, **kwargs):
            pass

        def tool(self):
            return lambda function: registered_tools.append(function)

    monkeypatch.setattr(mcp_server, "FastMCP", FakeFastMCP)
    monkeypatch.setattr(mcp_server, "MCP_AVAILABLE", True)
    main_thread_calls = []

    def run_on_main_thread(function):
        main_thread_calls.append(function)
        return function()

    monkeypatch.setattr(mcp_server, "run_on_main_thread", run_on_main_thread)
    server = mcp_server.MCPServer(
        SimpleNamespace(panel=SimpleNamespace(ctrl=SimpleNamespace(sp=sp))),
        8765,
    )

    result = server.get_character_samples("MAYA", limit=1)

    assert server.get_character_samples in registered_tools
    assert len(main_thread_calls) == 1
    assert result["returned"] == 1
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before_lines
    assert (sp.line, sp.column) == before_cursor
    assert (sp.mark.line, sp.mark.column) == before_mark
    assert (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed) == before_undo


@pytest.mark.parametrize(
    ("cursor_line", "expected_start", "expected_end", "expected_header"),
    [
        (2, 0, 3, "INT. KITCHEN - NIGHT"),
        (5, 4, 7, "INT. HALL - DAY"),
        (9, 8, 9, "EXT. STREET - NIGHT"),
    ],
)
def test_scene_context_returns_scene_containing_cursor(
    screenplay_fixture, cursor_line, expected_start, expected_end, expected_header
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. KITCHEN - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "MAYA"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "We should go."),
        Line(screenplay.LB_LAST, screenplay.ACTION, "She stands."),
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. HALL - DAY"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "JON"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "Maya (V.O.)"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Wait."),
        Line(screenplay.LB_LAST, screenplay.SCENE, "EXT. STREET - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "Rain falls."),
    ]
    sp.line = cursor_line

    context = ai_context.get_scene_context(sp)

    assert context["scene_header"] == expected_header
    assert context["start_line"] == expected_start
    assert context["end_line"] == expected_end
    assert context["cursor_line"] == cursor_line
    assert [line["index"] for line in context["lines"]] == list(
        range(expected_start, expected_end + 1)
    )
    if expected_start == 4:
        assert context["characters"] == ["JON", "Maya"]


def test_scene_context_accepts_internal_line_index_and_keeps_cursor(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. OFFICE - DAY"),
        Line(screenplay.LB_LAST, screenplay.ACTION, "An empty desk."),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "RILEY"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Hello?"),
        Line(screenplay.LB_LAST, screenplay.SCENE, "EXT. PARK - DAY"),
    ]
    sp.line = 1

    context = ai_context.get_scene_context(sp, scene_line=3)

    assert context["scene_header"] == "INT. OFFICE - DAY"
    assert context["start_line"] == 0
    assert context["end_line"] == 3
    assert context["cursor_line"] == 1
    assert context["characters"] == ["RILEY"]
    assert [line["index"] for line in context["lines"]] == [0, 1, 2, 3]


def test_scene_context_without_preceding_scene_and_empty_screenplay(
    screenplay_fixture,
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.ACTION, "Opening image."),
        Line(screenplay.LB_LAST, screenplay.ACTION, "A title appears."),
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT"),
    ]
    sp.line = 1

    expected_no_scene = {
        "scene_header": None,
        "start_line": None,
        "end_line": None,
        "cursor_line": 1,
        "characters": [],
        "lines": [],
    }
    assert ai_context.get_scene_context(sp) == expected_no_scene

    sp.lines = []
    assert ai_context.get_scene_context(sp) == {
        "scene_header": None,
        "start_line": None,
        "end_line": None,
        "cursor_line": sp.line,
        "characters": [],
        "lines": [],
    }


@pytest.mark.parametrize("scene_line", [-1, 10, True, False, 1.5, "1"])
def test_scene_context_rejects_invalid_scene_line(screenplay_fixture, scene_line):
    screenplay_fixture.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT")
    ]

    with pytest.raises(ValueError):
        ai_context.get_scene_context(screenplay_fixture, scene_line)


def test_scene_context_is_read_only_and_mcp_tool_uses_main_thread(
    screenplay_fixture, monkeypatch
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "MAYA"),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "I'm fine."),
        Line(screenplay.LB_LAST, screenplay.SCENE, "EXT. STREET - NIGHT"),
    ]
    sp.line, sp.column = 2, 3
    sp.setMark(1, 0)
    before_lines = [(line.lb, line.lt, line.text) for line in sp.lines]
    before_cursor = (sp.line, sp.column)
    before_mark = (sp.mark.line, sp.mark.column)
    before_undo = (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed)

    registered_tools = []

    class FakeFastMCP:
        def __init__(self, *args, **kwargs):
            pass

        def tool(self):
            return lambda function: registered_tools.append(function)

    monkeypatch.setattr(mcp_server, "FastMCP", FakeFastMCP)
    monkeypatch.setattr(mcp_server, "MCP_AVAILABLE", True)
    main_thread_calls = []

    def run_on_main_thread(function):
        main_thread_calls.append(function)
        return function()

    monkeypatch.setattr(mcp_server, "run_on_main_thread", run_on_main_thread)
    server = mcp_server.MCPServer(
        SimpleNamespace(panel=SimpleNamespace(ctrl=SimpleNamespace(sp=sp))),
        8765,
    )

    context = server.get_scene_context(scene_line=2)

    assert server.get_scene_context in registered_tools
    assert len(main_thread_calls) == 1
    assert context["scene_header"] == "INT. ROOM - NIGHT"
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before_lines
    assert (sp.line, sp.column) == before_cursor
    assert (sp.mark.line, sp.mark.column) == before_mark
    assert (sp.firstUndo, sp.lastUndo, sp.currentUndo, sp.undoMemoryUsed) == before_undo


def test_replace_selection_tool_is_registered_dispatched_and_refreshes(
    screenplay_fixture, monkeypatch
):
    sp = screenplay_fixture
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.ACTION, "Replace this text.")
    ]
    sp.line, sp.column = 0, len(sp.lines[0].text) - 1
    sp.setMark(0, 8)
    registered_tools = []

    class FakeFastMCP:
        def __init__(self, *args, **kwargs):
            pass

        def tool(self):
            return lambda function: registered_tools.append(function)

    monkeypatch.setattr(mcp_server, "FastMCP", FakeFastMCP)
    monkeypatch.setattr(mcp_server, "MCP_AVAILABLE", True)
    main_thread_calls = []

    def run_on_main_thread(function):
        main_thread_calls.append(function)
        return function()

    monkeypatch.setattr(mcp_server, "run_on_main_thread", run_on_main_thread)
    ctrl = Mock()
    ctrl.sp = sp
    server = mcp_server.MCPServer(
        SimpleNamespace(panel=SimpleNamespace(ctrl=ctrl)),
        8765,
    )

    result = server.replace_selection_blocks(
        [{"type": "ACTION", "text": "new"}]
    )

    assert server.replace_selection_blocks in registered_tools
    assert len(main_thread_calls) == 1
    assert result["replaced_lines"] == 1
    ctrl.makeLineVisible.assert_called_once_with(sp.line)
    ctrl.updateScreen.assert_called_once_with()
