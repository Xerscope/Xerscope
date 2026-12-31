"""A sentence turned into filters the reader picks: "critical not started in civil works".

The one entry point the rest of xerscope imports for the Ask field; the parts are in ``analysis/ask/``. A bilingual
(English / French) grammar over the file's own words: a number never comes from it, a filter picked is a set the
reader could have built by hand.
"""

from __future__ import annotations

from .ask.funnel import funnel_line
from .ask.generated import counts as variant_counts
from .ask.generated import lexicons, load_refusals, load_variants, near_spellings_from, refuse, terms, variants
from .ask.generated import to_toml as variants_toml
from .ask.lexicon import CURATED, GENERATED, Lexicon, load_lexicon
from .ask.parser import MAX_CHARS
from .ask.proposals import (
    Asked,
    Population,
    Slot,
    counts,
    funnel_of,
    is_period,
    likeliest,
    names_level_of_effort,
    propose,
    said_in_list,
)
from .ask.vocab import Vocabulary, vocabulary
from .schedule.task_filters import fold

__all__ = [
    "CURATED",
    "GENERATED",
    "MAX_CHARS",
    "Asked",
    "Lexicon",
    "Population",
    "Slot",
    "Vocabulary",
    "counts",
    "fold",
    "funnel_line",
    "funnel_of",
    "is_period",
    "lexicons",
    "likeliest",
    "load_lexicon",
    "load_refusals",
    "load_variants",
    "names_level_of_effort",
    "near_spellings_from",
    "propose",
    "said_in_list",
    "refuse",
    "terms",
    "variant_counts",
    "variants",
    "variants_toml",
    "vocabulary",
]
