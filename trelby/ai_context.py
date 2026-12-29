# -*- coding: utf-8 -*-
"""Read-only AI context helpers for Trelby screenplays."""


def line_type_ids():
    """Return screenplay line type names mapped to their numeric values."""
    import trelby.screenplay as screenplay

    return {
        "SCENE": screenplay.SCENE,
        "ACTION": screenplay.ACTION,
        "CHARACTER": screenplay.CHARACTER,
        "DIALOGUE": screenplay.DIALOGUE,
        "PAREN": screenplay.PAREN,
        "TRANSITION": screenplay.TRANSITION,
        "SHOT": screenplay.SHOT,
        "NOTE": screenplay.NOTE,
        "ACTBREAK": screenplay.ACTBREAK,
    }


def line_type_names():
    """Return screenplay line type values mapped to their names."""
    return {line_type: name for name, line_type in line_type_ids().items()}


def _utf8_text(value):
    if not isinstance(value, str):
        raise ValueError("Text values must be strings.")

    try:
        return value.encode("utf-8", errors="strict").decode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError("Text values must be valid UTF-8.") from exc


def _line_data(index, line, type_names):
    return {
        "index": index,
        "type": type_names[line.lt],
        "text": _utf8_text(line.text),
    }


def _normalize_character_name(name):
    normalized = _utf8_text(name).strip().casefold()
    extensions = {"v.o.", "o.s.", "cont'd", "cont’d"}

    while normalized.endswith(")"):
        opening = normalized.rfind("(")
        if opening < 0 or normalized[opening + 1 : -1].strip() not in extensions:
            break
        normalized = normalized[:opening].strip()

    return normalized


def get_character_samples(sp, character_name, limit=15):
    """Return read-only dialogue samples for one screenplay character."""
    if not isinstance(character_name, str) or not character_name.strip():
        raise ValueError("character_name must be a non-empty string.")
    if type(limit) is not int or limit <= 0:
        raise ValueError("limit must be a positive integer.")

    requested_name = _normalize_character_name(character_name)
    if not requested_name:
        raise ValueError("character_name must be a non-empty string.")

    import trelby.screenplay as screenplay

    lines = sp.lines
    type_names = line_type_names()
    current_scene = None
    samples = []
    total_found = 0

    for index, line in enumerate(lines):
        if line.lt == screenplay.SCENE:
            current_scene = _utf8_text(line.text)
        elif (
            line.lt == screenplay.CHARACTER
            and _normalize_character_name(line.text) == requested_name
        ):
            speech_lines = []
            has_dialogue = False

            for speech_index in range(index + 1, len(lines)):
                speech_line = lines[speech_index]
                if speech_line.lt not in (screenplay.PAREN, screenplay.DIALOGUE):
                    break
                speech_lines.append(
                    _line_data(speech_index, speech_line, type_names)
                )
                if speech_line.lt == screenplay.DIALOGUE:
                    has_dialogue = True

            if has_dialogue:
                total_found += 1
                if len(samples) < limit:
                    samples.append(
                        {
                            "index": index,
                            "scene": current_scene,
                            "lines": speech_lines,
                        }
                    )

    return {
        "character": character_name.strip(),
        "total_found": total_found,
        "returned": len(samples),
        "samples": samples,
    }


def get_selection_context(sp, lines_before=10, lines_after=10):
    """Return selection and surrounding screenplay context without mutations."""
    if type(lines_before) is not int or lines_before < 0:
        raise ValueError("lines_before must be a non-negative integer.")
    if type(lines_after) is not int or lines_after < 0:
        raise ValueError("lines_after must be a non-negative integer.")

    lines = sp.lines
    cursor_line = sp.line
    if not lines or not 0 <= cursor_line < len(lines):
        raise RuntimeError("The active screenplay has an invalid cursor line.")

    type_names = line_type_names()
    mark = sp.mark
    has_selection = mark is not None and (
        mark.line != cursor_line or mark.column != sp.column
    )

    selection = None
    if has_selection:
        marked_lines = sp.getMarkedLines()
        if marked_lines is None:
            raise RuntimeError("The active screenplay selection is invalid.")

        start_line, end_line = marked_lines
        if not 0 <= start_line <= end_line < len(lines):
            raise RuntimeError("The active screenplay selection is invalid.")

        selected = sp.getSelectedAsCD(False)
        if selected is None:
            raise RuntimeError("The active screenplay selection is invalid.")
        if len(selected.lines) != end_line - start_line + 1:
            raise RuntimeError("The active screenplay selection is invalid.")

        selection = {
            "start_line": start_line,
            "end_line": end_line,
            "lines": [
                _line_data(index, line, type_names)
                for index, line in enumerate(selected.lines, start_line)
            ],
        }
        anchor_line = start_line
        after_line = end_line
    else:
        anchor_line = cursor_line
        after_line = cursor_line

    import trelby.screenplay as screenplay

    current_scene = None
    for index in range(anchor_line, -1, -1):
        if lines[index].lt == screenplay.SCENE:
            current_scene = _utf8_text(lines[index].text)
            break

    before_start = max(0, anchor_line - lines_before)
    context_before = [
        _line_data(index, lines[index], type_names)
        for index in range(before_start, anchor_line)
    ]

    after_start = after_line + 1
    after_end = min(len(lines), after_start + lines_after)
    context_after = [
        _line_data(index, lines[index], type_names)
        for index in range(after_start, after_end)
    ]

    return {
        "current_scene": current_scene,
        "cursor_line": cursor_line,
        "selection": selection,
        "context_before": context_before,
        "context_after": context_after,
    }
