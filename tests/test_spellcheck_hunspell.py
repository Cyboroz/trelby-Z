"""
Test per il modulo spellcheck_hunspell.py
"""

import pytest

from trelby.spellcheck_hunspell import (
    HunspellChecker,
    discover_dictionaries,
    is_hunspell_available,
    load_hunspell_dictionaries,
)


def test_is_hunspell_available():
    """Test della funzione is_hunspell_available."""
    result = is_hunspell_available()
    assert isinstance(result, bool)


def test_discover_dictionaries(tmp_path):
    """Test della funzione discover_dictionaries con file temporanei."""
    test_dir = tmp_path / "test_dicts"
    test_dir.mkdir()

    dic_file = test_dir / "it_IT.dic"
    dic_file.write_text("test\nword\n", encoding="utf-8")

    aff_file = test_dir / "it_IT.aff"
    aff_file.write_text("SET UTF-8\n", encoding="utf-8")

    result = discover_dictionaries([str(test_dir)])
    assert "it_IT" in result
    assert result["it_IT"] == (str(dic_file), str(aff_file))

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    result_empty = discover_dictionaries([str(empty_dir)], include_defaults=False)
    assert result_empty == {}


def test_hunspell_checker_basic(tmp_path):
    """Test base della classe HunspellChecker."""
    test_dir = tmp_path / "test_dicts"
    test_dir.mkdir()

    dic_file = test_dir / "it_IT.dic"
    dic_file.write_text("ciao\nmondo\nparola\n", encoding="utf-8")

    aff_file = test_dir / "it_IT.aff"
    aff_file.write_text("SET UTF-8\n", encoding="utf-8")

    checker = HunspellChecker(str(dic_file), str(aff_file))
    assert checker is not None
    assert checker.dic_path == str(dic_file)
    assert checker.aff_path == str(aff_file)


def test_hunspell_checker_session_dict(tmp_path):
    """Test del dizionario personale della sessione."""
    test_dir = tmp_path / "test_dicts"
    test_dir.mkdir()

    dic_file = test_dir / "it_IT.dic"
    dic_file.write_text("ciao\nmondo\n", encoding="utf-8")

    aff_file = test_dir / "it_IT.aff"
    aff_file.write_text("SET UTF-8\n", encoding="utf-8")

    checker = HunspellChecker(str(dic_file), str(aff_file))
    session_dict = checker.get_session_dict()
    assert isinstance(session_dict, set)
    assert len(session_dict) == 0

    checker.add_word("test")
    session_dict = checker.get_session_dict()
    assert "test" in session_dict
    assert len(session_dict) == 1

    checker.add_word("parola")
    session_dict = checker.get_session_dict()
    assert "test" in session_dict
    assert "parola" in session_dict
    assert len(session_dict) == 2


def test_hunspell_checker_add_word_case_insensitive(tmp_path):
    """Test dell'aggiunta di parole con case insensitive."""
    test_dir = tmp_path / "test_dicts"
    test_dir.mkdir()

    dic_file = test_dir / "it_IT.dic"
    dic_file.write_text("ciao\nmondo\n", encoding="utf-8")

    aff_file = test_dir / "it_IT.aff"
    aff_file.write_text("SET UTF-8\n", encoding="utf-8")

    checker = HunspellChecker(str(dic_file), str(aff_file))
    checker.add_word("Test")
    checker.add_word("TEST")
    checker.add_word("test")

    session_dict = checker.get_session_dict()
    assert len(session_dict) == 1
    assert "test" in session_dict


def test_load_hunspell_dictionaries(tmp_path):
    """Test della funzione load_hunspell_dictionaries."""
    test_dir = tmp_path / "test_dicts"
    test_dir.mkdir()

    dic_file = test_dir / "it_IT.dic"
    dic_file.write_text("ciao\nmondo\n", encoding="utf-8")

    aff_file = test_dir / "it_IT.aff"
    aff_file.write_text("SET UTF-8\n", encoding="utf-8")

    result = load_hunspell_dictionaries([str(test_dir)])
    assert "it_IT" in result
    assert isinstance(result["it_IT"], HunspellChecker)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
