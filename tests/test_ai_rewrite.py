import builtins
from types import SimpleNamespace

import pytest

import trelby.ai_config as ai_config
import trelby.ai_context as ai_context
import trelby.ai_rewrite as ai_rewrite
import trelby.ai_rewrite_dialog as ai_rewrite_dialog
import trelby.mcp_server as mcp_server
import trelby.screenplay as screenplay
import tests.u as u
from trelby.ai_rewrite_dialog import AIRewriteDialog
from trelby.line import Line


def test_build_rewrite_prompts_is_compact_and_includes_optional_context():
    system_prompt, user_prompt = ai_rewrite.build_rewrite_prompts(
        [
            {"type": "DIALOGUE", "text": "I never said it was safe."},
            "I said it was interesting.",
        ],
        "Make it drier and more sarcastic.",
        character_samples=[
            {
                "character": "MARA",
                "lines": [{"text": "You call that a plan?"}],
            }
        ],
        scene_header="INT. OFFICE - NIGHT",
        max_chars=800,
    )

    assert len(system_prompt) + len(user_prompt) <= 800
    assert "Make it drier and more sarcastic." in user_prompt
    assert "INT. OFFICE - NIGHT" in user_prompt
    assert "You call that a plan?" in user_prompt
    assert "I never said it was safe.\nI said it was interesting." in user_prompt
    assert "<<<SCENE CONTEXT>>>" in user_prompt
    assert "<<<CHARACTER VOICE SAMPLES>>>" in user_prompt
    assert "<<<TEXT TO REWRITE>>>" in user_prompt
    assert "<<<INSTRUCTION>>>" in user_prompt
    assert "Output only the rewrite" in system_prompt
    assert "do not repeat" in system_prompt.casefold()
    assert "MCP" not in system_prompt + user_prompt
    assert "history" not in system_prompt + user_prompt.casefold()


def test_unwrap_block_lines_joins_wrapped_dialogue_and_prompt_text():
    wrapped_dialogue = [
        {"type": "DIALOGUE", "text": "I never"},
        {"type": "DIALOGUE", "text": "said it"},
        {"type": "DIALOGUE", "text": "was safe"},
        {"type": "DIALOGUE", "text": "for you."},
    ]

    blocks = ai_rewrite.unwrap_block_lines(wrapped_dialogue)
    _, user_prompt = ai_rewrite.build_rewrite_prompts(
        wrapped_dialogue,
        "Make it sharper.",
    )

    assert blocks == [
        {"type": "DIALOGUE", "text": "I never said it was safe for you."}
    ]
    assert "I never said it was safe for you." in user_prompt
    assert "I never\nsaid it" not in user_prompt


def test_multi_block_prompt_and_parser_preserve_screenplay_types():
    original_blocks = [
        {"type": "CHARACTER", "text": "MARA"},
        {"type": "DIALOGUE", "text": "We leave at dawn."},
        {"type": "CHARACTER", "text": "JASON"},
        {"type": "DIALOGUE", "text": "Then I'll be ready."},
    ]
    _, user_prompt = ai_rewrite.build_rewrite_prompts(
        original_blocks,
        "Make the exchange more tense.",
    )

    rewritten = (
        "[CHARACTER]\nMARA\n"
        "[DIALOGUE]\nWe leave before dawn.\n"
        "[CHARACTER]\nJASON\n"
        "[DIALOGUE]\nI'll be ready."
    )
    blocks = ai_rewrite.parse_rewritten_blocks(
        rewritten,
        "ACTION",
        original_blocks=original_blocks,
    )

    assert "[CHARACTER]\nMARA" in user_prompt
    assert "[DIALOGUE]\nWe leave at dawn." in user_prompt
    assert blocks == [
        {"type": "CHARACTER", "text": "MARA"},
        {"type": "DIALOGUE", "text": "We leave before dawn."},
        {"type": "CHARACTER", "text": "JASON"},
        {"type": "DIALOGUE", "text": "I'll be ready."},
    ]


