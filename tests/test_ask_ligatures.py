"""A name written with "œ", "æ", "ø" or "ß" and the same name spelt out are one, whichever the reader types.

Expected sets read by hand on the names below; the letters are those of Unicode CLDR's Latin-ASCII transform.
"""

import pytest
from askkit import kept
from xerkit import snap, todo

pytestmark = pytest.mark.oracle("property")

NAMES = {"G1": "Gros œuvre", "G2": "Gros oeuvre", "G3": "Straße", "G4": "Strasse", "G5": "Ærø", "G6": "Main d'œuvre"}


@pytest.mark.parametrize(
    ("sentence", "tasks"),
    [
        ("gros œuvre", {"G1", "G2"}),
        ("gros oeuvre", {"G1", "G2"}),
        ("œuvre", {"G1", "G2", "G6"}),
        ("ŒUVRE", {"G1", "G2", "G6"}),
        ("strasse", {"G3", "G4"}),
        ("straße", {"G3", "G4"}),
        ("aero", {"G5"}),
        ("main d'oeuvre", {"G6"}),
        ("main d’œuvre", {"G6"}),
    ],
)
def test_each_spelling_finds_both(sentence, tasks):
    assert kept(sentence, snap([todo(code, task_name=name) for code, name in NAMES.items()])) == tasks
