import re

_SYSTEM_PROMPT = (
    "Rewrite only delimited text per instruction; context is reference. "
    "Preserve meaning and screenplay voice. Output only the rewrite, without "
    "explanation or Markdown. Do not repeat labels (Scene: or Character voice "
    "samples:), delimiters, or instruction."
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
    required_sections = [
        "<<<TEXT TO REWRITE>>>\n{}\n<<<END TEXT TO REWRITE>>>".format(
            selected_text
        ),
        "<<<INSTRUCTION>>>\n{}\n<<<END INSTRUCTION>>>".format(instruction.strip()),
    ]
    required_prompt = "\n\n".join(required_sections)
    user_limit = max_chars - len(_SYSTEM_PROMPT)
    if user_limit <= 0:
        raise ValueError("max_chars is too small for a rewrite prompt.")
    if len(required_prompt) > user_limit:
        raise ValueError(
            "The instruction and selection exceed the prompt size limit. "
            "Shorten the selection or use a larger context profile."
        )

    optional_context = []
    if scene_header is not None:
        if not isinstance(scene_header, str):
            raise ValueError("scene_header must be a string or None.")
        if scene_header.strip():
            optional_context.append(("SCENE CONTEXT", scene_header.strip()))

    samples = _sample_text(character_samples)
    if samples:
        optional_context.append(("CHARACTER VOICE SAMPLES", samples))

    context_sections = []
    for label, content in optional_context:
        prefix = "<<<{}>>>\n".format(label)
        suffix = "\n<<<END {}>>>".format(label)
        available = (
            user_limit
            - len(required_prompt)
            - sum(len(section) for section in context_sections)
            - 2 * (len(context_sections) + 1)
            - len(prefix)
            - len(suffix)
        )
        if available > 0:
            context_sections.append(prefix + content[:available] + suffix)

    user_prompt = "\n\n".join(context_sections + [required_prompt])
    return _SYSTEM_PROMPT, user_prompt


def _prompt_section_text(prompt, section_name):
    start_marker = "<<<{}>>>\n".format(section_name)
    end_marker = "\n<<<END {}>>>".format(section_name)
    start = prompt.find(start_marker)
    if start < 0:
        return ""
    start += len(start_marker)
    end = prompt.find(end_marker, start)
    if end < 0:
        return ""
    return prompt[start:end]


def summarize_rewrite_context(profile, character_samples, system_prompt, user_prompt):
    """Summarize the optional context and size of prompts already built."""
    if not isinstance(profile, str) or not profile.strip():
        raise ValueError("profile must be a non-empty string.")
    if not isinstance(system_prompt, str) or not isinstance(user_prompt, str):
        raise ValueError("Prompts must be strings.")

    if isinstance(character_samples, dict):
        character_samples = character_samples.get("samples", [])
    if not isinstance(character_samples, (list, tuple)):
        raise ValueError("character_samples must be a list.")

    included_sample_text = _prompt_section_text(
        user_prompt,
        "CHARACTER VOICE SAMPLES",
    )
    remaining_sample_text = included_sample_text
    included_sample_count = 0
    for sample in character_samples:
        sample_text = _sample_text([sample])
        if not sample_text:
            continue
        position = remaining_sample_text.find(sample_text)
        if position >= 0:
            included_sample_count += 1
            remaining_sample_text = remaining_sample_text[
                position + len(sample_text) :
            ]

    character_count = len(system_prompt) + len(user_prompt)
    return (
        "Profilo attivo: {}\n"
        "Incluso: intestazione scena: {}; esempi personaggio: {}; "
        "trama/note: No (non incluse nel payload).\n"
        "Dimensione stimata: {} caratteri (~{} token)."
    ).format(
        profile.strip(),
        "Sì"
        if _prompt_section_text(user_prompt, "SCENE CONTEXT")
        else "No",
        included_sample_count,
        character_count,
        character_count // 4,
    )


def _normalize_line_type(default_line_type):
    if isinstance(default_line_type, str):
        line_type = default_line_type.strip().upper()
        if line_type in _LINE_TYPES:
            return line_type
    raise ValueError("default_line_type must be a valid screenplay line type.")


def _has_repetitive_run(values):
    previous = None
    count = 0
    for value in values:
        normalized = re.sub(r"[^\w]+", " ", value.casefold()).strip()
        if len(normalized) < 8:
            previous = None
            count = 0
        elif normalized == previous:
            count += 1
            if count >= 3:
                return True
        else:
            previous = normalized
            count = 1
    return False


def parse_rewritten_blocks(raw_text, default_line_type, max_chars=12000):
    """Clean model output and map each non-empty line to the original type."""
    if not isinstance(raw_text, str):
        raise ValueError("The model response must be text.")
    if type(max_chars) is not int or max_chars <= 0:
        raise ValueError("max_chars must be a positive integer.")
    if len(raw_text) > max_chars:
        raise ValueError(
            "The model response exceeds the maximum length and may contain a "
            "repetitive loop."
        )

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
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    if _has_repetitive_run(cleaned_lines) or _has_repetitive_run(sentences):
        raise ValueError(
            "The model response contains a repetitive loop and cannot be applied."
        )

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
    if "max_tokens" in message and "reasoning" in message:
        return (
            "Il modello ha esaurito il limite di token durante il ragionamento "
            "senza produrre testo. Aumenta il limite o prova un modello diverso."
        )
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
        for marker in (
            "model returned",
            "truncated",
            "invalid text",
            "repetitive loop",
            "exceeds the maximum length",
        )
    ):
        return (
            "Il modello ha restituito una risposta vuota, eccessiva o ripetitiva. "
            "Prova a modificare l'istruzione o a generare di nuovo."
        )

    return (
        "La richiesta al modello non è riuscita. Controlla lo stato del server "
        "locale e riprova."
    )
