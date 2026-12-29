import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import trelby.ai_metadata as ai_metadata
import trelby.mcp_server as mcp_server


def test_get_metadata_path_replaces_or_adds_extension(tmp_path):
    trelby_path = tmp_path / "script.trelby"

    assert Path(ai_metadata.get_metadata_path(trelby_path)) == tmp_path / "script.meta.json"
    assert ai_metadata.get_metadata_path(str(tmp_path / "untitled")) == str(
        tmp_path / "untitled.meta.json"
    )


@pytest.mark.parametrize("script_path", [None, "", " \t "])
def test_get_metadata_path_rejects_empty_script_path(script_path):
    with pytest.raises(ValueError, match="path"):
        ai_metadata.get_metadata_path(script_path)


def test_load_metadata_returns_default_without_creating_sidecar(tmp_path):
    script_path = tmp_path / "script.trelby"
    metadata_path = tmp_path / "script.meta.json"

    assert ai_metadata.load_metadata(script_path) == {
        "version": 1,
        "scenes": {},
        "characters": {},
        "notes": {},
    }
    assert not metadata_path.exists()


@pytest.mark.parametrize(
    "data",
    [
        {"version": 1, "scenes": {}, "characters": {}},
        {"version": True, "scenes": {}, "characters": {}, "notes": {}},
        {"version": 2, "scenes": {}, "characters": {}, "notes": {}},
        {"version": 1, "scenes": [], "characters": {}, "notes": {}},
    ],
)
def test_save_metadata_rejects_invalid_base_schema(tmp_path, data):
    with pytest.raises(ValueError):
        ai_metadata.save_metadata(tmp_path / "script.trelby", data)

    assert not (tmp_path / "script.meta.json").exists()


def test_save_metadata_is_atomic_and_round_trips_utf8(tmp_path, monkeypatch):
    script_path = tmp_path / "script.trelby"
    metadata_path = Path(ai_metadata.get_metadata_path(script_path))
    initial_data = {
        "version": 1,
        "scenes": {},
        "characters": {},
        "notes": {},
    }
    ai_metadata.save_metadata(script_path, initial_data)
    original_replace = os.replace
    replace_calls = []

    def checked_replace(source, destination):
        source_path = Path(source)
        destination_path = Path(destination)
        assert source_path.parent == destination_path.parent
        assert source_path.exists()
        assert json.loads(source_path.read_text(encoding="utf-8")) == new_data
        assert json.loads(metadata_path.read_text(encoding="utf-8")) == initial_data
        replace_calls.append((source_path, destination_path))
        original_replace(source, destination)

    monkeypatch.setattr(ai_metadata.os, "replace", checked_replace)
    new_data = {
        "version": 1,
        "scenes": {"1:4": {"summary": "Una scena a Café."}},
        "characters": {},
        "notes": {},
    }

    ai_metadata.save_metadata(script_path, new_data)

    assert len(replace_calls) == 1
    assert ai_metadata.load_metadata(script_path) == new_data
    assert "Café".encode("utf-8") in metadata_path.read_bytes()


