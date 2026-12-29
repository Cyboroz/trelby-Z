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


def get_active_block_range(lines, cursor_line):
    """Return the inclusive range of a rewritable same-type block."""
    if not isinstance(lines, (list, tuple)) or not lines:
        raise ValueError("lines must be a non-empty sequence.")
    if type(cursor_line) is not int or not 0 <= cursor_line < len(lines):
        raise ValueError("cursor_line is outside the screenplay.")

    line_types = line_type_ids()
    rewritable_types = {
        line_types["ACTION"],
        line_types["DIALOGUE"],
        line_types["PAREN"],
    }
    active_type = lines[cursor_line].lt
    if active_type not in rewritable_types or not lines[cursor_line].text.strip():
        raise ValueError("The cursor must be on non-empty rewritable text.")

    start = cursor_line
    while start > 0 and lines[start - 1].lt == active_type:
        start -= 1

    end = cursor_line
    while end + 1 < len(lines) and lines[end + 1].lt == active_type:
        end += 1

    return start, end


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


def _character_name_without_extension(name):
    name = _utf8_text(name).strip()
    extensions = {"v.o.", "o.s.", "cont'd", "cont’d"}

    while name.endswith(")"):
        opening = name.rfind("(")
        if (
            opening < 0
            or name[opening + 1 : -1].strip().casefold() not in extensions
        ):
            break
        name = name[:opening].strip()

    return name


def _normalize_character_name(name):
    return _character_name_without_extension(name).casefold()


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


def get_scene_context(sp, scene_line=None):
    """Return the complete scene containing the requested line, without mutations."""
    lines = sp.lines
    cursor_line = sp.line

    if scene_line is not None:
        if type(scene_line) is not int or scene_line < 0:
            raise ValueError("scene_line must be a non-negative integer.")
        if scene_line >= len(lines):
            raise ValueError("scene_line is outside the screenplay.")
        reference_line = scene_line
    elif not lines:
        return {
            "scene_header": None,
            "start_line": None,
            "end_line": None,
            "cursor_line": cursor_line,
            "characters": [],
            "lines": [],
        }
    else:
        if type(cursor_line) is not int or not 0 <= cursor_line < len(lines):
            raise RuntimeError("The active screenplay has an invalid cursor line.")
        reference_line = cursor_line

    import trelby.screenplay as screenplay

    start_line = None
    for index in range(reference_line, -1, -1):
        if lines[index].lt == screenplay.SCENE:
            start_line = index
            break

    if start_line is None:
        return {
            "scene_header": None,
            "start_line": None,
            "end_line": None,
            "cursor_line": cursor_line,
            "characters": [],
            "lines": [],
        }

    end_line = len(lines) - 1
    for index in range(start_line + 1, len(lines)):
        if lines[index].lt == screenplay.SCENE:
            end_line = index - 1
            break

    type_names = line_type_names()
    scene_lines = [
        _line_data(index, lines[index], type_names)
        for index in range(start_line, end_line + 1)
    ]
    characters = []
    seen_characters = set()
    for index in range(start_line, end_line + 1):
        line = lines[index]
        if line.lt != screenplay.CHARACTER:
            continue
        character_name = _character_name_without_extension(line.text)
        normalized_name = character_name.casefold()
        if normalized_name and normalized_name not in seen_characters:
            seen_characters.add(normalized_name)
            characters.append(character_name)

    return {
        "scene_header": _utf8_text(lines[start_line].text),
        "start_line": start_line,
        "end_line": end_line,
        "cursor_line": cursor_line,
        "characters": characters,
        "lines": scene_lines,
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