def test_summarize_rewrite_context_reports_only_included_context():
    samples = [
        {
            "character": "MARA",
            "lines": [{"text": "You call that a plan?"}],
        },
        {
            "character": "MARA",
            "lines": [{"text": "I have seen worse."}],
        },
    ]
    system_prompt, user_prompt = ai_rewrite.build_rewrite_prompts(
        [{"type": "DIALOGUE", "text": "Not today."}],
        "Make it sharper.",
        character_samples=samples[:1],
        scene_header="INT. OFFICE - NIGHT",
    )

    summary = ai_rewrite.summarize_rewrite_context(
        "balanced",
        samples[:1],
        system_prompt,
        user_prompt,
    )

    assert "Profilo attivo: balanced" in summary
    assert "intestazione scena: Sì" in summary
    assert "esempi personaggio: 1" in summary
    assert "trama/note: No" in summary
    prompt_size = len(system_prompt) + len(user_prompt)
    assert "{} caratteri (~{} token)".format(prompt_size, prompt_size // 4) in summary


def test_get_active_block_range_expands_dialogue_without_neighbor_types():
    line_types = ai_context.line_type_ids()
    lines = [
        SimpleNamespace(lt=line_types["SCENE"], text="INT. ROOM - NIGHT"),
        SimpleNamespace(lt=line_types["CHARACTER"], text="JASON"),
        SimpleNamespace(lt=line_types["DIALOGUE"], text="First."),
        SimpleNamespace(lt=line_types["DIALOGUE"], text="Second."),
        SimpleNamespace(lt=line_types["DIALOGUE"], text="Third."),
        SimpleNamespace(lt=line_types["DIALOGUE"], text="Fourth."),
        SimpleNamespace(lt=line_types["ACTION"], text="He stands."),
    ]

    assert ai_context.get_active_block_range(lines, 4) == (2, 5)


def test_apply_single_line_rewrite_to_active_multiline_dialogue(monkeypatch):
    monkeypatch.setattr(builtins, "_", lambda text: text, raising=False)
    sp = u.new()
    sp.lines = [
        Line(screenplay.LB_LAST, screenplay.SCENE, "INT. ROOM - NIGHT"),
        Line(screenplay.LB_LAST, screenplay.CHARACTER, "JASON"),
        Line(screenplay.LB_NONE, screenplay.DIALOGUE, "First original line."),
        Line(screenplay.LB_LAST, screenplay.DIALOGUE, "Second original line."),
        Line(screenplay.LB_LAST, screenplay.ACTION, "Jason turns away."),
    ]

    start_line, end_line = ai_context.get_active_block_range(sp.lines, 3)
    sp.setMark(start_line, 0)
    sp.gotoPos(end_line, len(sp.lines[end_line].text))
    selected = sp.getSelectedAsCD(False)
    before = [(line.lb, line.lt, line.text) for line in sp.lines]

    assert [line.text for line in selected.lines] == [
        "First original line.",
        "Second original line.",
    ]

    mcp_server._replace_selection_blocks(
        sp,
        [{"type": "DIALOGUE", "text": "A shorter reply."}],
    )

    assert [
        (line.lt, line.text)
        for line in sp.lines
    ] == [
        (screenplay.SCENE, "INT. ROOM - NIGHT"),
        (screenplay.CHARACTER, "JASON"),
        (screenplay.DIALOGUE, "A shorter reply."),
        (screenplay.ACTION, "Jason turns away."),
    ]
    assert 0 <= sp.line < len(sp.lines)
    assert 0 <= sp.column <= len(sp.lines[sp.line].text)
    sp.undoCmd(None)
    assert [(line.lb, line.lt, line.text) for line in sp.lines] == before


def test_build_rewrite_prompts_rejects_empty_or_oversized_input():
    with pytest.raises(ValueError, match="instruction"):
        ai_rewrite.build_rewrite_prompts(["Selected."], "  ")

    with pytest.raises(ValueError, match="exceed"):
        ai_rewrite.build_rewrite_prompts(["A" * 100], "Rewrite.", max_chars=350)


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        ("```text\nEcco la battuta: “No, grazie.”\n```", ["No, grazie."]),
        ('"Una battuta."', ["Una battuta."]),
        ("Here is the rewrite: Try me.", ["Try me."]),
        ("Prima battuta.\nSeconda battuta.", ["Prima battuta.", "Seconda battuta."]),
        ("> - 1. Keep moving.", ["Keep moving."]),
    ],
)
def test_parse_rewritten_blocks_cleans_model_wrappers(raw_text, expected):
    blocks = ai_rewrite.parse_rewritten_blocks(raw_text, "DIALOGUE")

    assert [block["text"] for block in blocks] == expected
    assert all(block["type"] == "DIALOGUE" for block in blocks)


def test_parse_rewritten_blocks_preserves_line_type_and_rejects_invalid_output():
    assert ai_rewrite.parse_rewritten_blocks("Action continues.", "ACTION") == [
        {"type": "ACTION", "text": "Action continues."}
    ]

    for raw_text in (
        "",
        "```text\n```",
        "```text\nunfinished",
        "...",
        "[truncated]",
        "Error: no output",
    ):
        with pytest.raises(ValueError):
            ai_rewrite.parse_rewritten_blocks(raw_text, "ACTION")


@pytest.mark.parametrize(
    "raw_text",
    [
        "The same line keeps returning.\n"
        "The same line keeps returning.\n"
        "The same line keeps returning.",
        "Nothing changed. Nothing changed. Nothing changed.",
    ],
)
def test_parse_rewritten_blocks_rejects_repetitive_loops(raw_text):
    with pytest.raises(ValueError, match="repetitive loop"):
        ai_rewrite.parse_rewritten_blocks(raw_text, "DIALOGUE")


