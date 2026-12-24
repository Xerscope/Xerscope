"""Matching text the way a planner types it: folded, whole words, a typo at most."""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable

import pandas as pd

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

_LEXEME = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"  # 2026-12-31
    r"|\d{1,2}/\d{1,2}(?:/\d{2,4})?"  # 31/12, 31/12/2026
    r"|(?<![a-z0-9])-\d+(?:[.,]\d+)?"  # a negative number; "el-100" and "10-20" keep their two parts
    r"|[a-z0-9]+(?:[.,]\d+)?"  # words, Activity IDs, numbers (10, 10.5, 10,5)
    r"|<=|>=|[<>=%(),]"
)


def fold(text) -> str:
    """Lower-case without accents, for matching: fold("Béton") == "beton"."""
    text = "" if text is None or (not isinstance(text, str) and pd.isna(text)) else str(text)
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def plain(text: str) -> str:
    """A label as the folded sentence spells it: letters and digits, single spaces ("Mechanical &
    electrical" -> "mechanical electrical")."""
    return re.sub(r"[^a-z0-9]+", " ", fold(text)).strip()


def words_of(text: str) -> list[str]:
    """The folded words (letters and digits) of a text."""
    return [w for w in re.split(r"[^a-z0-9]+", fold(text)) if w]


_WITH_UNIT = re.compile(r"(\d+(?:[.,]\d+)?)(d|j|h|hr|hrs|jo|wd)")


def tokens(text: str) -> list[str]:
    """The folded sentence as tokens: words, numbers, dates, comparison signs, parentheses; a
    number glued to its unit ("10d", "8h") is two tokens."""
    found = []
    signs = str.maketrans({"≤": "<=", "≥": ">=", "\u2212": "-"})  # U+2212: the typographic minus
    for token in _LEXEME.findall(fold(text).translate(signs)):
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
