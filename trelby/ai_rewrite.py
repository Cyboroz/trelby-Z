import re

_SYSTEM_PROMPT = (
    "You are a screenplay editor. Rewrite only the selected text according "
    "to the user's instruction. Preserve its meaning and screenplay voice. "
    "Return only the rewritten text: no explanation, extra quotation marks, "
    "labels, or Markdown."
)
_LINE_TYPES = {
    "SCENE",
    "ACTION",
    "CHARACTER",
    "DIALOGUE",
    "PAREN",
    "TRANSITION",
    "SHOT",
    "NOTE",
    "ACTBREAK",
}
_INTRO_PREFIX = re.compile(
    r"^(?:ecco(?:\s+(?:la|una))?\s+(?:battuta|riscrittura|versione)|"
    r"riscrittura|testo\s+riscritto|here(?:'s| is)(?:\s+the)?\s+"
    r"(?:rewrite|rewritten text|dialogue|line)|rewritten text|rewrite|output)"
    r"\s*:\s*",
    re.IGNORECASE,
)


def _text_from_lines(lines, label):
    if not isinstance(lines, (list, tuple)) or not lines:
        raise ValueError("{} must be a non-empty list of lines.".format(label))

    text_lines = []
    for line in lines:
        if isinstance(line, str):
            text = line
        elif isinstance(line, dict) and isinstance(line.get("text"), str):
            text = line["text"]
        else:
            raise ValueError("{} must contain strings or line dictionaries.".format(label))
        text_lines.append(text)

    text = "\n".join(text_lines).strip()
    if not text:
        raise ValueError("{} must contain text.".format(label))
    return text


def _sample_text(character_samples):
    if not character_samples:
        return ""
    if isinstance(character_samples, dict):
        character_samples = character_samples.get("samples", [])
    if not isinstance(character_samples, (list, tuple)):
        raise ValueError("character_samples must be a list.")

    result = []
    for sample in character_samples:
        if isinstance(sample, str):
            text = sample.strip()
        elif isinstance(sample, dict):
            lines = sample.get("lines", [])
            if isinstance(lines, (list, tuple)):
                text = "\n".join(
                    line["text"]
                    for line in lines
                    if isinstance(line, dict) and isinstance(line.get("text"), str)
                ).strip()
            else:
                text = ""
        else:
            raise ValueError("Character samples must be strings or dictionaries.")
        if text:
            result.append(text)
    return "\n\n".join(result)


