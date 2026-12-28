import builtins
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import tests.u as u
import trelby.mcp_server as mcp_server
import trelby.screenplay as screenplay
from trelby.line import Line
from trelby.mcp_server import _insert_script_blocks, _script_context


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
