import re

_SYSTEM_PROMPT = (
    "Rewrite only delimited text per instruction; context is reference. "
    "Preserve meaning and screenplay voice. Output only the rewrite, without "
    "explanation or Markdown. Do not repeat labels (Scene: or Character voice "
    "samples:), delimiters, or instruction. When [TYPE] blocks are present, "
    "preserve their labels, order, and boundaries."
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
_TYPE_MARKERS = {
    "SCENE": "SCENE",
    "ACTION": "ACTION",
    "CHARACTER": "CHARACTER",
    "DIALOGUE": "DIALOGUE",
    "PAREN": "PARENTHETICAL",
    "TRANSITION": "TRANSITION",
    "SHOT": "SHOT",
    "NOTE": "NOTE",
    "ACTBREAK": "ACTBREAK",
}
_INTRO_PREFIX = re.compile(
    r"^(?:ecco(?:\s+(?:la|una))?\s+(?:battuta|riscrittura|versione)|"
    r"riscrittura|testo\s+riscritto|here(?:'s| is)(?:\s+the)?\s+"
    r"(?:rewrite|rewritten text|dialogue|line)|rewritten text|rewrite|output)"
    r"\s*:\s*",
    re.IGNORECASE,
)
_BLOCK_MARKER = re.compile(
    r"^\s*\[(SCENE|ACTION|CHARACTER|DIALOGUE|PAREN|PARENTHETICAL|"
    r"TRANSITION|SHOT|NOTE|ACTBREAK)\]\s*$",
    re.IGNORECASE,
)


def _normalize_block_type(value):
    if not isinstance(value, str):
        raise ValueError("Block types must be strings.")
    line_type = value.strip().upper()
    if line_type == "PARENTHETICAL":
        line_type = "PAREN"
    if line_type not in _LINE_TYPES:
        raise ValueError("Unknown screenplay block type: {!r}.".format(value))
    return line_type


def unwrap_block_lines(lines):
    """Join wrapped lines into contiguous, same-type screenplay blocks."""
    if not isinstance(lines, (list, tuple)):
        raise ValueError("lines must be a list of line dictionaries.")

    blocks = []
    for line in lines:
        if not isinstance(line, dict) or not isinstance(line.get("text"), str):
            raise ValueError("lines must contain dictionaries with string text.")
        line_type = _normalize_block_type(line.get("type", line.get("lt")))
        text = " ".join(line["text"].split())
        if not text:
            continue
        if blocks and blocks[-1]["type"] == line_type:
            blocks[-1]["text"] += " " + text
        else:
            blocks.append({"type": line_type, "text": text})
    return blocks


def format_blocks_for_ai(blocks):
    """Format blocks as plain text or typed markers when types differ."""
    blocks = unwrap_block_lines(blocks)
    if len(blocks) == 1:
        return blocks[0]["text"]
    return "\n\n".join(
        "[{}]\n{}".format(_TYPE_MARKERS[block["type"]], block["text"])
        for block in blocks
    )


def _text_from_lines(lines, label):
    if not isinstance(lines, (list, tuple)) or not lines:
        raise ValueError("{} must be a non-empty list of lines.".format(label))

    if all(
        isinstance(line, dict) and ("type" in line or "lt" in line)
        for line in lines
    ):
        text = format_blocks_for_ai(unwrap_block_lines(lines))
        if text:
            return text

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
                if lines and all(
                    isinstance(line, dict)
                    and isinstance(line.get("text"), str)
                    and ("type" in line or "lt" in line)
                    for line in lines
                ):
                    text = format_blocks_for_ai(unwrap_block_lines(lines))
                else:
                    text = " ".join(
                        " ".join(line["text"].split())
                        for line in lines
                        if isinstance(line, dict)
                        and isinstance(line.get("text"), str)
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


def _clean_output_line(line):
    line = re.sub(r"^\s*>\s?", "", line)
    while True:
        unwrapped_line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line)
        if unwrapped_line == line:
            break
        line = unwrapped_line
    return _strip_outer_quotes(line.strip())


def _parse_marked_blocks(lines):
    if not any(_BLOCK_MARKER.fullmatch(line) for line in lines):
        return None

    blocks = []
    current_type = None
    current_lines = []
    preamble = []

    def finish_block():
        if current_type is None:
            return
        text = " ".join(" ".join(current_lines).split())
        if not text:
            raise ValueError(
                "The model returned an empty typed screenplay block."
            )
        blocks.append({"type": current_type, "text": text})

    for line in lines:
        marker = _BLOCK_MARKER.fullmatch(line)
        if marker:
            finish_block()
            current_type = _normalize_block_type(marker.group(1))
            current_lines = []
        elif current_type is None:
            if line.strip():
                preamble.append(line)
        else:
            current_lines.append(line)

    finish_block()
    if preamble:
        raise ValueError("The model returned text before the typed screenplay blocks.")
    if not blocks:
        return None
    return unwrap_block_lines(blocks)


def parse_rewritten_blocks(
    raw_text,
    default_line_type,
    max_chars=12000,
    original_blocks=None,
):
    """Clean model output while preserving explicit or corresponding block types."""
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

    cleaned_lines = [
        cleaned
        for line in lines
        if (cleaned := _clean_output_line(line))
    ]
    marked_blocks = _parse_marked_blocks(cleaned_lines)

    if marked_blocks is not None:
        output_blocks = marked_blocks
    else:
        if original_blocks is not None:
            original_blocks = unwrap_block_lines(original_blocks)
        if original_blocks and len(original_blocks) == 1:
            output_blocks = [
                {
                    "type": original_blocks[0]["type"],
                    "text": " ".join(cleaned_lines),
                }
            ]
        elif original_blocks and len(cleaned_lines) == len(original_blocks):
            output_blocks = [
                {"type": block["type"], "text": line}
                for block, line in zip(original_blocks, cleaned_lines)
            ]
        else:
            output_blocks = [
                {"type": line_type, "text": line} for line in cleaned_lines
            ]

    output_lines = [block["text"] for block in output_blocks]
    text = "\n".join(output_lines)
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    if _has_repetitive_run(output_lines) or _has_repetitive_run(sentences):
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

    return output_blocks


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
