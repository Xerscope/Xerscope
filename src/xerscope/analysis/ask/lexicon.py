"""A company's trade words, read as one: "mécanique" for "Mechanical", "CVC" for "HVAC".

None ships with the package: the words live in the private folder XERSCOPE_LEXICON names,
outside the repository, as ``[[group]] words = [...]`` tables. That folder holds two:
``generated/`` (the files' variants, written by ``xerscope lexicon build`` only) and ``curated/``
(edited by hand: trade words, refusals of generated groups)."""

from __future__ import annotations

import json
import os
import tempfile
import tomllib
from collections.abc import Iterable
from pathlib import Path

from ..schedule.task_filters import fold

Lexicon = dict[str, tuple[str, ...]]  # folded word -> the other words of its group
GENERATED, CURATED = "generated", "curated"  # the folders of XERSCOPE_LEXICON


def lexicon_from_groups(groups: list[list[str]]) -> Lexicon:
    """Groups of words read as one (each word folded; a group of fewer than two is dropped)."""
    lexicon: dict[str, list[str]] = {}
    for group in groups:
        words = [fold(word) for word in group if isinstance(word, str) and fold(word)]
        if len(words) < 2:
            continue
        for word in words:
            lexicon.setdefault(word, []).extend(other for other in words if other != word)
    return {word: tuple(dict.fromkeys(others)) for word, others in lexicon.items()}


def tables(data: dict, key: str) -> list:
    """The ``[[key]]`` tables of a TOML file edited by hand; a single value written in their place
    (``key = "x"``) is one entry, for the caller to refuse by its number."""
    value = data.get(key, [])
    return value if isinstance(value, list) else [value]


def words_of(table: object) -> list | None:
    """The ``words`` list of a table, None when the table is not one or has no such list."""
    words = table.get("words") if isinstance(table, dict) else None
    return words if isinstance(words, list) else None


def _read_tables(file: Path) -> tuple[dict, str]:
    """Return the tables of a lexicon file (none when it cannot be read) and what is wrong with it."""
    try:
        data = tomllib.loads(file.read_text(encoding="utf-8"))
    except UnicodeDecodeError as error:  # its message quotes the byte
        return {}, f"not UTF-8 at byte {error.start}"
    except (OSError, tomllib.TOMLDecodeError) as error:
        return {}, str(error)
    except RecursionError:
        return {}, "TOML too deeply nested"
    unknown = data.keys() - {"group", "refuse"}  # named, and the rest is read
    return data, "a key other than [[group]] and [[refuse]]" if unknown else ""


def toml_files(dirs: Iterable[str | Path]) -> list[Path]:
    """Return the ``*.toml`` of each folder of ``dirs`` that exists, sorted within it."""
    folders = [Path(folder).expanduser() for folder in dirs]
    return [file for folder in folders if folder.is_dir() for file in sorted(folder.glob("*.toml"))]


def load_lexicon(*dirs: str | Path) -> tuple[Lexicon, list[str]]:
    """Every ``*.toml`` of ``dirs`` (the folder XERSCOPE_LEXICON names). Returns the lexicon and
    the load errors (never fatal). A file is skipped whole and named with where it fails when it is
    not UTF-8 (its byte), not TOML (tomllib's line and column), nested too deeply, or holds a group
    that is not a table with a list of words (its number). A key other than ``[[group]]`` and
    ``[[refuse]]`` is reported (never named: a key can be a word) and the rest is read."""
    groups: list[list[str]] = []
    errors: list[str] = []
    for file in toml_files(dirs):
        data, error = _read_tables(file)
        if error:
            errors.append(f"{file.name}: {error}")
        found = tables(data, "group")
        bad = [number for number, table in enumerate(found, start=1) if words_of(table) is None]
        if bad:
            errors.append(f"{file.name}: group #{bad[0]} needs a list of words")
            continue
        # a group naming its source column (generated.load_variants) holds within that column only
        groups += [table["words"] for table in found if "column" not in table]
    return lexicon_from_groups(groups), errors


def write_private(path: Path, text: str) -> None:
    """Replace ``path`` whole: a temporary file of the same folder (0600, not *.toml, so no reader
    takes it for a lexicon), then a rename; a reader sees the old file or the new one."""
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def json_quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)
