"""The files' own variants: words of one source column read as one ("Fondation" / "Fondations",
"Mec." / "Mechanical"), generated from every loaded file, in memory.

A. Every term keeps its source column (``COLUMNS``, XER table.field). A group never crosses a
   column, so a common word of an activity name never joins a WBS name.
B. Written rules only, no clustering:
   - folding: case, accents and the letters œ, æ, ø, ß ("Béton" / "beton" are one word, "Œuvre" /
     "oeuvre" too);
   - plural, French or English: w / w+s, w / w+es, -al / -aux;
   - an abbreviation written with its dot ("Mec.", "Elec.", 3+ letters) and the one longer
     word of the column it begins.
C. Two words of 6+ letters with the same first letter, one letter added, removed or changed
   ("Instalation" / "Installation"), are never grouped: on public XER files the rule joined
   different words ("screed" / "screen", "coarse" / "course", "lighting" / "lightning") and no
   frequency told them from a typo ("gybsum" / "gypsum"). ``near_spellings_from`` lists them;
   ``xerscope lexicon build`` writes them to generated/report.txt for review, and the maintainer
   copies the true typos into curated/. Neither the app nor the Ask field reads that list.
Pure and deterministic: the same files give the same groups, sorted. ``xerscope lexicon build``
writes them to generated/variants.toml; the app derives them per session and never writes them."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Iterator
from collections.abc import Set as AbstractSet
from pathlib import Path

from ...xer import Snapshot
from ..schedule.task_filters import fold
from .lexicon import Lexicon, json_quote, lexicon_from_groups, tables, toml_files, words_of

MIN_ABBREVIATION = 3  # letters of an abbreviation ("Mec.")
MIN_EDITED = 6  # letters of two words one edit apart


def _column_values(snapshot: Snapshot) -> dict[str, list[str]]:
    """The text values of each source column of one file."""
    wbs, tasks, codes, assigned = snapshot.wbs, snapshot.activities, snapshot.code_values, snapshot.assignments
    values = {
        "PROJWBS.wbs_short_name": wbs.get("wbs_short_name"),
        "PROJWBS.wbs_name": wbs.get("wbs_name"),
        "TASK.task_code": tasks.get("task_code"),
        "TASK.task_name": tasks.get("task_name"),
        "ACTVTYPE.actv_code_type": codes.get("code_type"),
        "ACTVCODE.short_name": codes.get("value"),
        "ACTVCODE.actv_code_name": codes.get("name"),
        "RSRC.rsrc_short_name": assigned.get("rsrc_short_name"),
        "RSRC.rsrc_name": assigned.get("rsrc_name"),
    }
    return {column: list(series.dropna().astype(str)) for column, series in values.items() if series is not None}


COLUMNS = (
    "PROJWBS.wbs_short_name",
    "PROJWBS.wbs_name",
    "TASK.task_code",
    "TASK.task_name",
    "ACTVTYPE.actv_code_type",
    "ACTVCODE.short_name",
    "ACTVCODE.actv_code_name",
    "RSRC.rsrc_short_name",
    "RSRC.rsrc_name",
)
GROUPED = tuple(column for column in COLUMNS if column != "TASK.task_code")  # Activity IDs are never variants
Terms = dict[str, tuple[set[str], set[str]]]  # column: (words, abbreviated)


def terms(snapshots: Iterable[Snapshot]) -> Terms:
    """Per column: its folded words (letters only, 3+), and those written as an abbreviation."""
    found: Terms = {}
    for snapshot in snapshots:
        add_terms(found, snapshot)
    return found


def add_terms(found: Terms, snapshot: Snapshot) -> None:
    """Adds one file's terms to ``found``: ``xerscope lexicon build`` reads one export at a time
    and keeps its words only, never the snapshot."""
    for column, values in _column_values(snapshot).items():
        words, abbreviated = found.setdefault(column, (set(), set()))
        for value in values:
            text = fold(value)
            words.update(word for word in re.findall(r"[a-z]+", text) if len(word) >= 3)
            before_a_dot = re.findall(r"(?<![a-z])([a-z]+)\.", text)
            abbreviated.update(word for word in before_a_dot if len(word) >= MIN_ABBREVIATION)


def variants(snapshots: Iterable[Snapshot]) -> dict[str, list[list[str]]]:
    """Per grouped column, its groups of variants (each sorted, the groups sorted); a column
    with no group is left out."""
    return variants_from(terms(snapshots))


def variants_from(found: Terms) -> dict[str, list[list[str]]]:
    """``variants`` of the files whose terms are ``found``."""
    groups = {column: group_words(*found[column]) for column in GROUPED if column in found}
    return {column: column_groups for column, column_groups in groups.items() if column_groups}


def near_spellings_from(found: Terms) -> dict[str, list[tuple[str, str]]]:
    """Per grouped column of the files whose terms are ``found``, its pairs one letter apart (rule C)
    that its groups do not already join (a plural is one letter apart too), sorted; a column with no
    pair is left out."""
    pairs: dict[str, list[tuple[str, str]]] = {}
    for column in found.keys() & GROUPED:
        joined = [set(group) for group in group_words(*found[column])]
        near = _near_spellings(found[column][0])
        pairs[column] = sorted(pair for pair in near if not any(group.issuperset(pair) for group in joined))
    return {column: pairs[column] for column in GROUPED if pairs.get(column)}


def group_words(words: set[str], abbreviated: AbstractSet[str] = frozenset()) -> list[list[str]]:
    """The words of one column joined by the rules B of the module docstring."""
    parent = {word: word for word in words}

    def root(word: str) -> str:
        while parent[word] != word:
            parent[word] = parent[parent[word]]
            word = parent[word]
        return word

    for word, variant in _pairs(words, abbreviated):
        parent[root(word)] = root(variant)
    groups: dict[str, list[str]] = {}
    for word in sorted(words):
        groups.setdefault(root(word), []).append(word)
    return sorted(group for group in groups.values() if len(group) > 1)


def _pairs(words: set[str], abbreviated: AbstractSet[str]) -> list[tuple[str, str]]:
    """Return the words said as one: a singular and its plural, an abbreviation and the one word it begins."""
    pairs = [(word, plural) for word in words for plural in _plurals(word) if plural in words]
    for short in abbreviated & words:
        longer = [word for word in words if word != short and word.startswith(short)]
        if len(longer) == 1:  # the one word of the column it can stand for
            pairs.append((short, longer[0]))
    return pairs


def _near_spellings(words: set[str]) -> list[tuple[str, str]]:
    """Words of 6+ letters, same first letter, one edit apart; compared within length buckets."""
    buckets: dict[tuple[str, int], list[str]] = {}
    for word in sorted(words):
        if len(word) >= MIN_EDITED:
            buckets.setdefault((word[0], len(word)), []).append(word)
    pairs = []
    for (first, size), bucket in buckets.items():
        for other in (*bucket, *buckets.get((first, size + 1), [])):
            pairs += [(word, other) for word in bucket if word < other and _is_one_edit(word, other)]
    return pairs


def _plurals(word: str) -> list[str]:
    forms = [word + "s", word + "es"]
    return forms + ([word[:-2] + "aux"] if word.endswith("al") else [])


def _is_one_edit(word: str, other: str) -> bool:
    """Return whether one letter added, removed or changed makes one of the other (Levenshtein distance 1)."""
    short, long = sorted((word, other), key=len)
    if len(long) - len(short) > 1:
        return False
    if len(short) == len(long):
        return sum(letter != instead for letter, instead in zip(short, long, strict=True)) == 1
    first_gap = next((at for at, letter in enumerate(short) if letter != long[at]), len(short))
    return short[first_gap:] == long[first_gap + 1 :]


def lexicons(*sources: dict[str, list[list[str]]]) -> dict[str, Lexicon]:
    """Each column's groups, from every source (generated in memory, read from a file), as a
    lexicon (word -> the other words of its groups)."""
    columns = sorted({column for groups in sources for column in groups})
    return {
        column: lexicon_from_groups([group for groups in sources for group in groups.get(column, [])])
        for column in columns
    }


def load_variants(*dirs: str | Path) -> dict[str, list[list[str]]]:
    """The groups that name their ``column`` in the ``*.toml`` of ``dirs`` (a file ``xerscope
    lexicon build`` wrote and the company reviewed), per column; a bad file is skipped
    (``load_lexicon`` names it)."""
    found: dict[str, list[list[str]]] = {}
    groups = [group for _, data in _files_read(dirs) for group in tables(data, "group")]
    for group in groups:
        words = words_of(group)
        if words is not None and group.get("column") in GROUPED:
            found.setdefault(group["column"], []).append([word for word in words if isinstance(word, str)])
    return found


def _files_read(dirs: Iterable[str | Path]) -> Iterator[tuple[str, dict]]:
    """Yield the name and the tables of each ``*.toml`` of ``dirs``, a bad one skipped (``load_lexicon`` names it)."""
    for file in toml_files(dirs):
        try:
            data = tomllib.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):  # TOMLDecodeError and UnicodeDecodeError are ValueErrors
            continue
        yield file.name, data


def load_refusals(*dirs: str | Path) -> tuple[list[tuple[str, frozenset[str]]], list[str]]:
    """The ``[[refuse]] column = ..., words = [...]`` tables of the ``*.toml`` of ``dirs`` (the
    hand-edited curated/ folder): words of one column never to read as one. Returns the refusals
    (folded words) and the tables that cannot apply, named: a group whose column gives no words
    (not one of ``GROUPED``), a refusal of no such column or of fewer than two words."""
    refusals: list[tuple[str, frozenset[str]]] = []
    errors: list[str] = []
    for file_name, data in _files_read(dirs):
        read, unusable = _refusals_of(file_name, data)
        refusals += read
        errors += _groups_of_no_column(file_name, data) + unusable
    return refusals, errors


def _refusals_of(file_name: str, data: dict) -> tuple[list[tuple[str, frozenset[str]]], list[str]]:
    """Return the refusals of one file, and the tables that cannot apply, named."""
    refusals, errors = [], []
    for number, table in enumerate(tables(data, "refuse"), start=1):
        words = frozenset(fold(word) for word in words_of(table) or [] if isinstance(word, str) and fold(word))
        if len(words) < 2 or table.get("column") not in GROUPED:
            errors.append(f"{file_name}: refuse #{number} needs a column and two words or more")
        else:
            refusals.append((table["column"], words))
    return refusals, errors


def _groups_of_no_column(name: str, data: dict) -> list[str]:
    """Return one error per group whose column no word is read from."""
    return [
        f"{name}: group #{number} names a column that gives no words"
        for number, table in enumerate(tables(data, "group"), start=1)
        if words_of(table) is not None and "column" in table and table["column"] not in GROUPED
    ]


def refuse(
    groups: dict[str, list[list[str]]], refusals: list[tuple[str, frozenset[str]]]
) -> dict[str, list[list[str]]]:
    """The generated groups less those holding every word of a refusal of their column (dropped
    whole); a column left with no group is left out."""
    kept: dict[str, list[list[str]]] = {}
    for column, column_groups in groups.items():
        refused = [words for refused_column, words in refusals if refused_column == column]
        left = [group for group in column_groups if not _holds_one_of(group, refused)]
        if left:
            kept[column] = left
    return kept


def _holds_one_of(group: list[str], refused: list[frozenset[str]]) -> bool:
    """Return whether ``group`` holds every word of one of the sets ``refused``."""
    words = {fold(word) for word in group}
    return any(together <= words for together in refused)


def counts(groups: dict[str, list[list[str]]]) -> dict[str, int]:
    """Groups per column: what the Debug page shows (counts, never the words)."""
    return {column: len(column_groups) for column, column_groups in sorted(groups.items())}


def to_toml(groups: dict[str, list[list[str]]]) -> str:
    """The groups as a lexicon file (``[[group]] column = ..., words = [...]``), for review; the
    folder XERSCOPE_LEXICON names reads it as any lexicon file (the column is kept as a note)."""
    lines = ["# Variants generated from the files, one source column per group (xerscope lexicon build).", ""]
    for column, column_groups in sorted(groups.items()):
        for group in column_groups:
            lines += [
                "[[group]]",
                f"column = {json_quote(column)}",
                f"words = [{', '.join(map(json_quote, group))}]",
                "",
            ]
    return "\n".join(lines)
