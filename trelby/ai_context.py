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