def test_save_metadata_keeps_old_file_if_atomic_replace_fails(tmp_path, monkeypatch):
    script_path = tmp_path / "script.trelby"
    metadata_path = Path(ai_metadata.get_metadata_path(script_path))
    initial_data = {
        "version": 1,
        "scenes": {},
        "characters": {},
        "notes": {},
    }
    ai_metadata.save_metadata(script_path, initial_data)
    original_content = metadata_path.read_bytes()

    def fail_replace(source, destination):
        raise OSError("replace failed: {} -> {}".format(source, destination))

    monkeypatch.setattr(ai_metadata.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        ai_metadata.save_metadata(
            script_path,
            {
                "version": 1,
                "scenes": {"1:2": {"summary": "New"}},
                "characters": {},
                "notes": {},
            },
        )

    assert metadata_path.read_bytes() == original_content
    assert list(tmp_path.glob("*.tmp-*.json")) == []


def test_scene_and_character_updates_preserve_unspecified_metadata(tmp_path):
    script_path = tmp_path / "script.trelby"
    ai_metadata.save_metadata(
        script_path,
        {
            "version": 1,
            "scenes": {
                "scene-1": {
                    "summary": "Old summary",
                    "notes": "Keep these notes",
                    "status": "reviewed",
                }
            },
            "characters": {
                "maya": {
                    "bio": "Original bio",
                    "voice_notes": "Old voice",
                    "traits": ["curious"],
                }
            },
            "notes": {"outline": {"text": "Preserve this"}},
        },
    )

    scene = ai_metadata.update_scene_metadata(
        script_path, " scene-1 ", summary="New summary"
    )
    character = ai_metadata.update_character_metadata(
        script_path,
        "MAYA (V.O.)",
        voice_notes="Direct and concise",
        traits=["curious", "brave"],
    )
    saved = ai_metadata.load_metadata(script_path)

    assert scene == {
        "summary": "New summary",
        "notes": "Keep these notes",
        "status": "reviewed",
    }
    assert character == {
        "bio": "Original bio",
        "voice_notes": "Direct and concise",
        "traits": ["curious", "brave"],
    }
    assert saved["notes"] == {"outline": {"text": "Preserve this"}}


def test_metadata_updates_reject_empty_keys_and_invalid_values(tmp_path):
    script_path = tmp_path / "script.trelby"

    with pytest.raises(ValueError, match="scene_key"):
        ai_metadata.update_scene_metadata(script_path, "  ", summary="Summary")
    with pytest.raises(ValueError, match="character_name"):
        ai_metadata.update_character_metadata(script_path, " (V.O.)", bio="Bio")
    with pytest.raises(ValueError, match="traits"):
        ai_metadata.update_character_metadata(
            script_path, "Maya", traits="not a list"
        )

    assert not Path(ai_metadata.get_metadata_path(script_path)).exists()


def test_corrupt_metadata_is_not_overwritten(tmp_path):
    script_path = tmp_path / "script.trelby"
    metadata_path = Path(ai_metadata.get_metadata_path(script_path))
    metadata_path.write_text("{broken", encoding="utf-8")
    original_content = metadata_path.read_bytes()

    with pytest.raises(ValueError, match="valid UTF-8 JSON"):
        ai_metadata.load_metadata(script_path)
    with pytest.raises(ValueError, match="valid UTF-8 JSON"):
        ai_metadata.update_scene_metadata(
            script_path, "scene-1", summary="Must not replace corrupt data"
        )

    assert metadata_path.read_bytes() == original_content


def test_story_metadata_tools_dispatch_on_main_thread_and_are_read_only(
    tmp_path, monkeypatch
):
    script_path = tmp_path / "script.trelby"
    lines = [object(), object()]
    mark = object()
    undo_before = object()
    undo_after = object()
    undo_current = object()
    sp = SimpleNamespace(
        lines=lines,
        line=1,
        column=4,
        mark=mark,
        firstUndo=undo_before,
        lastUndo=undo_after,
        currentUndo=undo_current,
        undoMemoryUsed=123,
    )
    ctrl = SimpleNamespace(sp=sp, fileName=str(script_path))
    registered_tools = []

    class FakeFastMCP:
        def __init__(self, name, host, port):
            self.options = (name, host, port)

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
        SimpleNamespace(panel=SimpleNamespace(ctrl=ctrl)),
        8765,
    )

    assert server.get_story_metadata() == {
        "version": 1,
        "scenes": {},
        "characters": {},
        "notes": {},
    }
    assert not Path(ai_metadata.get_metadata_path(script_path)).exists()
    updated = server.update_story_metadata(
        "characters",
        "Maya (V.O.)",
        {"bio": "A careful observer", "traits": ["curious"]},
    )
    note = server.update_story_metadata("notes", "review", {"text": "First note"})
    note = server.update_story_metadata("notes", "review", {"author": "Writer"})
    current = server.get_story_metadata()

    assert registered_tools.count(server.get_story_metadata) == 1
    assert registered_tools.count(server.update_story_metadata) == 1
    assert len(main_thread_calls) == 5
    assert updated == {"bio": "A careful observer", "traits": ["curious"]}
    assert note == {"text": "First note", "author": "Writer"}
    assert current["characters"] == {
        "maya": {"bio": "A careful observer", "traits": ["curious"]}
    }
    assert current["notes"] == {
        "review": {"text": "First note", "author": "Writer"}
    }
    assert sp.lines is lines
    assert (sp.line, sp.column, sp.mark) == (1, 4, mark)
    assert (
        sp.firstUndo,
        sp.lastUndo,
        sp.currentUndo,
        sp.undoMemoryUsed,
    ) == (undo_before, undo_after, undo_current, 123)


@pytest.mark.parametrize(
    ("section", "key", "data"),
    [
        ("invalid", "key", {}),
        ("scenes", " ", {"summary": "Text"}),
        ("scenes", "key", "not a dictionary"),
        ("scenes", "key", {"unknown": "field"}),
        ("characters", "Maya", {"unknown": "field"}),
    ],
)
def test_update_story_metadata_validates_section_key_and_data(
    tmp_path, section, key, data
):
    with pytest.raises(ValueError):
        mcp_server._update_story_metadata(
            str(tmp_path / "script.trelby"),
            section,
            key,
            data,
        )

    assert not (tmp_path / "script.meta.json").exists()


@pytest.mark.parametrize("tool_name", ["get_story_metadata", "update_story_metadata"])
def test_story_metadata_tools_require_saved_script(monkeypatch, tool_name):
    ctrl = SimpleNamespace(
        sp=SimpleNamespace(lines=[], line=0, column=0, mark=None),
        fileName="",
    )
    main_thread_calls = []

    def run_on_main_thread(function):
        main_thread_calls.append(function)
        return function()

    monkeypatch.setattr(mcp_server, "run_on_main_thread", run_on_main_thread)
    server = object.__new__(mcp_server.MCPServer)
    server.frame = SimpleNamespace(panel=SimpleNamespace(ctrl=ctrl))

    with pytest.raises(ValueError, match="Save the screenplay"):
        if tool_name == "get_story_metadata":
            server.get_story_metadata()
        else:
            server.update_story_metadata("scenes", "scene-1", {"summary": "Text"})

    assert len(main_thread_calls) == 1
