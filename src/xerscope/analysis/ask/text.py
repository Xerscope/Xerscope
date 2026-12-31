"""Matching text the way a planner types it: folded, whole words, a typo at most."""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable

from ..schedule.task_filters import fold

# A typo is read only between a word of 5+ letters, no digit, and a name or grammar phrase of
# 5+ letters starting with the same letter, at a difflib ratio of FUZZY or more ("mecanque" /
# "mecanique" = 0.94; "starting" / "setting" = 0.80, refused). At most MAX_FUZZY words of a
# sentence are tried per pass, each against the names of close length only: no pass grows as
# unknown words x the file's words.
FUZZY = 0.85
MAX_FUZZY = 5

# words that carry no filter, dropped before the leftover becomes a text search. "tâche",
# "task", "activité" do not filter the activity type: milestones stay in "tâches critiques".
_STOP_WORDS = """
    a au aux avec ce ces cette d de des du en l la le les pour qui que quoi sur un une tout toute
    tous toutes dans lot phase partie est sont ont c qu celles ceux montre montrer affiche afficher voir
    filtre filtrer activite activites tache taches noeud branche moi
    the an of in on for with all every any at to from by is are that which ones show list display
    filter task tasks activity activities wbs node branch me
    """
STOP = frozenset(_STOP_WORDS.split())

# A word is letters and digits of any alphabet, as the file writes it: "10Ω", "КЖ1", "3号楼". It keeps the vowel signs
# that South and South-East Asian scripts (U+0900 to U+17FF) write as combining marks, which \w leaves out: without
# them "हिन्दी" is cut into pieces.
_MARKS = "".join(c for c in map(chr, range(0x0900, 0x1800)) if unicodedata.category(c).startswith("M"))
_WORD = rf"[^\W_](?:[^\W_]|[{_MARKS}])*"

# Its parts, one alphabet each: "泵P101安装" holds "p101", "Φ200" holds "200"
_LATIN = r"[0-9a-z\u00df-\u00f6\u00f8-\u024f\u0250-\u02af\u1e00-\u1eff]"  # with "ł", "đ", which fold keeps
_OTHER = rf"(?:(?!{_LATIN})[^\W_])"
_PART = rf"{_LATIN}+|{_OTHER}(?:{_OTHER}|[{_MARKS}])*"

# "Ø200", "200Ø", "ø 110", "4xØ16": the diameter sign, not the Norwegian letter, which stands beside letters ("Rør",
# "SØ1"); "Φ200", the Greek letter written for it before a size
_DIAMETER = re.compile(
    r"(?:(?<![^\W\d_])|(?<=\dx)|(?<=\dX))[øØΦφ](?=\d)|(?<![^\W\d_])[øØ](?=\s+\d)|(?<=\d)[øØ](?![^\W\d_])"
)

# the "y" of French "there is" ("il y a", "y a-t-il", "y en a") and of "qu'y", "n'y": a pronoun, no branch coded Y
_FRENCH_THERE = re.compile(
    r"(?<=\w['’])y(?![^\W_])|(?<![^\W_])y(?=[ -](?:en[ -])?(?:a|avait|aura|aurait|avoir)(?![^\W_]))",
    re.IGNORECASE,
)

_LEXEME = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"  # 2026-12-31
    r"|\d{1,2}/\d{1,2}(?:/\d{2,4})?"  # 31/12, 31/12/2026
    r"|(?<![^\W_])-\d+(?:[.,]\d+)?"  # a negative number; "el-100" and "10-20" keep their two parts
    rf"|{_WORD}(?:[.,]\d+)?"  # words of any alphabet, Activity IDs, numbers (10, 10.5, 10,5)
    r"|<=|>=|[<>=%(),]"
)


def plain(text: str) -> str:
    """A label as the folded sentence spells it: letters and digits, single spaces ("Mechanical &
    electrical" -> "mechanical electrical")."""
    return " ".join(words_of(text))


def words_of(text: str) -> list[str]:
    """The folded words (letters and digits) of a text."""
    return re.findall(_WORD, _folded(text))


def is_written(name: str, typed: str) -> bool:
    """Return whether ``typed`` holds ``name`` as it is, no letter or digit touching it."""
    return re.search(rf"(?<!\w){re.escape(name.casefold())}(?!\w)", typed) is not None


# the French nouns in "ail" whose plural is in "aux" (the others take "s": "détails")
_AIL_TO_AUX = frozenset({"bail", "soupirail", "travail", "vantail", "vitrail"})


def parts_of(word: str) -> list[str]:
    """Return the runs of one alphabet in a folded word: Latin letters and digits, or the letters of the others."""
    return re.findall(_PART, word)


