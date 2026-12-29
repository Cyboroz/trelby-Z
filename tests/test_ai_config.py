import json
from pathlib import Path

import pytest

import trelby.ai_config as ai_config


def test_save_and_load_settings_atomically(tmp_path, monkeypatch):
    settings_path = tmp_path / "ai_settings.json"
    settings = ai_config.AISettings(
        provider="ollama",
        ollama_url="http://127.0.0.1:11435",
        model_id="story-model",
        context_profile="extended",
        mcp_enabled=False,
        mcp_host="localhost",
        mcp_port=9000,
    )
    real_replace = ai_config.os.replace
    replace_calls = []

    def record_replace(source, destination):
        source = Path(source)
        destination = Path(destination)
        assert source.parent == destination.parent
        assert source.exists()
        replace_calls.append((source, destination))
        real_replace(source, destination)

    monkeypatch.setattr(ai_config.os, "replace", record_replace)
    ai_config.save_ai_settings(settings, settings_path)

    assert len(replace_calls) == 1
    assert replace_calls[0][1] == settings_path
    assert ai_config.load_ai_settings(settings_path) == settings
    assert json.loads(settings_path.read_text(encoding="utf-8"))["provider"] == "ollama"
    assert list(tmp_path.iterdir()) == [settings_path]


def test_missing_or_corrupt_settings_fall_back_to_defaults(tmp_path):
    settings_path = tmp_path / "ai_settings.json"
    defaults = ai_config.AISettings()

    assert ai_config.load_ai_settings(settings_path) == defaults
    settings_path.write_text("{broken", encoding="utf-8")
    assert ai_config.load_ai_settings(settings_path) == defaults
    settings_path.write_text('{"provider": "unrecognized"}', encoding="utf-8")
    assert ai_config.load_ai_settings(settings_path) == defaults


@pytest.mark.parametrize(
    "values",
    [
        {"provider": "unknown"},
        {"context_profile": "huge"},
        {"mcp_port": True},
        {"mcp_port": 0},
    ],
)
def test_invalid_settings_are_rejected(values):
    with pytest.raises(ValueError):
        ai_config.AISettings(**values)


@pytest.mark.parametrize(
    ("profile", "expected"),
    [
        (
            "compact",
            {
                "max_lines": 30,
                "lines_before": 5,
                "lines_after": 5,
                "sample_limit": 5,
            },
        ),
        (
            "balanced",
            {
                "max_lines": 100,
                "lines_before": 10,
                "lines_after": 10,
                "sample_limit": 15,
            },
        ),
        (
            "extended",
            {
                "max_lines": 200,
                "lines_before": 25,
                "lines_after": 25,
                "sample_limit": 30,
            },
        ),
    ],
)
def test_context_budget_profiles(profile, expected):
    assert ai_config.get_context_budget(profile) == expected


def test_unknown_context_budget_profile_is_rejected():
    with pytest.raises(ValueError, match="Unknown context profile"):
        ai_config.get_context_budget("unlimited")
    with pytest.raises(ValueError, match="Unknown context profile"):
        ai_config.get_context_budget([])
