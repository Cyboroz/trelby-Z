import pytest

import trelby.ai_rewrite as ai_rewrite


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
        max_chars=500,
    )

    assert len(system_prompt) + len(user_prompt) <= 500
    assert "Make it drier and more sarcastic." in user_prompt
    assert "INT. OFFICE - NIGHT" in user_prompt
    assert "You call that a plan?" in user_prompt
    assert "I never said it was safe.\nI said it was interesting." in user_prompt
    assert "Return only the rewritten text" in system_prompt
    assert "MCP" not in system_prompt + user_prompt
    assert "history" not in system_prompt + user_prompt.casefold()


def test_build_rewrite_prompts_rejects_empty_or_oversized_input():
    with pytest.raises(ValueError, match="instruction"):
        ai_rewrite.build_rewrite_prompts(["Selected."], "  ")

    with pytest.raises(ValueError, match="exceed"):
        ai_rewrite.build_rewrite_prompts(["A" * 100], "Rewrite.", max_chars=250)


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