def test_parse_rewritten_blocks_rejects_oversized_output():
    with pytest.raises(ValueError, match="maximum length"):
        ai_rewrite.parse_rewritten_blocks(
            "A response that is too long.",
            "DIALOGUE",
            max_chars=10,
        )


@pytest.mark.parametrize(
    "error_text",
    [
        "exceeds the available context size",
        "context length is too small",
        "n_tokens is over the limit",
    ],
)
def test_classify_ai_error_explains_context_overflow(error_text):
    message = ai_rewrite.classify_ai_error(RuntimeError(error_text))

    assert "Accorcia la selezione" in message
    assert "Compatto" in message
    assert "context length" in message


def test_classify_ai_error_explains_timeout_and_connection_failures():
    timeout_message = ai_rewrite.classify_ai_error(TimeoutError("timed out"))
    connection_message = ai_rewrite.classify_ai_error(
        ConnectionRefusedError("connection refused")
    )

    assert "non ha risposto in tempo" in timeout_message
    assert "richiesta è stata interrotta" in timeout_message
    assert "LM Studio o Ollama" in connection_message
    assert "modello sia caricato" in connection_message


def test_classify_ai_error_explains_server_rejection():
    message = ai_rewrite.classify_ai_error(
        RuntimeError("POST /v1/chat returned HTTP 500.")
    )

    assert "server locale ha rifiutato" in message
    assert "modello selezionato" in message


def test_classify_ai_error_explains_reasoning_token_exhaustion():
    message = ai_rewrite.classify_ai_error(
        RuntimeError(
            "LM Studio exhausted max_tokens during reasoning "
            "(finish_reason='length') without producing response content."
        )
    )

    assert "limite di token" in message
    assert "ragionamento" in message
    assert "senza produrre testo" in message


def test_rewrite_dialog_uses_system_font_when_font_size_is_omitted():
    import inspect

    parameter = inspect.signature(AIRewriteDialog.__init__).parameters["font_size"]
    assert parameter.default is None

    dialog = SimpleNamespace()
    AIRewriteDialog._apply_editor_font(dialog, None)

    assert dialog.font_size is None


def test_rewrite_dialog_applies_clamped_font_to_text_fields():
    class Font:
        def __init__(self):
            self.point_size = 12

        def SetPointSize(self, point_size):
            self.point_size = point_size

    class Control:
        def __init__(self):
            self.font = Font()

        def GetFont(self):
            return self.font

        def SetFont(self, font):
            self.font = font

        def SetMinSize(self, size):
            self.min_size = size

    dialog = SimpleNamespace(
        model_label=Control(),
        model_choice=Control(),
        instruction_label=Control(),
        instruction_entry=Control(),
        result_label=Control(),
        result_preview=Control(),
        status_label=Control(),
        status_text=Control(),
        preset_buttons=[Control()],
        cancel_button=Control(),
        context_button=Control(),
        generate_button=Control(),
        apply_button=Control(),
    )

    AIRewriteDialog._apply_editor_font(dialog, 30)

    for control in (
        dialog.model_label,
        dialog.model_choice,
        dialog.instruction_label,
        dialog.instruction_entry,
        dialog.result_label,
        dialog.result_preview,
        dialog.status_label,
        dialog.status_text,
        *dialog.preset_buttons,
        dialog.cancel_button,
        dialog.generate_button,
        dialog.apply_button,
    ):
        assert control.font.point_size == 24
    assert dialog.instruction_entry.min_size == (500, 180)
    assert dialog.result_preview.min_size == (500, 360)
    assert dialog.status_text.min_size == (-1, 110)