def is_same_word(asked: str, held: str) -> bool:
    """Return whether two folded words are one, or the singular and the plural of one ("box", "boxes")."""
    return held in _with_plurals(asked) or asked in _with_plurals(held)


def number_forms(word: str) -> list[str]:
    """Return the folded ``word`` in its singular and its plural (``is_same_word``), in the order of the letters."""
    cut = (word[:-1], word[:-2], f"{word[:-3]}y", f"{word[:-3]}al", f"{word[:-3]}ail")
    return sorted(form for form in _with_plurals(word).union(cut) if is_same_word(word, form))


def _with_plurals(word: str) -> set[str]:
    """Return ``word`` and the plurals it may take.

    English: "s", "es" after a sibilant, "ies" for the "y" after a consonant. French: "x" after "au", "eu" or
    "ou", "aux" for "al" and for the nouns of ``_AIL_TO_AUX``. A word of one or two letters has none: the axis "A"
    is not "as", "GA" is not "gas".
    """
    forms = {word}
    if len(word) < 3:
        return forms
    forms.add(f"{word}s")
    if word.endswith(("s", "x", "z", "ch", "sh")):
        forms.add(f"{word}es")
    if word.endswith(("au", "eu", "ou")):
        forms.add(f"{word}x")
    if word.endswith("y") and word[-2] not in "aeiou":
        forms.add(f"{word[:-1]}ies")
    if word.endswith("al"):
        forms.add(f"{word[:-2]}aux")
    if word in _AIL_TO_AUX:
        forms.add(f"{word[:-3]}aux")
    return forms


def _folded(text: str) -> str:
    """Return ``text`` folded, the diameter signs taken out: ``fold`` would spell each as the letter "o"."""
    return fold(_DIAMETER.sub(" ", text))


_WITH_UNIT = re.compile(r"(\d+(?:[.,]\d+)?)(d|j|h|hr|hrs|jo|wd)")


_SHORT_NOT = re.compile(r"(?<=[a-z])n['’]t\b")  # "isn't", "haven’t": the verb, then "not"


# "03/03-12/03", as the page labels a range: a dash between two day/month dates says "to". An ISO date keeps its own.
_DATE_DASH = re.compile(r"(\d{1,2}/\d{1,2}(?:/\d{2,4})?) ?[-–—] ?(?=\d{1,2}/\d{1,2})")


def tokens(text: str) -> list[str]:
    """The folded sentence as tokens: words, numbers, dates, comparison signs, parentheses; a
    number glued to its unit ("10d", "8h") is two tokens."""
    found = []
    signs = str.maketrans({"≤": "<=", "≥": ">=", "\u2212": "-"})  # U+2212: the typographic minus
    folded = _folded(_FRENCH_THERE.sub(" ", text))
    said = _DATE_DASH.sub(r"\1 to ", _SHORT_NOT.sub(" not", folded.translate(signs)))
    for token in _LEXEME.findall(said):
        glued = _WITH_UNIT.fullmatch(token)
        found += list(glued.groups()) if glued else [token]
    return found


# common words a typo pass never reads as a label ("long" is not "Long-lead", "next" not "nest")
_COMMON_WORDS = """
    next this last long short week weeks month start starting end ending time first early high low big small
    new old more less what which when where how why who need want give make take see get set week today
    prochain prochaine dernier derniere semaine mois debut fin long longue court courte tous quand quel quelle
    """
COMMON = frozenset(_COMMON_WORDS.split())


def typo_word(word: str) -> bool:
    """A word a typo pass may read: 5+ letters, no digit (never an Activity ID: "A1000" is not
    "A1001"), not a stop word nor a common word."""
    return len(word) >= 5 and not any(c.isdigit() for c in word) and word not in STOP and word not in COMMON


def closest(word: str, phrases: Iterable[str]) -> str | None:
    """The phrase ``word`` may misspell: "critque" finds "critique", "crnae" finds "crane"; None: nothing is close.

    Both of 5+ letters, with the same first letter and a length within 2, at a ratio of FUZZY or more; else the
    same letters in another order.
    """
    if not typo_word(word.split()[-1]):  # the typo is in the last word
        return None
    near = [
        phrase
        for phrase in phrases
        if len(phrase) >= 5 and phrase[:1] == word[:1] and abs(len(phrase) - len(word)) <= 2
    ]
    found = difflib.get_close_matches(word, near, n=1, cutoff=FUZZY)
    swapped = [phrase for phrase in near if sorted(phrase) == sorted(word)]
    return next(iter(found + swapped), None)