def _strip_outer_quotes(text):
    for opening, closing in (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’")):
        if len(text) >= 2 and text.startswith(opening) and text.endswith(closing):
            return text[1:-1].strip()
    return text


def build_rewrite_prompts(
    selected_lines,
    instruction,
    character_samples=None,
    scene_header=None,
    max_chars=6000,
):
    """Build a bounded, stateless prompt for rewriting selected screenplay text."""
    if type(max_chars) is not int or max_chars <= 0:
        raise ValueError("max_chars must be a positive integer.")
    if not isinstance(instruction, str) or not instruction.strip():
        raise ValueError("instruction must be a non-empty string.")

    selected_text = _text_from_lines(selected_lines, "selected_lines")
    user_prompt = "Instruction:\n{}\n\nSelected text:\n{}".format(
        instruction.strip(), selected_text
    )
    user_limit = max_chars - len(_SYSTEM_PROMPT)
    if user_limit <= 0:
        raise ValueError("max_chars is too small for a rewrite prompt.")
    if len(user_prompt) > user_limit:
        raise ValueError(
            "The instruction and selection exceed the prompt size limit. "
            "Shorten the selection or use a larger context profile."
        )

    optional_context = []
    if scene_header is not None:
        if not isinstance(scene_header, str):
            raise ValueError("scene_header must be a string or None.")
        if scene_header.strip():
            optional_context.append(("Scene", scene_header.strip()))

    samples = _sample_text(character_samples)
    if samples:
        optional_context.append(("Character voice samples", samples))

    for label, content in optional_context:
        section_prefix = "\n\n{}:\n".format(label)
        remaining = user_limit - len(user_prompt) - len(section_prefix)
        if remaining <= 0:
            break
        user_prompt += section_prefix + content[:remaining]

    return _SYSTEM_PROMPT, user_prompt


def _normalize_line_type(default_line_type):
    if isinstance(default_line_type, str):
        line_type = default_line_type.strip().upper()
        if line_type in _LINE_TYPES:
            return line_type
    raise ValueError("default_line_type must be a valid screenplay line type.")


def parse_rewritten_blocks(raw_text, default_line_type):
    """Clean model output and map each non-empty line to the original type."""
    if not isinstance(raw_text, str):
        raise ValueError("The model response must be text.")

    line_type = _normalize_line_type(default_line_type)
    text = raw_text.strip()

    if text.startswith("```"):
        if text.count("```") < 2:
            raise ValueError("The model response appears truncated.")
        text = re.sub(r"^```[^\r\n]*\r?\n?", "", text, count=1)
        text = re.sub(r"\r?\n?```[\t ]*$", "", text, count=1)

    text = text.strip()
    text = _strip_outer_quotes(text)

    lines = text.splitlines()
    if lines:
        first_line = _INTRO_PREFIX.sub("", lines[0], count=1)
        if first_line != lines[0]:
            if first_line.strip():
                lines[0] = first_line
            else:
                lines = lines[1:]

    cleaned_lines = []
    for line in lines:
        line = re.sub(r"^\s*>\s?", "", line)
        while True:
            unwrapped_line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line)
            if unwrapped_line == line:
                break
            line = unwrapped_line
        if line.strip():
            cleaned_lines.append(_strip_outer_quotes(line.strip()))

    text = "\n".join(cleaned_lines)
    lowered = text.casefold()
    if (
        not text
        or len(text) < 2
        or not re.search(r"[\w]", text, re.UNICODE)
        or lowered in {
            "[truncated]",
            "[response truncated]",
            "[incomplete response]",
            "<truncated>",
            "n/a",
        }
        or re.match(r"^(?:error|errore|unable to|impossibile)\b", text, re.I)
    ):
        raise ValueError("The model returned empty, truncated, or invalid text.")

    return [{"type": line_type, "text": line} for line in cleaned_lines]


def classify_ai_error(exc):
    """Translate common local-model failures into actionable user messages."""
    message = str(exc).casefold()
    if any(
        marker in message
        for marker in (
            "exceeds the available context size",
            "context length",
            "context window",
            "context size",
            "context_length",
            "context_size",
            "n_tokens",
            "too many tokens",
            "prompt size limit",
            "input is too long",
            "prompt is too long",
        )
    ):
        return (
            "La richiesta supera la finestra di contesto del modello. Accorcia la "
            "selezione, scegli il profilo Compatto oppure aumenta la context length "
            "nelle impostazioni del server."
        )

    if isinstance(exc, TimeoutError) or any(
        marker in message for marker in ("timed out", "timeout", "time-out")
    ):
        return (
            "Il modello non ha risposto in tempo e la richiesta è stata interrotta. "
            "Verifica che il modello sia pronto e riprova."
        )

    if any(
        marker in message
        for marker in (
            "connection refused",
            "connection error",
            "failed to connect",
            "connection reset",
            "actively refused",
            "no connection could be made",
            "winerror 10061",
            "failed to establish a new connection",
            "connection aborted",
            "temporary failure in name resolution",
            "name or service not known",
            "unreachable",
            "not loaded",
            "isn't loaded",
            "must be loaded",
            "no active instance",
        )
    ):
        return (
            "Impossibile raggiungere il modello. Controlla che LM Studio o Ollama "
            "sia avviato, che il modello sia caricato e che l'URL sia corretto."
        )

    if any(marker in message for marker in ("http 400", "http 500", "http 503")):
        return (
            "Il server locale ha rifiutato la richiesta. Controlla il modello "
            "selezionato e le impostazioni del server, poi riprova."
        )

    if any(
        marker in message
        for marker in ("model returned", "truncated", "invalid text")
    ):
        return (
            "Il modello ha restituito una risposta vuota o non valida. Prova a "
            "modificare l'istruzione o a generare di nuovo."
        )

    return (
        "La richiesta al modello non è riuscita. Controlla lo stato del server "
        "locale e riprova."
    )