@pytest.mark.parametrize(
    ("use_server_defaults", "expected_max_tokens"),
    [(False, 1536), (True, None)],
)
def test_rewrite_dialog_requests_reasoning_token_budget(
    monkeypatch,
    use_server_defaults,
    expected_max_tokens,
):
    requests = []

    class Widget:
        def __init__(self, value=""):
            self.value = value

        def GetValue(self):
            return self.value

        def SetValue(self, value):
            self.value = value

        def SetLabel(self, value):
            self.value = value

        def Disable(self):
            pass

        def SetForegroundColour(self, colour):
            self.foreground = colour

        def SetEditable(self, editable):
            self.editable = editable

    class Timer:
        def Start(self, interval):
            self.interval = interval

    class ImmediateThread:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()

    def generate_text_stream(*args, **kwargs):
        requests.append(kwargs)
        return "Rewritten line."

    monkeypatch.setattr(ai_rewrite_dialog.threading, "Thread", ImmediateThread)
    monkeypatch.setattr(ai_rewrite_dialog.wx, "CallAfter", lambda *args: None)
    monkeypatch.setattr(
        ai_rewrite_dialog.ai_providers,
        "generate_text_stream",
        generate_text_stream,
    )

    dialog = SimpleNamespace(
        _busy=False,
        _selected_model=lambda: (
            "lmstudio",
            "http://lmstudio",
            SimpleNamespace(id="reasoning-model"),
        ),
        selected_lines=[{"type": "DIALOGUE", "text": "Original line."}],
        original_blocks=[{"type": "DIALOGUE", "text": "Original line."}],
        settings=SimpleNamespace(use_server_defaults=use_server_defaults),
        context_budget={"max_lines": 10, "sample_limit": 0},
        character_samples=[],
        scene_header=None,
        instruction_entry=Widget("Make it sharper."),
        default_line_type="DIALOGUE",
        _request_id=0,
        _cancel_event=None,
        _generation_started=None,
        blocks=None,
        result_preview=Widget(),
        original_text="Original line.",
        _result_hint_colour="hint",
        status_label=Widget(),
        status_text=Widget(),
        apply_button=Widget(),
        timer=Timer(),
        _update_controls=lambda: None,
        _OnGenerationComplete=lambda *args: None,
        _remember_selected_model=lambda provider, model_id: True,
        _build_prompts=lambda: ai_rewrite.build_rewrite_prompts(
            [{"type": "DIALOGUE", "text": "Original line."}],
            "Make it sharper.",
            max_chars=4000,
        ),
    )

    AIRewriteDialog.OnGenerate(dialog)

    assert requests[0]["max_tokens"] == expected_max_tokens
    assert requests[0]["temperature"] == 0.7
    assert requests[0]["idle_timeout"] == ai_rewrite_dialog.GENERATION_IDLE_TIMEOUT
    assert requests[0]["cancel_event"].is_set() is False
    assert callable(requests[0]["on_progress"])


def test_rewrite_dialog_persists_last_used_model(tmp_path):
    settings_path = tmp_path / "ai_settings.json"
    dialog = SimpleNamespace(
        settings=ai_config.AISettings(),
        settings_path=settings_path,
        status_text=SimpleNamespace(SetValue=lambda value: None),
    )

    assert AIRewriteDialog._remember_selected_model(
        dialog,
        "ollama",
        "gemma:latest",
    )

    saved_settings = ai_config.load_ai_settings(settings_path)
    assert saved_settings.provider == "ollama"
    assert saved_settings.model_id == "gemma:latest"


def test_model_discovery_labels_loaded_models_and_selects_preferred_model():
    class ModelChoice:
        def SetItems(self, items):
            self.items = items

        def SetSelection(self, selection):
            self.selection = selection

    class StatusText:
        def SetValue(self, value):
            self.value = value

    dialog = SimpleNamespace(
        _closing=False,
        settings=SimpleNamespace(provider="lmstudio", model_id="local-model"),
        model_choice=ModelChoice(),
        status_text=StatusText(),
        _update_controls=lambda: None,
    )
    statuses = [
        SimpleNamespace(
            reachable=True,
            provider="lmstudio",
            base_url="http://127.0.0.1:1234",
            models=[SimpleNamespace(id="local-model", loaded=True)],
        )
    ]

    AIRewriteDialog._OnModelsDiscovered(dialog, statuses, None)

    assert dialog.model_choice.items == ["LM Studio — local-model (caricato)"]
    assert dialog.model_choice.selection == 0


def test_dialog_position_uses_available_quadrant_and_stays_on_screen(monkeypatch):
    class Display:
        @staticmethod
        def GetCount():
            return 1

        @staticmethod
        def GetFromPoint(point):
            return 0

        def __init__(self, display_index=0):
            assert display_index == 0

        def GetClientArea(self):
            return SimpleNamespace(x=0, y=0, width=1000, height=800)

    class PositionableDialog:
        min_size = SimpleNamespace(width=620, height=560)
        size = SimpleNamespace(width=620, height=560)

        def GetMinSize(self):
            return self.min_size

        def SetMinSize(self, size):
            self.min_size = SimpleNamespace(width=size[0], height=size[1])

        def GetSize(self):
            return self.size

        def SetSize(self, size):
            self.size = SimpleNamespace(width=size[0], height=size[1])

        def Layout(self):
            pass

        def SetPosition(self, position):
            self.position = position

    monkeypatch.setattr(ai_rewrite_dialog.wx, "Display", Display)
    dialog = PositionableDialog()

    AIRewriteDialog._position_near(
        dialog,
        SimpleNamespace(x=900, y=700),
    )

    x, y = dialog.position
    assert 0 <= x and x + dialog.size.width <= 1000
    assert 0 <= y and y + dialog.size.height <= 800
    assert not (
        x <= 900 <= x + dialog.size.width
        and y <= 700 <= y + dialog.size.height
    )
