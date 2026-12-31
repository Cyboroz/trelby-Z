"""Pure-Python Hunspell/LibreOffice dictionary support for Trelby-Z.

This module intentionally has no wxPython dependency so it can be unit-tested
and reused independently from the UI.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


# Detect optional Hunspell backends without crashing on import.
_BACKEND: Optional[str] = None

try:
    import spylls.hunspell  # type: ignore

    _BACKEND = "spylls"
except Exception:
    try:
        import hunspell  # type: ignore

        _BACKEND = "hunspell"
    except Exception:
        try:
            import cyhunspell  # type: ignore

            _BACKEND = "cyhunspell"
        except Exception:
            _BACKEND = None


def is_hunspell_available() -> bool:
    """Return True if at least one Python Hunspell backend is importable."""
    return _BACKEND is not None


def _default_search_dirs() -> List[Path]:
    """Return standard directories where LibreOffice/Hunspell dictionaries live."""
    dirs: List[Path] = []

    # Project-local dictionaries folder: trelby/dicts/
    project_dicts = Path(__file__).resolve().parent / "dicts"
    dirs.append(project_dicts)

    # User home folders
    home = Path.home()
    dirs.extend(
        [
            home / ".trelbyz" / "dicts",
            home / ".local" / "share" / "hunspell",
        ]
    )

    if sys.platform.startswith("win"):
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        program_files_x86 = os.environ.get(
            "ProgramFiles(x86)", r"C:\Program Files (x86)"
        )
        for base in (program_files, program_files_x86):
            lo_ext = Path(base) / "LibreOffice" / "share" / "extensions"
            if lo_ext.is_dir():
                for child in lo_ext.iterdir():
                    if child.is_dir() and child.name.startswith("dict-"):
                        dirs.append(child)
    elif sys.platform == "darwin":
        dirs.extend(
            [
                Path("/Library/Spelling"),
                home / "Library" / "Spelling",
                Path("/Applications/LibreOffice.app/Contents/Resources/extensions"),
            ]
        )
    else:
        dirs.extend(
            [
                Path("/usr/share/hunspell"),
                Path("/usr/share/myspell"),
                Path("/usr/share/myspell/dicts"),
                Path("/usr/lib/libreoffice/share/extensions"),
            ]
        )

    return dirs


def discover_dictionaries(
    extra_dirs: Optional[Iterable[str | os.PathLike[str]]] = None,
    include_defaults: bool = True,
) -> Dict[str, Tuple[str, str]]:
    """Discover `<lang>.dic` / `<lang>.aff` dictionary pairs.

    Returns an alphabetically sorted dict mapping language codes (e.g. ``"it_IT"``)
    to ``(dic_path, aff_path)`` string tuples.
    """
    search_dirs: List[Path] = []
    if extra_dirs:
        for d in extra_dirs:
            search_dirs.append(Path(d))
    if include_defaults:
        search_dirs.extend(_default_search_dirs())

    found: Dict[str, Tuple[str, str]] = {}

    for directory in search_dirs:
        if not directory.is_dir():
            continue
        try:
            entries = list(directory.iterdir())
        except OSError:
            continue

        for entry in entries:
            if not entry.is_file() or entry.suffix.lower() != ".dic":
                continue
            aff_path = entry.with_suffix(".aff")
            if not aff_path.is_file():
                continue
            lang = entry.stem
            if lang not in found:
                found[lang] = (str(entry), str(aff_path))

    return dict(sorted(found.items(), key=lambda item: item[0]))




class HunspellChecker:
    """Lightweight wrapper around available Hunspell backends with safe fallback."""

    def __init__(
        self,
        dic_path: Optional[str] = None,
        aff_path: Optional[str] = None,
        user_dict_path: Optional[str] = None,
    ) -> None:
        self.dic_path = dic_path
        self.aff_path = aff_path
        self.user_dict_path = user_dict_path
        self.user_words: set[str] = set()
        self._engine = None

        if user_dict_path:
            self.load_user_words(user_dict_path)

        if dic_path and aff_path and is_hunspell_available():
            self._init_engine(dic_path, aff_path)

    def _init_engine(self, dic_path: str, aff_path: str) -> None:
        try:
            if _BACKEND == "spylls":
                import spylls.hunspell  # type: ignore

                base = str(Path(dic_path).with_suffix(""))
                self._engine = spylls.hunspell.Dictionary.from_files(base)
            elif _BACKEND == "hunspell":
                import hunspell  # type: ignore

                self._engine = hunspell.HunSpell(dic_path, aff_path)
            elif _BACKEND == "cyhunspell":
                import cyhunspell  # type: ignore

                self._engine = cyhunspell.Hunspell(dic_path, aff_path)
        except Exception:
            self._engine = None

    def get_session_dict(self) -> set[str]:
        """Return a copy of the in-memory session dictionary."""
        return set(self.user_words)

    def check(self, word: str) -> bool:
        """Return True if *word* is spelled correctly (or in fallback mode)."""
        if not word:
            return True

        cleaned = word.strip()
        if not cleaned:
            return True

        if cleaned.lower() in self.user_words:
            return True

        if self._engine is None:
            return True

        try:
            if _BACKEND == "spylls":
                if self._engine.lookup(cleaned):
                    return True
                if "'" in cleaned:
                    part = cleaned.split("'", 1)[1]
                    if part and self._engine.lookup(part):
                        return True
                return False
            else:
                if self._engine.spell(cleaned):
                    return True
                if "'" in cleaned:
                    part = cleaned.split("'", 1)[1]
                    if part and self._engine.spell(part):
                        return True
                return False
        except Exception:
            return True

    def suggest(self, word: str, limit: int = 10) -> List[str]:
        """Return up to *limit* spelling suggestions for *word*."""
        if not word or self._engine is None or limit <= 0:
            return []

        try:
            results = list(self._engine.suggest(word))
            return results[:limit]
        except Exception:
            return []

    def add_word(self, word: str) -> None:
        """Add *word* (lowercased) to the in-memory personal dictionary."""
        cleaned = word.strip().lower()
        if not cleaned:
            return
        self.user_words.add(cleaned)
        if self._engine is not None and hasattr(self._engine, "add"):
            try:
                self._engine.add(cleaned)
            except Exception:
                pass

    def load_user_words(self, path: str) -> None:
        """Load personal dictionary words from a UTF-8 text file."""
        p = Path(path)
        if not p.is_file():
            return
        for line in p.read_text(encoding="utf-8").splitlines():
            w = line.strip().lower()
            if w:
                self.user_words.add(w)

    def save_user_words(self, path: Optional[str] = None) -> None:
        """Save personal dictionary words to a UTF-8 text file."""
        target = path or self.user_dict_path
        if not target:
            return
        p = Path(target)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(sorted(self.user_words)) + "\n", encoding="utf-8")


def load_hunspell_dictionaries(
    extra_dirs: Optional[Iterable[str | os.PathLike[str]]] = None,
) -> Dict[str, HunspellChecker]:
    """Discover dictionaries and return a mapping `{lang: HunspellChecker}`."""
    discovered = discover_dictionaries(extra_dirs=extra_dirs)
    return {
        lang: HunspellChecker(dic_path, aff_path)
        for lang, (dic_path, aff_path) in discovered.items()
    }
